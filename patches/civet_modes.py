"""Gwendolyn semantic Civet biofeedback modes + Adaptive Auto-Mode transition narration.

Supports Vector 1A's 4 Civet volume curve presets (with automatic CivLOW re-anchor):
  - escalate   : both Primary & Prostate rise (90% -> 100%) on clench
  - neutral    : both flat (90% -> 90%)
  - deescalate : both gently decay (90% -> 80%) on clench
  - denial     : Primary decays (100% -> 40%) while Prostate rises (75% -> 98%)

1. Matches spoken requests even with Whisper STT spellings (civet/civit/civic/sivet/sevit).
2. Supports switching modes, toggling Auto Civet 20s Mode, and toggling Denial vs Escalate Arc.
3. Injects grounded execution confirmation into Gemma's prompt so she acknowledges changes.
4. Watches Vector's `last_auto_transition` and narrates Adaptive Civet Auto-Mode shifts
   as well as sustained clenches.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any

MODE_ALIASES = {
    "escalate": "escalate",
    "escalation": "escalate",
    "neutral": "neutral",
    "flat": "neutral",
    "deescalate": "deescalate",
    "de-escalate": "deescalate",
    "de escalate": "deescalate",
    "calm": "deescalate",
    "denial": "denial",
    "deny": "denial",
}

MODE_CUES = {
    "escalate": (
        "Civet biofeedback is in ESCALATE mode (both Primary and Prostate rise 90%→100% on clench). "
        "Acknowledge how leaning in or clenching rewards him and builds intensity together."
    ),
    "neutral": (
        "Civet biofeedback is in NEUTRAL mode (steady 90% baseline). "
        "Note his clench calmly without claiming volume changed."
    ),
    "deescalate": (
        "Civet biofeedback is in DE-ESCALATE mode (both Primary and Prostate ease 90%→80% on clench). "
        "Soothe and ground him as clenching softens the sensation."
    ),
    "denial": (
        "Civet biofeedback is in DENIAL mode (clenching pulls Primary down 100%→40% while driving Prostate up 75%→98%). "
        "Tease him about how every clench pulls the front away while deepening the prostate — deliciously ineffectual clenches."
    ),
}

_CIVET_WORD = r"(?:civet|civit|civic|sivet|sevit|clench|biofeedback|curve|pressure)"
TAG_RE = re.compile(r"\[civet\s*:\s*([a-z\- ]+)\]", re.I)
USER_REQ_RE = re.compile(
    rf"\b{_CIVET_WORD}\b[^.!?]{{0,40}}\b(escalat\w*|neutral|flat|de[\-\s]?escalat\w*|denial|deny)\b"
    rf"|\b(escalat\w*|neutral|de[\-\s]?escalat\w*|denial)\b[^.!?]{{0,30}}\b{_CIVET_WORD}\b",
    re.I,
)
AUTO_ON_RE = re.compile(rf"\b(?:enable|turn on|start|activate)\b[^.!?]{{0,25}}\bauto\b[^.!?]{{0,20}}\b{_CIVET_WORD}\b", re.I)
AUTO_OFF_RE = re.compile(rf"\b(?:disable|turn off|stop)\b[^.!?]{{0,25}}\bauto\b[^.!?]{{0,20}}\b{_CIVET_WORD}\b", re.I)

_LOCK = threading.RLock()
_STATE = {
    "last_narrated_at": 0.0,
    "last_transition_at": None,
    "last_poll_at": 0.0,
    "inflight": False,
}
CLENCH_COOLDOWN_SECONDS = 45.0


def canonical_mode(raw: str) -> str | None:
    low = str(raw or "").strip().lower()
    if low in MODE_ALIASES:
        return MODE_ALIASES[low]
    if low.startswith("escalat"):
        return "escalate"
    if low.startswith(("de-escalat", "de escalat", "deescalat")):
        return "deescalate"
    if low.startswith("den"):
        return "denial"
    if low in ("neutral", "flat"):
        return "neutral"
    return None


def detect_user_civet_request(text: str) -> dict[str, Any] | None:
    s = str(text or "")
    if AUTO_ON_RE.search(s):
        return {"auto_mode": True}
    if AUTO_OFF_RE.search(s):
        return {"auto_mode": False}
    m = USER_REQ_RE.search(s)
    if not m:
        return None
    raw = m.group(1) or m.group(2) or ""
    mode = canonical_mode(raw)
    return {"mode": mode} if mode else None


def apply_civet_payload(core: Any, payload: dict[str, Any], log: Any = print) -> tuple[bool, str]:
    poster = getattr(core, "vector_post", None)
    if not callable(poster):
        return False, "vector_post unavailable"
    try:
        res = poster("/v1/semantic/civet-mode", payload)
        ok = isinstance(res, dict) and bool(res.get("ok", True))
        if ok:
            mode = res.get("civet_mode", payload.get("mode", ""))
            log(f"CIVET MODE applied: {payload} -> {mode}")
            return True, str(mode)
        return False, str((res or {}).get("error") or "failed")
    except Exception as exc:
        log(f"CIVET MODE switch failed ({payload}): {exc}")
        return False, str(exc)


def _live_civet_info(core: Any, *, fetch_fresh: bool = False) -> dict[str, Any]:
    state = getattr(core, "last_live_state", None)
    if fetch_fresh:
        getter = getattr(core, "vector_get", None)
        if callable(getter):
            try:
                fresh = getter("/v1/state", timeout=0.8)
                if isinstance(fresh, dict):
                    state = fresh
            except Exception:
                pass
    if not isinstance(state, dict):
        return {}
    pc = state.get("pressure_control")
    if not isinstance(pc, dict):
        return {}
    sensor = pc.get("sensor") or {}
    vl = pc.get("volume_loop") or {}
    pl = pc.get("prostate_vol_loop") or {}
    drive = max(float(vl.get("drive") or 0.0), float(pl.get("drive") or 0.0))
    return {
        "fresh": bool(sensor.get("fresh", False)),
        "kpa": sensor.get("pressure_kpa"),
        "armed": bool(pc.get("enabled") or pc.get("prostate_vol_enabled")),
        "mode": str(pc.get("civet_mode") or "custom"),
        "auto_mode": bool(pc.get("auto_civet_mode", False)),
        "denial_arc": bool(pc.get("auto_civet_denial_arc", True)),
        "trend_20s": str(pc.get("trend_20s") or "stable"),
        "last_transition": pc.get("last_auto_transition"),
        "cue": str(pc.get("civet_mode_cue") or ""),
        "drive": drive,
    }


def _speak_reaction(core: Any, orig_chat: Any, gw: Any, log: Any, prompt: str, tag: str) -> None:
    def _worker() -> None:
        try:
            if getattr(core, "current_state", "READY") != "READY":
                return
            msgs = [
                {"role": "system", "content": prompt},
                {"role": "user", "content": "Give one short, natural spoken reaction now."},
            ]
            line = str(orig_chat(core, msgs, None, phase="vector-narration") or "").strip().strip('"')
            if not line or len(line) < 10:
                return
            try:
                core.emit("assistant", line)
            except Exception:
                pass
            vid = core.next_voice_tx("CIVET")
            timings = gw.Timings() if hasattr(gw, "Timings") else None
            core.enqueue_voice(line, timings, voice_id=vid)
            log(f"CIVET {tag}: {line[:80]}")
        except Exception as exc:
            log(f"CIVET {tag} skipped: {exc}")
        finally:
            with _LOCK:
                _STATE["inflight"] = False

    threading.Thread(target=_worker, daemon=True, name="CivetNarration").start()


def _check_civet_events(core: Any, orig_chat: Any, gw: Any, log: Any) -> None:
    now = time.monotonic()
    with _LOCK:
        if (now - _STATE["last_poll_at"]) < 3.0:
            return
        _STATE["last_poll_at"] = now
    info = _live_civet_info(core, fetch_fresh=True)
    if not info.get("fresh") or not info.get("armed"):
        return

    # 1. Adaptive Auto-Mode transition narration (highest priority)
    trans = info.get("last_transition")
    if isinstance(trans, dict) and trans.get("at") is not None:
        t_at = trans.get("at")
        with _LOCK:
            is_new = (_STATE["last_transition_at"] is not None and t_at != _STATE["last_transition_at"])
            if _STATE["last_transition_at"] is None:
                _STATE["last_transition_at"] = t_at
                is_new = False
            if is_new and not _STATE["inflight"]:
                _STATE["last_transition_at"] = t_at
                _STATE["inflight"] = True
                _STATE["last_narrated_at"] = now
            else:
                is_new = False
        if is_new:
            to_mode = str(trans.get("to") or "neutral")
            reason = str(trans.get("reason") or "pressure shift")
            cue = MODE_CUES.get(to_mode, "")
            prompt = (
                f"CIVET ADAPTIVE TRANSITION: The biofeedback rules just shifted from {trans.get('from')} "
                f"to {to_mode.upper()} ({reason}). {cue} "
                "React in 1 short, intimate spoken sentence acknowledging the shift. "
                "Do not mention numbers, percentages, kPa, or technical names."
            )
            _speak_reaction(core, orig_chat, gw, log, prompt, f"AUTO->{to_mode}")
            return

    # 2. Sustained clench narration (45 s cooldown)
    mode = info.get("mode")
    if mode not in MODE_CUES or info.get("drive", 0.0) < 0.52:
        return
    with _LOCK:
        if _STATE["inflight"] or (now - _STATE["last_narrated_at"]) < CLENCH_COOLDOWN_SECONDS:
            return
        _STATE["inflight"] = True
        _STATE["last_narrated_at"] = now
    cue = MODE_CUES[mode]
    prompt = (
        f"CIVET BIOFEEDBACK REACTION: Stephen just clenched noticeably. {cue} "
        "Respond in 1 short, natural, intimate spoken sentence reacting to his clench. "
        "Do not mention percentages, kPa, or technical names."
    )
    _speak_reaction(core, orig_chat, gw, log, prompt, f"CLENCH({mode})")


def install(gw: Any, log: Any = print) -> None:
    """Install Civet semantic mode control and Adaptive Auto-Mode narration."""
    cls = gw.GwendolynCore
    if getattr(cls, "_civet_modes_installed", False):
        return

    orig_chat = cls.ollama_chat
    orig_publish = cls._publish_reply
    orig_checkin = getattr(cls, "restim_sensor_checkin_tick", None)

    def _civet_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        executed_note = ""
        if isinstance(messages, list) and messages and phase not in ("dual-voice-bounce", "vector-narration"):
            last_user = next((m.get("content", "") for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "user"), "")
            req_payload = detect_user_civet_request(str(last_user))
            if req_payload:
                ok, detail = apply_civet_payload(self, req_payload, log=log)
                if ok:
                    executed_note = (
                        f"CONFIRMED EXECUTED JUST NOW: Civet biofeedback updated ({req_payload}, active={detail}, "
                        "CivLOW re-anchored to current resting pressure). Acknowledge this naturally in your reply."
                    )

        info = _live_civet_info(self)
        if (info.get("fresh") or executed_note) and isinstance(messages, list) and messages and phase != "dual-voice-bounce":
            mode = info.get("mode", "custom")
            cue = MODE_CUES.get(mode, info.get("cue", ""))
            auto_txt = f"Auto-20s={'ON' if info.get('auto_mode') else 'OFF'} ({'Denial arc' if info.get('denial_arc') else 'Escalate arc'}, trend={info.get('trend_20s')})"
            clench_note = "Stephen is actively clenching right now." if info.get("drive", 0.0) >= 0.45 else "Civet pressure is calm."
            note = (
                f"CIVET BIOFEEDBACK STATE: mode={mode} | {auto_txt}. {cue} {clench_note}\n"
                "You may change the Civet biofeedback rules anytime by adding one silent tag at the end of your reply: "
                "[civet: escalate], [civet: neutral], [civet: deescalate], or [civet: denial] (stripped before speaking)."
            )
            if executed_note:
                note = executed_note + "\n" + note
            patched = []
            injected = False
            for m in messages:
                if not injected and isinstance(m, dict) and m.get("role") == "system":
                    patched.append({**m, "content": str(m.get("content") or "") + "\n\n" + note})
                    injected = True
                else:
                    patched.append(m)
            if not injected:
                patched.insert(0, {"role": "system", "content": note})
            messages = patched

        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    def _civet_publish_reply(self, text: str) -> str:
        raw = str(text or "")
        m = TAG_RE.search(raw)
        if m:
            chosen = canonical_mode(m.group(1))
            raw = TAG_RE.sub("", raw).strip()
            if chosen:
                apply_civet_payload(self, {"mode": chosen}, log=log)
        return orig_publish(self, raw)

    cls.ollama_chat = _civet_ollama_chat
    cls._publish_reply = _civet_publish_reply

    if callable(orig_checkin):
        def _civet_checkin(self):
            res = orig_checkin(self)
            try:
                _check_civet_events(self, orig_chat, gw, log)
            except Exception:
                pass
            return res
        cls.restim_sensor_checkin_tick = _civet_checkin

    cls._civet_modes_installed = True
    log("PATCH civet_modes installed (fuzzy STT + Auto-20s transition & clench narration)")
