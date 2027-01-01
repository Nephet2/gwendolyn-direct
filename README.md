# Gwendolyn Direct

Gwendolyn is a local voice-and-text AI Director for [Vector 1A](https://github.com/Nephet2/restim-vector-live). She listens, talks, reads Vector's live state and its script lookahead, and shapes a session with the bounded actions Vector offers:

- focus and texture
- the level band
- curated effects
- pulse feel
- stroke shaping

Everything runs on your own PC.

**v0.50.0-alpha1** is the Gwendolyn used day to day during development, in a public Vector-only build:

- The app, plus 44 feature patches in the order they were tested.
- Personal configuration, memories, voices and logs are removed.

What's new: [RELEASE_NOTES_v0.52.9-alpha1.md](RELEASE_NOTES_v0.52.9-alpha1.md) (Voice Exemplars & Full On pack, Narration Seeds, Prompt Diet / KV-Cache speedup, Real-Time Transparent Caption Overlay, and Stereo Binaural Audio Bed) · [RELEASE_NOTES_v0.50.md](RELEASE_NOTES_v0.50.md).

## What you need

- Windows 10 or 11 and 64-bit Python 3.11 or 3.12
- An NVIDIA GPU with about 10 GB of free VRAM, for the recommended model
- [Vector 1A v1.6.0-alpha107](https://github.com/Nephet2/restim-vector-live/releases/tag/v1.6.0-alpha107) or newer
- A microphone (typing works without one) and, optionally, an Xbox controller for push-to-talk

## Setup

New to the full stack? Start with the [Step-by-Step Setup Guide](SETUP_GUIDE.md) (MultiFunPlayer → Primary & Prostate ReStim → Vector 1A → Gwendolyn Direct) and the [Gwendolyn Studio Guide & AI Setup Notes](GWENDOLYN_STUDIO_GUIDE.md).

1. Download or clone this repository into a normal writable folder.
2. Run `SETUP_GWENDOLYN.bat`. It creates `.venv` and your local copies of the four `*.example.json` files.
3. **Model:** follow [docs/MODEL_SERVER_SETUP.md](docs/MODEL_SERVER_SETUP.md) to get llama.cpp and Gemma 4 12B StyleTune (Q4_K_M), then run `START_MODEL.bat`.
4. **Voice (optional):** run `SETUP_KOKORO.bat` once, then `START_KOKORO.bat`. See [docs/VOICE_SETUP.md](docs/VOICE_SETUP.md).
5. **Vector:** set it up as described in [docs/VECTOR_SETUP.md](docs/VECTOR_SETUP.md): Director API on, effects allowed if you want them.
6. **Configure & Launch with Gwendolyn Studio:** double-click **`GWENDOLYN_STUDIO.bat`** (zero VRAM required) to cast personas/voices, pick or write a scenario arc, set POV/Twists/Session Features, and launch — or use `CHECK_SETUP.bat` and `START_GWENDOLYN_VECTOR_CONSOLE.bat` directly.
   - *Need help setting up?* Click **`Copy AI Setup Prompt`** in Gwendolyn Studio (or share [GWENDOLYN_STUDIO_GUIDE.md](GWENDOLYN_STUDIO_GUIDE.md) with ChatGPT/Claude/Gemini) for guided troubleshooting.

## Make her yours

All of these files are local and ignored by Git:

| File | What to put there |
|---|---|
| `director_profile.json` | `user_name` (what she calls you), `opening_line`, `roleplay_description`, `persistent_narrative_preferences` (the tone and imagery you enjoy), and your electrode names and maps (`top_electrode_*`, `bottom_electrode_*`). The prompts assume the usual Vector layout of a **Primary** output on the penis and a **Prostate** output. Describe your own setup here. |
| `private_lexicon.json` | Optional words: anatomy terms, your own sensation words, and how signals relate to language. It starts empty. |
| `director_voices.json` | Her name, personality and default pacing. |
| `config.json` | Model server, voice server, microphone and speaker. You can also change most of these in the app. |
| `patches/voice_exemplars.json` & `patches/voice_exemplars_full_on.json` | User-editable spoken cadence & dramatic beat exemplars (Velvet default + opt-in Full On pack). Hot-reloads live; open from Gwendolyn Studio Tab 3. |
| `patches/overlay_captions.json` & `patches/lorebook.json` | Real-time click-through desktop overlay flashes and keyword-triggered continuity lorebook (both hot-reload live from Studio Tab 3). |

Over time she builds memories locally: continuity, narrative arcs, care notes and preferences. They are stored under `patches/session_features/` and beside the app, and they never leave your PC. Don't share these files or your logs. See [SECURITY.md](SECURITY.md).

## Not included

These parts of the development setup are deliberately left out:

- **Signal Lab**, the offline audio-signal simulator Gwendolyn can also direct
- **live webcam / camera sight**, where she watches a webcam
- **the Session Desk launcher**, which starts the model, voice and vision together
- **the cloned development voice**

*(Optional offline **Video Vision** pre-analysis + live MPC-HC sync IS included — see [docs/VIDEO_VISION_SETUP.md](docs/VIDEO_VISION_SETUP.md)!)*

The core of the app still contains some Signal Lab code. This build always starts in Vector mode.

## Responsible operation

Gwendolyn requests real output changes through Vector:

- Set Vector's output limits first.
- Keep Neutral, Stop and the physical master level within reach.
- Start each new setup low.

Vector enforces its own limits and allows only its curated effects. Neutral and Stop clear them. Autonomous control is off until you turn it on. She also has a care advisor that checks in, eases off and offers aftercare.

This project is for consenting adults. It is not a medical device, and it can't know what you feel from telemetry. Keep Vector, the model server and the voice server bound to localhost.

## Development

```powershell
.venv\Scripts\python.exe -m unittest discover -p "test_*.py"
.venv\Scripts\python.exe check_setup.py --offline
```

`test_public_build.py` starts the build from the example files and checks that every Vector patch installs.

Gwendolyn Direct is released under the MIT License. Models, voice engines, Python packages and Vector have their own licences. Gemma 4 12B StyleTune is Apache-2.0 (by Gryphe, based on Google's Gemma 4).
