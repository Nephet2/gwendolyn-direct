# Gwendolyn Direct v0.51.5-alpha1

High-priority safety and reliability release addressing retrospective verification guard enforcement, proposal-capture accuracy, unavailable semantic profile blocking, and autonomous generated-motion reassessment.

---

## What's Fixed

### 1. Safety: Read-Only & Retrospective Verification Enforced at Every Boundary
- Expanded `READ_ONLY_PROHIBITION_RE` to recognize retrospective verification questions (*"Did you actually execute..."*, *"Verify against..."*, *"Earlier you told me..."*, *"execution records"*, *"action ledger"*).
- `select_tools_for_turn()` now immediately returns `[]` for read-only and verification prompts so mutating tools are never exposed to the LLM.
- Added a final execution-boundary guard (`_turn_read_only`) inside `_execute_tool()` that hard-blocks any mutating tool call during a read-only or verification turn.

### 2. Proposal Capture Accuracy
- Tightened the stroke-range parser in `direct_vector_action()` to require explicit stroke-range phrasing and exclude waveform descriptions (`sine-wave`, `triangle-wave`, `sawtooth`, `waveform`), preventing waveform proposals from being misparsed as `vector_adjust_stroke_range`.

### 3. Autonomous Generated Motion Starvation (`review_due: true`)
- Decoupled generated-motion reassessment from `vector_autonomous_decision_count` parity: whenever Vector reports `generated_motion.review_due == True`, Gwendolyn now immediately reassesses and applies a new motion plan rather than stalling on unsuccessful semantic turns.

### 4. Hard-Block Unavailable Semantic Profiles
- Added `_semantic_choice_available()` and enforced it in `_execute_tool()`, `_capture_conversational_proposal()`, and `_run_proactive_proposal()`, preventing uncaptured Texture, Variation, or Symphony Mix labels from being proposed or executed when Vector advertises an empty or restricted `available` list.

### 5. Note on `Neutral` vs. `Stop`
- In Vector 1A, **Neutral** intentionally holds at neutral while preserving the active generated-motion session so **Resume** continues cleanly; **Stop** zeros output and returns motion source to `authored_tcode`.

---

## Verification
- Added regression tests in `test_vector_patches.py` covering retrospective verification blocking at all boundaries, waveform vs. stroke-range parsing, and unavailable-profile blocking at `_execute_tool()`.
