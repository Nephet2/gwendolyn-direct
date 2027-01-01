"""Dual-Voice Conspiratorial Counterpoint with Castable Voice Slots (Voice 1 & Voice 2).

Uses Breeze GPU's per-voice reference caching so both speakers share one
Breeze server with zero extra VRAM and zero restart:
  - Voice 1 (slot 'eleanor') uses Breeze `eleanor_reference.wav` (Posh British)
  - Voice 2 (slot 'gwendolyn') uses Breeze `natasha_reference.wav` (Original)

Each slot can be cast to Eleanor & Gwendolyn's rich built-in character sheets
OR any custom Persona Preset / imported SillyTavern Card — automatically
using each cast character's real name, personality, and style in both lead
turns and conspiratorial bounce replies!
"""
from __future__ import annotations

import json
from pathlib import Path
import re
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
DEFAULT_SLOT1 = "eleanor_default"
DEFAULT_SLOT2 = "gwendolyn_default"

# Rotating conspiratorial bounce styles so their chemistry stays fresh & varied
CONSPIRACY_BEATS = (
    "Address your partner ({partner}) by name and conspire aloud about Stephen right in front of him — share a knowing observation as close accomplices.",
    "Pick up a specific word or image {partner} just used and build on it together, deepening the mood rather than contradicting her.",
    "Play along as a seamless tag-team: agree with {partner}'s move with a sly smile and add your own complementary layer.",
    "Turn back to Stephen as a united team ('You heard her, Stephen…' / 'Both of us can tell…'), reinforcing your shared command.",
)

FALLBACK_SLOTS: Dict[str, Dict[str, str]] = {
    "eleanor": {
        "name": "Eleanor",
        "breeze_key": "eleanor",
        "desc": "Poised, warm, affectionate upper-class British accomplice with unhurried velvet charm.",
        "style": "Refined, warm, intimate Received Pronunciation cadence — affectionate and lightly teasing.",
    },
    "gwendolyn": {
        "name": "Gwendolyn",
        "breeze_key": "natasha",
        "desc": "Dark-edged, composed, observant conductor with dry amused certainty and quiet authority.",
        "style": "Crisp, low, poised, and wryly commanding — concise sentences with knowing amusement.",
    },
}

_LOCK = threading.RLock()
_VOICE_SPEAKER_MAP: Dict[str, str] = {}
_STATE: Dict[str, Any] = {
    "next_lead": "eleanor",
    "current_lead": "eleanor",
    "bounce_inflight": False,
    "beat_idx": 0,
    "voice1": "eleanor",
    "voice2": "natasha",
}


def sync_voices_from_cfg(cfg: Optional[Dict[str, Any]]) -> None:
    if not isinstance(cfg, dict):
        return
    with _LOCK:
        v1 = str(cfg.get("dual_voice_voice1") or "").strip().lower()
        v2 = str(cfg.get("dual_voice_voice2") or "").strip().lower()
        if v1:
            _STATE["voice1"] = v1
        if v2:
            _STATE["voice2"] = v2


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


def _presets_dir() -> Path:
    here = Path(__file__).resolve().parent
    cand = here / "persona_presets"
    if cand.is_dir():
        return cand
    return here.parent / "persona_presets"


def _extract_char_name(label: str, fallback: str) -> str:
    s = str(label or "").strip()
    s = re.sub(r"^\[[^\]]+\]\s*", "", s)
    s = re.sub(r"\s*\[Custom\]\s*$", "", s, flags=re.I)
    if "—" in s:
        s = s.split("—", 1)[0].strip()
    elif " - " in s:
        s = s.split(" - ", 1)[0].strip()
    elif "|" in s:
        s = s.split("|", 1)[-1].strip()
    return s[:40].strip() or fallback


def list_castable_presets() -> list[tuple[str, str]]:
    """Return list of (preset_key, display_label) available for Voice 1 / Voice 2 casting."""
    try:
        import persona_presets as _pp
        out = []
        for p in _pp.list_presets(_presets_dir()):
            tag = " [Custom]" if p.custom else ""
            out.append((p.key, f"{p.label}{tag}"))
        if out:
            return out
    except Exception:
        pass
    return [(DEFAULT_SLOT1, "Eleanor — Posh British Accomplice"), (DEFAULT_SLOT2, "Gwendolyn — Dark & Composed Conductor")]


def resolve_slot_character(cfg: Optional[Dict[str, Any]], slot: str) -> Dict[str, str]:
    """Resolve the active cast character for 'eleanor' (Voice 1) or 'gwendolyn' (Voice 2)."""
    base = dict(FALLBACK_SLOTS["eleanor" if slot == "eleanor" else "gwendolyn"])
    cfg_key = "dual_voice_slot1" if slot == "eleanor" else "dual_voice_slot2"
    default_key = DEFAULT_SLOT1 if slot == "eleanor" else DEFAULT_SLOT2
    preset_key = str((cfg or {}).get(cfg_key) or default_key).strip()
    try:
        import persona_presets as _pp
        preset = _pp.resolve_preset(preset_key, presets_dir=_presets_dir())
        if preset is not None:
            base["name"] = _extract_char_name(preset.label, base["name"])
            if preset.character_description:
                base["desc"] = preset.character_description.strip()[:600]
            if preset.conversation_style:
                base["style"] = preset.conversation_style.strip()[:300]
    except Exception:
        pass
    return base


def build_lead_cue(cfg: Optional[Dict[str, Any]], slot: str) -> str:
    me = resolve_slot_character(cfg, slot)
    other = resolve_slot_character(cfg, _other_speaker(slot))
    return (
        f"DUAL-VOICE LEAD SPEAKER — {me['name'].upper()}: {me['desc']} "
        f"Style: {me['style']}\n"
        f"You and {other['name']} are close, conspiratorial partners sharing this session with Stephen — you are on the SAME team. "
        "Keep it natural and spoken; never write your own name prefix."
    )


def build_bounce_prompt(cfg: Optional[Dict[str, Any]], slot: str, beat: str) -> str:
    me = resolve_slot_character(cfg, slot)
    other = resolve_slot_character(cfg, _other_speaker(slot))
    formatted_beat = beat.format(partner=other["name"])
    return (
        f"You are {me['name']}: {me['desc']} Style: {me['style']}\n"
        f"You share a close, conspiratorial alliance with {other['name']} as the two of you guide Stephen together. "
        f"You NEVER bicker or compete with {other['name']} — you enjoy working together and building on each other's moves.\n"
        f"INTERACTION BEAT THIS TURN: {formatted_beat}\n"
        "Speak 1–2 natural spoken sentences in character. Plain spoken dialogue ONLY — no stage directions, no name prefix, no Vector settings, no markdown lists, no JSON."
    )


def register_voice_speaker(voice_id: str, speaker: str) -> None:
    if not voice_id or speaker not in FALLBACK_SLOTS:
        return
    with _LOCK:
        _VOICE_SPEAKER_MAP[str(voice_id)] = speaker
        if len(_VOICE_SPEAKER_MAP) > 256:
            for old_key in list(_VOICE_SPEAKER_MAP.keys())[:128]:
                _VOICE_SPEAKER_MAP.pop(old_key, None)


def voice_override_for(voice_id: str) -> Optional[str]:
    """Return configured Breeze voice key for a queued voice_id, or None."""
    if not voice_id:
        return None
    vid = str(voice_id)
    with _LOCK:
        sp = _VOICE_SPEAKER_MAP.get(vid)
        v1 = str(_STATE.get("voice1") or "eleanor")
        v2 = str(_STATE.get("voice2") or "natasha")
    if sp == "eleanor":
        return v1
    if sp == "gwendolyn":
        return v2
    upper = vid.upper()
    if "DUAL-ELEANOR" in upper:
        return v1
    if "DUAL-GWENDOLYN" in upper:
        return v2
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


def _next_beat() -> str:
    with _LOCK:
        idx = int(_STATE.get("beat_idx", 0))
        _STATE["beat_idx"] = (idx + 1) % len(CONSPIRACY_BEATS)
    return CONSPIRACY_BEATS[idx]


_SINGLE_ARG_MAP: Dict[str, str] = {
    "vector_set_texture": "texture",
    "vector_set_variation": "variation",
    "vector_set_symphony_mix": "symphony_mix",
    "vector_set_top_focus": "top_focus",
    "vector_set_bottom_focus": "bottom_focus",
    "vector_trigger_event": "event",
    "vector_set_level_band": "level_band",
    "vector_set_civet_mode": "mode",
}


def _parse_leaked_tool_obj(obj: Any, allowed_tools: Optional[set[str]] = None) -> Optional[Dict[str, Any]]:
    """Convert a leaked inline JSON dict (e.g. from DommyMommy 12B) into a real Ollama/OpenAI tool_call."""
    if not isinstance(obj, dict) or not obj:
        return None
    name = ""
    args: Dict[str, Any] = {}
    if isinstance(obj.get("action"), str) and obj["action"].strip().lower().startswith("vector_"):
        name = obj["action"].strip()
        args = {k: v for k, v in obj.items() if k != "action"}
    elif isinstance(obj.get("name"), str) and obj["name"].strip().lower().startswith("vector_"):
        name = obj["name"].strip()
        raw_args = obj.get("arguments")
        if isinstance(raw_args, dict):
            args = dict(raw_args)
        elif isinstance(raw_args, str):
            try:
                parsed = json.loads(raw_args)
                if isinstance(parsed, dict):
                    args = parsed
            except Exception:
                pass
    elif len(obj) == 1:
        k, v = next(iter(obj.items()))
        if isinstance(k, str) and k.strip().lower().startswith("vector_"):
            name = k.strip()
            if isinstance(v, dict):
                args = dict(v)
            else:
                arg_key = _SINGLE_ARG_MAP.get(name.lower(), "value")
                args = {arg_key: v}
    if not name:
        return None
    if allowed_tools is not None and name not in allowed_tools:
        return None
    return {"function": {"name": name, "arguments": args}}


def _extract_inline_json_tools(
    text: str,
    allowed_tools: Optional[set[str]] = None,
) -> tuple[str, list[Dict[str, Any]]]:
    """Strip inline JSON tool/command blocks and return (clean_spoken_text, promoted_tool_calls)."""
    promoted: list[Dict[str, Any]] = []
    s = re.sub(r"```(?:json)?\s*([\s\S]*?)```", r" \1 ", text, flags=re.I)
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "{":
            depth = 0
            in_str = False
            esc = False
            j = i
            while j < n:
                ch = s[j]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                else:
                    if ch == '"':
                        in_str = True
                    elif ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            break
                j += 1
            if depth == 0 and j < n:
                chunk = s[i : j + 1]
                if re.search(r'"(?:action|vector_[^"]*|passage_id|symphony_mix|texture|variation|event|top_focus|bottom_focus|name|arguments|tool_call|remaining_seconds|nominal_ceiling|primary_factor|secondary_factor|elapsed_seconds)"', chunk, re.I):
                    try:
                        parsed = json.loads(chunk)
                        tc = _parse_leaked_tool_obj(parsed, allowed_tools=allowed_tools)
                        if tc is not None:
                            promoted.append(tc)
                    except Exception:
                        pass
                    i = j + 1
                    continue
        out.append(s[i])
        i += 1
    cleaned = "".join(out)
    # Strip markdown or plain-text Vector parameter dumps (e.g. **Symphony Mix:** Velvet Drift, **Vector Texture:** Smooth, **Vector Passage:** ...)
    cleaned = re.sub(
        r"(?im)(?:^|\s)\*{0,2}(?:Symphony\s+Mix|Bottom\s+Spatial|Primary\s+Spatial|Secondary\s+Pulse|Pulse[- ]?width\s+Shift|Vector\s+[A-Za-z0-9_ -]+)\s*:\*{0,2}[^\n]*",
        "",
        cleaned,
    )
    cleaned = re.sub(r'\{\s*"(?:action|vector_[^"]*|passage_id|id|remaining_seconds)[\s\S]*$', "", cleaned, flags=re.I)
    cleaned = re.sub(r"\b(?:call:)?vector_[a-z0-9_]+\s*\([^)]*\)", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(), promoted


def _strip_inline_json_tools(text: str) -> str:
    """Remove inline JSON tool/command blocks (e.g. DommyMommy emitting { "action": "vector_..." } in speech)."""
    cleaned, _ = _extract_inline_json_tools(text, allowed_tools=None)
    return cleaned


def _clean_reply(text: Any, extra_names: tuple[str, ...] = ()) -> str:
    if isinstance(text, dict):
        text = text.get("content") or text.get("text") or ""
    out = str(text or "").strip()
    out = _strip_inline_json_tools(out)
    prefixes = ["Eleanor:", "Gwendolyn:", "[Eleanor]", "[Gwendolyn]"]
    for n in extra_names:
        if n:
            prefixes.extend([f"{n}:", f"[{n}]"])
    for prefix in prefixes:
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


def _recent_thread(core: Any, limit: int = 4) -> str:
    hist = list(getattr(core, "history", None) or [])
    out = []
    for m in hist[-limit:]:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        txt = str(m.get("content") or "").strip()
        if role in ("user", "assistant") and txt:
            who = "Stephen" if role == "user" else "Previous"
            out.append(f"- {who}: {txt[:180]}")
    return "\n".join(out)


def install(gw: Any, log: Any = print) -> None:
    """Install Castable Dual-Voice conspiratorial cueing, Breeze routing, and bounce replies."""
    cls = gw.GwendolynCore
    if getattr(cls, "_dual_voice_installed", False):
        return

    orig_chat = cls.ollama_chat
    orig_enqueue = cls.enqueue_voice

    def _dual_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        cfg = getattr(self, "cfg", None)
        sync_voices_from_cfg(cfg)
        mode = active_mode(cfg)
        if mode != "Off" and phase != "dual-voice-bounce" and isinstance(messages, list) and messages:
            with _LOCK:
                sp = _STATE.get("current_lead", "eleanor")
            cue = build_lead_cue(cfg, sp)
            act_cue = _scenario_act_cue(self, sp)
            if act_cue:
                cue = cue + "\n" + act_cue
            # Append as a trailing system message rather than mutating messages[0]
            # so llama-server's KV-cache prefix stays intact across alternating turns.
            messages = [*messages, {"role": "system", "content": cue}]
        res = orig_chat(self, messages, tools, phase=phase, *args, **kwargs)
        # Promote leaked inline JSON Vector commands into real tool_calls (so DommyMommy 12B drives Vector!)
        # and scrub them from spoken content, without touching native structured tool_calls.
        if isinstance(res, dict) and isinstance(res.get("content"), str) and res["content"]:
            allowed: Optional[set[str]] = None
            if isinstance(tools, list) and tools:
                names = set()
                for t in tools:
                    if isinstance(t, dict):
                        fn = t.get("function") if isinstance(t.get("function"), dict) else t
                        nm = fn.get("name") if isinstance(fn, dict) else None
                        if isinstance(nm, str) and nm:
                            names.add(nm)
                if names:
                    allowed = names
            cleaned, promoted = _extract_inline_json_tools(res["content"], allowed_tools=allowed)
            res = dict(res)
            res["content"] = cleaned
            if promoted and tools and not res.get("tool_calls"):
                res["tool_calls"] = promoted
                try:
                    log(f"DM-TOOL-PROMOTE: promoted {len(promoted)} inline tool call(s): {[t['function']['name'] for t in promoted]}")
                except Exception:
                    pass
        elif isinstance(res, str) and res:
            res = _strip_inline_json_tools(res)
        return res

    def _spawn_bounce(core: Any, lead_speaker: str, lead_text: str) -> None:
        other = _other_speaker(lead_speaker)
        cfg = getattr(core, "cfg", None)
        lead_char = resolve_slot_character(cfg, lead_speaker)
        other_char = resolve_slot_character(cfg, other)
        with _LOCK:
            if _STATE.get("bounce_inflight"):
                return
            _STATE["bounce_inflight"] = True

        def _worker() -> None:
            try:
                time.sleep(0.4)
                cur_cfg = getattr(core, "cfg", None)
                if active_mode(cur_cfg) not in ("Alternate + Bounce", "Eleanor + Chime-in"):
                    return
                beat = _next_beat()
                sys_prompt = build_bounce_prompt(cur_cfg, other, beat)
                act_cue = _scenario_act_cue(core, other)
                if act_cue:
                    sys_prompt = sys_prompt + "\n" + act_cue
                thread = _recent_thread(core, limit=4)
                ctx = f"Recent exchange:\n{thread}\n\n" if thread else ""
                msgs = [
                    {"role": "system", "content": sys_prompt},
                    {
                        "role": "user",
                        "content": f"{ctx}Your partner {lead_char['name']} just said: \"{lead_text}\"\n\nRespond warmly and conspiratorially now.",
                    },
                ]
                try:
                    import authors_note as _an
                    with _LOCK:
                        recent_b = list(_STATE.get("recent_bounces") or ())
                    b_note = _an.bounce_steering_note(
                        cur_cfg,
                        recent_b,
                        lead_text=lead_text,
                        history=getattr(core, "history", None),
                    )
                    if b_note:
                        msgs.insert(1, {"role": "system", "content": b_note})
                except Exception:
                    pass
                raw = orig_chat(core, msgs, None, phase="dual-voice-bounce")
                reply = _clean_reply(raw, (other_char["name"], lead_char["name"]))
                if not reply or len(reply) < 8:
                    return
                if active_mode(getattr(core, "cfg", None)) not in ("Alternate + Bounce", "Eleanor + Chime-in"):
                    return
                with _LOCK:
                    rb = list(_STATE.get("recent_bounces") or ())
                    rb.append(reply)
                    _STATE["recent_bounces"] = rb[-6:]
                display = f"[{other_char['name']}] {reply}"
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
                log(f"DUAL-VOICE bounce {other_char['name']} ({vid}): {reply[:80]}")
            except Exception as exc:
                log(f"DUAL-VOICE bounce skipped: {exc}")
            finally:
                with _LOCK:
                    _STATE["bounce_inflight"] = False

        threading.Thread(target=_worker, daemon=True, name="DualVoiceBounce").start()

    def _dual_enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        cfg = getattr(self, "cfg", None)
        mode = active_mode(cfg)
        vid = str(voice_id or "")
        spoken = _strip_inline_json_tools(str(text or "")) if text else ""
        if not spoken:
            return None
        if mode != "Off" and not vid.upper().startswith(("DUAL-ELEANOR", "DUAL-GWENDOLYN")):
            lead = _pick_lead(mode)
            if vid:
                register_voice_speaker(vid, lead)
            lead_char = resolve_slot_character(cfg, lead)
            clean_txt = _clean_reply(spoken, (lead_char["name"],))
            should_bounce = (
                mode in ("Alternate + Bounce", "Eleanor + Chime-in")
                and len(clean_txt) >= 24
                and not vid.upper().startswith(("PREVIEW", "ACK", "ERROR", "STOP"))
            )
            result = orig_enqueue(self, clean_txt or spoken, timings, voice_id=voice_id, *args, **kwargs)
            if should_bounce:
                _spawn_bounce(self, lead, clean_txt)
            return result
        return orig_enqueue(self, spoken, timings, voice_id=voice_id, *args, **kwargs)

    cls.ollama_chat = _dual_ollama_chat
    cls.enqueue_voice = _dual_enqueue_voice
    cls._dual_voice_installed = True
    log("PATCH dual_voice installed (Castable Dual-Voice conspiratorial counterpoint)")


def attach(app: Any, save_config: Any, parent: Any = None) -> None:
    """Attach the Castable Dual-Voice Counterpoint card to Session Features."""
    import tkinter as tk
    from tkinter import ttk

    container = parent or app.root
    cfg = getattr(app, "cfg", None) or {}
    core = getattr(app, "core", None)
    initial = active_mode(cfg)

    box = ttk.LabelFrame(container, text="Dual-Voice Counterpoint (Castable Voices)", padding=6)
    box.pack(fill="x", pady=(0, 6))

    row = ttk.Frame(box)
    row.pack(fill="x")
    ttk.Label(row, text="Mode:").pack(side="left", padx=(0, 6))

    mode_var = tk.StringVar(master=app.root, value=initial)
    combo = ttk.Combobox(row, textvariable=mode_var, values=MODES, state="readonly", width=22)
    combo.pack(side="left", padx=(0, 10))

    live_badge = tk.StringVar(master=app.root, value="Live ✓ (applies immediately)")
    ttk.Label(row, textvariable=live_badge, foreground="#0f766e").pack(side="left")

    # Voice 1 & Voice 2 casting pickers
    cast_items = list_castable_presets()
    label_to_key = {lbl: k for k, lbl in cast_items}
    key_to_label = {k: lbl for k, lbl in cast_items}

    s1_key = str(cfg.get("dual_voice_slot1") or DEFAULT_SLOT1)
    s2_key = str(cfg.get("dual_voice_slot2") or DEFAULT_SLOT2)
    s1_var = tk.StringVar(master=app.root, value=key_to_label.get(s1_key, cast_items[0][1]))
    s2_var = tk.StringVar(master=app.root, value=key_to_label.get(s2_key, cast_items[-1][1]))

    cast_row = ttk.Frame(box)
    cast_row.pack(fill="x", pady=(6, 2))
    ttk.Label(cast_row, text="Voice 1 (British):").pack(side="left", padx=(0, 4))
    s1_combo = ttk.Combobox(cast_row, textvariable=s1_var, values=[lbl for _, lbl in cast_items], state="readonly", width=28)
    s1_combo.pack(side="left", padx=(0, 10))
    ttk.Label(cast_row, text="Voice 2 (Natasha):").pack(side="left", padx=(0, 4))
    s2_combo = ttk.Combobox(cast_row, textvariable=s2_var, values=[lbl for _, lbl in cast_items], state="readonly", width=28)
    s2_combo.pack(side="left", padx=(0, 4))

    def _refresh_cast() -> None:
        nonlocal cast_items, label_to_key, key_to_label
        cast_items = list_castable_presets()
        label_to_key = {lbl: k for k, lbl in cast_items}
        key_to_label = {k: lbl for k, lbl in cast_items}
        vals = [lbl for _, lbl in cast_items]
        s1_combo.configure(values=vals)
        s2_combo.configure(values=vals)

    ttk.Button(cast_row, text="↻", width=3, command=_refresh_cast).pack(side="left")

    descriptions = {
        "Off": "Single voice mode (uses whichever Breeze voice is selected above).",
        "Alternate + Bounce": "Voice 1 & Voice 2 work as close co-conspirators, alternating turns and bouncing knowing banter off each other.",
        "Alternate Only": "Voice 1 and Voice 2 alternate leading turns as co-conspirators without extra bounce replies.",
        "Eleanor + Chime-in": "Voice 1 leads each turn; Voice 2 chimes in right after as her sly, firmer accomplice.",
    }
    desc_var = tk.StringVar(master=app.root, value=descriptions[initial])
    ttk.Label(box, textvariable=desc_var, foreground="#475569", wraplength=720).pack(anchor="w", pady=(4, 0))

    def _apply(*, save: bool = True, announce: bool = False) -> None:
        chosen = normalize_mode(mode_var.get())
        mode_var.set(chosen)
        k1 = label_to_key.get(s1_var.get(), DEFAULT_SLOT1)
        k2 = label_to_key.get(s2_var.get(), DEFAULT_SLOT2)
        for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
            if isinstance(c, dict):
                c["dual_voice_mode"] = chosen
                c["dual_voice_slot1"] = k1
                c["dual_voice_slot2"] = k2
        c1 = resolve_slot_character(app.cfg, "eleanor")["name"]
        c2 = resolve_slot_character(app.cfg, "gwendolyn")["name"]
        sync_voices_from_cfg(app.cfg)
        desc_var.set(descriptions[chosen])
        live_badge.set(f"Live ✓ ({chosen} · {c1} & {c2})")
        if save and callable(save_config):
            try:
                save_config(app.cfg)
            except Exception:
                pass
        if announce and core is not None and hasattr(core, "emit"):
            try:
                core.emit("log", f"Dual-Voice: {chosen} ({c1} & {c2}) — applied live")
            except Exception:
                pass

    _apply(save=False, announce=False)
    combo.bind("<<ComboboxSelected>>", lambda _e=None: _apply(save=True, announce=True))
    s1_combo.bind("<<ComboboxSelected>>", lambda _e=None: _apply(save=True, announce=True))
    s2_combo.bind("<<ComboboxSelected>>", lambda _e=None: _apply(save=True, announce=True))
