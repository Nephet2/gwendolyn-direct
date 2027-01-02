"""Gwendolyn Coyote 3.0 Conductor Patch — active AI direction for Vector-Coyote (:11436).

Auto-detects when http://127.0.0.1:11436/v1/state reports ``backend == "coyote_v3"``.
When active (zero impact when running standard Restim Vector 1A!):
1. Executes direct user requests immediately (e.g. "vary the variety", "Rough Thump",
   "Denial Drop", "turn it up/down", "ease off", "back to baseline") and injects
   CONFIRMED EXECUTED context for Gwendolyn.
2. Enforces a Restim-style ±15% Channel A/B volume band anchored to the user's starting
   channel volumes, strictly inside the user's locked Calib: Power hardware ceilings.
3. Logs every executed Coyote action to Gwendolyn's session journal & conducted decision
   counter so session summaries accurately reflect all controlled changes.
4. Strips & executes silent inline tags ([coyote_preset:], [coyote_volume:], [coyote_scene:],
   [coyote_harmony:], [coyote_texture:], [coyote_event:], [coyote_am:], [coyote_fm:]) before TTS.
5. Actively evolves Coyote Presets (Pulse Range + AM/FM tones), Scenes/Harmony/Texture,
   and Curated Events every ~50 s across proactive & narration turns.
"""
from __future__ import annotations

import random
import re
import time
from typing import Any

TAG = "PATCH coyote_conductor"

COYOTE_TAG_RE = re.compile(
    r"\[coyote_(preset|volume|scene|harmony|texture|event|am|fm)\s*:\s*([^\]]+?)\]",
    re.I,
)

_VARIETY_REQ_RE = re.compile(
    r"\b(?:vary|variety|mix it up|change (?:the )?(?:scene|texture|feel|pattern|preset|mode)|switch it up|something different)\b",
    re.I,
)
_VOL_UP_RE = re.compile(
    r"\b(?:turn\s+(?:it|volume|intensity|power|channel\s*[ab])\s+up|increase\s+(?:the\s+)?(?:volume|intensity|power|level)|more\s+(?:intensity|power|volume)|stronger|harder|boost\s+(?:volume|intensity|channel\s*[ab]|it)|nudge\s+up)\b",
    re.I,
)
_VOL_DOWN_RE = re.compile(
    r"\b(?:turn\s+(?:it|volume|intensity|power|channel\s*[ab])\s+down|decrease\s+(?:the\s+)?(?:volume|intensity|power|level)|less\s+(?:intensity|power|volume)|softer|gentler|ease\s+off|lower\s+(?:the\s+)?(?:volume|intensity|power|channel\s*[ab])|back\s+off|dial\s+(?:it\s+)?back)\b",
    re.I,
)
_VOL_BASE_RE = re.compile(
    r"\b(?:back\s+to\s+baseline|reset\s+(?:the\s+)?(?:volume|level|intensity)|return\s+to\s+baseline)\b",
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

_ROTATION_PRESETS = ("Warm Induction", "Smooth Flow", "Milking", "Rough Thump", "Tease & Deny")
_ROTATION_SCENES = ("Sweep", "Restless", "Centred", "Reversal", "Tease & Thump", "Tour")
_ROTATION_TEXTURES = ("velvet", "thump", "flutter", "edge_buzz", "smooth", "stutter")
_ROTATION_HARMONIES = ("alternating", "dual_sync", "opposite", "independent_b")
_ROTATION_EVENTS = ("slow_swell", "flutter_tease", "thump_volley", "rocking_tug", "stutter_brink")

VOLUME_BAND_DELTA = 0.15  # ±15% around operator's starting Channel A/B baseline

_LAST_CACHE: dict[str, Any] = {"ts": 0.0, "state": None}
_VOL_BASELINE: dict[str, float] = {}  # {"a": 0.70, "b": 0.70} captured on first live read
_LAST_SHIFT_AT = 0.0
_SHIFT_COUNTER = 0
PROACTIVE_SHIFT_COOLDOWN_S = 40.0
_VARIETY_CYCLE = ("preset", "volume", "event", "preset", "volume", "variety")


def _record_coyote_action(core: Any, name: str, args: dict[str, Any], result: Any = None) -> None:
    """Log executed Coyote changes to Gwendolyn's session journal & conducted decision count."""
    try:
        journal_fn = getattr(core, "_journal_event", None)
        if callable(journal_fn):
            journal_fn("control_action_executed", {
                "name": name,
                "args": dict(args or {}),
                "result": result if isinstance(result, dict) else {"ok": True},
                "backend": "coyote_v3",
            })
        if hasattr(core, "conducted_decision_count"):
            core.conducted_decision_count = int(getattr(core, "conducted_decision_count", 0) or 0) + 1
        ledger = getattr(core, "last_action_ledger", None)
        if isinstance(ledger, dict) and isinstance(ledger.get("executed"), list):
            ledger["executed"].append({"name": name, "args": dict(args or {})})
    except Exception:
        pass


def _ensure_volume_baseline(state: dict[str, Any]) -> tuple[float, float]:
    c = state.get("coyote") if isinstance(state.get("coyote"), dict) else {}
    ca = c.get("channel_a") if isinstance(c.get("channel_a"), dict) else {}
    cb = c.get("channel_b") if isinstance(c.get("channel_b"), dict) else {}
    if "a" not in _VOL_BASELINE and "volume" in ca:
        _VOL_BASELINE["a"] = max(0.05, min(1.0, float(ca["volume"])))
    if "b" not in _VOL_BASELINE and "volume" in cb:
        _VOL_BASELINE["b"] = max(0.05, min(1.0, float(cb["volume"])))
    return _VOL_BASELINE.get("a", 0.70), _VOL_BASELINE.get("b", 0.70)


def _apply_volume_band(
    core: Any,
    state: dict[str, Any],
    *,
    delta: float = 0.0,
    channel: str = "both",
    reset_baseline: bool = False,
    log: Any = print,
) -> str:
    """Adjust Channel A and/or B volume strictly within ±15% of the session baseline."""
    global _LAST_SHIFT_AT
    poster = getattr(core, "vector_post", None)
    if not callable(poster):
        return ""
    base_a, base_b = _ensure_volume_baseline(state)
    c = state.get("coyote") if isinstance(state.get("coyote"), dict) else {}
    ca = c.get("channel_a") if isinstance(c.get("channel_a"), dict) else {}
    cb = c.get("channel_b") if isinstance(c.get("channel_b"), dict) else {}
    cur_a = float(ca.get("volume", base_a))
    cur_b = float(cb.get("volume", base_b))

    targets: list[tuple[str, float, float]] = []
    if channel in ("both", "a"):
        lo_a, hi_a = max(0.05, base_a - VOLUME_BAND_DELTA), min(1.0, base_a + VOLUME_BAND_DELTA)
        new_a = base_a if reset_baseline else max(lo_a, min(hi_a, cur_a + delta))
        targets.append(("a", cur_a, round(new_a, 3)))
    if channel in ("both", "b"):
        lo_b, hi_b = max(0.05, base_b - VOLUME_BAND_DELTA), min(1.0, base_b + VOLUME_BAND_DELTA)
        new_b = base_b if reset_baseline else max(lo_b, min(hi_b, cur_b + delta))
        targets.append(("b", cur_b, round(new_b, 3)))

    changed: list[str] = []
    for ch_key, old_v, new_v in targets:
        try:
            res = poster(f"/v1/channel/{ch_key}", {"volume": new_v})
            _record_coyote_action(core, f"coyote_volume_{ch_key}", {"from": round(old_v, 3), "to": new_v}, res)
            base_v = base_a if ch_key == "a" else base_b
            rel_pct = int(round((new_v - base_v) * 100))
            sign = "+" if rel_pct > 0 else ""
            changed.append(f"Channel {ch_key.upper()} ({sign}{rel_pct}% vs baseline)")
        except Exception as exc:
            log(f"COYOTE CONDUCTOR volume update failed ({ch_key}): {exc}")
    if not changed:
        return ""
    _LAST_SHIFT_AT = time.monotonic()
    _LAST_CACHE["ts"] = 0.0
    if reset_baseline:
        desc = "bringing the intensity cleanly back to your starting baseline"
    elif delta > 0:
        desc = f"nudging intensity up slightly on {', '.join(changed)}"
    else:
        desc = f"easing intensity down gently on {', '.join(changed)}"
    log(f"COYOTE CONDUCTOR volume -> {desc}")
    return desc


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
    if result is not None:
        _ensure_volume_baseline(result)
    _LAST_CACHE["ts"] = now
    _LAST_CACHE["state"] = result
    return result


_HUMAN_FEEL = {
    "Warm Induction": "a warm, gentle rolling wave with soft swell",
    "Smooth Flow": "a smooth, shimmering flow with subtle pitch drift",
    "Milking": "a deep, rhythmic milking pulse across both channels",
    "Rough Thump": "crisp pulsing thumps with a rich low-frequency kick",
    "Tease & Deny": "a soft teasing edge paired with a fluttering hold",
    "Afterglow": "a soft, calming cooldown wave",
    "No AM/FM (Pure)": "a clean, unmodulated pure wave",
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
    "slow_swell": "a slow, building swell",
    "flutter_tease": "a playful fluttering tease",
    "thump_volley": "a burst of deep rhythmic thumps",
    "rocking_tug": "a rocking push-and-pull volley",
    "stutter_brink": "teasing stuttering pauses right at the brink",
    "denial_drop": "a sudden teasing drop on one channel",
    "afterglow_melt": "a soft melting cooldown",
}


def _step_variety(core: Any, state: dict[str, Any], log: Any = print) -> str:
    """Balanced cycle: Preset (Pulse Range + AM/FM) -> ±5% Volume -> Event -> Preset -> Volume -> Scene/Harmony/Texture."""
    global _LAST_SHIFT_AT, _SHIFT_COUNTER
    poster = getattr(core, "vector_post", None)
    if not callable(poster):
        return ""
    c = state.get("coyote") if isinstance(state.get("coyote"), dict) else {}
    cur_preset = str(c.get("preset") or "No AM/FM (Pure)")
    cur_scene = str(c.get("scene") or "Baseline")
    cur_tex = str(c.get("texture") or "smooth")
    cur_harm = str(c.get("harmony") or "alternating")
    media_kind = str((c.get("media") or {}).get("kind") or "")
    direct_stereo = media_kind in ("electron", "hwl")

    action = _VARIETY_CYCLE[_SHIFT_COUNTER % len(_VARIETY_CYCLE)]
    _SHIFT_COUNTER += 1
    if direct_stereo and action in ("variety", "event"):
        action = "preset" if (_SHIFT_COUNTER % 2 == 0) else "volume"

    if action == "preset":
        presets = [p for p in _ROTATION_PRESETS if p != cur_preset] or list(_ROTATION_PRESETS)
        new_preset = random.choice(presets)
        try:
            res = poster("/v1/preset", {"preset": new_preset})
            _record_coyote_action(core, "coyote_preset", {"preset": new_preset}, res)
            _LAST_SHIFT_AT = time.monotonic()
            _LAST_CACHE["ts"] = 0.0
            log(f"COYOTE CONDUCTOR stepped preset -> {new_preset}")
            return _HUMAN_FEEL.get(new_preset, new_preset)
        except Exception as exc:
            log(f"COYOTE CONDUCTOR preset step failed: {exc}")
            return ""

    if action == "volume":
        base_a, base_b = _ensure_volume_baseline(state)
        ca = c.get("channel_a") if isinstance(c.get("channel_a"), dict) else {}
        cur_a = float(ca.get("volume", base_a))
        if cur_a >= base_a + VOLUME_BAND_DELTA - 0.01:
            delta = -0.05
        elif cur_a <= base_a - VOLUME_BAND_DELTA + 0.01:
            delta = 0.05
        else:
            delta = random.choice((-0.05, 0.05, 0.05))
        return _apply_volume_band(core, state, delta=delta, channel="both", log=log)

    if action == "event":
        ev_id = random.choice(_ROTATION_EVENTS)
        try:
            res = poster("/v1/events/trigger", {"event": ev_id})
            _record_coyote_action(core, "coyote_event", {"event": ev_id}, res)
            _LAST_SHIFT_AT = time.monotonic()
            _LAST_CACHE["ts"] = 0.0
            log(f"COYOTE CONDUCTOR triggered event -> {ev_id}")
            return _HUMAN_FEEL.get(ev_id, ev_id)
        except Exception as exc:
            log(f"COYOTE CONDUCTOR event step failed: {exc}")
            return ""

    # action == "variety": rotate Scene + Harmony + Texture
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
        _record_coyote_action(core, "coyote_variety", {"scene": new_scene, "harmony": new_harm, "texture": new_tex})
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
                res = poster("/v1/preset", {"preset": pname})
                _record_coyote_action(core, "coyote_preset", {"preset": pname}, res)
                _LAST_SHIFT_AT = time.monotonic()
                _LAST_CACHE["ts"] = 0.0
                log(f"COYOTE CONDUCTOR user request -> preset {pname}")
                return _HUMAN_FEEL.get(pname, pname)
            except Exception:
                return ""
    for rx, eid in _EVENT_MAP:
        if rx.search(txt):
            try:
                res = poster("/v1/events/trigger", {"event": eid})
                _record_coyote_action(core, "coyote_event", {"event": eid}, res)
                _LAST_SHIFT_AT = time.monotonic()
                _LAST_CACHE["ts"] = 0.0
                log(f"COYOTE CONDUCTOR user request -> event {eid}")
                return _HUMAN_FEEL.get(eid, eid)
            except Exception:
                return ""
    if _VOL_BASE_RE.search(txt):
        return _apply_volume_band(core, state, reset_baseline=True, log=log)
    if _VOL_UP_RE.search(txt):
        ch = "a" if re.search(r"\bchannel\s*a\b", txt, re.I) else ("b" if re.search(r"\bchannel\s*b\b", txt, re.I) else "both")
        step = 0.10 if re.search(r"\b(lot|much|big|10%)\b", txt, re.I) else 0.05
        return _apply_volume_band(core, state, delta=step, channel=ch, log=log)
    if _VOL_DOWN_RE.search(txt):
        ch = "a" if re.search(r"\bchannel\s*a\b", txt, re.I) else ("b" if re.search(r"\bchannel\s*b\b", txt, re.I) else "both")
        step = -0.10 if re.search(r"\b(lot|much|big|10%)\b", txt, re.I) else -0.05
        return _apply_volume_band(core, state, delta=step, channel=ch, log=log)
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
    base_a, base_b = _ensure_volume_baseline(state)
    va = int(round(float(ca.get("volume", base_a)) * 100))
    vb = int(round(float(cb.get("volume", base_b)) * 100))
    rel_a = int(round((float(ca.get("volume", base_a)) - base_a) * 100))
    rel_b = int(round((float(cb.get("volume", base_b)) - base_b) * 100))
    civet = str(c.get("civet_mode") or "neutral")
    exec_line = (
        f"\nIMPORTANT — YOU JUST CHANGED THE SENSATION RIGHT NOW to: {executed_note}. "
        "Weave a brief, natural comment about this new physical sensation right into your reply (use evocative plain English, never technical names or numbers)."
        if executed_note else ""
    )
    return (
        f"COYOTE 3.0 LIVE STATE ({running}): Preset={preset} | Scene={scene} | Harmony={harmony} | "
        f"Texture={texture} | Event={ev} | Civet={civet} | "
        f"ChA Vol={va}% ({rel_a:+d}% vs baseline, allowed ±15%) AM={ca.get('am_type','none')} FM={ca.get('fm_type','none')} | "
        f"ChB Vol={vb}% ({rel_b:+d}% vs baseline, allowed ±15%) AM={cb.get('am_type','none')} FM={cb.get('fm_type','none')}.\n"
        "You are conducting a dual-channel DG-Lab Coyote 3.0 inside the user's locked safety ceilings. "
        "You CAN adjust channel volume within ±15% of baseline and change presets/AM/FM/events freely. "
        "To change feel naturally while speaking, append at most 1-2 silent tags (stripped before speech): "
        "[coyote_preset: Warm Induction | Smooth Flow | Milking | Rough Thump | Tease & Deny | Afterglow | No AM/FM (Pure)], "
        "[coyote_volume: +5% | -5% | +10% | -10% | baseline | a +5% | b -5%], "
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

    state = _fetch_coyote_state(core) or {}
    for kind_raw, val_raw in matches[:3]:
        kind = kind_raw.strip().lower()
        val = val_raw.strip()
        try:
            if kind == "preset":
                res = poster("/v1/preset", {"preset": val})
                _record_coyote_action(core, "coyote_preset", {"preset": val}, res)
            elif kind == "volume":
                low = val.lower()
                if "base" in low or "reset" in low:
                    _apply_volume_band(core, state, reset_baseline=True, log=log)
                else:
                    ch = "a" if re.search(r"\ba\b", low) else ("b" if re.search(r"\bb\b", low) else "both")
                    m_num = re.search(r"([+-]?\d+(?:\.\d+)?)", low)
                    if m_num:
                        delta = max(-0.15, min(0.15, float(m_num.group(1)) / 100.0))
                    elif "up" in low or "+" in low:
                        delta = 0.05
                    elif "down" in low or "-" in low:
                        delta = -0.05
                    else:
                        delta = 0.0
                    if delta != 0.0:
                        _apply_volume_band(core, state, delta=delta, channel=ch, log=log)
            elif kind == "scene":
                res = poster("/v1/semantic/scene", {"scene": val})
                _record_coyote_action(core, "coyote_scene", {"scene": val}, res)
            elif kind == "harmony":
                res = poster("/v1/semantic/harmony", {"harmony": val})
                _record_coyote_action(core, "coyote_harmony", {"harmony": val}, res)
            elif kind == "texture":
                res = poster("/v1/semantic/texture", {"texture": val})
                _record_coyote_action(core, "coyote_texture", {"texture": val}, res)
            elif kind == "event":
                res = poster("/v1/events/trigger", {"event": val})
                _record_coyote_action(core, "coyote_event", {"event": val}, res)
            elif kind in ("am", "fm"):
                parts = [p.strip().lower() for p in re.split(r"[,:\s]+", val) if p.strip()]
                if len(parts) >= 2 and parts[0] in ("a", "b"):
                    ch_path = f"/v1/channel/{parts[0]}"
                    field = "am_type" if kind == "am" else "fm_type"
                    res = poster(ch_path, {field: parts[1]})
                    _record_coyote_action(core, f"coyote_{kind}_{parts[0]}", {field: parts[1]}, res)
                elif len(parts) == 1:
                    field = "am_type" if kind == "am" else "fm_type"
                    poster("/v1/channel/a", {field: parts[0]})
                    res = poster("/v1/channel/b", {field: parts[0]})
                    _record_coyote_action(core, f"coyote_{kind}_both", {field: parts[0]}, res)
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
                    utterance = last_user.split("\n\nON SCREEN RIGHT NOW", 1)[0]
                    executed_note = _maybe_execute_user_request(self, utterance, st, log=log)
                elif phase in ("proactive", "signal-narration", "vector-narration", "vector-autonomous-narration", "dialogue-narration", "vector-rotation-line"):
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
    log(f"{TAG} installed (active Coyote 3.0 conduction on :11436, ±15% volume band & presets)")
    return ["coyote_conductor"]
