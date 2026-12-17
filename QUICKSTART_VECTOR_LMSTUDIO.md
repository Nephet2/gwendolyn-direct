# Quickstart: ReStim + Vector 1A + Gwendolyn Direct + LM Studio

This guide gets **ReStim**, **Vector 1A**, **LM Studio** (or **Ollama**), and **Gwendolyn Direct** running together cleanly in ~10 minutes — starting in **Text-Only Mode** first so you can verify everything before adding voice.

---

## 1. Recommended Local LLMs by GPU VRAM

| GPU VRAM | Recommended Model | Quant | Context Length |
|---|---|---|---|
| **8 GB** (e.g. RTX 4070 laptop/desktop) | **Qwen3.5-9B** or **Qwen3-8B** or **Llama-3.1-8B-Instruct** | `Q4_K_M` / `Q5_K_M` | `8192–16384` |
| **12–16 GB** (e.g. RTX 4070 Ti / 4080 / 5080) | **Gemma-4-12B-it** or **Qwen3-14B** | `Q4_K_M` | `16384` |
| **24 GB+** (e.g. RTX 3090 / 4090 / 5090) | **Gemma-4-26B** or **Qwen3-30B-A3B** | `Q4_K_M` | `16384–32768` |

> **Tip for 8 GB VRAM:** Keep LM Studio's context length at `8192–16384` so the KV cache stays inside VRAM and replies stay snappy.

---

## 2. Start LM Studio (or Ollama)
1. In **LM Studio**, load your model and start the **Local Server** (default: `http://127.0.0.1:1234/v1`).
2. *(If using Ollama instead)*: `ollama serve` (default: `http://127.0.0.1:11434`) and `ollama pull qwen3:8b` (or `gemma4:12b`).

---

## 3. Start ReStim & Vector 1A (`v1.6.0-alpha112+`)
1. Launch **ReStim** and enable its WebSocket server.
2. Launch **Vector 1A**, connect to ReStim, and under **Automation & Input → Director API**, enable the local Director API (`127.0.0.1:11436`).
3. **Optional — Capture 2–3 Texture profiles in 2 minutes:**
   - **Symphony Mix** profiles ship pre-saved because they are pure normalized channel ratios.
   - **Texture** (`Smoothest`–`Roughest`) and **Variation** (`Still`–`Wild`) are intentionally blank on a fresh install because comfortable carrier/pulse ranges vary widely across hardware (ZC-95, 2B, 312, stereostim) and electrode placement.
   - Under **Pulse & Texture**, dial in a comfortable everyday feel and click **Capture** on `Normal` (under **Automation & Input → Semantic Profiles**). Nudge smoother for `Smooth` and punchier for `Rough`.
   - Even if you leave Texture/Variation blank, Gwendolyn `v0.50.1+` respects Vector's `available` list and will stick cleanly to Symphony Mix & Focus with zero `409 Conflict` errors.

---

## 4. Launch Gwendolyn Direct (Start Text-Only First!)
1. Run `SETUP_GWENDOLYN.bat`, then launch `START_GWENDOLYN_VECTOR.bat`.
2. Open the **Director Setup** tab:
   - **LLM backend:** Select **LM Studio (local :1234)** (or **Ollama (local :11434)**), click **Detect model**, and click **Save LLM**.
   - **Text-only mode:** Uncheck **Enable TTS voice output (uncheck for text-only mode)** if you haven't set up Kokoro/Breeze TTS yet.
   - **Temperament:** Pick **Warm & Intimate**, **Playful & Witty**, **Composed & Commanding**, or **Strict & Distant**.
3. Check the **Pre-Flight** strip at the top of the window — once **Vector**, **LLM**, and **Text-only (TTS off)** are green, switch to **Conversation** and say hello!

---

## 5. Adding Voice Later (Optional)
- Run `SETUP_KOKORO.bat` and `START_KOKORO.bat`, then re-check **Enable TTS voice output** in **Director Setup** and select **Kokoro 82M**.
