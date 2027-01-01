"""Rotate live dual-ReStim semantic controls during an explicitly armed session."""
from collections import deque
from random import Random
from time import monotonic

from vector_capabilities import allowed, FULL


CONTROLS = {
    "texture": ("vector_set_texture", "texture"),
    "symphony_mix": ("vector_set_symphony_mix", "symphony mix"),
    "bottom_focus": ("vector_set_bottom_focus", "bottom spatial"),
    "primary_spatial": ("vector_set_primary_spatial", "primary spatial"),
    "variation": ("vector_set_variation", "variation"),
    "top_focus": ("vector_set_top_focus", "top spatial"),
}
PRIMARY_LABELS = {
    "top_moving_focus": "Moving Focus",
    "top_depth_spread": "Depth Spread",
    "top_split_stroke_cascade": "Split-Stroke Cascade",
}


def semantic_value(state, key):
    value = (state.get("semantic") or {}).get(key)
    return value.get("id") if isinstance(value, dict) else value


def choices_for(state, key):
    advertised = (((state.get("capabilities") or {}).get("commands") or {}).get("semantic") or {}).get(key)
    if key == "primary_spatial":
        return [value for value in (advertised or ()) if value in PRIMARY_LABELS]
    if isinstance(advertised, dict):
        return advertised.get("conducted_available" if key == "texture" else "available", [])
    return []


def describe(key, value):
    return f"{CONTROLS[key][1]} to {PRIMARY_LABELS.get(value, value)}"


def narrative_reason(core):
    stage = core._narrative_arc_stage()
    if stage == "opening":
        return "I want to introduce a little contrast without giving away where we're headed."
    if stage in ("denouement", "late-session"):
        return "I want to give this part of the story a clear ending."
    arc = core.narrative_arc_template
    if arc == "Challenge / relief":
        if stage in ("escalation", "culmination"):
            return "I want the next beat to feel more decisive before we give it room to breathe."
        return "A little contrast here will give the next quiet moment more weight."
    return {
        "Slow burn": "I want the next turn to arrive gradually.",
        "Deceptive calm": "I want a hint that the calm has more going on underneath.",
        "Escalating control": "I want the next beat to feel more deliberate.",
        "Contrast / restraint": "I want one clear contrast before we settle again.",
    }.get(arc, "I want to give this part of the story a different character.")


class Rotation:
    def __init__(self, clock=monotonic, rng=None):
        self.clock = clock
        self.rng = rng or Random()
        self.ring = deque(CONTROLS)
        self.history = {}
        self.due = clock() + self.rng.uniform(60, 180)
        self.pending = None
        self.beats = 0

    def plan(self, state, profile):
        changes = []
        target_count = 1 if self.beats % 2 == 0 else 2
        for _ in CONTROLS:
            key = self.ring[0]
            self.ring.rotate(-1)
            action, _ = CONTROLS[key]
            if not allowed(profile, action):
                continue
            current = semantic_value(state, key)
            usable = [v for v in choices_for(state, key) if v != current]
            if not usable:
                continue
            fresh = [v for v in usable if v != self.history.get(key)]
            changes.append((key, current, self.rng.choice(fresh or usable)))
            if len(changes) == target_count:
                break
        if changes:
            self.beats += 1
        return changes

    def reschedule(self):
        self.due = self.clock() + self.rng.uniform(60, 180)


def dual_connected(state):
    restim = state.get("restim") or {}
    return bool(restim.get("primary_connected") and restim.get("prostate_connected"))


def eligible(core, state):
    return (core.vector_autonomous_active and not core.vector_autonomous_held and not core.recording
            and core.current_state == "READY" and not core.proactive_inflight
            and not core._awaiting_vector_proposal_reply()
            and not any(getattr(core, key, False) for key in
                        ("modulation_active", "modulation_pending", "modulation_held", "session_finish_stage"))
            and state.get("running") and state.get("output_enabled") and dual_connected(state))


def speak(core, text, timings):
    core.history.append({"role": "assistant", "content": text})
    core.trim_history()
    core.continuity_assistant(text)
    core.emit("assistant", text)
    core.enqueue_voice(text, timings(), voice_id=core.next_voice_tx("DUAL-RESTIM"))


def conduct_tick(core, timings):
    """Return true when the armed dual-ReStim session owns the proactive tick."""
    if (not getattr(core, "vector_autonomous_active", False)
            or core.profile.get("session_hardware", "Electrodes") != "Electrodes"
            or core.profile.get("vector_control_profile", FULL) != FULL):
        core._dual_restim_rotation = None
        return False
    rotation = getattr(core, "_dual_restim_rotation", None)
    if core._awaiting_vector_proposal_reply():
        if rotation is not None:
            rotation.pending = None
            # Give the reply room before resuming automatic changes, even if overdue.
            rotation.due = max(rotation.due, rotation.clock() + 15)
        return True
    try:
        state = core.vector_get("/v1/state", timeout=1)
    except (OSError, ValueError, RuntimeError):
        return rotation is not None
    if not dual_connected(state):
        if rotation is not None:
            rotation.pending = None
        return rotation is not None
    if rotation is None:
        rotation = core._dual_restim_rotation = Rotation()
    if not eligible(core, state):
        if getattr(core, "vector_autonomous_held", False) or not state.get("running"):
            rotation.pending = None
            rotation.reschedule()
        return True
    now = rotation.clock()
    if rotation.pending is None:
        if now < rotation.due or now < getattr(core, "proactive_snooze_until", 0):
            return True
        changes = rotation.plan(state, core.profile)
        rotation.reschedule()
        if changes:
            generation = core.current_voice_generation()
            rotation.pending = (now + 3, generation, changes)
            change = " and ".join(describe(key, chosen) for key, _, chosen in changes)
            speak(core, f"I'll change {change}. {narrative_reason(core)}", timings)
        return True
    ready_at, generation, changes = rotation.pending
    if core.current_voice_generation() != generation:
        rotation.pending = None
        return True
    if now < ready_at:
        return True
    rotation.pending = None
    # Recheck before each write so a manual change or hold wins over a queued step.
    failures = []
    skipped = []
    for key, before, chosen in changes:
        try:
            state = core.vector_get("/v1/state", timeout=1)
            if not eligible(core, state) or core.current_voice_generation() != generation:
                break
            current = semantic_value(state, key)
            action, label = CONTROLS[key]
            if current != before or chosen not in choices_for(state, key):
                if current != chosen:
                    skipped.append(label)
                continue
            result = core.execute_tool(action, {key: chosen})
            state = core.vector_get("/v1/state", timeout=1)
            if result.get("ok") and semantic_value(state, key) == chosen:
                rotation.history[key] = chosen
                core._journal_event("dual_restim_change_verified", {"control": key, "value": chosen})
            else:
                failures.append(label)
        except (OSError, ValueError, RuntimeError):
            failures.append(CONTROLS[key][1])
    if core.current_voice_generation() == generation and not core.recording:
        messages = []
        if failures:
            messages.append("I couldn't confirm the " + " and ".join(failures) + " change.")
        if skipped:
            messages.append("I left " + " and ".join(skipped) + " unchanged.")
        if messages:
            speak(core, " ".join(messages), timings)
    return True
