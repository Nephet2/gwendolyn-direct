"""Explicit VacuGlide voice and text commands for Gwendolyn's Vector session."""
import re
from time import monotonic
from urllib.parse import urlsplit


DEVICE = r"(?:the )?(?:vacu\s*glider?|vacuum\s*glider?)"
SPEED = r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent)?"


def command_from_text(text):
    text = text.strip().lower().rstrip(".!?")
    text = re.sub(r"^(?:gwendolyn|natasha)[,\s]+", "", text)
    text = re.split(r"[,;]\s*(?=(?:can|could|would) you |please )", text)[-1]
    text = re.sub(r"^(?:(?:can|could|would) you |please )+", "", text)
    text = re.sub(r",? please$", "", text)
    if re.fullmatch(rf"(?:switch|swap|change)(?: {DEVICE})? to (?:the )?script(?: mode)? for (?:30|thirty) seconds?"
                    rf"(?: on {DEVICE})?", text):
        return "script_trial", None
    mode = re.fullmatch(rf"(?:switch|swap|change)(?: {DEVICE})? to (?:the )?"
                        rf"(script|mfp|blend|manual(?: speed)?)(?: mode)?(?: on {DEVICE})?", text)
    if mode:
        return "follow_" + mode[1].split()[0], None
    if re.fullmatch(rf"pause(?: {DEVICE})? for (?:30|thirty) seconds?(?: on {DEVICE})?", text):
        return "timed_pause", None
    trim = rf"(?:the )?(?:{DEVICE}(?:'s|’s)? )?(?:speed )?(?:trim|gain)"
    absolute_trim = re.fullmatch(rf"(?:set|change|reduce|lower|increase|raise) {trim} to {SPEED}(?: on {DEVICE})?", text)
    if absolute_trim:
        return "trim", float(absolute_trim[1])
    relative_trim = re.fullmatch(
        rf"(reduce|lower|decrease|increase|raise) {trim}(?: by {SPEED}(?:age points?| points?)?)?(?: on {DEVICE})?",
        text,
    )
    if relative_trim:
        change = float(relative_trim[2]) if relative_trim[2] is not None else 5.0
        return "trim_delta", -change if relative_trim[1] in ("reduce", "lower", "decrease") else change
    if re.fullmatch(rf"(?:stop|pause|turn off) {DEVICE}", text):
        return "stop", None
    start = re.fullmatch(rf"(?:start|turn on) {DEVICE}(?: (?:at )?{SPEED})?", text)
    if start:
        return "start", float(start[1]) if start[1] is not None else None
    speed = re.fullmatch(rf"(?:set|change) {DEVICE}(?:'s|’s)?(?: speed)? to {SPEED}", text)
    if speed:
        return "speed", float(speed[1])
    if re.fullmatch(rf"(?:{DEVICE} (?:status|state|speed)|what(?:'s| is) {DEVICE}(?:'s|’s)? speed)", text):
        return "status", None
    if re.match(r"^(?:switch|swap|change|pause|start|set|reduce|raise|increase|lower)\b", text) and re.search(DEVICE, text):
        return "unsupported", None
    return None


def trim_confirmation(data, current):
    requested = data.get("trim_percent")
    applied = current.get("trim_percent")
    if type(applied) not in (int, float):
        return "Vector accepted the request, but its current trim could not be read back."
    if requested != applied:
        return f"The requested trim was not retained. Vector now shows {applied:g} percent."
    before = data.get("previous_trim_percent")
    line = (f"Vector's trim is still {applied:g} percent." if before == applied
            else f"Vector now shows {applied:g} percent trim.")
    ceiling = current.get("effective_trim_percent")
    if type(ceiling) in (int, float) and ceiling < applied:
        line += f" The device cap keeps the speed ceiling at {ceiling:g} percent."
    return line


def run_command(app, action, speed):
    if action == "unsupported":
        return "I couldn't match that to a VacuGlide command. Try asking for Script mode, a trim setting, or a pause."
    base = str(app.cfg["vector_base"]).rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        return "VacuGlide commands require the local Vector Director API."
    try:
        if action == "status":
            response = app.session.get(base + "/v1/vacuglide", timeout=2)
        else:
            response = app.session.post(base + "/v1/vacuglide",
                                        json={"action": action, "speed_percent": speed}, timeout=24)
        data = response.json()
    except (OSError, ValueError):
        return ("Vector didn't confirm the VacuGlide command. Check the VacuGlide panel in Vector."
                if action != "stop" else "I couldn't confirm the VacuGlide stopped. Use its physical power control.")
    if not response.ok or data.get("ok") is not True:
        if response.status_code == 404:
            return "The running Vector doesn't expose the VacuGlide output."
        return data.get("error") or "Vector did not confirm the VacuGlide command."
    if action.startswith("follow_"):
        mode = action.removeprefix("follow_")
        if data.get("mode") != mode:
            return "Vector did not confirm that source change."
        source = {"script": "Script", "mfp": "MFP", "blend": "Blend", "manual": "Manual Speed"}[mode]
        if data.get("playing"):
            return f"Vector confirmed {source} is the current VacuGlide source."
        return f"Vector selected {source}. Playback is paused."
    if action == "start" and data.get("playing") is True and not (
            speed is not None and "trim_percent" in data and data.get("mode") != "manual"):
        if data.get("mode") == "manual" and "manual_speed_percent" in data:
            target = data["manual_speed_percent"]
            if data.get("confirmed_speed_percent") == target and data.get("state") == "running":
                return f"VacuGlide confirmed {target:g} percent in Manual Speed."
            return f"Vector selected Manual Speed at {target:g} percent. The device has yet to confirm that speed."
        source = {"script": "Script", "mfp": "MFP", "blend": "Blend", "manual": "Manual Speed"}.get(data.get("mode"))
        if source:
            if data.get("state") == "running":
                return f"Vector reports {source} is already playing."
            return f"Vector enabled {source} playback. The device has yet to confirm motion."
        return "Vector did not report the playback source."
    if action in ("trim", "trim_delta") or (action == "start" and "trim_percent" in data
                                              and speed is not None and data.get("mode") != "manual"):
        try:
            readback = app.session.get(base + "/v1/vacuglide", timeout=2)
            current = readback.json() if readback.ok else {}
        except (OSError, ValueError):
            current = {}
        return trim_confirmation(data, current)
    if action == "timed_pause":
        if data.get("state") != "stopped" or data.get("stop_verified") is not True:
            return "Vector could not verify the pause from the device's readback."
        return "The device reports it is paused. Vector will try to resume after thirty seconds."
    if action == "script_trial":
        if data.get("mode") != "script" or data.get("script_trial_seconds_remaining") is None:
            return "Vector did not confirm a timed switch to Script."
        app._vacuglide_seen = {event["id"] for event in data.get("playback_events", [])}
        app._vacuglide_trial_at = monotonic()
        return "I’ve switched to Script for thirty seconds. Vector will return to MFP if it still has live motion."
    if action == "status" and data.get("playing") and isinstance(data.get("targets_percent"), dict):
        targets = data["targets_percent"]
        speed = data.get("confirmed_speed_percent")
        current = f" The device confirms {speed:g} percent." if speed is not None else ""
        return (f"VacuGlide is following {data.get('mode', 'the selected source')}."
                f"{current} Script would target {targets.get('script', 0):g} percent.")
    state = data.get("state")
    if state == "released":
        return "VacuGlide is released. Claim it in Vector before starting it."
    if state == "running":
        return f"VacuGlide confirmed {data['confirmed_speed_percent']:g} percent speed."
    if state == "stopped":
        if data.get("stop_verified") is True:
            return "The device reports paused."
        return "Vector shows paused, with no verified device readback."
    return data.get("error") or f"Vector reports VacuGlide is {state}."


def semantic_state(state):
    if not isinstance(state, dict) or state.get("ownership") != "vector":
        return None
    keys = ("mode", "playing", "state", "confirmed_speed_percent", "targets_percent",
            "max_speed_percent", "mfp_motion_ready", "script_position_ms",
            "script_trial_seconds_remaining", "playback_events")
    return {**{key: state.get(key) for key in keys if key in state},
            "interpretation": "Percentages describe motor speed. Use the user's feedback for perceived intensity."}


def playback_feedback(app, state):
    events = state.get("playback_events")
    if not isinstance(events, list):
        return
    seen = getattr(app, "_vacuglide_seen", None)
    app._vacuglide_seen = {event["id"] for event in events}
    if seen is None:
        return
    pending = getattr(app, "_vacuglide_feedback", None)
    for event in events:
        if event["id"] in seen:
            continue
        app._journal_event("vacuglide_playback", event)
        kind = event["kind"]
        reason = event.get("reason")
        if kind == "mfp_resumed":
            pending = "Thirty seconds are up. VacuGlide is back on MFP."
        elif kind == "return_unavailable":
            pending = "MFP has no live motion, so I left VacuGlide paused."
        elif kind == "trial_cancelled":
            pending = "The timed Script switch was cancelled."
        elif kind == "timed_pause_ended":
            pending = ("The pause is over and Vector restored the playback source."
                       if reason == "Playback source restored" else
                       "VacuGlide is staying paused. " + (reason or "The source is unavailable") + ".")
        elif kind == "playback_ended":
            if reason in ("MFP motion unavailable after script trial", "Timed pause"):
                continue
            if reason == "Paused by Gwendolyn":
                pending = None
            else:
                label = reason or "Paused"
                pending = f"VacuGlide playback ended. {label}."
    app._vacuglide_feedback = pending


def feedback_tick(app):
    try:
        state = app.vector_get("/v1/vacuglide", timeout=1.0)
    except (OSError, ValueError, RuntimeError):
        return
    playback_feedback(app, state)
    conductor = getattr(app, "_vacuglide_conductor", None)
    if conductor is not None:
        reply = conductor.tick(state)
        if reply:
            app._vacuglide_feedback = reply
    if getattr(app, "_vacuglide_feedback", None):
        app._vacuglide_verified_notice = app._vacuglide_feedback


ELECTRODES = "Electrodes"
VACUGLIDE_WITH_BOTTOM = "VacuGlide + bottom electrode"
VACUGLIDE_ONLY = "VacuGlide only"
HARDWARE_SETUPS = (ELECTRODES, VACUGLIDE_WITH_BOTTOM, VACUGLIDE_ONLY)
ELECTRODE_TOP_TOOLS = {"vector_set_top_focus", "vector_top_spatial_gain", "vector_set_primary_spatial"}
ELECTRODE_BOTTOM_TOOLS = {"vector_set_bottom_focus", "vector_bottom_spatial_gain", "vector_secondary_pulse"}
SHARED_ELECTRICAL_TOOLS = {
    "vector_set_texture", "vector_set_preset", "vector_set_rolling_variety",
    "vector_set_variation", "vector_set_symphony_mix", "vector_trigger_event", "vector_tempo_window",
    "vector_set_targeting", "vector_restore_modifiers", "vector_adjust_stroke_range",
    "vector_generated_motion_plan", "vector_generated_motion_hold",
    "vector_generated_motion_resume", "vector_use_authored_tcode",
}


def uses_vacuglide(profile):
    return profile.get("session_hardware") in (VACUGLIDE_WITH_BOTTOM, VACUGLIDE_ONLY)


def has_bottom_electrode(profile):
    return profile.get("session_hardware") != VACUGLIDE_ONLY


def hardware_map(profile):
    lines = [
        "SESSION HARDWARE MAP",
        "VacuGlide occupies the top position. It uses mechanical movement and vacuum.",
        "Use motor speed, movement, and valve timing to describe VacuGlide.",
        "Stroke Plus is a valve event. Describe valve changes only when Vector reports them.",
        "Confirm a source change, trim adjustment, or pause using its successful Vector reply.",
        "Follow Script uses authored movement and valve tracks. MFP drives speed from its motion input. "
        "In Blend, MFP drives speed and the script drives valves.",
        "Use confirmed motor speed and playback events for claims about hardware. "
        "A target is a request. The user's feedback is the evidence for a felt sensation.",
    ]
    if has_bottom_electrode(profile):
        name = profile.get("bottom_electrode_name", "Bottom electrode")
        lines.append(f"Bottom electrode: {name}. {profile.get('bottom_electrode_map', '')}")
        lines.append("Attribute any ReStim pulse, field, contact, or signal texture to the bottom electrode.")
    else:
        lines.append("The session hardware is VacuGlide only. Discuss its speed, rhythm, and valves.")
    lines.append("The session hardware map persists during pause, disconnect, and missing telemetry.")
    return "\n".join(lines)


def language_context(profile, lexicon):
    if not uses_vacuglide(profile):
        return ""
    return ("\nVACUGLIDE PRIVATE LANGUAGE\n"
            f"Preferred movement vocabulary: {lexicon.get('vacuglide_terms', '')}\n"
            f"User-reported sensations and associations: {lexicon.get('vacuglide_sensation_terms', '')}\n"
            "Use the movement vocabulary for reported device changes. "
            "Attribute sensations to the user's reports. Use electrical language solely for a configured electrode.")


def tool_available(profile, name):
    if not uses_vacuglide(profile):
        return True
    if name in ELECTRODE_TOP_TOOLS or name == "vector_adjust_stroke_range":
        return False
    if not has_bottom_electrode(profile):
        return name not in ELECTRODE_BOTTOM_TOOLS | SHARED_ELECTRICAL_TOOLS
    return True


def control_context(profile, current, choices):
    hardware = {"top": profile.get("top_electrode_name", "Top electrode"),
                "bottom": profile.get("bottom_electrode_name", "Bottom electrode")}
    if uses_vacuglide(profile):
        hardware["top"] = "VacuGlide"
        choices.pop("top_focus", None)
        current.pop("top_focus", None)
        if not has_bottom_electrode(profile):
            hardware.pop("bottom")
            for key in ("bottom_focus", "texture", "variation", "symphony_mix"):
                choices.pop(key, None)
                current.pop(key, None)
    return hardware


def trial_followup(app, text):
    started = getattr(app, "_vacuglide_trial_at", None)
    if started is None or monotonic() - started > 120:
        return None
    text = text.strip().lower().rstrip(".!?")
    if re.fullmatch(r"(?:so[, ]+)?what (?:changed|just changed|happened|just happened)", text):
        try:
            state = app.vector_get("/v1/vacuglide", timeout=1.0)
        except (OSError, ValueError, RuntimeError):
            return "I switched VacuGlide to Script. I can't confirm its current source from Vector."
        recent = []
        for event in reversed(state.get("playback_events", [])):
            if event.get("kind") == "trial_started":
                break
            recent.append(event.get("kind"))
        if state.get("script_trial_seconds_remaining") is not None and state.get("mode") == "script":
            return "I switched VacuGlide from MFP to the script's speed and valve track. The timed run is still going."
        if "mfp_resumed" in recent:
            return ("I switched VacuGlide from MFP to the script's speed and valve track for thirty seconds. "
                    "Vector confirmed the return to MFP.")
        if "return_unavailable" in recent:
            return "VacuGlide ran the script, then paused because MFP had no live motion."
        if "trial_cancelled" in recent:
            return "VacuGlide switched to Script, and the timed return was cancelled."
        return "I switched VacuGlide to Script. I don't have a confirmed return to MFP yet."
    sensory = re.match(r"^(?:that|it|this|the (?:motion|movement)) (?:feels?|felt)\b", text)
    terms = re.search(r"\b(?:faster|quicker|slower|steadier|smoother|more intense|less intense|stronger|motion|movement|rhythm)\b", text)
    if sensory and terms and not re.search(r"\b(?:switch|change|make|set|stop|pause|please|can you|could you)\b", text):
        app._journal_event("vacuglide_sensation_feedback", {"reported_by_user": text})
        if re.search(r"\b(?:faster|quicker)\b", text) and "more intense" in text:
            return "You felt the faster movement as more intense. I'll keep that distinction in mind."
        return "I hear the difference you're feeling in the movement."
    return None


def suppress_unavailable_proposals(profile, text, parse_action):
    if not uses_vacuglide(profile):
        return text
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    kept = []
    for sentence in sentences:
        action = parse_action(sentence, vector_stopped=False)
        if not action or tool_available(profile, action[0]):
            kept.append(sentence)
    if len(kept) == len(sentences):
        return text
    return " ".join(part.strip() for part in kept if part.strip()) or "I'll leave the current settings as they are."


def publish_verified_reply(app, text):
    thread = app.director_thread
    previous = getattr(thread, "vacuglide_verified", False)
    thread.vacuglide_verified = True
    try:
        return app._publish_reply(text)
    finally:
        thread.vacuglide_verified = previous


def ground_vacuglide_reply(app, text):
    if getattr(app.director_thread, "vacuglide_verified", False):
        return text
    if text == getattr(app, "_vacuglide_verified_notice", None) and not getattr(app, "_vacuglide_feedback", None):
        app._vacuglide_verified_notice = None
        return text
    if not uses_vacuglide(app.profile):
        return text
    claim = re.compile(
        r"\b(?:i(?:['’]ve| have| am|['’]m)?\s+(?:just\s+|now\s+)?"
        r"(?:chang(?:e|ed|ing)|set(?:ting)?|lower(?:ed|ing)?|rais(?:e|ed|ing)|"
        r"adjust(?:ed|ing)?|reduc(?:e|ed|ing)|eas(?:e|ed|ing)|"
        r"increas(?:e|ed|ing)|decreas(?:e|ed|ing)|switch(?:ed|ing)?|paus(?:e|ed|ing)|"
        r"start(?:ed|ing)?|stop(?:ped|ping)?|bring(?:ing)?|brought))\b",
        re.I,
    )
    device = re.compile(r"\b(?:trim|gain|vacu\s*glide|vacuum glide|script mode|manual speed|mfp)\b", re.I)
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    kept = [part.strip() for part in parts if part.strip() and not (claim.search(part) and device.search(part))]
    if len(kept) == len(parts):
        return text
    return " ".join(kept) or "I don't have a confirmed VacuGlide change to report."
