"""Interactive Voice Games for Gwendolyn Direct (Vector mode).

Five voice-driven suggestion & sensory games that work with zero extra sensors
and route every device action through Gwendolyn's normal verified tool boundary:

1. "Where Do You Feel It?" — Gwendolyn asks where sensation feels strongest; your
   spoken answer triggers a Follow/Deepen or Mischievous/Contrast focus shift.
2. "Breathing Cadence" — Guided hypnotic breath pacing paired with Vector's
   `breath` / `caress` / `heartbeat` curated effects and optional `Tidal Swell`.
3. "Verbal Red Light / Green Light" — Playful endurance rounds paired with
   Vector's ceiling-relative `tease_return` / `build_release` passage sequence.
4. "Deeper or Brighter?" — Rapid two-way sensory contrast game where your spoken
   choice (deeper/brighter, upper/lower, faster/slower) drives verified Vector shifts.
5. "Hold Still (Composure)" — Endurance & stillness challenge using bounded
   tease/throb/calm waves that respond to your spoken composure check-ins.
"""
from __future__ import annotations

import random
import re
import time
from typing import Any

TAG = "PATCH voice_games"

GAME_FOCUS = "where_do_you_feel_it"
GAME_BREATH = "breathing_cadence"
GAME_RLGL = "red_light_green_light"
GAME_CONTRAST = "deeper_or_brighter"
GAME_COMPOSURE = "hold_still_composure"

FOCUS_MODES = ("her_choice", "follow", "contrast")
FOCUS_MODE_LABELS = {
    "her_choice": "Her choice (follows Temperament)",
    "follow": "Follow & deepen",
    "contrast": "Mischievous contrast",
}

# Spoken anatomy cues -> (tool_name, arg_key, target_label, friendly_name, contrast_alternative)
ANATOMY_SPOTS: tuple[tuple[str, str, str, str, str, tuple[str, str, str]], ...] = (
    (
        r"\b(?:tip|glans|head|corona)\b",
        "vector_set_top_focus", "top_focus", "Glans Focus", "the tip",
        ("vector_set_bottom_focus", "bottom_focus", "Prostate Focus"),
    ),
    (
        r"\b(?:mid[\s-]?shaft|middle\s+of\s+(?:the\s+)?shaft|shaft)\b",
        "vector_set_top_focus", "top_focus", "Shaft Focus", "the shaft",
        ("vector_set_top_focus", "top_focus", "Glans Focus"),
    ),
    (
        r"\b(?:lower\s+shaft)\b",
        "vector_set_top_focus", "top_focus", "Lower Shaft Focus", "the lower shaft",
        ("vector_set_top_focus", "top_focus", "Glans Focus"),
    ),
    (
        r"\b(?:root|base)\b",
        "vector_set_top_focus", "top_focus", "Root Focus", "the base",
        ("vector_set_top_focus", "top_focus", "Glans Focus"),
    ),
    (
        r"\b(?:prostate|deep\s+inside|inside|deep|core|internal)\b",
        "vector_set_bottom_focus", "bottom_focus", "Prostate Focus", "deep inside",
        ("vector_set_top_focus", "top_focus", "Glans Focus"),
    ),
    (
        r"\b(?:perineum|taint|balls|testicles)\b",
        "vector_set_bottom_focus", "bottom_focus", "Perineum Focus", "the perineum",
        ("vector_set_top_focus", "top_focus", "Top Sweep"),
    ),
    (
        r"\b(?:anal|anus|ass|back)\b",
        "vector_set_bottom_focus", "bottom_focus", "Anal Focus", "the lower channel",
        ("vector_set_top_focus", "top_focus", "Glans Focus"),
    ),
)

START_FOCUS_RE = re.compile(
    r"\b(?:play|start|begin|let(?:'|’)s\s+(?:play|do))\b.{0,30}\b(?:where\s+do\s+(?:you|i)\s+feel\s+it|focus\s+game|spot\s+game)\b",
    re.I,
)
START_BREATH_RE = re.compile(
    r"\b(?:play|start|begin|let(?:'|’)s\s+(?:play|do))\b.{0,30}\b(?:breathing\s+(?:game|cadence)|breath\s+game|breathe\s+with\s+me\s+game)\b",
    re.I,
)
START_RLGL_RE = re.compile(
    r"\b(?:play|start|begin|let(?:'|’)s\s+(?:play|do))\b.{0,30}\b(?:verbal\s+red\s+light|red\s+light\s+green\s+light\s+game|patience\s+game)\b",
    re.I,
)
START_CONTRAST_RE = re.compile(
    r"\b(?:play|start|begin|let(?:'|’)s\s+(?:play|do))\b.{0,30}\b(?:deeper\s+or\s+brighter|contrast\s+game|higher\s+or\s+lower)\b",
    re.I,
)
START_COMPOSURE_RE = re.compile(
    r"\b(?:play|start|begin|let(?:'|’)s\s+(?:play|do))\b.{0,30}\b(?:hold\s+still|composure\s+(?:game|challenge)|stillness\s+(?:game|challenge))\b",
    re.I,
)
STOP_GAME_RE = re.compile(
    r"\b(?:stop|end|quit|exit|finish|cancel)\s+(?:the\s+|this\s+)?(?:voice\s+)?game\b",
    re.I,
)
MERCY_OR_BEG_RE = re.compile(
    r"\b(?:mercy|too\s+much|please\s+(?:stop|ease|slow)|i\s+can(?:'|’)t\s+hold|beg(?:ging)?)\b",
    re.I,
)
COMPOSURE_HOLD_RE = re.compile(
    r"\b(?:holding|steady|still\s+here|i(?:'|’)m\s+good|ready|more|keep\s+going|harder|push\s+me)\b",
    re.I,
)

# Two-way choices for "Deeper or Brighter?" -> (tool, args, label, opposite_key)
CONTRAST_CHOICES: dict[str, tuple[str, dict[str, Any], str, str]] = {
    "deeper": ("vector_set_bottom_focus", {"bottom_focus": "Prostate Focus"}, "Prostate Focus (deep)", "brighter"),
    "brighter": ("vector_set_top_focus", {"top_focus": "Glans Focus"}, "Glans Focus (bright)", "deeper"),
    "lower": ("vector_set_bottom_focus", {"bottom_focus": "Bottom Full"}, "Bottom Full (lower)", "upper"),
    "upper": ("vector_set_top_focus", {"top_focus": "Top Sweep"}, "Top Sweep (upper)", "lower"),
    "faster": ("vector_tempo_window", {"scale": 2.0, "duration_seconds": 15}, "2x tempo for 15s", "slower"),
    "slower": ("vector_tempo_window", {"scale": 0.5, "duration_seconds": 30}, "0.5x tempo for 30s", "faster"),
}
CONTRAST_CHOICE_RE = re.compile(r"\b(deeper|brighter|lower|upper|faster|slower)\b", re.I)


def parse_anatomy_spot(text: str) -> tuple[str, str, str, str, tuple[str, str, str]] | None:
    """Match a spoken anatomical region to a Vector focus tool + contrast option."""
    t = str(text or "").strip().lower()
    if not t:
        return None
    for pattern, tool, arg_key, label, friendly, contrast in ANATOMY_SPOTS:
        if re.search(pattern, t, re.I):
            return tool, arg_key, label, friendly, contrast
    return None


def resolve_focus_strategy(core: Any, mode_override: str | None = None) -> str:
    """Return 'follow' or 'contrast' based on config or active Temperament."""
    cfg = getattr(core, "cfg", None) or {}
    mode = str(mode_override or cfg.get("voice_game_focus_mode") or "her_choice").strip().lower()
    if mode in ("follow", "contrast"):
        return mode
    temp_key = str(cfg.get("director_temperament") or "composed_commanding").strip().lower()
    if temp_key in ("warm_intimate", "sensual_hypnotic", "tender_firm"):
        return "follow"
    if temp_key in ("playful_witty", "strict_distant", "poetic_dramatic"):
        return "contrast"
    return random.choice(("follow", "contrast"))


def _state(core: Any) -> dict[str, Any]:
    st = getattr(core, "_voice_game_state", None)
    if not isinstance(st, dict):
        st = core._voice_game_state = {"active": None, "rounds": 0, "started_at": 0.0}
    return st


def active_game(core: Any) -> str | None:
    return _state(core).get("active")


def end_game(core: Any) -> str:
    st = _state(core)
    prev = st.get("active")
    st["active"] = None
    st["rounds"] = 0
    if not prev:
        return "There isn't a voice game running right now."
    return "Game ended — we're back to our normal rhythm."


def start_focus_game(core: Any) -> str:
    st = _state(core)
    st.update(active=GAME_FOCUS, rounds=1, started_at=time.monotonic())
    return (
        "Let's play 'Where do you feel it?' Close your eyes for a moment and tell me honestly: "
        "where is the sensation pulling hardest right now — at the tip, along the shaft, or deep inside?"
    )


def handle_focus_game_answer(core: Any, text: str, *, strategy_override: str | None = None) -> str | None:
    """Respond to the user's anatomical report with a verified Follow or Contrast focus shift."""
    st = _state(core)
    if st.get("active") != GAME_FOCUS:
        return None
    parsed = parse_anatomy_spot(text)
    if parsed is None:
        return None
    tool, arg_key, label, friendly, (c_tool, c_key, c_label) = parsed
    strategy = resolve_focus_strategy(core, mode_override=strategy_override)
    if strategy == "follow":
        chosen_tool, chosen_args = tool, {arg_key: label}
    else:
        chosen_tool, chosen_args = c_tool, {c_key: c_label}

    res = core.execute_tool(chosen_tool, chosen_args)
    if not isinstance(res, dict) or not res.get("ok"):
        # Fallback: if contrast tool wasn't available (e.g. single-output), try the follow tool
        if strategy == "contrast":
            res = core.execute_tool(tool, {arg_key: label})
            if isinstance(res, dict) and res.get("ok"):
                strategy = "follow"
                chosen_args = {arg_key: label}
            else:
                return f"I heard you — {friendly}. I couldn't shift focus just now, so stay right with it and tell me how it evolves."
        else:
            return f"I heard you — {friendly}. I couldn't shift focus just now, so stay right with it."

    st["rounds"] = int(st.get("rounds", 0)) + 1
    target_val = next(iter(chosen_args.values()))
    if strategy == "follow":
        return (
            f"Right at {friendly}, then. I've moved focus straight to {target_val} so you can feel it "
            "even more clearly. Tell me when your attention drifts somewhere else."
        )
    return (
        f"You're fixated on {friendly} — so naturally I'm pulling your attention away to {target_val} instead. "
        "Notice how quickly your body has to adjust, and tell me where it lands next."
    )


def start_breathing_game(core: Any) -> str:
    st = _state(core)
    st.update(active=GAME_BREATH, rounds=1, started_at=time.monotonic())
    effect_started = False
    try:
        res = core.execute_tool("vector_trigger_event", {"event": "breath", "duration_seconds": 45.0})
        effect_started = bool(isinstance(res, dict) and res.get("ok"))
    except Exception:
        effect_started = False
    wave_note = " I've layered a slow Breath wave underneath to match your cadence." if effect_started else ""
    return (
        f"Let's slow everything down together.{wave_note} "
        "Breathe in slowly for four... hold softly at the top... and let it all melt out on a long exhale. "
        "Tell me when your breathing feels settled, or say 'end the game' whenever you're ready."
    )


def start_rlgl_game(core: Any) -> str:
    st = _state(core)
    st.update(active=GAME_RLGL, rounds=1, started_at=time.monotonic())
    seq_started = False
    try:
        plan = {
            "steps": [
                {"preset": "tease_return", "out_seconds": 25, "hold_seconds": 8, "return_seconds": 20},
                {"preset": "build_release", "out_seconds": 30, "hold_seconds": 10, "return_seconds": 25},
                {"preset": "tease_return", "out_seconds": 25, "hold_seconds": 8, "return_seconds": 20},
            ],
            "clock": "elapsed",
            "label": "Red light / green light",
        }
        res = core.execute_tool("vector_passage_sequence", plan)
        seq_started = bool(isinstance(res, dict) and res.get("ok"))
    except Exception:
        seq_started = False
    seq_note = " I've queued a three-step tease-and-build sequence." if seq_started else ""
    return (
        f"Verbal Red Light, Green Light.{seq_note} "
        "When the wave builds, hold steady and stay composed. If you beg or ask for mercy, I'll pull it back to a tease. "
        "Say 'end the game' anytime to stop."
    )


def start_contrast_game(core: Any) -> str:
    st = _state(core)
    st.update(active=GAME_CONTRAST, rounds=1, started_at=time.monotonic())
    return (
        "Let's play 'Deeper or Brighter?' You call the direction — say deeper or brighter, upper or lower, "
        "faster or slower — and I'll decide whether to grant it or playfully flip the contrast. "
        "What's your first call?"
    )


def handle_contrast_choice(core: Any, text: str, *, strategy_override: str | None = None) -> str | None:
    st = _state(core)
    if st.get("active") != GAME_CONTRAST:
        return None
    m = CONTRAST_CHOICE_RE.search(str(text or ""))
    if not m:
        return None
    asked = m.group(1).lower()
    strategy = resolve_focus_strategy(core, mode_override=strategy_override)
    chosen_key = asked if strategy == "follow" else CONTRAST_CHOICES[asked][3]
    tool, args, label, _opp = CONTRAST_CHOICES[chosen_key]

    res = core.execute_tool(tool, dict(args))
    if not isinstance(res, dict) or not res.get("ok"):
        if chosen_key != asked:
            # Fallback to the user's requested side if the contrast side isn't available
            f_tool, f_args, f_label, _ = CONTRAST_CHOICES[asked]
            res = core.execute_tool(f_tool, dict(f_args))
            if isinstance(res, dict) and res.get("ok"):
                chosen_key, label, strategy = asked, f_label, "follow"
            else:
                return f"I heard '{asked}', though Vector couldn't apply that shift right now. Call another contrast."
        else:
            return f"I heard '{asked}', though Vector couldn't apply that shift right now. Call another contrast."

    st["rounds"] = int(st.get("rounds", 0)) + 1
    if strategy == "follow":
        return f"You asked for {asked} — granted. Shifting to {label}. Ready for the next call?"
    return f"You asked for {asked} — so naturally I'm giving you {chosen_key} instead ({label}). What's your next call?"


def start_composure_game(core: Any) -> str:
    st = _state(core)
    st.update(active=GAME_COMPOSURE, rounds=1, started_at=time.monotonic())
    started = False
    try:
        res = core.execute_tool("vector_trigger_event", {"event": "mcb_tease", "duration_seconds": 25.0})
        started = bool(isinstance(res, dict) and res.get("ok"))
    except Exception:
        started = False
    wave_note = " I've started a 25-second tease wave to test you." if started else ""
    return (
        f"Hold Still — the composure challenge.{wave_note} "
        "Keep your breathing even and stay steady. Tell me 'holding' or 'ready' when you can take the next step, "
        "or ask for mercy if it's too much. Say 'end the game' anytime."
    )


def handle_composure_turn(core: Any, text: str) -> str | None:
    st = _state(core)
    if st.get("active") != GAME_COMPOSURE:
        return None
    if MERCY_OR_BEG_RE.search(text):
        st["rounds"] = int(st.get("rounds", 0)) + 1
        try:
            core.execute_tool("vector_trigger_event", {"event": "mcb_calm", "duration_seconds": 20.0})
        except Exception:
            pass
        return (
            "Good — you spoke up honestly. I'm easing it down with a calm breather; "
            "catch your breath and tell me when you're steady again."
        )
    if COMPOSURE_HOLD_RE.search(text):
        st["rounds"] = int(st.get("rounds", 0)) + 1
        event = "mcb_throb" if st["rounds"] % 2 == 0 else "mcb_intensity_build"
        try:
            core.execute_tool("vector_trigger_event", {"event": event, "duration_seconds": 25.0})
        except Exception:
            pass
        return (
            f"Nicely held — round {st['rounds']}. Let's see how steady you stay through this next wave; "
            "keep breathing smoothly and tell me when you're ready for more, or say mercy."
        )
    return None


def process_voice_game_turn(core: Any, text: str) -> str | None:
    """Intercept voice game start/stop/round replies. Returns reply text if handled, else None."""
    if not text:
        return None
    # Never run games on read-only / diagnostic turns
    try:
        import gwendolyn_direct as _gw
        if _gw.is_read_only_or_prohibited_request(text):
            return None
    except Exception:
        pass

    if STOP_GAME_RE.search(text):
        if active_game(core):
            return end_game(core)
        return None

    if START_FOCUS_RE.search(text):
        return start_focus_game(core)
    if START_BREATH_RE.search(text):
        return start_breathing_game(core)
    if START_RLGL_RE.search(text):
        return start_rlgl_game(core)
    if START_CONTRAST_RE.search(text):
        return start_contrast_game(core)
    if START_COMPOSURE_RE.search(text):
        return start_composure_game(core)

    cur = active_game(core)
    if cur == GAME_FOCUS:
        return handle_focus_game_answer(core, text)
    if cur == GAME_CONTRAST:
        return handle_contrast_choice(core, text)
    if cur == GAME_COMPOSURE:
        return handle_composure_turn(core, text)
    if cur == GAME_RLGL and MERCY_OR_BEG_RE.search(text):
        st = _state(core)
        st["rounds"] = int(st.get("rounds", 0)) + 1
        try:
            core.execute_tool("vector_trigger_event", {"event": "mcb_release", "duration_seconds": 15.0})
        except Exception:
            pass
        return (
            "Red light — you gave yourself away. I'm easing it back into a teasing breather; "
            "catch your composure before I decide whether you've earned the next green light."
        )
    return None


def install(gw: Any, log: Any = print) -> bool:
    """Hook voice game handling into GwendolynCore.handle_text (Vector mode only)."""
    cls = gw.GwendolynCore
    if getattr(cls, "_voice_games_installed", False):
        return True
    cls._voice_games_installed = True

    original_handle = cls.handle_text

    def handle_text(self: Any, text: str, timings: Any = None) -> None:
        if getattr(gw, "SESSION_MODE", "vector") == "vector":
            # Stop / Neutral also ends any active voice game quietly before normal handling
            if active_game(self) and re.search(r"\b(?:stop\s+vector|vector\s+stop|go\s+to\s+neutral|neutral)\b", str(text or ""), re.I):
                _state(self)["active"] = None
            reply = process_voice_game_turn(self, text)
            if reply:
                self._emit_local_turn(text, reply, timings or gw.Timings(), "VOICE-GAME", include_pending=False)
                return
        return original_handle(self, text, timings)

    cls.handle_text = handle_text
    log(f"{TAG} installed: 5 interactive voice games (Where do you feel it, Breathing Cadence, Verbal Red Light/Green Light, Deeper or Brighter, Hold Still)")
    return True


def attach(app: Any, save_config: Any, parent: Any = None) -> None:
    """Attach the Interactive Voice Games card to Session Features."""
    from tkinter import ttk

    container = parent or app.root
    box = ttk.LabelFrame(container, text="Interactive Voice Games (No Extra Sensors Required)", padding=6)
    box.pack(fill="x", pady=(0, 6))

    cfg = getattr(app, "cfg", None) or {}
    cur_mode = str(cfg.get("voice_game_focus_mode") or "her_choice")
    mode_var = app.tk.StringVar(value=FOCUS_MODE_LABELS.get(cur_mode, FOCUS_MODE_LABELS["her_choice"]))
    status_var = app.tk.StringVar(value="No voice game active — start one below or ask Gwendolyn by voice.")

    row1 = ttk.Frame(box)
    row1.pack(fill="x", pady=(0, 4))
    ttk.Label(row1, text="'Where do you feel it?' style:").pack(side="left", padx=(0, 6))
    inv_labels = {v: k for k, v in FOCUS_MODE_LABELS.items()}
    combo = ttk.Combobox(row1, textvariable=mode_var, values=list(FOCUS_MODE_LABELS.values()), state="readonly", width=30)
    combo.pack(side="left")

    def _save_mode(_event: Any = None) -> None:
        key = inv_labels.get(mode_var.get(), "her_choice")
        for target in (app.cfg, app.core.cfg):
            if isinstance(target, dict):
                target["voice_game_focus_mode"] = key
        if callable(save_config):
            save_config(app.cfg)

    combo.bind("<<ComboboxSelected>>", _save_mode)

    def _launch(fn: Any, label: str) -> None:
        reply = fn(app.core)
        status_var.set(f"Active: {label}")
        try:
            app.core._emit_local_turn(f"[Start {label}]", reply, app.core._game_timings(), "VOICE-GAME", include_pending=False)
        except Exception:
            try:
                app.core.emit("assistant", reply)
            except Exception:
                pass

    def _stop() -> None:
        reply = end_game(app.core)
        status_var.set("No voice game active.")
        try:
            app.core.emit("assistant", reply)
        except Exception:
            pass

    row2 = ttk.Frame(box)
    row2.pack(fill="x", pady=(0, 4))
    ttk.Button(row2, text="Where do you feel it?", command=lambda: _launch(start_focus_game, "Where do you feel it?")).pack(side="left", padx=(0, 4))
    ttk.Button(row2, text="Breathing Cadence", command=lambda: _launch(start_breathing_game, "Breathing Cadence")).pack(side="left", padx=(0, 4))
    ttk.Button(row2, text="Verbal Red/Green Light", command=lambda: _launch(start_rlgl_game, "Verbal Red Light / Green Light")).pack(side="left", padx=(0, 4))

    row3 = ttk.Frame(box)
    row3.pack(fill="x", pady=(0, 4))
    ttk.Button(row3, text="Deeper or Brighter?", command=lambda: _launch(start_contrast_game, "Deeper or Brighter?")).pack(side="left", padx=(0, 4))
    ttk.Button(row3, text="Hold Still (Composure)", command=lambda: _launch(start_composure_game, "Hold Still (Composure)")).pack(side="left", padx=(0, 4))
    ttk.Button(row3, text="End game", command=_stop).pack(side="right")

    ttk.Label(box, textvariable=status_var, foreground="#475569", wraplength=850).pack(anchor="w")
