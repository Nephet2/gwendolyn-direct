# Gwendolyn Studio — User Guide & AI Setup Notes

**Gwendolyn Studio** (`GWENDOLYN_STUDIO.bat`) is the single front door for **Gwendolyn Direct**. It opens instantaneously with **zero VRAM required** so you can cast characters, write or import scenarios, tune session features, and launch cleanly — without juggling four separate editors or touching raw JSON.

---

## Quick Start for New Users (4 Tabs, Left to Right)

Double-click **`GWENDOLYN_STUDIO.bat`** after running `SETUP_GWENDOLYN.bat` once.

### Tab 1 — `1. Persona & Cast` *(Who is speaking & how they sound)*
- **Dual-Voice Mode:** Choose `Alternate + Bounce` (two voices working as co-conspirators), `Eleanor + Chime-in`, `Alternate Only`, or `Off` (single voice).
- **Protagonist 1 + Voice 1** & **Protagonist 2 + Voice 2:** Pick any built-in character sheet (including the detailed **Eleanor — Posh British Accomplice** and **Gwendolyn — Dark & Composed Conductor** sheets) or any imported **SillyTavern Character Card (`.png` / `.json`)**.
  - Want more voices? Drop any `24 kHz mono WAV` reference clip into the `voices/` folder and click `↻` — it appears automatically in both Voice 1 and Voice 2 dropdowns.
- **Character Sheet Editor:** Click **`Import SillyTavern Card…`** to import V1/V2/V3 `.png` or `.json` cards (HTML/JanitorAI markup is scrubbed automatically), or edit/duplicate any character sheet offline.

### Tab 2 — `2. Scenario & Arc` *(What happens during the session)*
- Pick any built-in 4-act Scenario Pack (including the 3 Dual-Voice arcs: *Velvet & Iron*, *The Velvet Salon*, *Trial of Composure*), or click **`+ New`** / **`Clone`** to write your own.
- **Simple Scenario Mode:** Tick **`Simple Scenario only — leave Acts 1–4 blank`** if you just want to enter a Title + Premise and let the characters improvise the pacing organically.
- **Need inspiration?** Click **`Copy AI Arc Prompt`** and paste it into ChatGPT, Claude, or Gemini to generate a ready-to-import `.json` 4-act scenario.
- Whichever Scenario is selected in Tab 2 automatically becomes your active Scenario for Launch.

### Tab 3 — `3. Session Features` *(Tone, POV, unpredictability & hardware)*
- **Master Narration Density:** `Quiet` / `Balanced` / `High` / `Continuous`.
- **Narrative POV:** Control whether she speaks strictly in `1st Person (Direct)`, `Playful Mix`, `3rd Person (Narrator)`, or `Overheard Conspiracy` (where two voices occasionally compare notes about you in the third person).
- **Personality Drift (Twists):** `Off` / `Subtle` / `Dynamic` / `Wild` — periodically injects a temporary 2–3 turn shift (*Darker*, *More Assertive*, *More Explicit*, *Less Kind*, *Velvet Fake-Out*, *Mock Interrogation*, *Clinical Fascination*, *Conspiratorial Aside*) so no two sessions feel scripted.
- **Voice Exemplars & Packs (`voice_exemplars.json` / `voice_exemplars_full_on.json`):** Choose `Dynamic (Heated turns)`, `Always On (From Turn 1)`, or `Off`, and pick between **`Velvet (Default)`** and opt-in **`Full On (Explicit / Hypnotic)`**. Rotates dramatic beats, `Command / Teasing Question / Sensory Reaction` narration seeds, and spoken cadence samples at Depth-2. Click **`Edit Exemplars JSON`** to customize (hot-reloads live).
- **Depth-2 Author's Note, Anti-Slop & Lorebook (`lorebook.json`):** Injected 2 turns from the bottom of chat history where 12B local models obey steering most strongly. Click **`Edit lorebook.json`** to customize keyword-triggered continuity notes (also hot-reloads live).
- **Prompt Diet (Faster 12B Turns & KV-Cache):** Keeps the top system prompt static for `llama-server` KV-cache reuse, windows older spoken history, compacts video foresight blocks, and caps wasted spoken token generation.
- **Real-Time Transparent Caption Overlay (`overlay_captions.json`):** Opt-in click-through transparent desktop overlay that flashes short visual cues synced to Civet transitions, Vector events, and heated spoken turns (zero VRAM, never steals focus).
- **Real-Time Binaural Audio Bed (Headphones):** Opt-in gentle stereo binaural sine bed that smoothly glides from relaxed Alpha (10 Hz) in Warm-Up down to deep Theta (5.5 Hz) during Edge/Denial.
- **Video Vision (Pre-Analysed MPC-HC Sync):** Opt-in zero-VRAM companion that reads pre-analysed 4-second video timelines (`tools/analyse_video.py` → `vision-cache/`) and weaves live on-screen visuals + upcoming beats into Gwendolyn's narration during MPC-HC playback. See `docs/VIDEO_VISION_SETUP.md`.
- **Dark Mode (Main Live Gwendolyn Window):** Applies Gwendolyn Studio's dark slate theme to the main live Gwendolyn window (also toggleable live inside Session Features).
- **TTS Voice Backend & Civet Sensor Mode:** Choose `kokoro`, `chatterbox`, `f5`, or `voicestudio`, and `Clench` or `Balloon (Swell)`.
- Click **`Save Session Features`** — writes to `config.json` and pushes live if Gwendolyn is already running.

### Tab 4 — `4. Launch` *(Status check, Civet calibration & Go)*
- **Live Status Pills:** Shows real-time health for **Vector 1A**, **MFP UDP**, **Civet kPa**, and **Gwendolyn**.
- **Summary Strip:** Confirms your Cast, Scenario, and Narration Density from Tabs 1–3 at a glance (with `Edit Cast` / `Edit Scenario` jump buttons).
- **One-click actions:**
  1. **`▶ Launch Gwendolyn Direct`** — saves your latest Studio settings and starts `START_GWENDOLYN_VECTOR.bat`.
  2. **`Calibrate Civet (CivLOW = Resting kPa)`** — connects Civet via Vector, sets `CivLOW` to live resting pressure, enables Primary + Prostate curves, and turns on Auto 20s Mode + Denial Arc.
  3. **`Apply Arc & Start Listening`** — pushes your selected Scenario, Dual-Voice mode, and Narration Density to live Gwendolyn and arms the microphone.
- **`Open Vector /hud`** (top-right) opens Vector's 4-tab browser/Quest 3 Control HUD.

---

## Notes for an LLM Helping a User Set Up Gwendolyn Direct

> **For Users:** If you get stuck during setup, copy the prompt below (or click **`Copy AI Setup Prompt`** inside Gwendolyn Studio's top bar) and paste it into ChatGPT, Claude, Gemini, or your local coding agent alongside any error message.

### Architecture & Key Facts (LLM Reference)
- **Full Stack Order (4 local services on Windows):**
  1. **MultiFunPlayer (MFP)** — plays media/funscripts and sends T-Code over UDP to Vector 1A.
  2. **ReStim (Primary + optional Prostate)** — receives processed T-Code from Vector 1A.
  3. **Vector 1A** (`http://127.0.0.1:11436`) — runs the real-time signal engine, Director HTTP API (`/v1/state`, `/v1/action`, `/v1/pressure/*`, `/v1/semantic/civet-mode`), and built-in 4-tab VR/Browser HUD (`/hud`).
  4. **Gwendolyn Direct** (this repo) — local voice-and-text AI Director connecting to:
     - **LLM server:** OpenAI-compatible `llama-server` on `http://127.0.0.1:8091/v1` (recommended: **Gemma 4 12B StyleTune Q4_K_M**; non-tool-trained RP models are also supported via `patches/dual_voice.py`'s inline JSON-to-tool promoter).
     - **TTS server:** Kokoro (`:8770`), Chatterbox (`:8771`), F5 (`:8765`), or VoiceStudio (`:3900`).
     - **Local Control Bridge:** `http://127.0.0.1:18789` (`/state`, `/action`) used by Gwendolyn Studio and Vector's `/hud`.
- **Key Files in This Repo:**
  - `GWENDOLYN_STUDIO.bat` / `gwendolyn_studio.py` — 4-tab offline Studio & Launcher (no LLM/VRAM needed to open).
  - `SETUP_GWENDOLYN.bat` — creates `.venv` and copies `*.example.json` to local `config.json`, `director_profile.json`, `director_voices.json`, `private_lexicon.json`.
  - `CHECK_SETUP.bat` / `check_setup.py` — read-only diagnostic check for Python, `.venv`, Vector API, LLM server, and TTS server.
  - `START_GWENDOLYN_VECTOR.bat` / `START_GWENDOLYN_VECTOR_CONSOLE.bat` — launches live Gwendolyn Direct (use `_CONSOLE` to see tracebacks).
  - `gwendolyn_vector.py` — entrypoint that installs all patches from `patches/`.
  - `patches/persona_presets.py`, `patches/scenarios.py`, `patches/dual_voice.py`, `patches/authors_note.py`, `patches/prompt_diet.py`, `patches/caption_overlay.py`, `patches/binaural_bed.py`, `patches/civet_modes.py`, `patches/narration_density.py` — core Director features.
  - `voice_exemplars.json`, `voice_exemplars_full_on.json`, `overlay_captions.json` & `lorebook.json` — user-editable cadence exemplars, overlay flashes, and keyword continuity lorebook (all hot-reload live).
- **Top 5 Common New-User Issues & Fixes:**
  1. **"Gwendolyn says connected to Vector, but can't call tools":**
     - In Vector 1A → **Director** settings, ensure **Director API** is enabled AND **Allow Director Effects / Autonomous Control** is unlocked (not locked in Observer-only mode).
     - Ensure the LLM server (`llama-server`) was started with `--jinja` so Gemma tool calls parse cleanly. If using a non-tool-trained RP model, `patches/dual_voice.py` automatically promotes leaked `{ "action": "vector_..." }` JSON blocks into real tool calls.
  2. **No voice output:** Run `START_KOKORO.bat` (or check `tts_backend` and port in `config.json` / Studio Tab 3) and verify `tts_enabled` is `true`.
  3. **Model server unreachable (`127.0.0.1:8091`):** Run `START_MODEL.bat` and wait for `llama-server` to finish loading the GGUF model (~10 GB VRAM for 12B Q4_K_M).
  4. **Civet not calibrating:** Ensure Civet is in Bluetooth advertising mode (5 clicks on back button), Vector 1A is online, then click **Calibrate Civet** in Studio Tab 4.
  5. **Python / venv errors:** Re-run `SETUP_GWENDOLYN.bat` using 64-bit Python 3.11 or 3.12 on Windows 10/11, then run `CHECK_SETUP.bat` and paste its output to your LLM helper.
