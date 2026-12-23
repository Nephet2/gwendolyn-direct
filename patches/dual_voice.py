"""Dual-Voice Counterpoint: Eleanor (Posh British, warm/intimate) & Gwendolyn (Natasha, darker/firmer).

Uses Breeze GPU's per-voice reference caching so both speakers share one
Breeze server with zero extra VRAM and zero restart.

Modes:
- "Off"               : standard single-voice Gwendolyn.
- "Alternate + Bounce": Eleanor and Gwendolyn alternate leading turns, and the
                        other voice bounces a short 1-2 sentence counterpoint
                        right off what the lead just said.
- "Alternate Only"    : Eleanor and Gwendolyn alternate turns (no double-beat).
- "Eleanor + Chime-in": Eleanor leads with warmth/care; Gwendolyn chimes in
                        right after with darker, firmer counterpoint.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional

MODES = (
    "Off",
    "Alternate + Bounce",
    "Alternate Only",
    "Eleanor + Chime-in",
)
DEFAULT_MODE = "Alternate + Bounce"

SPEAKERS: Dict[str, Dict[str, str]] = {
    "eleanor": {
        "name": "Eleanor",
        "breeze_key": "eleanor",
        "lead_cue": (
            "DUAL-VOICE LEAD SPEAKER — ELEANOR: You are speaking as Eleanor "
            "(poised, warm, intimate, caring posh British voice). Bring genuine tenderness, "
            "closeness, and reassuring attentiveness. Keep it natural and spoken; do not write your own name prefix."
        ),
        "bounce_prompt": (
            "You are Eleanor (poised, warm, intimate, caring posh British voice), sharing the room with "
            "Gwendolyn and Stephen. Gwendolyn just spoke firmly or darkly to Stephen. "
            "Respond in 1–2 short spoken sentences that gently counter or soften her edge with warmth and intimacy "
            "(you may tease Gwendolyn lightly or reassure Stephen directly). "
            "Plain spoken dialogue only — no stage directions, no name prefix, no Vector tool proposals."
        ),
    },
    "gwendolyn": {
        "name": "Gwendolyn",
        "breeze_key": "natasha",
        "lead_cue": (
            "DUAL-VOICE LEAD SPEAKER — GWENDOLYN: You are speaking as Gwendolyn "
            "(darker, firmer, composed, subtly commanding voice). Bring quiet authority, playful edge, "
            "and deliberate firmness. Keep it natural and spoken; do not write your own name prefix."
        ),
        "bounce_prompt": (
            "You are Gwendolyn (darker, firmer, composed, subtly commanding voice), sharing the room with "
            "Eleanor and Stephen. Eleanor just spoke warmly or softly to Stephen. "
            "Chime in with 1–2 short spoken sentences of darker, firmer counterpoint — e.g. teasing him not to "
            "let her softness undo him, or reminding him that what he really wants is some firmness. "
            "Plain spoken dialogue only — no stage directions, no name prefix, no Vector tool proposals."
        ),
    },
}

_LOCK = threading.RLock()
_VOICE_SPEAKER_MAP: Dict[str, str] = {}
_STATE: Dict[str, Any] = {
    "next_lead": "eleanor",
    "current_lead": "eleanor",
    "bounce_inflight": False,
}


def normalize_mode(value: Any) -> str:
    low = str(value or "").strip().lower()
    for m in MODES:
        if m.lower() == low:
            return m
    return DEFAULT_MODE


def active_mode(cfg: Optional[Dict[str, Any]]) -> str:
    if not isinstance(cfg, dict):
        return "Off"
    return normalize_mode(cfg.get("dual_voice_mode", DEFAULT_MODE))


def register_voice_speaker(voice_id: str, speaker: str) -> None:
    if not voice_id or speaker not in SPEAKERS:
        return
    with _LOCK:
        _VOICE_SPEAKER_MAP[str(voice_id)] = speaker
        if len(_VOICE_SPEAKER_MAP) > 256:
            # Trim oldest entries
            for old_key in list(_VOICE_SPEAKER_MAP.keys())[:128]:
                _VOICE_SPEAKER_MAP.pop(old_key, None)


def voice_override_for(voice_id: str) -> Optional[str]:
    """Return Breeze voice key ('eleanor' or 'natasha') for a queued voice_id, or None."""
    if not voice_id:
        return None
    vid = str(voice_id)
    with _LOCK:
        sp = _VOICE_SPEAKER_MAP.get(vid)
    if sp in SPEAKERS:
        return SPEAKERS[sp]["breeze_key"]
    upper = vid.upper()
    if "DUAL-ELEANOR" in upper:
        return "eleanor"
    if "DUAL-GWENDOLYN" in upper:
        return "natasha"
    return None


def _pick_lead(mode: str) -> str:
    with _LOCK:
        if mode == "Eleanor + Chime-in":
            _STATE["current_lead"] = "eleanor"
            return "eleanor"
        lead = _STATE.get("next_lead", "eleanor")
        _STATE["current_lead"] = lead
        _STATE["next_lead"] = "gwendolyn" if lead == "eleanor" else "eleanor"
        return lead


def _other_speaker(speaker: str) -> str:
    return "gwendolyn" if speaker == "eleanor" else "eleanor"


def _clean_reply(text: str) -> str:
    out = str(text or "").strip()
    for prefix in ("Eleanor:", "Gwendolyn:", "[Eleanor]", "[Gwendolyn]"):
        if out.lower().startswith(prefix.lower()):
            out = out[len(prefix):].strip()
    return out.strip('"').strip()


def _scenario_act_cue(core: Any, speaker: str) -> str:
    try:
        import scenarios as _sc
        stage = "opening"
        if hasattr(core, "current_session_stage"):
            try:
                stage = str(core.current_session_stage() or "opening")
            except Exception:
                stage = "opening"
        elif hasattr(core, "narrative_stage"):
            stage = str(getattr(core, "narrative_stage", "opening") or "opening")
        return _sc.dual_voice_act_cue(core, speaker, stage=stage)
    except Exception:
        return ""


def install(gw: Any, log: Any = print) -> None:
    """Install Dual-Voice speaker cueing, Breeze voice routing, and counterpoint bounce."""
    cls = gw.GwendolynCore
    if getattr(cls, "_dual_voice_installed", False):
        return

    orig_chat = cls.ollama_chat
    orig_enqueue = cls.enqueue_voice

    def _dual_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        mode = active_mode(getattr(self, "cfg", None))
        if mode != "Off" and phase != "dual-voice-bounce" and isinstance(messages, list) and messages:
            with _LOCK:
                sp = _STATE.get("current_lead", "eleanor")
            cue = SPEAKERS[sp]["lead_cue"]
            act_cue = _scenario_act_cue(self, sp)
            if act_cue:
                cue = cue + "\n" + act_cue
            patched = []
            injected = False
            for m in messages:
                if not injected and isinstance(m, dict) and m.get("role") == "system":
                    patched.append({**m, "content": str(m.get("content") or "") + "\n\n" + cue})
                    injected = True
                else:
                    patched.append(m)
            if not injected:
                patched.insert(0, {"role": "system", "content": cue})
            messages = patched
        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    def _spawn_bounce(core: Any, lead_speaker: str, lead_text: str) -> None:
        other = _other_speaker(lead_speaker)
        spec = SPEAKERS[other]
        lead_name = SPEAKERS[lead_speaker]["name"]
        with _LOCK:
            if _STATE.get("bounce_inflight"):
                return
            _STATE["bounce_inflight"] = True

        def _worker() -> None:
            try:
                # Small pause so lead speech starts cleanly before LLM generates the counterpoint
                time.sleep(0.4)
                if active_mode(getattr(core, "cfg", None)) not in ("Alternate + Bounce", "Eleanor + Chime-in"):
                    return
                sys_prompt = spec["bounce_prompt"]
                act_cue = _scenario_act_cue(core, other)
                if act_cue:
                    sys_prompt = sys_prompt + "\n\n" + act_cue
                msgs = [
                    {"role": "system", "content": sys_prompt},
                    {
                        "role": "user",
                        "content": f"{lead_name} just said to Stephen: \"{lead_text}\"\n\nGive your brief counterpoint now.",
                    },
                ]
                raw = orig_chat(core, msgs, None, phase="dual-voice-bounce")
                reply = _clean_reply(raw)
                if not reply or len(reply) < 8:
                    return
                if active_mode(getattr(core, "cfg", None)) not in ("Alternate + Bounce", "Eleanor + Chime-in"):
                    return
                display = f"[{spec['name']}] {reply}"
                try:
                    core.history.append({"role": "assistant", "content": display})
                    if hasattr(core, "trim_history"):
                        core.trim_history()
                except Exception:
                    pass
                try:
                    core.emit("assistant", display)
                except Exception:
                    pass
                vid_tag = "DUAL-ELEANOR" if other == "eleanor" else "DUAL-GWENDOLYN"
                vid = core.next_voice_tx(vid_tag)
                register_voice_speaker(vid, other)
                timings = gw.Timings() if hasattr(gw, "Timings") else None
                orig_enqueue(core, reply, timings, voice_id=vid)
                log(f"DUAL-VOICE bounce {spec['name']} ({vid}): {reply[:80]}")
            except Exception as exc:
                log(f"DUAL-VOICE bounce skipped: {exc}")
            finally:
                with _LOCK:
                    _STATE["bounce_inflight"] = False

        threading.Thread(target=_worker, daemon=True, name="DualVoiceBounce").start()

    def _dual_enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        mode = active_mode(getattr(self, "cfg", None))
        vid = str(voice_id or "")
        if mode != "Off" and text and not vid.upper().startswith(("DUAL-ELEANOR", "DUAL-GWENDOLYN")):
            lead = _pick_lead(mode)
            if vid:
                register_voice_speaker(vid, lead)
            # Only bounce on conversational/narration/director turns (skip tiny acks/errors/previews)
            clean_txt = _clean_reply(text)
            should_bounce = (
                mode in ("Alternate + Bounce", "Eleanor + Chime-in")
                and len(clean_txt) >= 24
                and not vid.upper().startswith(("PREVIEW", "ACK", "ERROR", "STOP"))
            )
            result = orig_enqueue(self, text, timings, voice_id=voice_id, *args, **kwargs)
            if should_bounce:
                _spawn_bounce(self, lead, clean_txt)
            return result
        return orig_enqueue(self, text, timings, voice_id=voice_id, *args, **kwargs)

    cls.ollama_chat = _dual_ollama_chat
    cls.enqueue_voice = _dual_enqueue_voice
    cls._dual_voice_installed = True
    log("PATCH dual_voice installed (Eleanor & Gwendolyn counterpoint)")


def attach(app: Any, save_config: Any, parent: Any = None) -> None:
    """Attach the Dual-Voice Counterpoint card to Session Features."""
    import tkinter as tk
    from tkinter import ttk

    container = parent or app.root
    cfg = getattr(app, "cfg", None) or {}
    core = getattr(app, "core", None)
    initial = active_mode(cfg)

    box = ttk.LabelFrame(container, text="Dual-Voice Counterpoint (Eleanor & Gwendolyn)", padding=6)
    box.pack(fill="x", pady=(0, 6))

    row = ttk.Frame(box)
    row.pack(fill="x")
    ttk.Label(row, text="Mode:").pack(side="left", padx=(0, 6))

    mode_var = tk.StringVar(master=app.root, value=initial)
    combo = ttk.Combobox(row, textvariable=mode_var, values=MODES, state="readonly", width=22)
    combo.pack(side="left", padx=(0, 10))

    descriptions = {
        "Off": "Single voice mode (uses whichever Breeze voice is selected above).",
        "Alternate + Bounce": "Eleanor (posh British, warm) and Gwendolyn (darker, firmer) alternate turns AND bounce counterpoint off each other.",
        "Alternate Only": "Eleanor and Gwendolyn alternate leading turns without extra bounce replies.",
        "Eleanor + Chime-in": "Eleanor leads with warmth & changes; Gwendolyn chimes in right after with darker, firmer counterpoint.",
    }
    desc_var = tk.StringVar(master=app.root, value=descriptions[initial])
    ttk.Label(box, textvariable=desc_var, foreground="#475569", wraplength=720).pack(anchor="w", pady=(4, 0))

    def _apply(*, save: bool = True, announce: bool = False) -> None:
        chosen = normalize_mode(mode_var.get())
        mode_var.set(chosen)
        for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
            if isinstance(c, dict):
                c["dual_voice_mode"] = chosen
        desc_var.set(descriptions[chosen])
        if save and callable(save_config):
            try:
                save_config(app.cfg)
            except Exception:
                pass
        if announce and core is not None and hasattr(core, "emit"):
            try:
                core.emit("log", f"Dual-Voice mode: {chosen}")
            except Exception:
                pass

    _apply(save=False, announce=False)
    combo.bind("<<ComboboxSelected>>", lambda _e=None: _apply(save=True, announce=True))
