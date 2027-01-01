# Release Notes — Gwendolyn Direct v0.52.11-alpha1

**Audio-Trance Pre-Analyser, Auto-Funscript Cadence Synthesis, Silent Conductor & Live `/stage` Sync**

Pair with **Vector 1A `v1.6.0-alpha121`** for the live 60 FPS `/stage` hypnotic spiral visualizer!

---

## Highlights

### 1. One-Click Audio Trance Pre-Analyser & Auto-Funscript Synthesis (`tools/analyse_audio_trance.py`)
* Open **Gwendolyn Studio → Tab 3** and click **`Analyse Audio Trance…`** to pick any `.mp3`, `.m4a`, `.wav`, `.flac`, `.ogg`, or `.opus` hypno/ASMR audio track.
* Runs locally on **CPU (`faster-whisper` `small.en`, zero GPU/VRAM needed)** — roughly 1–2 minutes per 20–30 min audio track — and produces:
  1. **`trance-cache/<track>.trance.json`** — timestamped spoken lines, extracted trance/hypno trigger keywords (`DROP DEEPER`, `SINK & MELT`, `HOLD THE EDGE`, `DENIED`, `OBEY • SURRENDER`, etc.), natural pause windows, and Act hints.
  2. **Auto-generated full-range `<track>.funscript`** saved right beside the audio file (never overwrites an existing `.funscript`): smooth `5–95` hypnotic waves whose tempo and cadence track the audio's Acts (`~8.3 s` slow sweeps in Act 1 → `~2.9 s` waves in Act 3) and subtly swell with the performer's voice energy.

### 2. Silent Conductor Mode & Live `/stage` Sync (`patches/audio_trance_conductor.py`)
* Tick **`Silent Conductor (Audio Trance / Stage Sync)`** in **Gwendolyn Studio → Tab 3**.
* When playing an analysed audio track in **MPC-HC** (port `13579`), Gwendolyn automatically:
  * **Never talks over the hypno/ASMR performer** — holds unprompted narration while the performer is speaking, while still answering if you speak directly to her.
  * **Drives Vector 1A's `/stage` spiral Act & keyword flashes** in real time directly from the audio performer's words.
  * **Sends bounded, cooldown-throttled Vector cues** (`Depth Spread`, `Smooth`, `mcb_intensity_build`, `mcb_edge`, Civet `denial`) synced to the audio's trigger phrases.
* Added **`Open /stage Spiral`** button right in **Gwendolyn Studio → Tab 3** (and mirrored `caption_overlay.py` flashes straight to `/stage` as well!).

---

## Notes for Your Personal LLM Assistant (Copy & Paste for Setup / Troubleshooting)

> **For Users:** Copy and paste the block below into Claude, ChatGPT, or Gemini alongside any setup question or `CHECK_SETUP.bat` output:

```text
I am setting up Gwendolyn Direct v0.52.11-alpha1 with Vector 1A v1.6.0-alpha121 on Windows.
Please guide me step by step using this exact stack:

1. Services & Default Local Ports:
   - Vector 1A: Director HTTP API on http://127.0.0.1:11436 (also serves /hud and /stage spiral visualizer).
   - LLM Server: OpenAI-compatible llama-server on http://127.0.0.1:8091/v1 (recommended: Gemma 4 12B StyleTune Q4_K_M with --jinja).
   - TTS Server: Kokoro (:8770), Chatterbox (:8771), F5 (:8765), or VoiceStudio (:3900).
   - MPC-HC (for Audio-Trance & Video Vision sync): View -> Options -> Player -> Web Interface on port 13579 (localhost only).
   - Gwendolyn Studio: launch GWENDOLYN_STUDIO.bat (4 tabs, zero VRAM until Launch).

2. Audio-Trance + /stage Quick Flow:
   - In Gwendolyn Studio -> Tab 3, click "Analyse Audio Trance..." and pick any .mp3/.m4a/.wav hypno/ASMR track.
   - Runs faster-whisper ("small.en") on CPU -> writes trance-cache/<name>.trance.json AND auto-generates a full-range 5-95 <name>.funscript beside the audio file.
   - Tick "Silent Conductor (Audio Trance / Stage Sync)" in Studio Tab 3, click Save Session Features, launch Gwendolyn + Vector, click "Open /stage Spiral", and play the audio file in MPC-HC.
   - Note: FFmpeg (ffmpeg + ffprobe) must be on Windows PATH for audio/video pre-analysis.

Here is my question / error output:
[PASTE YOUR QUESTION OR OUTPUT HERE]
```
