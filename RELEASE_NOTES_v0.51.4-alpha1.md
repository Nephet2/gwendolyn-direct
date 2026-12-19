# Gwendolyn Direct v0.51.4-alpha1

Follow-up polish release to `v0.51.3-alpha1` fixing autonomous verification for Stroke Shaping and Pulse Feel, smoothing co-pilot pacing, stripping VacuGlide metadata in Electrodes-only sessions, and preventing accidental mouse-wheel dropdown changes in Director Setup.

---

## What's Fixed

1. **Stroke Shaping & Pulse Feel autonomous verification & narration**
   - Fixed `dynamic_conductor.py` to send `{'l0_shaping': <mode>, 'strength': 'gentle'|'medium'|'strong'}` matching `vector_shaping.py`.
   - Added `_verified_control` handling for `vector_set_pulse_feel` and `vector_set_l0_shaping` so verified autonomous changes always speak their in-character narrative explanation and never produce false *"I requested a change, but couldn't verify that it took effect"* replies.
2. **Smoother autonomous pacing**
   - Raised the default Activity Auto-Switch co-pilot interval (`activity_rules_copilot_seconds`) from 75 s to **150 s**, added a **45 s** spacing buffer after intensity/overlay moves (`dynamic_conductor_overlay_gap_seconds`), and updated `_variety_last_change_at` on every conductor change so `vector_variety` doesn't stack redundant check-ins on top.
3. **No VacuGlide context leakage in Electrodes-only sessions**
   - `compact_state()` now strips top-level `vacuglide` and `capabilities.commands.vacuglide` whenever `session_hardware` is not a VacuGlide configuration.
4. **Prevent accidental mouse-wheel dropdown changes**
   - Mouse-wheel scrolling over closed `TCombobox` dropdowns (such as `session_hardware` in Director Setup) now scrolls the enclosing panel instead of silently changing the selected value.
