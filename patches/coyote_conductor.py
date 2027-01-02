"""Gwendolyn Coyote 3.0 Conductor Patch — active AI direction for Vector-Coyote (:11436).

Auto-detects when http://127.0.0.1:11436/v1/state reports ``backend == "coyote_v3"``.
When active (zero impact when running standard Restim Vector 1A!):
1. Executes direct user requests immediately (e.g. "vary the variety", "Rough Thump",
   "Denial Drop", "add flutter") and injects CONFIRMED EXECUTED context for Gwendolyn.
2. Appends a compact trailing system context note (preserving static messages[0] KV-cache)
   with live Coyote 3.0 Preset, Darling Scene, Channel Harmony, 40 Hz Texture & Active Event.
3. Strips & executes silent inline tags ([coyote_preset:], [coyote_scene:], [coyote_harmony:],
   [coyote_texture:], [coyote_event:], [coyote_am:], [coyote_fm:]) before TTS.
4. Actively evolves Coyote Scene/Harmony/Texture/Events every ~50 s during proactive turns
   if Gwendolyn didn't emit an explicit tag — strictly inside the user's locked Calib: Power window.
"""
from __future__ import annotations

import random
import re
import time
from typing import Any

TAG = "PATCH coyote_conductor"

COYOTE_TAG_RE = re.compile(
    r"\[coyote_(preset|scene|harmony|texture|event|am|fm)\s*:\s*([^\]]+?)\]",
    re.I,
)

_VARIETY_REQ_RE = re.compile(
    r"\b(?:vary|variety|mix it up|change (?:the )?(?:scene|texture|feel|pattern|preset|mode)|switch it up|something different)\b",
    re.I,
)
_PRESET_MAP = (
    (re.compile(r"\bwarm\s+induction\b", re.I), "Warm Induction"),
    (re.compile(r"\bsmooth\s+flow\b", re.I), "Smooth Flow"),
    (re.compile(r"\bmilking\b", re.I), "Milking"),
    (re.compile(r"\brough\s+thump\b", re.I), "Rough Thump"),
    (re.compile(r"\btease\s*(?:&|and)\s*deny\b", re.I), "Tease & Deny"),
    (re.compile(r"\bafterglow\b", re.I), "Afterglow"),
    (re.compile(r"\bno\s+am|pure\s+funscript\b", re.I), "No AM/FM (Pure)"),
)
_EVENT_MAP = (
    (re.compile(r"\bslow\s+swell\b", re.I), "slow_swell"),
    (re.compile(r"\bdenial\s+drop\b", re.I), "denial_drop"),
    (re.compile(r"\bthump\s+volley\b", re.I), "thump_volley"),
    (re.compile(r"\bflutter\s+tease\b", re.I), "flutter_tease"),
    (re.compile(r"\brocking\s+tug\b", re.I), "rocking_tug"),
    (re.compile(r"\bstutter\s+brink\b", re.I), "stutter_brink"),
    (re.compile(r"\bafterglow\s+melt\b", re.I), "afterglow_melt"),
)

_ROTATION_SCENES = ("Sweep", "Restless", "Centred", "Reversal", "Tease & Thump", "Tour")
_ROTATION_TEXTURES = ("velvet", "thump", "flutter", "edge_buzz", "smooth", "stutter")
_ROTATION_HARMONIES = ("alternating", "dual_sync", "opposite", "independent_b")
_ROTATION_EVENTS = ("slow_swell", "flutter_tease", "thump_volley", "rocking_tug", "stutter_brink")

_LAST_CACHE: dict[str, Any] = {"ts": 0.0, "state": None}
_LAST_SHIFT_AT = 0.0
PROACTIVE_SHIFT_COOLDOWN_S = 50.0


def _fetch_coyote_state(core: Any) -> dict[str, Any] | None:
    """Return Vector-Coyote /v1/state dict if backend == 'coyote_v3', else None (cached 2s)."""
    now = time.monotonic()
    if (now - _LAST_CACHE["ts"]) < 2.0:
        return _LAST_CACHE["state"]
    state = getattr(core, "last_live_state", None)
    if not isinstance(state, dict) or state.get("backend") != "coyote_v3":
        getter = getattr(core, "vector_get", None)
        if callable(getter):
            try:
                fresh = getter("/v1/state", timeout=0.6)
                if isinstance(fresh, dict):
                    state = fresh
            except Exception:
                state = None
    result = state if (isinstance(state, dict) and state.get("backend") == "coyote_v3") else None
    _LAST_CACHE["ts"] = now
    _LAST_CACHE["state"] = result
    return result


_HUMAN_FEEL = {
    "Sweep": "a slow A-to-B sweeping shift",
    "Restless": "shifting, unpredictable geometric variation",
    "Centred": "a tighter, centred stroke",
    "Reversal": "inverted stroke direction",
    "Tease & Thump": "teasing thumps",
    "Tour": "a guided tour of shifting strokes",
    "Denial Split": "dropping one channel while holding the other",
    "alternating": "alternating A-to-B panning",
    "dual_sync": "both channels surging together in sync",
    "opposite": "a rocking push-and-pull between channels",
    "independent_b": "two independent rhythms",
    "denial_split": "a soft floor on one channel with a firm hold on the other",
    "velvet": "a warm velvet swell",
    "thump": "deep resonant thumps",
    "flutter": "a light fluttering shimmer",
    "edge_buzz": "a crisp buzzing edge",
    "stutter": "playful stuttering pauses",
    "smooth": "a smooth continuous glide",
}


def _step_variety(core: Any, state: dict[str, Any], log: Any = print) -> str:
    """Pick and apply a fresh complementary Scene + Texture (or Curated Event) on Vector-Coyote."""
    global _LAST_SHIFT_AT
    poster = getattr(core, "vector_post", None)
    if not callable(poster):
        return ""
    c = state.get("coyote") if isinstance(state.get("coyote"), dict) else {}
    cur_scene = str(c.get("scene") or "Baseline")
    cur_tex = str(c.get("texture") or "smooth")
    cur_harm = str(c.get("harmony") or "alternating")

    scenes = [s for s in _ROTATION_SCENES if s != cur_scene]
    textures = [t for t in _ROTATION_TEXTURES if t != cur_tex]
    harmonies = [h for h in _ROTATION_HARMONIES if h != cur_harm]

    new_scene = random.choice(scenes)
    new_tex = random.choice(textures)
    new_harm = random.choice(harmonies)
    try:
        poster("/v1/semantic/scene", {"scene": new_scene})
        poster("/v1/semantic/texture", {"texture": new_tex})
        poster("/v1/semantic/harmony", {"harmony": new_harm})
        _LAST_SHIFT_AT = time.monotonic()
        _LAST_CACHE["ts"] = 0.0
        desc = (
            f"{_HUMAN_FEEL.get(new_scene, new_scene)}, "
            f"{_HUMAN_FEEL.get(new_harm, new_harm)}, and "
            f"{_HUMAN_FEEL.get(new_tex, new_tex)}"
        )
        log(f"COYOTE CONDUCTOR stepped variety -> {new_scene}/{new_harm}/{new_tex}")
        return desc
    except Exception as exc:
        log(f"COYOTE CONDUCTOR variety step failed: {exc}")
        return ""


def _maybe_execute_user_request(core: Any, last_user: str, state: dict[str, Any], log: Any = print) -> str:
    """Immediately execute explicit user Coyote requests so Gwendolyn narrates the real change."""
    global _LAST_SHIFT_AT
    poster = getattr(core, "vector_post", None)
    if not callable(poster) or not last_user:
        return ""
    txt = str(last_user)
    for rx, pname in _PRESET_MAP:
        if rx.search(txt):
            try:
                poster("/v1/preset", {"preset": pname})
                _LAST_SHIFT_AT = time.monotonic()
                _LAST_CACHE["ts"] = 0.0
                log(f"COYOTE CONDUCTOR user request -> preset {pname}")
                return f"Preset={pname}"
            except Exception:
                return ""
    for rx, eid in _EVENT_MAP:
        if rx.search(txt):
            try:
                poster("/v1/events/trigger", {"event": eid})
                _LAST_SHIFT_AT = time.monotonic()
                _LAST_CACHE["ts"] = 0.0
                log(f"COYOTE CONDUCTOR user request -> event {eid}")
                return f"Curated Event={eid}"
            except Exception:
                return ""
    if _VARIETY_REQ_RE.search(txt):
        return _step_variety(core, state, log=log)
    return ""


def build_coyote_context(state: dict[str, Any], executed_note: str = "") -> str:
    """Format a compact, KV-cache-friendly trailing context block for Coyote 3.0."""
    c = state.get("coyote") if isinstance(state.get("coyote"), dict) else {}
    preset = str(c.get("preset") or "No AM/FM (Pure)")
    scene = str(c.get("scene") or "Baseline")
    harmony = str(c.get("harmony") or "alternating")
    texture = str(c.get("texture") or "smooth")
    running = "RUNNING" if c.get("running") else "PAUSED"
    ev = str(c.get("active_event") or "none")
    ca = c.get("channel_a") if isinstance(c.get("channel_a"), dict) else {}
    cb = c.get("channel_b") if isinstance(c.get("channel_b"), dict) else {}
    civet = str(c.get("civet_mode") or "neutral")
    exec_line = (
        f"\nIMPORTANT — YOU JUST CHANGED THE SENSATION RIGHT NOW to: {executed_note}. "
        "Weave a brief, natural comment about this new physical sensation right into your reply (use evocative plain English, never technical names or numbers)."
        if executed_note else ""
    )
    return (
        f"COYOTE 3.0 LIVE STATE ({running}): Preset={preset} | Scene={scene} | Harmony={harmony} | "
        f"Texture={texture} | Event={ev} | Civet={civet} | "
        f"ChA AM={ca.get('am_type','none')} FM={ca.get('fm_type','none')} | "
        f"ChB AM={cb.get('am_type','none')} FM={cb.get('fm_type','none')}.\n"
        "You are conducting a dual-channel DG-Lab Coyote 3.0 inside the user's locked safety ceilings. "
        "To change feel naturally while speaking, append at most 1-2 silent tags (stripped before speech): "
        "[coyote_preset: Warm Induction | Smooth Flow | Milking | Rough Thump | Tease & Deny | Afterglow | No AM/FM (Pure)], "
        "[coyote_event: slow_swell | denial_drop | thump_volley | flutter_tease | rocking_tug | stutter_brink | afterglow_melt], "
        "[coyote_scene: Pure | Centred | Sweep | Reversal | Restless | Tour | Tease & Thump | Denial Split], "
        "[coyote_harmony: alternating | dual_sync | opposite | independent_b | denial_split], "
        "[coyote_texture: smooth | velvet | thump | flutter | edge_buzz | stutter], "
        "[coyote_am: a|b, none|sine|triangle|sawtooth|pulse|flutter], or "
        "[coyote_fm: a|b, none|sine|triangle|sawtooth|pulse]. Never mention tags or raw numbers aloud."
        f"{exec_line}"
    )


def extract_and_apply_tags(core: Any, text: str, log: Any = print) -> tuple[str, list[tuple[str, str]]]:
    """Strip [coyote_*] tags from `text` and POST each command to Vector-Coyote (:11436)."""
    global _LAST_SHIFT_AT
    raw = str(text or "")
    matches = COYOTE_TAG_RE.findall(raw)
    if not matches:
        return raw, []
    cleaned = COYOTE_TAG_RE.sub("", raw)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    poster = getattr(core, "vector_post", None)
    applied: list[tuple[str, str]] = []
    if not callable(poster):
        return cleaned, applied

    for kind_raw, val_raw in matches[:3]:
        kind = kind_raw.strip().lower()
        val = val_raw.strip()
        try:
            if kind == "preset":
                poster("/v1/preset", {"preset": val})
            elif kind == "scene":
                poster("/v1/semantic/scene", {"scene": val})
            elif kind == "harmony":
                poster("/v1/semantic/harmony", {"harmony": val})
            elif kind == "texture":
                poster("/v1/semantic/texture", {"texture": val})
            elif kind == "event":
                poster("/v1/events/trigger", {"event": val})
            elif kind in ("am", "fm"):
                parts = [p.strip().lower() for p in re.split(r"[,:\s]+", val) if p.strip()]
                if len(parts) >= 2 and parts[0] in ("a", "b"):
                    ch_path = f"/v1/channel/{parts[0]}"
                    field = "am_type" if kind == "am" else "fm_type"
                    poster(ch_path, {field: parts[1]})
                elif len(parts) == 1:
                    field = "am_type" if kind == "am" else "fm_type"
                    poster("/v1/channel/a", {field: parts[0]})
                    poster("/v1/channel/b", {field: parts[0]})
            applied.append((kind, val))
            _LAST_SHIFT_AT = time.monotonic()
            _LAST_CACHE["ts"] = 0.0
            log(f"COYOTE CONDUCTOR applied [{kind}: {val}]")
        except Exception as exc:
            log(f"COYOTE CONDUCTOR failed [{kind}: {val}]: {exc}")
    return cleaned, applied


def install(gw: Any, log: Any = print) -> list[str]:
    """Install Coyote 3.0 live context injection, user-request fast-path & proactive variety."""
    cls = gw.GwendolynCore
    if getattr(cls, "_coyote_conductor_installed", False):
        return ["coyote_conductor"]

    orig_chat = cls.ollama_chat
    orig_publish = cls._publish_reply

    def _coyote_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        if isinstance(messages, list) and messages and phase not in ("dual-voice-bounce", "care", "signal-level-cue"):
            st = _fetch_coyote_state(self)
            if st is not None:
                executed_note = ""
                if phase in ("first-pass", "turn"):
                    last_user = next(
                        (str(m.get("content") or "") for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "user"),
                        "",
                    )
                    # Only inspect the spoken utterance before any appended ON SCREEN evidence
                    utterance = last_user.split("\n\nON SCREEN RIGHT NOW", 1)[0]
                    executed_note = _maybe_execute_user_request(self, utterance, st, log=log)
                elif phase in ("proactive", "vector-narration", "vector-autonomous-narration"):
                    c = st.get("coyote") if isinstance(st.get("coyote"), dict) else {}
                    if c.get("running") and (time.monotonic() - _LAST_SHIFT_AT) >= PROACTIVE_SHIFT_COOLDOWN_S:
                        executed_note = _step_variety(self, st, log=log)
                note = build_coyote_context(st, executed_note=executed_note)
                messages = [dict(m) for m in messages]
                if executed_note:
                    for idx in range(len(messages) - 1, -1, -1):
                        if messages[idx].get("role") == "user" and isinstance(messages[idx].get("content"), str):
                            messages[idx]["content"] += (
                                f"\n\n[YOU JUST DELIBERATELY CHANGED HIS SENSATION RIGHT NOW to: {executed_note}. "
                                "Own this shift proudly in first person ('I just shifted you to…', 'Feel what I'm giving you now…') "
                                "as part of your reply, in plain evocative language without jargon.]"
                            )
                            break
                messages.append({"role": "system", "content": note})
        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    def _coyote_publish_reply(self, text: str) -> str:
        cleaned, _ = extract_and_apply_tags(self, text, log=log)
        return orig_publish(self, cleaned)

    cls.ollama_chat = _coyote_ollama_chat
    cls._publish_reply = _coyote_publish_reply
    cls._coyote_conductor_installed = True
    log(f"{TAG} installed (active Coyote 3.0 conduction on :11436)")
    return ["coyote_conductor"]
