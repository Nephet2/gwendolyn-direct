# Gwendolyn Direct v0.51.0-alpha1

A major usability, tone, and coordination update for Gwendolyn Direct alongside **Vector 1A `v1.6.0-alpha112`**.

## What's New

### 1. Official Text-Only Mode (`tts_enabled: false`)
- New **"Enable TTS voice output (uncheck for text-only mode)"** checkbox in **Director Setup** (and `"tts_enabled": false` in `config.json`).
- Cleanly skips TTS autostart, skips the 60-second startup wait, marks TTS as `Text-only (TTS off)`, and still executes all announced Vector commands with zero Kokoro/TTS errors.

### 2. One-Click LLM Backend Presets + Model Auto-Detector
- New **LLM backend** picker in **Director Setup**: **LM Studio (local :1234)**, **Ollama (local :11434)**, **llama.cpp / llama-server (:8091)**, or **Custom**.
- Click **Detect model** to query `/v1/models` or `/api/tags` and auto-fill the loaded model name, then **Save LLM**.

### 3. Selectable Temperament Presets & Expanded Anti-Repeat Stock Lines
- Choose how Gwendolyn connects in **Director Setup → Temperament** (applies live):
  - **Warm & Intimate** — close, affectionate, unhurried, emotionally present.
  - **Playful & Witty** — light, teasing, amused, conversational.
  - **Composed & Commanding** — assured, poised, measured (classic Gwendolyn).
  - **Strict & Distant** — cool, crisp, demanding, minimal warmth.
- Shapes both the system prompt and expanded anti-repeat stock pools (arming lines, intensity breathers, baseline returns, and post-closure farewells).

### 4. Unified Conductor Coordination (for Vector 1A `v111`/`v112`)
- Autonomous effects automatically yield to Vector's scheduled/auto-planned timeline events and exclude clashing recipes during peaks/calms.
- Autonomous intensity moves respect funscript lulls, peaks, and pre-peak contrast windows, and inject scene-feel + counterpoint cues into narration.
- Voice-before-beat lead-ins foreshadow upcoming planned peak/build events cleanly.

### 5. Pre-Flight Health Strip, Quickstart Guide & Automated CI
- Top-of-window **Pre-Flight** strip with plain-English fix hints (offline LLM, offline Vector, uncaptured Texture profiles, offline TTS).
- Added [QUICKSTART_VECTOR_LMSTUDIO.md](QUICKSTART_VECTOR_LMSTUDIO.md) covering 8 GB / 16 GB / 24 GB local LLM recommendations, LM Studio setup, Text-Only startup, and capturing Vector Texture profiles.
- Added GitHub Actions CI (`.github/workflows/ci.yml`) running `compileall`, `pyflakes` undefined-name lint, `test_core.py`, and all unit/smoke tests on every push.
- Ported Breeze `409 Conflict` retry and post-closure repeat-shutdown guard.
