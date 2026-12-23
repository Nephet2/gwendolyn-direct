# Gwendolyn Direct + Vector 1A — AI Assistant Setup Helper

New to local LLMs, Vector 1A, or ReStim? Paste this file into **Claude, ChatGPT, or Gemini** and ask:
> *"Walk me through setting up Gwendolyn Direct with Vector 1A on my PC, one step at a time."*

---

## 1. The 3-Piece Stack (All Local, Zero Cloud Required)
1. **ReStim** (`ws://127.0.0.1:12346`) — drives your e-stim hardware.
2. **Vector 1A** (`http://127.0.0.1:11436`) — turns your funscript or MultiFunPlayer `L0` stream into smooth ReStim output. *(Start with **Easy Mode** checked in the top bar!)*
3. **Gwendolyn Direct** — connects to Vector 1A on `http://127.0.0.1:11436` and your local LLM (Ollama, LM Studio, or llama.cpp).

## 2. Minimal 3-Step First Session (Text-Only First!)
1. **Run `SETUP_GWENDOLYN.bat`**, then launch **`START_GWENDOLYN_VECTOR.bat`**.
2. In **Director Setup**:
   - Pick your local LLM backend (**LM Studio**, **Ollama**, or **llama.cpp**) and click **Detect model** → **Save LLM**.
   - On an **8 GB VRAM GPU**, check **Compact prompt / Low-VRAM mode**.
   - Start with **Enable TTS voice output** unchecked (text-only) until chat + Vector control work cleanly, then enable **Kokoro 82M**, **Chatterbox**, or **VoiceStudio (`voicestudio.sh`, `localhost:3900` — great for custom voice cloning & multilingual voices like Bulgarian)**.
3. In **Session Features**:
   - Pick a **Scenario Pack** (or **Persona & Brief Preset** — also editable offline via `EDIT_PERSONA_PRESETS.bat` without starting your LLM).
   - Start chatting! Ask *"Is Vector running?"* first to verify read-only status before asking Gwendolyn to adjust feel or play a voice game.
