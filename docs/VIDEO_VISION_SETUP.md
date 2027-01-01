# Video Vision Setup (Optional — Zero Live VRAM Overhead)

Gwendolyn can weave what is happening on screen into her live narration **without** running a vision model during your session. Instead, you pre-analyse a video once into a lightweight JSON timeline (`vision-cache/`), and during playback Gwendolyn follows your **MPC-HC** playback clock to inject *"on screen right now"* and *"coming up next"* context.

---

## Step 1 — Enable MPC-HC's Web Interface

1. Open **MPC-HC** → **View → Options → Player → Web Interface**.
2. Tick **Listen on port:** `13579`.
3. Tick **Allow access from localhost only**.
4. Click **OK**.

---

## Step 2 — Pre-Analyse a Video Offline

Make sure **FFmpeg** (`ffmpeg` and `ffprobe`) is on your Windows `PATH`, and start any local OpenAI-compatible multimodal `llama-server` (for example, Qwen-VL or Gemma 4 with its `--mmproj` projector) on `http://127.0.0.1:8091/v1`.

Then run:

```powershell
.venv\Scripts\python.exe tools\analyse_video.py "D:\Videos\your_video.mp4"
```

* You can also pass an entire folder to batch-analyse overnight.
* Progress is saved after each 4-second window to `vision-cache\<video_name>.vision.json`, so you can safely stop and resume anytime.
* Need a different server port? Pass `--endpoint http://127.0.0.1:1234/v1`.

---

## Step 3 — Enable Video Vision in Gwendolyn Studio

1. Open **Gwendolyn Studio** (`GWENDOLYN_STUDIO.bat`) → **Tab 3 (`3. Session Features`)**.
2. Tick **Video Vision (Pre-Analysed MPC-HC Sync)**.
3. Click **Save Session Features** and launch Gwendolyn Direct.

Now whenever you play an analysed video in MPC-HC, Gwendolyn automatically picks up the matching timeline and weaves on-screen details and upcoming beats into her commentary!
