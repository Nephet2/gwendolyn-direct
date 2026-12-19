# Gwendolyn Direct v0.51.3-alpha1

Restores rich, narrative-matched autonomous variety alongside **Vector 1A `v1.6.0-alpha113`**'s Unified Conductor, and closes the remaining no-Texture capability-grounding prompt gaps.

---

## What's New

### 1. Expanded Narrative-Matched Dynamic Conductor Palette
- `patches/dynamic_conductor.py` is no longer limited to `sequence | mode | texture | variation`.
- Gwendolyn can now autonomously choose across the full live semantic and event palette — **Top Focus** (Glans / Shaft / Lower Shaft / Root / Sweep), **Bottom Focus** (Prostate / Anal / Perineum / Sweep), **Primary Spatial** (Moving Focus / Depth Spread), **Variation** (Still / Subtle / Normal / Lively / Wild), **Texture**, **Symphony Mix**, **Prostate Harmony**, **Stroke Shaping (`l0_shaping`)**, **Pulse Feel** (Restless + Duty Cycle), **Temporary Tempo**, **Curated Events**, and **Ceiling Passages** — filtering out active/no-op values and rotating across dimensions to match the active narrative theme and arc stage.

### 2. Axis-Aware Activity Auto-Switch Co-Pilot
- Instead of stretching Gwendolyn's autonomous review interval to 240 seconds whenever Vector's Activity Auto-Switch is enabled, Gwendolyn now reads which axes Vector's active rules control (`activity_rule_owned_axes()`) and only yields those specific axes.
- All remaining dimensions stay active on a responsive co-pilot cadence (`activity_rules_copilot_seconds`, default 75 s) so Vector handles scene-boundary switches while Gwendolyn adds complementary, narrative-driven variety.

### 3. Smarter Auto-Plan Event Sharing
- Reduced `TIMELINE_EVENT_YIELD_SECONDS` in `patches/vector_lookahead.py` from **45 s** to **18 s** (configurable via `timeline_event_yield_seconds`).
- Clamped Gwendolyn's autonomous event durations to finish cleanly before the next scheduled Auto-Plan event (`next_event_in_seconds - 4 s`), allowing her to weave announced sensory/narrative effects into the open windows between Auto-Plan accents.

### 4. Consistent Capability Grounding & Symphony Mix / Focus Fallback
- When Vector reports no captured Texture or Variation profiles (`available: []`), `director_control_context()` now explicitly exposes `unavailable_categories` and adds a matching fallback instruction directing Gwendolyn to Symphony Mix, Prostate Harmony, and Focus.
- `patches/vector_variety.py` (`note()`) now switches to `NOTE_NO_TEXTURE` when `texture.available == []`, eliminating contradictory nudges toward unavailable Texture profiles.

---

## Compatibility
- Recommended with **Vector 1A `v1.6.0-alpha113`** (compatible with `v1.6.0-alpha110+`).
