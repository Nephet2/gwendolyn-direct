# Release Notes — Gwendolyn Direct v0.52.10-alpha1

Community-requested additions following v0.52.9-alpha1:

### 1. Dark Mode for Main Live Gwendolyn Window (`patches/dark_mode.py`)
* Applies Gwendolyn Studio's dark slate palette (`#0f172a` / `#1e293b` / `#e2e8f0`) across the main live Gwendolyn Tkinter window (both `ttk` and classic `tk` widgets).
* Toggleable in **Gwendolyn Studio → Tab 3 (`Dark Mode`)** or live inside Gwendolyn's **Session Features** tab, persisted automatically in `user-prefs.json` / `config.json`.

### 2. Optional Pre-Analysed Video Vision & Live MPC-HC Sync (`patches/video_vision.py`, `tools/analyse_video.py`, `docs/VIDEO_VISION_SETUP.md`)
* **Zero live VRAM overhead:** Pre-analyse any video offline in 4-second windows using `ffmpeg` + any local OpenAI-compatible multimodal `llama-server` (e.g. Qwen-VL or Gemma 4 with `--mmproj`):
  ```powershell
  .venv\Scripts\python.exe tools\analyse_video.py "D:\Videos\your_video.mp4"
  ```
* **Live MPC-HC clock sync:** Polls MPC-HC's local Web Interface (`127.0.0.1:13579/variables.html`) and injects compact, read-only `ON SCREEN RIGHT NOW` + `COMING UP NEXT IN THE VIDEO` context into spoken LLM turns—never into tool-design or JSON-schema phases.
* Supports both flat `<video_name>.vision.json` files and `vision-cache/<hash>/entry.json` + `windows.jsonl` layouts.
* Opt-in via **Gwendolyn Studio → Tab 3 (`Video Vision (Pre-Analysed MPC-HC Sync)`)**. Full setup guide in [docs/VIDEO_VISION_SETUP.md](docs/VIDEO_VISION_SETUP.md).
