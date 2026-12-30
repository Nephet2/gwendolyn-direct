"""Gwendolyn 3-Mode Traffic-Light Movement Game (proactively narrating Vector's Funscript Auto-Plan).

3 clean modes (all centered on 80% baseline):
  - punish_motion : 🔴 RED LIGHT   — Hold Still (80% with heartbeat shelf -> sharp drop to 60%)
  - neutral       : 🟡 AMBER       — Steady Baseline (80% flat)
  - thrust_reward : 🟢 GREEN LIGHT — Thrust Reward (80% -> 100% synced to live L0 funscript rhythm!)

Vector's MovementConductor owns the deterministic timing & funscript analysis; a 2.5 s
background poller here immediately triggers Gwendolyn to announce every Auto-Plan switch
(claiming it as her own deliberate choice) and tease you live when you fall behind the L0 beat!
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from typing import Any

_LOCK = threading.RLock()
_STATE: dict[str, Any] = {
    "last_switch_at": 0.0,
    "last_announced_at": 0.0,
    "last_transition_ts": None,
    "last_sync_tease_at": 0.0,
    "observed_mode": "neutral",
    "inflight": False,
    "poller_started": False,
    "recent_remarks": [],
}
ANNOUNCE_COOLDOWN_SECONDS = 18.0
SYNC_TEASE_COOLDOWN_SECONDS = 35.0

MODE_ALIASES: dict[str, str] = {
    "thrust_reward": "thrust_reward",
    "green": "thrust_reward",
    "green_light": "thrust_reward",
    "green light": "thrust_reward",
    "thrust": "thrust_reward",
    "thrust reward": "thrust_reward",
    "reward_motion": "thrust_reward",
    "punish_motion": "punish_motion",
    "red": "punish_motion",
    "red_light": "punish_motion",
    "red light": "punish_motion",
    "hold_still": "punish_motion",
    "hold still": "punish_motion",
    "freeze": "punish_motion",
    "neutral": "neutral",
    "amber": "neutral",
    "yellow": "neutral",
    "flat": "neutral",
    "normal": "neutral",
}

TAG_RE = re.compile(r"\[motion\s*:\s*([a-z0-9_\- ]+)\]", re.I)
USER_GREEN_RE = re.compile(r"\b(?:green\s+light|thrust\s+reward|reward\s+thrust(?:ing)?)\b", re.I)
USER_RED_RE = re.compile(r"\b(?:red\s+light|hold\s+still\s+mode|freeze\s+mode)\b", re.I)
USER_AMBER_RE = re.compile(r"\b(?:amber\s+light|motion\s+(?:normal|neutral|flat|off))\b", re.I)

SYSTEM_VOCAB_NOTE = (
    "[Traffic-Light Movement Game (3 Modes)]:\n"
    "  - RED LIGHT ([motion:punish_motion]): Hold Still — 80% still, sharp drop to 60% on any voluntary movement.\n"
    "  - AMBER ([motion:neutral]): Steady 80% flat baseline — catch your breath.\n"
    "  - GREEN LIGHT ([motion:thrust_reward]): Thrust Reward — 80% to 100% synced to the funscript L0 rhythm (only during Civet Escalate/Neutral)."
)


def canonical_mode(raw: str) -> str | None:
    low = str(raw or "").strip().lower()
    if low in MODE_ALIASES:
        return MODE_ALIASES[low]
    if "green" in low or "thrust" in low or "reward" in low:
        return "thrust_reward"
    if "red" in low or "still" in low or "punish" in low or "freeze" in low:
        return "punish_motion"
    if "amber" in low or "neutral" in low or "flat" in low or "normal" in low:
        return "neutral"
    return None


def detect_user_motion_request(text: str) -> str | None:
    s = str(text or "")
    if USER_GREEN_RE.search(s):
        return "thrust_reward"
    if USER_RED_RE.search(s):
        return "punish_motion"
    if USER_AMBER_RE.search(s):
        return "neutral"
    return None


def _post_motion_mode(vector_base: str, mode: str, enable: bool = True) -> dict[str, Any] | None:
    url = f"{vector_base.rstrip('/')}/v1/semantic/pawprints-mode"
    body = json.dumps({"mode": mode, "enable": enable}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
    except Exception:
        return None


def _fetch_state(vector_base: str) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(f"{vector_base.rstrip('/')}/v1/state", timeout=0.45) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
    except Exception:
        return {}


def _extract_reply_text(raw: Any) -> str:
    if isinstance(raw, dict):
        raw = raw.get("content") or raw.get("text") or ""
    txt = str(raw or "").strip().strip('"')
    txt = TAG_RE.sub("", txt).strip()
    return txt


def format_live_motion_cue(state: dict[str, Any]) -> str:
    paw = (state or {}).get("pawprints") or {}
    rs = (state or {}).get("restim_sensors") or {}
    imu = rs.get("imu") or {}
    mc = (state or {}).get("motion_control") or {}
    cond = (state or {}).get("movement_conductor") or {}
    has_paw = bool(paw.get("fresh"))
    has_imu = bool(imu.get("fresh"))
    if not has_paw and not has_imu:
        return ""
    if has_paw and not has_imu and str(mc.get("drive_mode") or "movement") != "movement":
        return ""
    if not (cond.get("auto_plan_enabled") or mc.get("enabled") or rs.get("imu_vol_enabled")):
        return ""
    mode = str(mc.get("motion_mode") or "neutral")
    if mode == "thrust_reward":
        ts = cond.get("thrust_sync") or {}
        s_status = str(ts.get("status") or "idle")
        t_hz = float(ts.get("target_hz") or 0.0)
        u_hz = float(ts.get("user_hz") or 0.0)
        s_pct = int(round(float(ts.get("score") or 0.0) * 100))
        if s_status == "falling_behind":
            return (
                f"[GREEN LIGHT — THRUST REWARD: FALLING BEHIND] Target rhythm is {t_hz:.1f} Hz, "
                f"he is lagging at {u_hz:.1f} Hz (sync {s_pct}%) — tease him diabolically ('dear, do keep up… you're falling behind my rhythm!')."
            )
        if s_status == "too_fast":
            return (
                f"[GREEN LIGHT — THRUST REWARD: TOO FAST] Target is {t_hz:.1f} Hz, he is rushing at {u_hz:.1f} Hz — "
                "tell him coolly not to rush ahead and to match your beat."
            )
        if s_status == "in_sync":
            return (
                f"[GREEN LIGHT — THRUST REWARD: LOCKED ON BEAT ({s_pct}%)] "
                f"He is matching your {t_hz:.1f} Hz rhythm and earning the full 100% surge — reward him with knowing approval!"
            )
        return "[GREEN LIGHT — THRUST REWARD (80%->100%)] Dare him to match the rhythm for the full surge."
    if mode == "punish_motion":
        pm = paw.get("motion") or {}
        st = str(pm.get("state") or "still")
        imu_vel = float(imu.get("velocity_mm_s") or 0.0) if has_imu else 0.0
        moving = (has_paw and st in ("shifting", "moving", "vigorous")) or (has_imu and imu_vel >= 14.0)
        if moving:
            return "[RED LIGHT — HOLD STILL (80%->60%)] He fidgeted and dropped to 60% — coolly remind him that moving is counterproductive!"
        return "[RED LIGHT — HOLD STILL (80%->60%)] He is holding still — keep him frozen on edge."
    return ""


def _build_transition_prompt(to_mode: str, reason: str, l0_hz: float) -> str:
    if to_mode == "punish_motion":
        return (
            f"You just switched the Traffic-Light game to RED LIGHT — HOLD STILL ({reason}). "
            "Announce it right now as YOUR own deliberate command in 1 crisp, natural spoken sentence "
            "(e.g. 'Red light, darling — freeze right there, any movement will cost you.'). Plain dialogue only, no tags."
        )
    if to_mode == "thrust_reward":
        hz_txt = f" at {l0_hz:.1f} cycles per second" if l0_hz > 0 else ""
        return (
            f"You just switched the Traffic-Light game to GREEN LIGHT — THRUST REWARD ({reason}{hz_txt}). "
            "Announce it right now as YOUR own deliberate challenge in 1 playful, teasing spoken sentence "
            "(e.g. 'Green light, Stephen — match my rhythm and earn every percent of this surge.'). Plain dialogue only, no tags."
        )
    return (
        f"You just switched the Traffic-Light game to AMBER — STEADY ({reason}). "
        "Announce it in 1 brief, warm spoken sentence letting him catch his breath at baseline. Plain dialogue only, no tags."
    )


def _speak_proactive(core: Any, orig_chat: Any, gw: Any, log: Any, prompt: str, tag: str) -> None:
    def _worker() -> None:
        try:
            if getattr(core, "current_state", "READY") != "READY":
                return
            with _LOCK:
                avoid = list(_STATE["recent_remarks"][-4:])
            avoid_txt = ("\nDo NOT repeat recent phrasing:\n" + "\n".join(f"- {x}" for x in avoid)) if avoid else ""
            msgs = [
                {"role": "system", "content": prompt + avoid_txt},
                {"role": "user", "content": "Speak 1 fresh, natural sentence in character right now."},
            ]
            raw = orig_chat(core, msgs, None, phase="vector-narration")
            line = _extract_reply_text(raw)
            if not line or len(line) < 8:
                return
            with _LOCK:
                _STATE["recent_remarks"].append(line[:140])
                if len(_STATE["recent_remarks"]) > 8:
                    _STATE["recent_remarks"] = _STATE["recent_remarks"][-8:]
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
            vid = core.next_voice_tx("MOTION")
            timings = gw.Timings() if hasattr(gw, "Timings") else None
            core.enqueue_voice(line, timings, voice_id=vid)
            log(f"MOTION-ANNOUNCE {tag}: {line[:80]}")
        except Exception as exc:
            log(f"MOTION-ANNOUNCE {tag} skipped: {exc}")
        finally:
            with _LOCK:
                _STATE["inflight"] = False

    threading.Thread(target=_worker, daemon=True, name="MotionAnnounce").start()


def _game_enabled(cfg: dict[str, Any] | None) -> str:
    """Return active movement game mode ('off', 'traffic_light', 'hold_still', 'green_only')."""
    raw = str((cfg or {}).get("movement_game_mode") or "Traffic-Light (Red / Amber / Green)").strip().lower()
    if raw.startswith("off"):
        return "off"
    if "hold still" in raw:
        return "hold_still"
    if "green" in raw and "only" in raw:
        return "green_only"
    return "traffic_light"


def _start_poller(core: Any, orig_chat: Any, gw: Any, log: Any) -> None:
    with _LOCK:
        if _STATE["poller_started"]:
            return
        _STATE["poller_started"] = True

    def _loop() -> None:
        while True:
            time.sleep(2.5)
            try:
                cfg = getattr(core, "cfg", None) or {}
                gmode = _game_enabled(cfg)
                if gmode == "off":
                    continue
                vbase = str(cfg.get("vector_base") or "http://127.0.0.1:11436")
                st = _fetch_state(vbase)
                if not st:
                    continue
                cond = st.get("movement_conductor") or {}
                mc = st.get("motion_control") or {}
                paw = st.get("pawprints") or {}
                rs = st.get("restim_sensors") or {}
                imu = rs.get("imu") or {}
                has_sensor = bool(paw.get("fresh") or imu.get("fresh"))
                game_active = bool(cond.get("auto_plan_enabled") or mc.get("enabled") or rs.get("imu_vol_enabled"))
                if not has_sensor or not game_active:
                    continue
                now = time.monotonic()

                # 1. Announce Vector Auto-Plan mode transitions immediately!
                lt = cond.get("last_transition")
                if isinstance(lt, dict) and lt.get("at") is not None:
                    with _LOCK:
                        already = (_STATE["last_transition_ts"] == lt.get("at"))
                        can_speak = (not _STATE["inflight"]) and (now - _STATE["last_announced_at"] >= ANNOUNCE_COOLDOWN_SECONDS)
                        if not already:
                            _STATE["last_transition_ts"] = lt.get("at")
                            if can_speak:
                                _STATE["inflight"] = True
                                _STATE["last_announced_at"] = now
                            else:
                                continue
                        else:
                            can_speak = False
                    if can_speak:
                        to_m = str(lt.get("to") or "neutral")
                        reason = str(lt.get("reason") or "funscript shift")
                        l0_hz = float(lt.get("l0_hz") or 0.0)
                        _speak_proactive(core, orig_chat, gw, log, _build_transition_prompt(to_m, reason, l0_hz), f"SWITCH->{to_m}")
                        continue

                # 2. Live diabolical rhythm-sync tease when lagging during Green Light!
                if str(mc.get("motion_mode") or "") == "thrust_reward":
                    ts = cond.get("thrust_sync") or {}
                    if ts.get("status") == "falling_behind":
                        with _LOCK:
                            can_tease = (not _STATE["inflight"]) and (now - _STATE["last_sync_tease_at"] >= SYNC_TEASE_COOLDOWN_SECONDS)
                            if can_tease:
                                _STATE["inflight"] = True
                                _STATE["last_sync_tease_at"] = now
                        if can_tease:
                            t_hz = float(ts.get("target_hz") or 1.0)
                            u_hz = float(ts.get("user_hz") or 0.5)
                            prompt = (
                                f"GREEN LIGHT — THRUST REWARD is active. The funscript rhythm is {t_hz:.1f} Hz, "
                                f"and Stephen is falling behind at {u_hz:.1f} Hz. Tease him wickedly in 1 short spoken sentence "
                                "(e.g. 'Oh dear, do keep up, Stephen — you're lagging behind my rhythm.'). Plain dialogue only."
                            )
                            _speak_proactive(core, orig_chat, gw, log, prompt, "SYNC_LAG")
            except Exception:
                continue

    threading.Thread(target=_loop, daemon=True, name="MotionConductorPoller").start()


def strip_and_apply_tags(text: str, vector_base: str, log: Any = print) -> str:
    if not text:
        return text
    found = TAG_RE.findall(text)
    if found:
        chosen = canonical_mode(found[-1])
        if chosen:
            res = _post_motion_mode(vector_base, chosen, enable=(chosen != "neutral"))
            try:
                log(f"MOTION-MODE semantic switch -> {chosen} ({'OK' if (res and res.get('ok')) else 'pending'})")
            except Exception:
                pass
        text = TAG_RE.sub("", text)
        text = re.sub(r"\s{2,}", " ", text).strip()
    return text


def install(gw: Any, log: Any = print) -> None:
    """Install 3-Mode Traffic-Light Movement Game + proactive 2.5 s Auto-Plan announcer."""
    cls = gw.GwendolynCore
    if getattr(cls, "_motion_modes_installed", False):
        return

    orig_chat = cls.ollama_chat

    def _motion_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        _start_poller(self, orig_chat, gw, log)
        cfg = getattr(self, "cfg", None) or {}
        if _game_enabled(cfg) == "off":
            return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)
        vbase = str(cfg.get("vector_base") or "http://127.0.0.1:11436")
        if isinstance(messages, list) and len(messages) >= 2 and phase not in ("dual-voice-bounce", "vector-narration"):
            vstate = _fetch_state(vbase)
            for m in reversed(messages[-3:]):
                if isinstance(m, dict) and m.get("role") == "user":
                    req_mode = detect_user_motion_request(str(m.get("content") or ""))
                    if req_mode:
                        _post_motion_mode(vbase, req_mode, enable=(req_mode != "neutral"))
                        try:
                            log(f"MOTION-MODE user spoken request -> {req_mode}")
                        except Exception:
                            pass
                    break
            live_cue = format_live_motion_cue(vstate)
            patched = list(messages)
            if isinstance(patched[0], dict) and patched[0].get("role") == "system":
                patched[0] = {**patched[0], "content": str(patched[0].get("content") or "") + "\n\n" + SYSTEM_VOCAB_NOTE}
            if live_cue:
                idx = max(1, len(patched) - 2)
                patched.insert(idx, {"role": "system", "content": live_cue})
            messages = patched

        res = orig_chat(self, messages, tools, phase=phase, *args, **kwargs)
        if isinstance(res, dict) and isinstance(res.get("content"), str) and res["content"]:
            cleaned = strip_and_apply_tags(res["content"], vbase, log=log)
            if cleaned != res["content"]:
                res = dict(res)
                res["content"] = cleaned
        elif isinstance(res, str) and res:
            res = strip_and_apply_tags(res, vbase, log=log)
        return res

    cls.ollama_chat = _motion_ollama_chat
    cls._motion_modes_installed = True
    log("PATCH motion_modes installed (3 Traffic-Light modes + proactive 2.5 s Auto-Plan announcer)")
