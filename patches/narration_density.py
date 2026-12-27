"""Master Narration Density control for Session Features (Vector + Signal Lab).

Maps one human-friendly preset (Off / Quiet / Balanced / Present / High) onto
both the spontaneous narration spacing gates in session_narration.py and
Gwendolyn's per-turn speech_verbosity, taking effect immediately mid-session.
"""
from __future__ import annotations

from typing import Any, Dict

DENSITY_PRESETS: Dict[str, Dict[str, Any]] = {
    "Off": {
        "enabled": False,
        "share": 0.0,
        "max_in_a_row": 0,
        "min_gap": 999.0,
        "quiet": 999.0,
        "verbosity": 3,
        "summary": "Unprompted narration off — she only speaks when you talk or on direct Vector actions.",
    },
    "Quiet": {
        "enabled": True,
        "share": 0.20,
        "max_in_a_row": 1,
        "min_gap": 90.0,
        "quiet": 35.0,
        "verbosity": 3,
        "summary": "Sparse check-ins (~90 s min gap, max 1 in a row, 20% share, verbosity 3).",
    },
    "Balanced": {
        "enabled": True,
        "share": 0.30,
        "max_in_a_row": 2,
        "min_gap": 60.0,
        "quiet": 25.0,
        "verbosity": 4,
        "summary": "Default pacing (~60 s min gap, max 2 in a row, 30% share, verbosity 4).",
    },
    "Present": {
        "enabled": True,
        "share": 0.50,
        "max_in_a_row": 3,
        "min_gap": 40.0,
        "quiet": 18.0,
        "verbosity": 4,
        "summary": "Attentive presence (~40 s min gap, max 3 in a row, 50% share, verbosity 4).",
    },
    "High": {
        "enabled": True,
        "share": 0.70,
        "max_in_a_row": 5,
        "min_gap": 28.0,
        "quiet": 12.0,
        "verbosity": 5,
        "summary": "Rich, frequent narration (~28 s min gap, max 5 in a row, 70% share, verbosity 5).",
    },
}

PRESET_ORDER = ("Off", "Quiet", "Balanced", "Present", "High")
DEFAULT_LEVEL = "High"


def normalize_level(value: Any) -> str:
    text = str(value or "").strip().lower()
    for name in PRESET_ORDER:
        if name.lower() == text:
            return name
    return DEFAULT_LEVEL


def apply_density(cfg: Dict[str, Any], profile: Dict[str, Any] | None, level: str) -> str:
    """Apply a narration density preset to cfg (and optionally profile) in place."""
    chosen = normalize_level(level)
    spec = DENSITY_PRESETS[chosen]
    cfg["narration_density"] = chosen
    cfg["vector_narration_enabled"] = bool(spec["enabled"])
    cfg["signal_narration_enabled"] = bool(spec["enabled"])
    cfg["signal_narration_share"] = float(spec["share"])
    cfg["signal_narration_max_in_a_row"] = int(spec["max_in_a_row"])
    cfg["signal_narration_min_gap_seconds"] = float(spec["min_gap"])
    cfg["signal_narration_quiet_seconds"] = float(spec["quiet"])
    if isinstance(profile, dict):
        profile["speech_verbosity"] = int(spec["verbosity"])
    return chosen


def attach(app: Any, save_config: Any, parent: Any = None) -> None:
    """Attach the Master Narration Density card to Session Features."""
    import tkinter as tk
    from tkinter import ttk

    container = parent or app.root
    cfg = getattr(app, "cfg", None) or {}
    core = getattr(app, "core", None)
    initial = normalize_level(cfg.get("narration_density", DEFAULT_LEVEL))

    box = ttk.LabelFrame(container, text="Narration Density (Master)", padding=6)
    box.pack(fill="x", pady=(0, 6))

    row = ttk.Frame(box)
    row.pack(fill="x")
    ttk.Label(row, text="Level:").pack(side="left", padx=(0, 6))

    level_var = tk.StringVar(master=app.root, value=initial)
    combo = ttk.Combobox(row, textvariable=level_var, values=PRESET_ORDER, state="readonly", width=14)
    combo.pack(side="left", padx=(0, 10))
    live_badge = tk.StringVar(master=app.root, value=f"Live ✓ ({initial} — applies immediately)")
    ttk.Label(row, textvariable=live_badge, foreground="#0f766e").pack(side="left")

    summary_var = tk.StringVar(master=app.root, value=DENSITY_PRESETS[initial]["summary"])
    ttk.Label(box, textvariable=summary_var, foreground="#475569", wraplength=720).pack(anchor="w", pady=(4, 0))

    def _apply(*, save: bool = True, announce: bool = False) -> None:
        chosen = normalize_level(level_var.get())
        level_var.set(chosen)
        targets = [getattr(app, "cfg", None), getattr(core, "cfg", None)]
        profiles = [getattr(app, "profile", None), getattr(core, "profile", None)]
        for c in targets:
            if isinstance(c, dict):
                apply_density(c, None, chosen)
        v = int(DENSITY_PRESETS[chosen]["verbosity"])
        for p in profiles:
            if isinstance(p, dict):
                p["speech_verbosity"] = v
        if hasattr(app, "speech_verbosity_var"):
            try:
                app.speech_verbosity_var.set(v)
            except Exception:
                pass
        summary_var.set(DENSITY_PRESETS[chosen]["summary"])
        live_badge.set(f"Live ✓ ({chosen} — active now)")
        if save and callable(save_config):
            try:
                save_config(app.cfg)
            except Exception:
                pass
        if announce and core is not None and hasattr(core, "emit"):
            try:
                core.emit("log", f"Narration Density set to {chosen}: {DENSITY_PRESETS[chosen]['summary']}")
            except Exception:
                pass

    # Apply initial preset on startup so live cfg/profile match immediately
    _apply(save=False, announce=False)
    combo.bind("<<ComboboxSelected>>", lambda _e=None: _apply(save=True, announce=True))
