"""Gwendolyn Studio — Unified 4-Tab Control Center for Gwendolyn Direct.

100% portable front door for new and experienced users alike:
  1. Persona & Cast      (Protagonist 1 + Voice 1, Protagonist 2 + Voice 2, Dual-Voice Mode, Character Sheets)
  2. Scenario & Arc      (Simple Scenario or 4-Act Scripted Arc + AI Prompt Helper)
  3. Session Features    (Narration Density, Depth-2 Author's Note, TTS Backend & Civet settings)
  4. Launch              (Live Vector / Civet / Gwendolyn status pills, Read-Only Summary, 1-click Launch)

Zero external dependencies (Python standard library + Tkinter); zero VRAM until you launch Gwendolyn.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
for _p in (ROOT / "patches", ROOT):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import persona_presets as pp
import persona_preset_editor as ppe
import scenario_editor as se

PROFILE_PATH = ROOT / "director_profile.json"
PRESETS_DIR = ROOT / "persona_presets"
VOICES_DIR = ROOT / "voices"
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE_PATH = ROOT / "config.example.json"
START_BAT = ROOT / "START_GWENDOLYN_VECTOR.bat"

DENSITY_LEVELS = ("Quiet", "Balanced", "High", "Continuous")
DUAL_MODES = ("Alternate + Bounce", "Eleanor + Chime-in", "Alternate Only", "Off")
POV_MODES = ("1st Person (Direct)", "Playful Mix", "3rd Person (Narrator)", "Overheard Conspiracy")
TWIST_LEVELS = ("Off", "Subtle", "Dynamic", "Wild")
EXEMPLAR_MODES = (
    ("dynamic", "Dynamic (Heated turns)"),
    ("always", "Always On (From Turn 1)"),
    ("off", "Off"),
)
EXEMPLAR_PACKS = (
    ("velvet", "Velvet (Default)"),
    ("full_on", "Full On (Explicit / Hypnotic)"),
)
BINAURAL_LEVELS = (
    (-36.0, "-36 dB (Whisper)"),
    (-30.0, "-30 dB (Very Soft)"),
    (-24.0, "-24 dB (Subtle)"),
    (-18.0, "-18 dB (Balanced)"),
    (-12.0, "-12 dB (Strong)"),
)
MOVEMENT_GAMES = (
    "Off (No Movement Game)",
    "Traffic-Light (Red / Amber / Green)",
    "Hold Still Only (Composure Test)",
    "Green Light Only (Thrust Sync)",
)
TTS_BACKENDS = ("kokoro", "chatterbox", "f5", "voicestudio")
CIVET_SENSOR_MODES = (("clench", "Clench"), ("swell", "Balloon (Swell)"))
HARDWARE_SETUPS = ("Electrodes", "VacuGlide + bottom electrode", "VacuGlide only")
DEFAULT_AUTHORS_NOTE = (
    "Keep every reply grounded, natural, and specific to what is happening right now. "
    "Avoid repetitive clichés ('delicious', 'symphony', 'exquisite', 'canvas', 'dance'). "
    "Roleplay dynamic: the user genuinely wants release — NEVER suggest denial was their idea. "
    "You designed the denial circuit and know it will ultimately prevail; at times vigorously encourage them "
    "to chase release so the reward feels right within reach, and when involuntary reflexes trip your circuit, "
    "express genuine, irrepressible joy at your design prevailing — eager to keep this evolving cycle going "
    "indefinitely, not just tonight but into the next session too."
)


AI_SETUP_PROMPT = """I am setting up Gwendolyn Direct (a local Windows AI voice Director for Vector 1A) via Gwendolyn Studio.
Please guide me step by step and help me troubleshoot anything that isn't green yet.

Architecture reference:
- Full stack order: MultiFunPlayer (UDP) -> Vector 1A (http://127.0.0.1:11436, Director API enabled) -> ReStim (Primary + optional Prostate) -> Gwendolyn Direct.
- LLM server: OpenAI-compatible llama-server on http://127.0.0.1:8091/v1 (Gemma 4 12B StyleTune Q4_K_M with --jinja; non-tool RP models also supported via inline JSON-to-tool promotion).
- TTS server: Kokoro (:8770), Chatterbox (:8771), F5 (:8765), or VoiceStudio (:3900).
- Control bridge: http://127.0.0.1:18789 (/state, /action) used by Gwendolyn Studio & Vector /hud.
- Key files: SETUP_GWENDOLYN.bat, CHECK_SETUP.bat, GWENDOLYN_STUDIO.bat, START_GWENDOLYN_VECTOR_CONSOLE.bat, config.json, director_profile.json, GWENDOLYN_STUDIO_GUIDE.md.

Here is where I am right now / the issue I'm seeing:
[PASTE YOUR QUESTION OR CHECK_SETUP.bat OUTPUT HERE]
"""


def _discover_voice_presets() -> list[tuple[str, str]]:
    voices: list[tuple[str, str]] = [
        ("eleanor", "Eleanor (Posh British)"),
        ("natasha", "Natasha (Original)"),
    ]
    seen = {"eleanor_reference.wav", "natasha_reference.wav"}
    if VOICES_DIR.is_dir():
        for wav in sorted(VOICES_DIR.glob("*.wav")):
            if wav.name.lower() in seen:
                continue
            stem = wav.stem.replace("_reference", "").replace("_", " ").strip().title()
            key = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_") or wav.stem.lower()
            voices.append((key, f"{stem} (Custom WAV)"))
    return voices


def _load_config() -> dict:
    src = CONFIG_PATH if CONFIG_PATH.is_file() else CONFIG_EXAMPLE_PATH
    try:
        return json.loads(src.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def _save_config(updates: dict) -> dict:
    cfg = _load_config()
    cfg.update(updates)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return cfg


def _read_session_hardware() -> str:
    try:
        v = str(json.loads(PROFILE_PATH.read_text(encoding="utf-8-sig")).get("session_hardware") or "").strip()
        if v in HARDWARE_SETUPS:
            return v
    except Exception:
        pass
    return HARDWARE_SETUPS[0]


def _write_session_hardware(val: str) -> None:
    if val not in HARDWARE_SETUPS or not PROFILE_PATH.is_file():
        return
    data = json.loads(PROFILE_PATH.read_text(encoding="utf-8-sig"))
    data["session_hardware"] = val
    PROFILE_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _http_json(url: str, payload: dict | None = None, timeout: float = 1.5) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace") or "{}")


class GwendolynStudioApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("Gwendolyn Studio — Persona & Cast · Scenario & Arc · Session Features · Launch")
        self.root.geometry("1140x880")
        self.root.minsize(960, 660)
        self.root.configure(bg="#0f172a")

        self._configure_styles()
        self._cfg = _load_config()
        self._vector_base = str(self._cfg.get("vector_base") or "http://127.0.0.1:11436").rstrip("/")
        self._gwen_bridge = "http://127.0.0.1:18789"
        self._cast_choices: list[tuple[str, str]] = []
        self._voice_choices: list[tuple[str, str]] = _discover_voice_presets()
        self._active_scenario_key = str(self._cfg.get("active_scenario") or "dual_velvet_iron")
        self._active_scenario_label = "Velvet & Iron"

        # ---- Top Header (2-row layout so buttons are never clipped) ----
        header = tk.Frame(self.root, bg="#0b1220", padx=14, pady=8)
        header.pack(fill="x")
        header_top = tk.Frame(header, bg="#0b1220")
        header_top.pack(fill="x")
        tk.Label(header_top, text="Gwendolyn Studio", bg="#0b1220", fg="#38bdf8", font=("Segoe UI", 15, "bold")).pack(side="left")
        tk.Button(
            header_top,
            text="Open Vector /hud",
            bg="#1e293b",
            fg="#38bdf8",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=lambda: webbrowser.open(f"{self._vector_base}/hud"),
        ).pack(side="right")
        tk.Button(
            header_top,
            text="Copy AI Setup Prompt",
            bg="#4f46e5",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._copy_ai_setup_prompt,
        ).pack(side="right", padx=(0, 8))
        tk.Button(
            header_top,
            text="Live Sensor Scope",
            bg="#0d9488",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._open_sensor_scope,
        ).pack(side="right", padx=(0, 8))
        self.summary_var = tk.StringVar(value="")
        tk.Label(header, textvariable=self.summary_var, bg="#0b1220", fg="#94a3b8", font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(4, 0))

        # ---- 4-Tab Notebook ----
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(8, 10))

        self.tab_persona = ttk.Frame(self.notebook)
        self.tab_scenario = ttk.Frame(self.notebook)
        self.tab_features = ttk.Frame(self.notebook)
        self.tab_launch = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_persona, text="  1. Persona & Cast  ")
        self.notebook.add(self.tab_scenario, text="  2. Scenario & Arc  ")
        self.notebook.add(self.tab_features, text="  3. Session Features  ")
        self.notebook.add(self.tab_launch, text="  4. Launch  ")

        self._build_tab_persona()
        self._build_tab_scenario()
        self._build_tab_features()
        self._build_tab_launch()
        self._update_summary()
        self._poll_status()

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background="#0f172a")
        style.configure("Card.TFrame", background="#1e293b")
        style.configure("TLabel", background="#0f172a", foreground="#f1f5f9", font=("Segoe UI", 10))
        style.configure("Head.TLabel", background="#0f172a", foreground="#38bdf8", font=("Segoe UI", 14, "bold"))
        style.configure("Card.TLabel", background="#1e293b", foreground="#e2e8f0", font=("Segoe UI", 9, "bold"))
        style.configure("Muted.TLabel", background="#1e293b", foreground="#94a3b8", font=("Segoe UI", 9))
        style.configure("TNotebook", background="#0f172a", borderwidth=0)
        style.configure("TNotebook.Tab", background="#1e293b", foreground="#cbd5e1", padding=(16, 8), font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", "#0284c7"), ("active", "#334155")], foreground=[("selected", "#ffffff")])
        style.configure("TButton", background="#334155", foreground="#f1f5f9", padding=(8, 4))
        style.map("TButton", background=[("active", "#475569")])

    # ---------------- TAB 1: PERSONA & CAST (ACTORS & VOICES ONLY) ----------------
    def _build_tab_persona(self) -> None:
        cast_card = ttk.Frame(self.tab_persona, style="Card.TFrame", padding=(12, 10))
        cast_card.pack(fill="x", padx=10, pady=(8, 4))

        r_top = ttk.Frame(cast_card, style="Card.TFrame")
        r_top.pack(fill="x", pady=(0, 6))
        ttk.Label(r_top, text="Casting & Dual-Voice Config", background="#1e293b", foreground="#38bdf8", font=("Segoe UI", 10, "bold")).pack(side="left")

        ttk.Label(r_top, text="Dual-Voice Mode:", style="Card.TLabel").pack(side="left", padx=(20, 6))
        self.dual_mode_var = tk.StringVar(value=str(self._cfg.get("dual_voice_mode") or "Alternate + Bounce"))
        dv_combo = ttk.Combobox(r_top, textvariable=self.dual_mode_var, values=DUAL_MODES, state="readonly", width=20)
        dv_combo.pack(side="left", padx=(0, 10))
        dv_combo.bind("<<ComboboxSelected>>", lambda _e: self._save_cast())

        tk.Button(r_top, text="↻", bg="#334155", fg="white", relief="flat", padx=8, pady=2, command=self._refresh_cast_dropdowns).pack(side="left", padx=(0, 6))
        tk.Button(r_top, text="Save Cast", bg="#0d9488", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=3, command=self._save_cast).pack(side="left")
        self.cast_status_var = tk.StringVar(value="")
        ttk.Label(r_top, textvariable=self.cast_status_var, background="#1e293b", foreground="#34d399", font=("Segoe UI", 9)).pack(side="right")

        r_p1 = ttk.Frame(cast_card, style="Card.TFrame")
        r_p1.pack(fill="x", pady=(2, 4))
        ttk.Label(r_p1, text="Protagonist 1:", style="Card.TLabel", width=14).pack(side="left")
        self.slot1_var = tk.StringVar()
        self.slot1_combo = ttk.Combobox(r_p1, textvariable=self.slot1_var, state="readonly", width=38)
        self.slot1_combo.pack(side="left", padx=(0, 16))
        ttk.Label(r_p1, text="Voice 1:", style="Card.TLabel", width=8).pack(side="left")
        self.voice1_var = tk.StringVar()
        self.voice1_combo = ttk.Combobox(r_p1, textvariable=self.voice1_var, state="readonly", width=26)
        self.voice1_combo.pack(side="left")

        r_p2 = ttk.Frame(cast_card, style="Card.TFrame")
        r_p2.pack(fill="x", pady=(2, 0))
        ttk.Label(r_p2, text="Protagonist 2:", style="Card.TLabel", width=14).pack(side="left")
        self.slot2_var = tk.StringVar()
        self.slot2_combo = ttk.Combobox(r_p2, textvariable=self.slot2_var, state="readonly", width=38)
        self.slot2_combo.pack(side="left", padx=(0, 16))
        ttk.Label(r_p2, text="Voice 2:", style="Card.TLabel", width=8).pack(side="left")
        self.voice2_var = tk.StringVar()
        self.voice2_combo = ttk.Combobox(r_p2, textvariable=self.voice2_var, state="readonly", width=26)
        self.voice2_combo.pack(side="left")

        for cb in (self.slot1_combo, self.slot2_combo, self.voice1_combo, self.voice2_combo):
            cb.bind("<<ComboboxSelected>>", lambda _e: self._save_cast())

        editor_host = ttk.Frame(self.tab_persona)
        editor_host.pack(fill="both", expand=True)
        self.persona_editor = ppe.OfflinePersonaEditor(PROFILE_PATH, PRESETS_DIR, parent=editor_host, on_change=self._refresh_cast_dropdowns, character_only=True)
        self._refresh_cast_dropdowns(initial=True)

    def _refresh_cast_dropdowns(self, initial: bool = False) -> None:
        presets = pp.list_presets(PRESETS_DIR)
        self._cast_choices = [(p.key, f"{p.label}{' [Custom]' if p.custom else ''}") for p in presets]
        self._voice_choices = _discover_voice_presets()
        p_labels = [lbl for _, lbl in self._cast_choices]
        v_labels = [lbl for _, lbl in self._voice_choices]
        self.slot1_combo.configure(values=p_labels)
        self.slot2_combo.configure(values=p_labels)
        self.voice1_combo.configure(values=v_labels)
        self.voice2_combo.configure(values=v_labels)
        if initial:
            k1 = str(self._cfg.get("dual_voice_slot1") or "eleanor_default")
            k2 = str(self._cfg.get("dual_voice_slot2") or "gwendolyn_default")
            v1 = str(self._cfg.get("dual_voice_voice1") or "eleanor")
            v2 = str(self._cfg.get("dual_voice_voice2") or "natasha")
            self.slot1_var.set(next((lbl for k, lbl in self._cast_choices if k == k1), p_labels[0] if p_labels else ""))
            self.slot2_var.set(next((lbl for k, lbl in self._cast_choices if k == k2), p_labels[0] if p_labels else ""))
            self.voice1_var.set(next((lbl for k, lbl in self._voice_choices if k == v1), v_labels[0] if v_labels else ""))
            self.voice2_var.set(next((lbl for k, lbl in self._voice_choices if k == v2), v_labels[-1] if v_labels else ""))

    def _save_cast(self) -> None:
        k1 = next((k for k, lbl in self._cast_choices if lbl == self.slot1_var.get()), "eleanor_default")
        k2 = next((k for k, lbl in self._cast_choices if lbl == self.slot2_var.get()), "gwendolyn_default")
        v1 = next((k for k, lbl in self._voice_choices if lbl == self.voice1_var.get()), "eleanor")
        v2 = next((k for k, lbl in self._voice_choices if lbl == self.voice2_var.get()), "natasha")
        self._cfg = _save_config({
            "dual_voice_mode": self.dual_mode_var.get(),
            "dual_voice_slot1": k1,
            "dual_voice_slot2": k2,
            "dual_voice_voice1": v1,
            "dual_voice_voice2": v2,
        })
        pushed = False
        try:
            _http_json(
                f"{self._gwen_bridge}/action",
                {
                    "action": "dual_voice_cast",
                    "value": {
                        "dual_voice_mode": self.dual_mode_var.get(),
                        "dual_voice_slot1": k1,
                        "dual_voice_slot2": k2,
                        "dual_voice_voice1": v1,
                        "dual_voice_voice2": v2,
                    },
                },
                timeout=0.6,
            )
            pushed = True
        except Exception:
            pass
        self.cast_status_var.set("Saved & pushed live ✓" if pushed else "Saved cast & voices ✓")
        self._update_summary()

    # ---------------- TAB 2: SCENARIO & ARC ----------------
    def _build_tab_scenario(self) -> None:
        self.scenario_editor = se.ScenarioEditorApp(
            parent=self.tab_scenario,
            on_change=self._on_scenario_selected,
            on_use_for_launch=self._on_select_scenario_for_launch,
        )
        if self._active_scenario_key:
            self.scenario_editor.refresh_list(select_key=self._active_scenario_key)

    def _on_scenario_selected(self) -> None:
        cur = getattr(self, "scenario_editor", None)
        if cur is not None and cur.current is not None:
            self._active_scenario_key = cur.current.key
            self._active_scenario_label = cur.current.label
            self._cfg = _save_config({"active_scenario": self._active_scenario_key})
            self._update_summary()

    def _on_select_scenario_for_launch(self, key: str, label: str) -> None:
        self._active_scenario_key = key
        self._active_scenario_label = label
        self._cfg = _save_config({"active_scenario": key})
        self._update_summary()
        self.notebook.select(self.tab_launch)

    # ---------------- TAB 3: SESSION FEATURES ----------------
    def _build_tab_features(self) -> None:
        outer = ttk.Frame(self.tab_features, padding=14)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Session Features & Pre-Flight Controls", style="Head.TLabel").pack(anchor="w", pady=(0, 8))

        cols = ttk.Frame(outer)
        cols.pack(fill="both", expand=True)

        left = ttk.Frame(cols, style="Card.TFrame", padding=14)
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        ttk.Label(left, text="Narration & Depth-2 Author's Note", background="#1e293b", foreground="#38bdf8", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 10))

        r_den = ttk.Frame(left, style="Card.TFrame")
        r_den.pack(fill="x", pady=(0, 8))
        ttk.Label(r_den, text="Master Narration Density:", style="Card.TLabel", width=24).pack(side="left")
        self.density_var = tk.StringVar(value=str(self._cfg.get("narration_density") or "High"))
        den_cb = ttk.Combobox(r_den, textvariable=self.density_var, values=DENSITY_LEVELS, state="readonly", width=22)
        den_cb.pack(side="left")
        den_cb.bind("<<ComboboxSelected>>", lambda _e: self._update_summary())

        r_pov = ttk.Frame(left, style="Card.TFrame")
        r_pov.pack(fill="x", pady=(0, 8))
        ttk.Label(r_pov, text="Narrative POV:", style="Card.TLabel", width=24).pack(side="left")
        self.pov_var = tk.StringVar(value=str(self._cfg.get("narrative_pov") or POV_MODES[0]))
        ttk.Combobox(r_pov, textvariable=self.pov_var, values=POV_MODES, state="readonly", width=22).pack(side="left")

        r_tw = ttk.Frame(left, style="Card.TFrame")
        r_tw.pack(fill="x", pady=(0, 6))
        ttk.Label(r_tw, text="Personality Drift (Twists):", style="Card.TLabel", width=24).pack(side="left")
        self.twist_var = tk.StringVar(value=str(self._cfg.get("twist_intensity") or "Subtle"))
        ttk.Combobox(r_tw, textvariable=self.twist_var, values=TWIST_LEVELS, state="readonly", width=22).pack(side="left")

        r_ex = ttk.Frame(left, style="Card.TFrame")
        r_ex.pack(fill="x", pady=(0, 4))
        ttk.Label(r_ex, text="Voice Exemplars:", style="Card.TLabel", width=24).pack(side="left")
        cur_ex_mode = str(self._cfg.get("voice_exemplars_mode") or "dynamic").strip().lower()
        self.exemplar_mode_var = tk.StringVar(
            value=next((lbl for k, lbl in EXEMPLAR_MODES if k == cur_ex_mode), EXEMPLAR_MODES[0][1])
        )
        ttk.Combobox(r_ex, textvariable=self.exemplar_mode_var, values=[lbl for _, lbl in EXEMPLAR_MODES], state="readonly", width=22).pack(side="left")
        tk.Button(r_ex, text="Edit Exemplars JSON", bg="#334155", fg="#e2e8f0", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=3, cursor="hand2", command=self._open_voice_exemplars).pack(side="left", padx=(8, 0))

        r_pk = ttk.Frame(left, style="Card.TFrame")
        r_pk.pack(fill="x", pady=(0, 2))
        ttk.Label(r_pk, text="Exemplar Pack:", style="Card.TLabel", width=24).pack(side="left")
        cur_pk = str(self._cfg.get("voice_exemplars_pack") or "velvet").strip().lower()
        self.exemplar_pack_var = tk.StringVar(
            value=next((lbl for k, lbl in EXEMPLAR_PACKS if k == cur_pk), EXEMPLAR_PACKS[0][1])
        )
        ttk.Combobox(r_pk, textvariable=self.exemplar_pack_var, values=[lbl for _, lbl in EXEMPLAR_PACKS], state="readonly", width=26).pack(side="left")
        ttk.Label(left, text="Hot-reloads live — add your own spoken cadence lines per heat tier to shape Gwendolyn's rhythm.", style="Muted.TLabel", wraplength=460).pack(anchor="w", pady=(0, 6))

        r_mg = ttk.Frame(left, style="Card.TFrame")
        r_mg.pack(fill="x", pady=(0, 12))
        ttk.Label(r_mg, text="Movement Game:", style="Card.TLabel", width=24).pack(side="left")
        self.movement_game_var = tk.StringVar(value=str(self._cfg.get("movement_game_mode") or MOVEMENT_GAMES[1]))
        ttk.Combobox(r_mg, textvariable=self.movement_game_var, values=MOVEMENT_GAMES, state="readonly", width=28).pack(side="left")

        self.an_enabled_var = tk.BooleanVar(value=bool(self._cfg.get("authors_note_enabled", True)))
        tk.Checkbutton(left, text="Enable Depth-2 Author's Note & Anti-Slop Steering", variable=self.an_enabled_var, bg="#1e293b", fg="#f1f5f9", selectcolor="#0f172a", activebackground="#1e293b", activeforeground="#f1f5f9", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(4, 2))
        ttk.Label(left, text="Injected 2 turns from the bottom of every reply to steer tone and prevent repetitive clichés.", style="Muted.TLabel", wraplength=460).pack(anchor="w", pady=(0, 6))

        self.an_text = tk.Text(left, height=7, bg="#0b1220", fg="#f1f5f9", insertbackground="white", font=("Segoe UI", 9), relief="flat", wrap="word", padx=8, pady=6)
        self.an_text.pack(fill="both", expand=True)
        self.an_text.insert("1.0", str(self._cfg.get("authors_note_text") or "").strip() or DEFAULT_AUTHORS_NOTE)

        r_lore = ttk.Frame(left, style="Card.TFrame")
        r_lore.pack(fill="x", pady=(6, 0))
        tk.Button(r_lore, text="Edit lorebook.json", bg="#334155", fg="#e2e8f0", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=3, cursor="hand2", command=self._open_lorebook).pack(side="left")
        ttk.Label(r_lore, text="Keyword-triggered continuity notes — edits reload live.", style="Muted.TLabel").pack(side="left", padx=(8, 0))

        right = ttk.Frame(cols, style="Card.TFrame", padding=12)
        right.pack(side="left", fill="both", expand=True)
        ttk.Label(right, text="Voice Backend, Sensors & Director", background="#1e293b", foreground="#38bdf8", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 10))

        r_tts = ttk.Frame(right, style="Card.TFrame")
        r_tts.pack(fill="x", pady=(0, 8))
        ttk.Label(r_tts, text="TTS Voice Backend:", style="Card.TLabel", width=22).pack(side="left")
        self.tts_var = tk.StringVar(value=str(self._cfg.get("tts_backend") or "kokoro"))
        ttk.Combobox(r_tts, textvariable=self.tts_var, values=TTS_BACKENDS, state="readonly", width=22).pack(side="left")

        r_civ = ttk.Frame(right, style="Card.TFrame")
        r_civ.pack(fill="x", pady=(0, 8))
        ttk.Label(r_civ, text="Civet Sensor Mode:", style="Card.TLabel", width=22).pack(side="left")
        cur_civ = str(self._cfg.get("civet_sensor_mode") or "clench").lower()
        self.civet_mode_var = tk.StringVar(value=next((lbl for k, lbl in CIVET_SENSOR_MODES if k == cur_civ), CIVET_SENSOR_MODES[0][1]))
        ttk.Combobox(r_civ, textvariable=self.civet_mode_var, values=[lbl for _, lbl in CIVET_SENSOR_MODES], state="readonly", width=22).pack(side="left")

        r_hw = ttk.Frame(right, style="Card.TFrame")
        r_hw.pack(fill="x", pady=(0, 14))
        ttk.Label(r_hw, text="Electrode / Hardware:", style="Card.TLabel", width=22).pack(side="left")
        self.hardware_setup_var = tk.StringVar(value=_read_session_hardware())
        ttk.Combobox(r_hw, textvariable=self.hardware_setup_var, values=HARDWARE_SETUPS, state="readonly", width=22).pack(side="left")

        self.feature_bools: dict[str, tk.BooleanVar] = {}
        for key, label, default_val in (
            ("gwendolyn_easy_mode", "Easy Mode (Simplified Startup View)", True),
            ("tts_enabled", "Voice Output Enabled (TTS)", True),
            ("compact_prompt_mode", "Compact Prompt Mode (Lower VRAM / Faster)", False),
            ("director_personality_profile", "Use Personality Profile (director_profile.json)", True),
            ("prompt_diet_enabled", "Prompt Diet (Faster 12B Turns & KV-Cache)", True),
            ("caption_overlay_enabled", "Real-Time Transparent Caption Overlay (Desktop)", False),
            ("binaural_bed_enabled", "Real-Time Binaural Audio Bed (Headphones)", False),
            ("silent_conductor_mode", "Silent Conductor (Audio Trance / Stage Sync)", False),
            ("video_vision_enabled", "Video Vision (Pre-Analysed MPC-HC Sync)", False),
            ("dark_mode", "Dark Mode (Main Live Gwendolyn Window)", False),
        ):
            var = tk.BooleanVar(value=bool(self._cfg.get(key, default_val)))
            self.feature_bools[key] = var
            tk.Checkbutton(right, text=label, variable=var, bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a", activebackground="#1e293b", activeforeground="#ffffff", font=("Segoe UI", 9), pady=2).pack(anchor="w")

        r_bin = ttk.Frame(right, style="Card.TFrame")
        r_bin.pack(fill="x", pady=(6, 0))
        ttk.Label(r_bin, text="Binaural Level:", style="Card.TLabel", width=15).pack(side="left")
        cur_db = float(self._cfg.get("binaural_bed_level_db", -18.0))
        cur_db_lbl = min(BINAURAL_LEVELS, key=lambda item: abs(item[0] - cur_db))[1]
        self.binaural_level_var = tk.StringVar(value=cur_db_lbl)
        ttk.Combobox(r_bin, textvariable=self.binaural_level_var, values=[lbl for _, lbl in BINAURAL_LEVELS], state="readonly", width=18).pack(side="left")

        r_sb = ttk.Frame(right, style="Card.TFrame")
        r_sb.pack(fill="x", pady=(6, 0))
        ttk.Label(r_sb, text="Stim Backend:", style="Card.TLabel", width=15).pack(side="left")
        cur_sb = str(self._cfg.get("stim_backend") or "restim_vector")
        self.stim_backend_var = tk.StringVar(
            value="Vector-Coyote 3.0 (BLE)" if cur_sb == "vector_coyote" else "Restim Vector 1A (ReStim)"
        )
        ttk.Combobox(
            r_sb,
            textvariable=self.stim_backend_var,
            values=["Restim Vector 1A (ReStim)", "Vector-Coyote 3.0 (BLE)"],
            state="readonly",
            width=24,
        ).pack(side="left")

        r_ov = ttk.Frame(right, style="Card.TFrame")
        r_ov.pack(fill="x", pady=(8, 0))
        tk.Button(r_ov, text="Edit overlay_captions.json", bg="#334155", fg="#e2e8f0", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=3, cursor="hand2", command=self._open_overlay_captions).pack(side="left")
        tk.Button(r_ov, text="Test Overlay", bg="#0f766e", fg="#f8fafc", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=3, cursor="hand2", command=self._test_caption_overlay).pack(side="left", padx=(6, 0))

        r_tr = ttk.Frame(right, style="Card.TFrame")
        r_tr.pack(fill="x", pady=(6, 0))
        tk.Button(r_tr, text="Analyse Audio Trance…", bg="#0284c7", fg="#ffffff", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=3, cursor="hand2", command=self._analyse_audio_trance).pack(side="left")
        tk.Button(r_tr, text="Open /stage Spiral", bg="#4f46e5", fg="#ffffff", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=3, cursor="hand2", command=lambda: webbrowser.open(f"{self._vector_base}/stage")).pack(side="left", padx=(6, 0))

        bar = ttk.Frame(outer, padding=(0, 12, 0, 0))
        bar.pack(fill="x")
        tk.Button(bar, text="Save Session Features (Persist + Push Live if Running)", bg="#0d9488", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=16, pady=8, cursor="hand2", command=self._save_session_features).pack(side="left")
        self.features_status_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.features_status_var, foreground="#34d399").pack(side="left", padx=14)

    def _open_voice_exemplars(self) -> None:
        pk = next((k for k, lbl in EXEMPLAR_PACKS if lbl == self.exemplar_pack_var.get()), "velvet")
        fname = "voice_exemplars_full_on.json" if pk == "full_on" else "voice_exemplars.json"
        path = ROOT / "patches" / fname
        if not path.is_file():
            try:
                import authors_note as _an
                path.write_text(json.dumps(_an.load_voice_exemplars(ROOT / "patches", pack=pk), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except Exception as exc:
                messagebox.showerror("Voice Exemplars", f"Could not create {fname}:\n{exc}")
                return
        try:
            os.startfile(str(path))
        except Exception as exc:
            messagebox.showinfo("Voice Exemplars", f"Edit this file directly (hot-reloads live):\n{path}\n\n({exc})")

    def _open_lorebook(self) -> None:
        path = ROOT / "patches" / "lorebook.json"
        if not path.is_file():
            try:
                import authors_note as _an
                path.write_text(json.dumps(list(_an.DEFAULT_LOREBOOK), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except Exception as exc:
                messagebox.showerror("Lorebook", f"Could not create lorebook.json:\n{exc}")
                return
        try:
            os.startfile(str(path))
        except Exception as exc:
            messagebox.showinfo("Lorebook", f"Edit this file directly (hot-reloads live):\n{path}\n\n({exc})")

    def _open_overlay_captions(self) -> None:
        path = ROOT / "patches" / "overlay_captions.json"
        if not path.is_file():
            try:
                import caption_overlay as _co
                path.write_text(json.dumps(_co.load_overlay_captions(ROOT / "patches"), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except Exception as exc:
                messagebox.showerror("Overlay Captions", f"Could not create overlay_captions.json:\n{exc}")
                return
        try:
            os.startfile(str(path))
        except Exception as exc:
            messagebox.showinfo("Overlay Captions", f"Edit this file directly (hot-reloads live):\n{path}\n\n({exc})")

    def _test_caption_overlay(self) -> None:
        try:
            import caption_overlay as _co
            pk = next((k for k, lbl in EXEMPLAR_PACKS if lbl == self.exemplar_pack_var.get()), "velvet")
            txt = _co.pick_caption("civet_denial", pack=pk, root=ROOT / "patches") or "EYES ON SCREEN"
            _co.flash(txt, category="civet_denial", duration_s=10.0, max_alpha=0.92, show_ui=True)
            self.features_status_var.set(f"Overlay test flashed: {txt!r} ✓")
        except Exception as exc:
            messagebox.showerror("Test Overlay", f"Overlay test failed:\n{exc}")

    def _analyse_audio_trance(self) -> None:
        audio_file = filedialog.askopenfilename(
            parent=self.root,
            title="Choose a hypno/ASMR audio track (.mp3, .m4a, .wav, .ogg, .flac)",
            filetypes=[("Audio files", "*.mp3 *.m4a *.wav *.flac *.ogg *.opus *.aac"), ("All files", "*.*")],
        )
        if not audio_file:
            return
        venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
        py = str(venv_py) if venv_py.is_file() else sys.executable
        script = ROOT / "tools" / "analyse_audio_trance.py"
        if not script.is_file():
            messagebox.showerror("Audio Trance", f"Analyser script not found:\n{script}")
            return
        cmd_line = f'/k ""{py}" -B "{script}" "{audio_file}""'
        subprocess.Popen(["cmd.exe", "/c", "start", "Audio Trance Pre-Analyser", "cmd.exe", cmd_line], cwd=str(ROOT))
        self.features_status_var.set("Started Audio Trance analysis + funscript synthesis ✓")

    def _save_session_features(self) -> None:
        civ_key = next((k for k, lbl in CIVET_SENSOR_MODES if lbl == self.civet_mode_var.get()), "clench")
        ex_mode_key = next((k for k, lbl in EXEMPLAR_MODES if lbl == self.exemplar_mode_var.get()), "dynamic")
        ex_pack_key = next((k for k, lbl in EXEMPLAR_PACKS if lbl == self.exemplar_pack_var.get()), "velvet")
        bin_db = next((db for db, lbl in BINAURAL_LEVELS if lbl == self.binaural_level_var.get()), -18.0)
        updates = {
            "narration_density": self.density_var.get(),
            "narrative_pov": self.pov_var.get(),
            "twist_intensity": self.twist_var.get(),
            "voice_exemplars_mode": ex_mode_key,
            "voice_exemplars_pack": ex_pack_key,
            "binaural_bed_level_db": bin_db,
            "stim_backend": ("vector_coyote" if "Coyote" in self.stim_backend_var.get() else "restim_vector"),
            "movement_game_mode": self.movement_game_var.get(),
            "authors_note_enabled": bool(self.an_enabled_var.get()),
            "authors_note_text": self.an_text.get("1.0", "end").strip(),
            "tts_backend": self.tts_var.get(),
            "civet_sensor_mode": civ_key,
        }
        for key, var in self.feature_bools.items():
            updates[key] = bool(var.get())
        self._cfg = _save_config(updates)
        try:
            _write_session_hardware(self.hardware_setup_var.get())
        except Exception:
            pass
        pushed = False
        try:
            _http_json(f"{self._gwen_bridge}/action", {"action": "narration_density", "value": updates["narration_density"]}, timeout=0.6)
            pushed = True
        except Exception:
            pass
        self.features_status_var.set("Saved & pushed live to Gwendolyn ✓" if pushed else "Saved to config.json ✓")
        self._update_summary()

    # ---------------- TAB 4: LAUNCH (PURE PRE-FLIGHT & GO) ----------------
    def _build_tab_launch(self) -> None:
        main = ttk.Frame(self.tab_launch, padding=14)
        main.pack(fill="both", expand=True)

        ttk.Label(main, text="Session Launch & Calibration Hub", style="Head.TLabel").pack(anchor="w")

        pill_row = ttk.Frame(main)
        pill_row.pack(fill="x", pady=(8, 12))
        self.pills: dict[str, tk.Label] = {}
        for key, text in (("vector", "Vector: …"), ("mfp", "MFP UDP: …"), ("civet", "Civet: …"), ("gwen", "Gwendolyn: …")):
            lbl = tk.Label(pill_row, text=text, bg="#1e293b", fg="#94a3b8", font=("Segoe UI", 9, "bold"), padx=10, pady=4)
            lbl.pack(side="left", padx=(0, 8))
            self.pills[key] = lbl

        cfg_card = ttk.Frame(main, style="Card.TFrame", padding=12)
        cfg_card.pack(fill="x", pady=(0, 12))

        sum_row = ttk.Frame(cfg_card, style="Card.TFrame")
        sum_row.pack(fill="x", pady=(0, 10))
        self.launch_summary_var = tk.StringVar(value="")
        ttk.Label(sum_row, textvariable=self.launch_summary_var, background="#1e293b", foreground="#38bdf8", font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Button(sum_row, text="Edit Scenario", bg="#334155", fg="#e2e8f0", font=("Segoe UI", 8), relief="flat", padx=8, pady=3, command=lambda: self.notebook.select(1)).pack(side="right", padx=(6, 0))
        tk.Button(sum_row, text="Edit Cast", bg="#334155", fg="#e2e8f0", font=("Segoe UI", 8), relief="flat", padx=8, pady=3, command=lambda: self.notebook.select(0)).pack(side="right")

        btn_row = ttk.Frame(cfg_card, style="Card.TFrame")
        btn_row.pack(fill="x")
        tk.Button(btn_row, text="▶  Launch Gwendolyn Direct", bg="#0284c7", fg="white", font=("Segoe UI", 11, "bold"), relief="flat", padx=16, pady=8, cursor="hand2", command=self._launch_gwendolyn).pack(side="left", padx=(0, 10))
        tk.Button(btn_row, text="Calibrate Civet (CivLOW = Resting kPa)", bg="#0d9488", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=12, pady=8, cursor="hand2", command=lambda: threading.Thread(target=self._calibrate_civet, daemon=True).start()).pack(side="left", padx=(0, 10))
        tk.Button(btn_row, text="Apply Arc & Start Listening", bg="#4f46e5", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=12, pady=8, cursor="hand2", command=lambda: threading.Thread(target=self._arm_gwendolyn, daemon=True).start()).pack(side="left")

        self.log_box = tk.Text(main, height=14, bg="#0b1220", fg="#cbd5e1", font=("Consolas", 9), relief="flat", padx=8, pady=6)
        self.log_box.pack(fill="both", expand=True)
        self._log("Ready. Selections from Tabs 1–3 are synced automatically — click Launch Gwendolyn Direct when ready.")

    def _log(self, msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.root.after(0, lambda: (self.log_box.insert("end", f"[{stamp}] {msg}\n"), self.log_box.see("end")))

    def _launch_gwendolyn(self) -> None:
        self._save_cast()
        self._save_session_features()
        if START_BAT.is_file():
            subprocess.Popen(["cmd", "/c", "start", "", str(START_BAT)], cwd=str(ROOT))
            self._log(f"Launched {START_BAT.name}!")
        else:
            self._log(f"Could not find {START_BAT.name} in {ROOT}")

    def _calibrate_civet(self) -> None:
        self._log("Checking Civet reading on Vector…")
        try:
            vs = _http_json(f"{self._vector_base}/v1/state", timeout=1.5)
            sensor = (vs.get("pressure_control") or {}).get("sensor") or {}
            if not (sensor.get("fresh") and sensor.get("pressure_kpa") is not None):
                _http_json(f"{self._vector_base}/v1/pressure/connect", {}, timeout=3.0)
                self._log("Connecting Civet Bluetooth (ensure 5-click advertising)…")
                for _ in range(30):
                    time.sleep(1.0)
                    vs = _http_json(f"{self._vector_base}/v1/state", timeout=1.0)
                    sensor = (vs.get("pressure_control") or {}).get("sensor") or {}
                    if sensor.get("fresh") and sensor.get("pressure_kpa") is not None:
                        break
            if sensor.get("fresh") and sensor.get("pressure_kpa") is not None:
                kpa = round(float(sensor["pressure_kpa"]), 2)
                _http_json(f"{self._vector_base}/v1/pressure/config", {"volume_mode": "curve", "vol_civ_low": kpa, "vol_civ_high": round(kpa + 2.0, 2), "enabled": True, "prostate_vol_enabled": True}, timeout=2.5)
                _http_json(f"{self._vector_base}/v1/semantic/civet-mode", {"auto_mode": True, "denial_arc": True}, timeout=2.0)
                self._log(f"Civet armed: CivLOW={kpa:.2f} kPa, CivHIGH={kpa + 2.0:.2f} kPa (Auto 20s + Denial Arc ON).")
            else:
                self._log("No fresh Civet reading yet — check Bluetooth advertising and retry.")
        except Exception as exc:
            self._log(f"Civet calibration error: {exc}")

    def _arm_gwendolyn(self) -> None:
        try:
            _http_json(f"{self._gwen_bridge}/action", {"action": "scenario", "value": self._active_scenario_key}, timeout=2.0)
            _http_json(f"{self._gwen_bridge}/action", {"action": "dual_voice_mode", "value": self.dual_mode_var.get()}, timeout=2.0)
            _http_json(f"{self._gwen_bridge}/action", {"action": "narration_density", "value": self.density_var.get()}, timeout=2.0)
            _http_json(f"{self._gwen_bridge}/action", {"action": "start_listening"}, timeout=2.0)
            self._log(f"Gwendolyn ARMED: Scenario={self._active_scenario_label} · Density={self.density_var.get()} · Listening ON!")
        except Exception as exc:
            self._log(f"Gwendolyn not reachable on {self._gwen_bridge}: {exc}")

    def _poll_status(self) -> None:
        def _worker():
            v_ok, mfp_ok, civ_txt, civ_ok, g_ok = False, False, "Civet: —", None, False
            try:
                vs = _http_json(f"{self._vector_base}/v1/state", timeout=0.6)
                v_ok = True
                mfp_ok = bool(vs.get("mfp_receiving") or "Receiving" in str(vs.get("mfp_status") or ""))
                sensor = (vs.get("pressure_control") or {}).get("sensor") or {}
                kpa = sensor.get("pressure_kpa")
                if kpa is not None and sensor.get("fresh"):
                    civ_txt, civ_ok = f"Civet: {float(kpa):.2f} kPa", True
                elif kpa is not None:
                    civ_txt, civ_ok = f"Civet: {float(kpa):.2f} (stale)", False
                else:
                    civ_txt, civ_ok = "Civet: Disconnected", False
            except Exception:
                pass
            try:
                g_ok = bool(_http_json(f"{self._gwen_bridge}/state", timeout=0.4).get("ok"))
            except Exception:
                pass

            def _apply():
                for key, txt, ok in (
                    ("vector", "Vector: Online" if v_ok else "Vector: Offline", v_ok),
                    ("mfp", "MFP UDP: Active" if mfp_ok else "MFP UDP: Waiting", True if mfp_ok else None),
                    ("civet", civ_txt, civ_ok),
                    ("gwen", "Gwendolyn: Live" if g_ok else "Gwendolyn: Offline", g_ok),
                ):
                    bg = "#064e3b" if ok is True else "#450a0a" if ok is False else "#1e293b"
                    fg = "#34d399" if ok is True else "#fca5a5" if ok is False else "#94a3b8"
                    self.pills[key].configure(text=txt, bg=bg, fg=fg)

            if self.root.winfo_exists():
                self.root.after(0, _apply)
                self.root.after(2000, self._poll_status)

        threading.Thread(target=_worker, daemon=True).start()

    def _open_sensor_scope(self) -> None:
        import sensor_scope
        sensor_scope.open_scope(self.root, vector_base=self._vector_base)

    def _copy_ai_setup_prompt(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(AI_SETUP_PROMPT)
        self.root.update_idletasks()
        messagebox.showinfo(
            "Copied AI Setup Prompt",
            "Copied the Gwendolyn Direct AI Setup Prompt to your clipboard!\n\n"
            "Paste it into ChatGPT, Claude, or Gemini alongside any CHECK_SETUP.bat output or question.\n"
            "See GWENDOLYN_STUDIO_GUIDE.md for the full 4-tab walkthrough.",
            parent=self.root,
        )

    def _update_summary(self) -> None:
        c1 = self.slot1_var.get().split(" — ")[0].replace("[ST Card] ", "").replace(" [Custom]", "")
        c2 = self.slot2_var.get().split(" — ")[0].replace("[ST Card] ", "").replace(" [Custom]", "")
        v1 = self.voice1_var.get().split(" (")[0]
        v2 = self.voice2_var.get().split(" (")[0]
        dv = self.dual_mode_var.get()
        arc = self._active_scenario_label
        den = self.density_var.get() if hasattr(self, "density_var") else "High"
        cast_txt = f"{c1} [{v1}]" if dv == "Off" else f"{c1} [{v1}] + {c2} [{v2}] ({dv})"
        summary = f"Cast: {cast_txt}   ·   Scenario: {arc}   ·   Density: {den}"
        self.summary_var.set(summary)
        if hasattr(self, "launch_summary_var"):
            self.launch_summary_var.set(summary)

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    GwendolynStudioApp().run()
