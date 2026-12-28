"""Live Multi-Sensor Visual Scope & Gwendolyn Telemetry Feed.

Polls Vector 1A's /v1/state for all active body sensors:
  - Civet Pressure (kPa)
  - ReStim IMU Hip-Thrust Velocity (mm/s) & Position (mm)
  - ReStim AS5311 Position / Diameter
  - Pawprints Movement Score & Inclination Change (Δ°)
  - Heart Rate (BPM)

Provides:
  1. `open_scope(parent, vector_base)` — live dark-mode multi-trace waveform popout
     (similar to Vector's Signal Quality popout) with per-sensor checkboxes.
  2. `install(gw, log)` — injects a concise `[Live Body Sensors]` line into
     Gwendolyn's LLM context whenever ReStim IMU, AS5311, or Pawprints inclination
     is streaming so she weaves real-time physical cues into her narration.
"""
from __future__ import annotations

import collections
import json
import threading
import time
import urllib.request
from typing import Any

TRACES: tuple[tuple[str, str, str, float, float], ...] = (
    ("civet_kpa", "Civet (kPa)", "#2dd4bf", 0.0, 20.0),
    ("imu_vel", "ReStim IMU Vel (mm/s)", "#fbbf24", 0.0, 200.0),
    ("imu_pos", "ReStim IMU Pos (mm)", "#fb923c", -30.0, 30.0),
    ("as5311", "ReStim AS5311", "#a78bfa", 0.0, 100.0),
    ("paw_move", "Pawprints Move", "#38bdf8", 0.0, 40.0),
    ("paw_inc", "Pawprints Angle (Δ°)", "#f472b6", 0.0, 60.0),
    ("hr_bpm", "Heart Rate (BPM)", "#fb7185", 50.0, 160.0),
)


def _fetch_state(vector_base: str, timeout: float = 0.6) -> dict[str, Any]:
    url = f"{vector_base.rstrip('/')}/v1/state"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace") or "{}")


def extract_sensor_sample(state: dict[str, Any]) -> dict[str, float | None]:
    out: dict[str, float | None] = {k: None for k, *_ in TRACES}
    if not isinstance(state, dict):
        return out

    pc = state.get("pressure_control") or {}
    ps = pc.get("sensor") or {}
    if ps.get("fresh") and ps.get("pressure_kpa") is not None:
        out["civet_kpa"] = float(ps["pressure_kpa"])

    rs = state.get("restim_sensors") or {}
    imu = rs.get("imu") or {}
    if imu.get("fresh"):
        if imu.get("velocity_mm_s") is not None:
            out["imu_vel"] = float(imu["velocity_mm_s"])
        if imu.get("position_mm") is not None:
            out["imu_pos"] = float(imu["position_mm"])
    as5 = rs.get("as5311") or {}
    if as5.get("fresh") and as5.get("value") is not None:
        out["as5311"] = float(as5["value"])

    paw = state.get("pawprints") or {}
    pm = paw.get("motion") or {}
    if paw.get("fresh"):
        if pm.get("score") is not None:
            out["paw_move"] = float(pm["score"])
        if pm.get("inclination_delta_deg") is not None:
            out["paw_inc"] = float(pm["inclination_delta_deg"])

    for hr_key in ("heart_rate", "heart_tempo", "hr"):
        hr = state.get(hr_key)
        if isinstance(hr, dict):
            bpm = hr.get("bpm") or hr.get("heart_rate_bpm")
            if bpm is not None:
                try:
                    out["hr_bpm"] = float(bpm)
                    break
                except (TypeError, ValueError):
                    pass
    return out


def format_sensor_context(state: dict[str, Any]) -> str:
    """Compact 1-line summary of ReStim IMU, AS5311, and Pawprints inclination for Gwendolyn."""
    parts: list[str] = []
    rs = (state or {}).get("restim_sensors") or {}
    imu = rs.get("imu") or {}
    if imu.get("fresh"):
        vel = float(imu.get("velocity_mm_s") or 0.0)
        pos = float(imu.get("position_mm") or 0.0)
        tilt = float(imu.get("tilt_deg") or 0.0)
        cadence = "still" if vel < 8 else ("gentle rocking" if vel < 30 else ("steady hip thrusting" if vel < 80 else "vigorous thrusting"))
        parts.append(f"ReStim IMU ({cadence}: vel={vel:.0f} mm/s, pos={pos:+.1f} mm, tilt={tilt:.0f}°)")

    as5 = rs.get("as5311") or {}
    if as5.get("fresh") and as5.get("value") is not None:
        parts.append(f"ReStim AS5311={float(as5['value']):.1f}")

    paw = (state or {}).get("pawprints") or {}
    pm = paw.get("motion") or {}
    if paw.get("fresh") and pm.get("inclination_delta_deg") is not None:
        parts.append(f"Pawprints inclination Δ={float(pm['inclination_delta_deg']):.1f}° (abs={float(pm.get('inclination_deg') or 0.0):.1f}°)")

    return " | ".join(parts)


class SensorScopeWindow:
    def __init__(self, parent: Any, vector_base: str = "http://127.0.0.1:11436") -> None:
        import tkinter as tk
        from tkinter import ttk

        self.vector_base = vector_base
        self.win = tk.Toplevel(parent)
        self.win.title("Live Multi-Sensor Telemetry Scope (Civet · ReStim IMU · AS5311 · Pawprints · HR)")
        self.win.geometry("860x480")
        self.win.configure(bg="#0f172a")

        self._running = True
        self._lock = threading.Lock()
        self._buf: dict[str, collections.deque] = {k: collections.deque(maxlen=150) for k, *_ in TRACES}
        self._latest: dict[str, float | None] = {k: None for k, *_ in TRACES}
        self._status = "Connecting to Vector…"

        top = tk.Frame(self.win, bg="#0b1220", padx=12, pady=8)
        top.pack(fill="x")
        tk.Label(top, text="Live Multi-Sensor Telemetry Scope", bg="#0b1220", fg="#38bdf8", font=("Segoe UI", 12, "bold")).pack(side="left")
        self.status_var = tk.StringVar(value=self._status)
        tk.Label(top, textvariable=self.status_var, bg="#0b1220", fg="#94a3b8", font=("Segoe UI", 9)).pack(side="right")

        chk_row = tk.Frame(self.win, bg="#1e293b", padx=10, pady=6)
        chk_row.pack(fill="x", padx=10, pady=(8, 6))
        self.enabled_vars: dict[str, tk.BooleanVar] = {}
        self.readout_vars: dict[str, tk.StringVar] = {}
        for idx, (key, label, color, _lo, _hi) in enumerate(TRACES):
            var = tk.BooleanVar(value=True)
            self.enabled_vars[key] = var
            rvar = tk.StringVar(value=f"{label}: —")
            self.readout_vars[key] = rvar
            cb = tk.Checkbutton(
                chk_row,
                textvariable=rvar,
                variable=var,
                bg="#1e293b",
                fg=color,
                selectcolor="#0f172a",
                activebackground="#1e293b",
                activeforeground=color,
                font=("Segoe UI", 9, "bold"),
            )
            cb.grid(row=idx // 4, column=idx % 4, sticky="w", padx=(0, 12), pady=2)

        self.canvas = tk.Canvas(self.win, bg="#0b1220", highlightthickness=1, highlightbackground="#334155")
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.win.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._poll_loop, daemon=True, name="SensorScopePoll").start()
        self._draw_loop()

    def _on_close(self) -> None:
        self._running = False
        try:
            self.win.destroy()
        except Exception:
            pass

    def _poll_loop(self) -> None:
        while self._running:
            try:
                st = _fetch_state(self.vector_base, timeout=0.6)
                sample = extract_sensor_sample(st)
                active_cnt = sum(1 for v in sample.values() if v is not None)
                with self._lock:
                    for k, v in sample.items():
                        self._latest[k] = v
                        self._buf[k].append(v)
                    self._status = f"Vector Online · {active_cnt} active sensor trace(s)"
            except Exception:
                with self._lock:
                    self._status = "Vector Offline (waiting for 127.0.0.1:11436)"
            time.sleep(0.2)

    def _draw_loop(self) -> None:
        if not self._running or not self.win.winfo_exists():
            return
        with self._lock:
            snap_buf = {k: list(d) for k, d in self._buf.items()}
            latest = dict(self._latest)
            st_txt = self._status
        self.status_var.set(st_txt)
        for key, label, _color, _lo, _hi in TRACES:
            v = latest.get(key)
            self.readout_vars[key].set(f"{label}: {v:.1f}" if v is not None else f"{label}: —")

        c = self.canvas
        w = max(200, c.winfo_width())
        h = max(120, c.winfo_height())
        c.delete("all")
        # Horizontal grid lines (0%, 25%, 50%, 75%, 100%)
        for frac in (0.2, 0.4, 0.6, 0.8):
            y = int(h * frac)
            c.create_line(0, y, w, y, fill="#1e293b", dash=(3, 4))

        for key, _label, color, lo, hi in TRACES:
            if not self.enabled_vars[key].get():
                continue
            pts = snap_buf.get(key) or []
            if len(pts) < 2:
                continue
            span = max(1e-6, hi - lo)
            dx = w / max(1, 149)
            seg: list[float] = []
            for idx, val in enumerate(pts):
                if val is None:
                    if len(seg) >= 4:
                        c.create_line(*seg, fill=color, width=2, smooth=False)
                    seg = []
                    continue
                norm = max(0.0, min(1.0, (val - lo) / span))
                x = idx * dx
                y = h - 10 - norm * (h - 20)
                seg.extend((x, y))
            if len(seg) >= 4:
                c.create_line(*seg, fill=color, width=2, smooth=False)

        self.win.after(200, self._draw_loop)


def open_scope(parent: Any, vector_base: str = "http://127.0.0.1:11436") -> SensorScopeWindow:
    return SensorScopeWindow(parent, vector_base=vector_base)


def install(gw: Any, log: Any = print) -> None:
    """Inject live ReStim IMU, AS5311 & Pawprints inclination cues into GwendolynCore LLM turns."""
    cls = gw.GwendolynCore
    if getattr(cls, "_sensor_scope_installed", False):
        return
    orig_chat = cls.ollama_chat

    def _sensor_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        if isinstance(messages, list) and len(messages) >= 2 and phase not in ("dual-voice-bounce",):
            cfg = getattr(self, "cfg", None) or {}
            vbase = str(cfg.get("vector_base") or "http://127.0.0.1:11436")
            try:
                st = _fetch_state(vbase, timeout=0.35)
                summary = format_sensor_context(st)
                if summary:
                    patched = list(messages)
                    idx = max(1, len(patched) - 2)
                    patched.insert(idx, {"role": "system", "content": f"[Live Body Sensors]: {summary}"})
                    messages = patched
            except Exception:
                pass
        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    cls.ollama_chat = _sensor_ollama_chat
    cls._sensor_scope_installed = True
    log("PATCH sensor_scope installed (ReStim IMU, AS5311 & Pawprints inclination telemetry feed)")


def attach(app: Any, save_config: Any = None, parent: Any = None) -> None:
    """Add a 1-click Live Multi-Sensor Scope button to Gwendolyn's Session Features tab."""
    from tkinter import ttk

    container = parent or app.root
    cfg = getattr(app, "cfg", None) or {}
    vbase = str(cfg.get("vector_base") or "http://127.0.0.1:11436")
    row = ttk.Frame(container)
    row.pack(fill="x", pady=(0, 6))
    ttk.Button(row, text="Open Live Multi-Sensor Scope (IMU · AS5311 · Pawprints · Civet · HR)",
               command=lambda: open_scope(app.root, vector_base=vbase)).pack(side="left")
