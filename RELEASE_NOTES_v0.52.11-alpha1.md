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
