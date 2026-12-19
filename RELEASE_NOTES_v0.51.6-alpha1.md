# Gwendolyn Direct v0.51.6-alpha1

Major reliability, autonomy-respect, and deterministic diagnostics release based on end-to-end integration testing.

---

## What's Fixed

### 1. Critical — Deterministic Recovery Infinite Loop Fixed
- `_deterministic_recovery_action()` now filters candidates against Vector's advertised `capabilities.commands.semantic.*.available` (skipping uncaptured baseline Texture/Variation profiles) and enforces a 180 s cooldown on failed candidates.
- `_execute_due_recovery()` resets `intervention_count = 0` when no valid recovery candidate exists (so autonomous planning is never blocked) and applies a 60 s snooze without repeating failure notifications.
- `_state_arc_context()` now reports the actual configured baseline (`self._baseline_summary()`) instead of hardcoded `"Normal texture, Normal variation"`.

### 2. Suggestive Autonomy Protection (`"Surprise me with an idea."`)
- `_delegated_surprise_action()` and its wrapper in `patches/vector_harmony.py` now respect Suggestive mode and idea/suggestion phrasing (*"surprise me with an idea"*, *"surprise me with a suggestion"*, *"what would you suggest"*), never executing directly unless Delegated autonomy is active or execution is explicitly requested.
- Candidates are also filtered through `_semantic_choice_available()`.

### 3. `motion_source.review_due` State Key & Startup Race Fixes
- `compact_state()` now preserves `motion_source`, and `_run_proactive_proposal()` reads `motion_source.review_due` (with fallback to `generated_motion.review_due`) so overdue motion plans always trigger reassessment even when `vector_autonomous_decision_count` is odd.
- `_handle_vector_autonomous_command()` now advances `proactive_snooze_until` before designing the initial motion plan and arms `vector_autonomous_active` only after the initial plan succeeds, eliminating duplicate overlapping `vector-motion-json` requests on startup.

### 4. Proposal Capture Hardening
- `_capture_conversational_proposal()` is completely disabled on read-only turns (`_turn_read_only == True`).
- Tightened `direct_vector_action()`'s custom-event context so casual words like `"tease"` inside tempo or harmony prose no longer misparse as `vector_trigger_event {'event': 'mcb_tease'}`.

### 5. Deterministic Factual Diagnostic Mode & Session Execution History
- Added `session_execution_history` tracking every verified non-noop Vector command across the session.
- Added `_deterministic_diagnostic_reply()` for read-only factual queries about available profiles, session execution history (*"Have you changed anything in Vector since we started talking?"*), and live Vector state / ReStim connections / `motion_source.review_due`, returning verified API & ledger data directly without creative rewriting or truncation.
- Expanded `READ_ONLY_PROHIBITION_RE` to cover past participles (*"Have you changed/executed/applied..."*).

---

## Verification
- Added regression tests in `test_vector_patches.py` covering Suggestive-mode surprise protection, unavailable-baseline recovery completion, `motion_source.review_due`, read-only proposal suppression, `mcb_tease` false-positive prevention, and deterministic diagnostic/history replies (**16/16 tests pass**).
