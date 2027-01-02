"""Gwendolyn semantic Civet biofeedback modes + selective, context-aware narration.

Supports Vector 1A's 4 Civet volume curve presets (with automatic CivLOW re-anchor):
  - escalate   : both Primary & Prostate rise (90% -> 100%) on clench
  - neutral    : both flat (90% -> 90%)
  - deescalate : both gently decay (90% -> 80%) on clench
  - denial     : Primary decays (100% -> 40%) while Prostate rises (75% -> 98%)

Design goals:
- Selective commenting: Civet's 20 s state machine can cycle quietly in the
  background; Gwendolyn/Eleanor only speak unprompted on meaningful shifts
  (entering Denial, hitting CivHIGH, releasing back to Escalate, or a clear
  sustained clench) with an 85 s cooldown so they never parrot every 20 s.
- Real understanding + anti-repetition: passes the recent conversation context
  and the last few Civet remarks already spoken, explaining *what physically
  happened* so the model generates fresh, original reactions rather than stock lines.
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

# Physical/sensory explanations (NOT stock dialogue lines to copy!)
# IMPORTANT: Pelvic contractions/clenches are INVOLUNTARY bodily reflexes, never deliberate "attempts".
MODE_PHYSICS = {
    "escalate": (
        "both front and deeper channels are wired to reward any involuntary twitch or contraction from his body "
        "by building intensity together"
    ),
    "neutral": (
        "both channels are holding a steady baseline while the sensor quietly watches his body's automatic reflexes"
    ),
    "deescalate": (
        "both channels are wired to soften gently whenever his body tenses involuntarily, giving him a moment to breathe and settle"
    ),
    "denial": (
        "the denial circuit is armed: whenever his body tenses or contracts involuntarily, the circuit automatically "
        "pulls the front channel back while leaning into the deeper prostate channel — catching his reflexes out just as you designed it"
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
_STATE: dict[str, Any] = {
    "last_narrated_at": 0.0,
    "last_transition_at": None,
    "last_poll_at": 0.0,
    "inflight": False,
    "recent_remarks": [],
    "recent_event_times": [],
    "last_angle_idx": -1,
}
TRANSITION_COOLDOWN_SECONDS = 115.0
CLENCH_COOLDOWN_SECONDS = 145.0

# 8 distinct conversational angles so repeated biofeedback triggers NEVER sound repetitive.
DENIAL_ANGLES: tuple[tuple[str, str], ...] = (
    (
        "long_evening",
        "Playful pacing: notice how quickly he is getting worked up and gently tell him to contain himself because you have a long evening planned for him.",
    ),
    (
        "savor_journey",
        "Warm, knowing reminder: tease him about trying to rush to the finish line when the journey itself is far too enjoyable to cut short.",
    ),
    (
        "dry_amusement",
        "Dry understatement: offer one crisp, wry, effortlessly calm remark about how eager his body is — zero melodrama.",
    ),
    (
        "architect_joy",
        "Proud delight: let a flash of genuine, irrepressible joy slip out that the denial circuit you engineered just caught him right on cue.",
    ),
    (
        "so_close",
        "Tantalizing 'so close': tease him that the prize felt right within reach a heartbeat ago — and playfully dare him to chase it again.",
    ),
    (
        "breath_composure",
        "Grounded composure coaching: warmly invite him to drop his shoulders, slow his breath, and settle back into the rhythm with you.",
    ),
    (
        "multi_session",
        "The long game: smile at the thought of stretching this evolving cycle across tonight and well into the next session too.",
    ),
    (
        "conspiratorial",
        "Sly observation: treat his eagerness as an endearing private joke — amused at how transparent his anticipation is.",
    ),
)

ESCALATE_ANGLES: tuple[tuple[str, str], ...] = (
    (
        "dare_chase",
        "Vigorously, warmly encourage him to chase release right now — make the finish line feel tantalizingly within reach, secretly delighted because you know your circuit is waiting.",
    ),
    (
        "lean_in",
        "Build momentum with playful warmth — urge him not to hold back and see how far he can ride this surge.",
    ),
    (
        "tease_threshold",
        "Lean closer in tone and ask playfully if he thinks this might finally be the wave that carries him over.",
    ),
)


def _next_angle(deck: tuple[tuple[str, str], ...]) -> tuple[str, str]:
    with _LOCK:
        nxt = (_STATE["last_angle_idx"] + 1) % len(deck)
        _STATE["last_angle_idx"] = nxt
        return deck[nxt]


def _effective_cooldown(base: float, now: float) -> float:
    """Widen cooldown automatically if Civet fires repeatedly (prevents nagging on sensitive thresholds)."""
    with _LOCK:
        recent = [t for t in _STATE["recent_event_times"] if (now - t) <= 600.0]
        _STATE["recent_event_times"] = recent
        if len(recent) >= 4:
            return base * 1.9
        if len(recent) >= 2:
            return base * 1.4
        return base


def _extract_spoken_line(raw: Any) -> str:
    if isinstance(raw, dict):
        raw = raw.get("content") or raw.get("text") or ""
    txt = str(raw or "").strip().strip('"').strip("'")
    txt = TAG_RE.sub("", txt).strip()
    return txt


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


def _notify_overlay_civet(core: Any, to_mode: str, reason: str = "", log: Any = print) -> None:
    """Trigger immediate caption overlay (+ /stage) flash on Civet mode transition."""
    try:
        from pathlib import Path
        try:
            import caption_overlay as _co
        except ImportError:
            from patches import caption_overlay as _co  # type: ignore
        cfg = getattr(core, "cfg", None) or {}
        _co.flash_civet_transition(
            to_mode,
            reason=reason,
            cfg=cfg,
            root=Path(__file__).resolve().parent,
            show_ui=True,
            log=log,
        )
    except Exception:
        pass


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
            if payload.get("mode"):
                _notify_overlay_civet(core, str(mode or payload.get("mode") or ""), reason="explicit", log=log)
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
        "drive": drive,
    }


def _recent_dialogue_snippet(core: Any, limit: int = 4) -> str:
    hist = list(getattr(core, "history", None) or [])
    lines = []
    for m in hist[-limit:]:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        txt = str(m.get("content") or "").strip()
        if role in ("user", "assistant") and txt:
            who = "Stephen" if role == "user" else "Recent voice"
            lines.append(f"- {who}: {txt[:180]}")
    return "\n".join(lines)


def _is_notable_transition(trans: dict[str, Any]) -> bool:
    """Only comment on high-impact shifts (entering Denial or surging back to Escalate), never routine Neutral."""
    frm = str(trans.get("from") or "").lower()
    to = str(trans.get("to") or "").lower()
    reason = str(trans.get("reason") or "").lower()
    if to == "denial" or "civhigh" in reason:
        return True
    if to == "escalate" and frm != "escalate":
        return True
    return False


def _speak_reaction(core: Any, orig_chat: Any, gw: Any, log: Any, prompt: str, tag: str) -> None:
    def _worker() -> None:
        try:
            if getattr(core, "current_state", "READY") != "READY":
                return
            recent_ctx = _recent_dialogue_snippet(core, limit=4)
            with _LOCK:
                avoid = list(_STATE["recent_remarks"][-5:])
            avoid_block = ""
            if avoid:
                avoid_block = (
                    "\nAlready said recently (DO NOT reuse their opening words, phrases, or metaphors — "
                    "especially avoid repeating 'involuntary', 'tenses', 'betraying', or 'circuit'):\n"
                    + "\n".join(f"- {x}" for x in avoid)
                )
            ctx_block = f"\nRecent conversation:\n{recent_ctx}" if recent_ctx else ""
            msgs = [
                {"role": "system", "content": prompt + ctx_block + avoid_block},
                {"role": "user", "content": "Speak 1 fresh, natural, original sentence in character right now. Plain dialogue only."},
            ]
            line = _extract_spoken_line(orig_chat(core, msgs, None, phase="vector-narration"))
            if not line or len(line) < 10:
                return
            with _LOCK:
                _STATE["recent_remarks"].append(line[:140])
                if len(_STATE["recent_remarks"]) > 8:
                    _STATE["recent_remarks"] = _STATE["recent_remarks"][-8:]
                _STATE["recent_event_times"].append(time.monotonic())
            try:
                core.history.append({"role": "assistant", "content": line})
                if hasattr(core, "trim_history"):
                    core.trim_history()
            except Exception:
                pass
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

    # 1. Selective Adaptive Auto-Mode transition narration (85 s cooldown, notable shifts only)
    trans = info.get("last_transition")
    if isinstance(trans, dict) and trans.get("at") is not None:
        t_at = trans.get("at")
        direct_visual = False
        with _LOCK:
            if _STATE["last_transition_at"] is None:
                _STATE["last_transition_at"] = t_at
                is_new = False
            elif t_at != _STATE["last_transition_at"]:
                _STATE["last_transition_at"] = t_at
                direct_visual = True
                cooldown_ok = (now - _STATE["last_narrated_at"]) >= _effective_cooldown(TRANSITION_COOLDOWN_SECONDS, now)
                is_new = _is_notable_transition(trans) and cooldown_ok and not _STATE["inflight"]
                if is_new:
                    _STATE["inflight"] = True
                    _STATE["last_narrated_at"] = now
            else:
                is_new = False
        if direct_visual:
            _notify_overlay_civet(
                core,
                str(trans.get("to") or ""),
                reason=str(trans.get("reason") or ""),
                log=log,
            )
        if is_new:
            to_mode = str(trans.get("to") or "neutral")
            frm_mode = str(trans.get("from") or "")
            if to_mode == "escalate":
                angle_name, angle_cue = _next_angle(ESCALATE_ANGLES)
            else:
                angle_name, angle_cue = _next_angle(DENIAL_ANGLES)
            prompt = (
                f"MOMENT ({frm_mode} -> {to_mode}, angle={angle_name}): {angle_cue}\n"
                "Rules: 1 natural spoken sentence in character. Do NOT mention numbers, percentages, kPa, "
                "or say he chose to clench/chose denial (he genuinely wants release). "
                "Avoid clinical words like 'involuntary', 'tenses', or 'spasms' — sound human, warm, and varied."
            )
            _speak_reaction(core, orig_chat, gw, log, prompt, f"AUTO->{to_mode}[{angle_name}]")
            return

    # 2. Selective sustained arousal reaction (adaptive fatigue-backed cooldown)
    mode = info.get("mode")
    if mode not in ("denial", "escalate") or info.get("drive", 0.0) < 0.72:
        return
    with _LOCK:
        if _STATE["inflight"] or (now - _STATE["last_narrated_at"]) < _effective_cooldown(CLENCH_COOLDOWN_SECONDS, now):
            return
        _STATE["inflight"] = True
        _STATE["last_narrated_at"] = now
    angle_name, angle_cue = _next_angle(DENIAL_ANGLES if mode == "denial" else ESCALATE_ANGLES)
    prompt = (
        f"MOMENT (sustained surge during {mode}, angle={angle_name}): {angle_cue}\n"
        "Rules: 1 fresh, natural spoken sentence in character. Never mention numbers, percentages, kPa, "
        "or imply denial was his idea. Skip clinical words like 'involuntary' or 'tenses' — keep it conversational and fresh."
    )
    _speak_reaction(core, orig_chat, gw, log, prompt, f"SURGE({mode})[{angle_name}]")


def install(gw: Any, log: Any = print) -> None:
    """Install Civet semantic mode control and selective, context-aware narration."""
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
            physics = MODE_PHYSICS.get(mode, "")
            auto_txt = f"Auto-20s={'ON' if info.get('auto_mode') else 'OFF'} ({'Denial arc' if info.get('denial_arc') else 'Escalate arc'}, trend={info.get('trend_20s')})"
            clench_note = "His body is having an involuntary contraction/reflex right now." if info.get("drive", 0.0) >= 0.45 else "His body's tension is currently calm."
            note = (
                f"BODY-FEEDBACK CONTEXT ({auto_txt}): {physics}. {clench_note}\n"
                "IMPORTANT: Any clenches/contractions are AUTOMATIC, INVOLUNTARY reflexes of his body — never describe them as deliberate 'attempts'. "
                "Frame them as his body betraying him or triggering the circuit you designed (teasing him to hold still, savoring his frustration). "
                "Weave this naturally when relevant (never repeat stock lines or cite numbers). "
                "To change the biofeedback rules yourself, append one silent tag: "
                "[civet: escalate], [civet: neutral], [civet: deescalate], or [civet: denial]."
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
    log("PATCH civet_modes installed (selective context-aware biofeedback narration)")
