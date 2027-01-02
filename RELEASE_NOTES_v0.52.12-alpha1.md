# Release Notes — Gwendolyn Direct v0.52.12-alpha1

**Native DG-Lab Coyote 3.0 Conduction (Vector-Coyote), Direct Civet Overlay Hook, Viewer-vs-Actor Vision Framing & Anti-Clipping Speech Polish**

---

## Highlights

### 1. Native DG-Lab Coyote 3.0 Support via `Vector-Coyote` (`patches/coyote_conductor.py` + Studio Tab 3)
* **Where to get Vector-Coyote (Standalone Windows BLE, Zero Phone / Zero Restim Needed):**
  * Download the latest Windows release ZIP from: **https://github.com/Nephet2/vector-coyote/releases** (pair with **`v0.3.1-alpha1`** or newer).
  * Extract it anywhere, run `CHECK_SETUP.bat` once (installs `bleak`), and launch `START_VECTOR_COYOTE.bat`.
* **How to select it in Gwendolyn Studio:**
  1. Open **Gwendolyn Studio → Tab 3 (`3. Session Features`)**.
  2. Set **`Stim Backend`** to **`Vector-Coyote 3.0 (BLE)`** (saves automatically, or click **Save Session Features**).
  3. Launch **Vector-Coyote 3.0** (connect your Coyote 3.0 BLE, calibrate your **Calib: Power** Min–Max caps, tick **`Lock Limits`**, click **`Start Output`**, and raise Master gently from `0%`), then launch **Gwendolyn Direct**.
* **What Gwendolyn does automatically on Coyote 3.0:**
  * Auto-detects `backend == "coyote_v3"` on `http://127.0.0.1:11436/v1/state` (zero effect when using standard Restim Vector 1A!).
  * Proactively evolves Coyote's **Darling V3.6 Scenes**, **Channel A/B Harmony**, **40 Hz Textures**, **Curated Events**, and **A.M./F.M. modulation** — owning every shift naturally in first person while strictly respecting your locked hardware ceilings.
  * Responds immediately to direct voice requests (*"vary the variety"*, *"switch to Rough Thump"*, *"Denial Drop"*, *"Milking"*, *"Afterglow"*, etc.).

### 2. Direct Civet Transition Overlay Hook (`patches/caption_overlay.py`, `patches/civet_modes.py`)
* Flashes the desktop transparent overlay (and `/stage`) **immediately** whenever Civet transitions to `denial` (or trips `civhigh`), `escalate`, or `deescalate` — independent of Gwendolyn's 85 s voice cooldown or what words she chooses.

### 3. Viewer-vs-Actor Video Vision Framing (`patches/video_vision.py`)
* Explicitly tells Gwendolyn that `ON SCREEN RIGHT NOW` is a **video playing on screen to heighten the user's arousal** and that the user is the **viewer watching it (not a performer inside the video)** — keeping her commentary grounded and natural without confusing on-screen actors with the user.

### 4. Anti-Clipping Spoken Replies & Studio Layout Polish (`patches/prompt_diet.py`, `patches/speech_text.py`, `gwendolyn_studio.py`)
* Raised `prompt_diet.py` spoken token headroom (`220 → 280` narration, `160 → 210` bounce/event, `360 → 420` longer asks) and added a graceful sentence-boundary safety net in `speech_text.for_speech` so TTS never speaks a clipped mid-sentence fragment.
* Increased Gwendolyn Studio's default height (`1140×880`) so the **Save Session Features** button in Tab 3 is never cut off.

---

## Notes for Your Personal LLM Assistant (Copy & Paste for Setup / Troubleshooting)

> **For Users:** Copy and paste the block below into Claude, ChatGPT, or Gemini alongside any setup question or `CHECK_SETUP.bat` output:

```text
I am setting up Gwendolyn Direct v0.52.12-alpha1 on Windows.
Please guide me step by step using this exact stack:

1. Supported Stim Backends (both run their Director API on http://127.0.0.1:11436):
   - Option A (ReStim / FOC-Stim): Vector 1A v1.6.0-alpha121 (https://github.com/Nephet2/restim-vector-live/releases)
   - Option B (DG-Lab Coyote 3.0, zero phone): Vector-Coyote v0.3.1-alpha1 (https://github.com/Nephet2/vector-coyote/releases)
   - Select your backend in Gwendolyn Studio -> Tab 3 -> "Stim Backend" ("Restim Vector 1A (ReStim)" or "Vector-Coyote 3.0 (BLE)").

2. Other Services & Default Local Ports:
   - LLM Server: OpenAI-compatible llama-server on http://127.0.0.1:8091/v1 (recommended: Gemma 4 12B StyleTune Q4_K_M with --jinja).
   - TTS Server: Kokoro (:8770), Chatterbox (:8771), F5 (:8765), or VoiceStudio (:3900).
   - MPC-HC (for Video Vision, Audio-Trance & Vector-Coyote script sync): View -> Options -> Player -> Web Interface on port 13579 (localhost only).
   - Gwendolyn Studio: launch GWENDOLYN_STUDIO.bat (4 tabs, zero VRAM until Launch).

3. Coyote 3.0 Quick Flow:
   - Close the DG-Lab phone app so Windows BLE can see Coyote 3.0 ("47L121000") and optional Civet ("47L124000").
   - Launch Vector-Coyote (START_VECTOR_COYOTE.bat), connect BLE, set Channel A & B "Calib: Power" Min-Max caps, tick "Lock Limits", click "Start Output", and raise Master gently from 0%.
   - Launch Gwendolyn Direct — she auto-detects Coyote 3.0 on :11436 and conducts Scenes, Harmony, Textures, Presets, and Curated Events inside your locked ceilings.

Here is my question / error output:
[PASTE YOUR QUESTION OR OUTPUT HERE]
```
