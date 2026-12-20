# Gwendolyn Direct v0.52.2-alpha1 — Named Persona & Brief Presets, Offline Editor & Zero-PII Flight Recorder

`v0.52.2-alpha1` adds **Named Persona & Brief Presets** (with 8 matching starter packs and a standalone **Offline Editor** so you can tinker without waking your local LLM), a **Zero-PII Flight Recorder & Invariant Auditor**, and smoother baseline-recovery pacing.

---

## What's New

### 1. Named Persona & Brief Presets + Standalone Offline Editor (`patches/persona_presets.py`, `persona_preset_editor.py`, `EDIT_PERSONA_PRESETS.bat`)
- Bundles all 6 character/narrative fields of `director_profile.json` (`character_description`, `roleplay_description`, `director_role`, `conversation_style`, `persistent_narrative_preferences`, `session_brief`, plus optional `opening_line`) into named `.json` presets under `persona_presets/`.
- **8 Internally Consistent Starter Packs** matched 1-to-1 with all 8 Temperaments & Scenario Packs (*Warm & Intimate / After Hours*, *Playful & Witty / Velvet Tease*, *Composed & Commanding / Quiet Study*, *Strict & Distant / Iron & Velvet*, *Sensual & Hypnotic / Deep Focus*, *Clinical & Curious / Calibration Lab*, *Tender & Firm / Guiding Hand*, *Poetic & Dramatic / Midnight Overture*).
- **Standalone Offline Editor:** Run `EDIT_PERSONA_PRESETS.bat` (or `python persona_preset_editor.py`) to browse, create, duplicate, snapshot, import/export, and activate presets directly into `director_profile.json` without starting Ollama/LM Studio, TTS, or Vector.
- **Opt-in Auto-Load with Tone & Scenario:** New **Persona & Brief Presets** card in **Session Features** with an optional checkbox to auto-load the matching Persona Preset whenever you switch Temperament or Scenario Pack (keeping hardware/electrode/baseline settings untouched).

### 2. Zero-PII Flight Recorder & Invariant Auditor (`patches/flight_recorder.py`, `test_flight_recorder.py`)
- Records strictly structural per-turn telemetry to `run/flight_recorder.jsonl` — **zero user prose, zero assistant prose, zero media filenames, zero PII**.
- Runs **11 deterministic invariant checks** (read-only safety boundaries, stuck recovery loops, repeated unavailable profile attempts, prompt budget ceiling, latency spikes, unhandled `review_due`, and non-Latin tool routing).
- Adds a **Flight Recorder & Overseer Audit (Zero-PII)** card in **Session Features** with **Run Audit**, **Export Sanitized Digest…**, and **Clear Log**, plus a 36-scenario **Automated Edge-Case Matrix** in `test_flight_recorder.py`.

### 3. Smoother Recovery Pacing & Richer Baseline-Return Voice (`gwendolyn_direct.py`, `patches/temperament.py`, `patches/dynamic_conductor.py`)
- Expanded **Changes before recovery** options to `2–4`, `4–6`, **`6–8` (new default)**, `8–12`, and `Rare (12+ changes)`.
- Expanded anti-repeat `red_end` baseline-return pools to **8–10 lines** per Temperament across all 8 Temperaments, and wired `_execute_due_recovery()` to draw from them instead of repeating a canned technical confirmation.
- Prevented autonomous `dynamic_conductor` runs from piling `intervention_count` past `intervention_target`.

---

## Verification & Compatibility
- `test_core.py` (all static assertions) + **32/32** unit & smoke tests pass (`test_flight_recorder.py`, `test_temperament.py`, `test_vector_patches.py`, `test_public_build.py`, `test_restim_sensor_bridge.py`, `test_vector_heart_tempo.py`).
- Recommended with **Vector 1A `v1.6.0-alpha114`**.
