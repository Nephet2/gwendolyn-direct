# Release Notes — Gwendolyn Direct v0.52.9-alpha1

This release focuses on **12B local model voice craft, turn latency, and real-time audiovisual immersion**, inspired by modern lightweight RP prompting patterns ("Examples Beat Lists", KV-cache prefix discipline, anti-rut cadence pivots) and real-time overlay/binaural concepts.

---

## Highlights

### 1. User-Editable Voice Exemplars & Opt-In `Full On` Pack (`patches/voice_exemplars.json`, `patches/voice_exemplars_full_on.json`)
* **Examples Beat Lists (Heat-Triggered Cadence Priming):** Rather than relying only on abstract personality adjectives or negative word lists, Gwendolyn now dynamically injects rotating, temperament-matched **Dramatic Beats** and **2-line Spoken Cadence References** at Depth-2 across 4 session heat tiers (`warm_up`, `escalation`, `denial_edge`, `afterglow`).
* **Two Built-In Packs:**
  * **`Velvet (Default)`** — warm, poised, commanding, suggestive phrasing (`patches/voice_exemplars.json`).
  * **`Full On (Explicit / Hypnotic)`** — opt-in NSFW pack with punchy triadic hypnotic cadence and direct edge/denial framing (`patches/voice_exemplars_full_on.json`).
* **Three Modes:** `Dynamic (Heated turns)` *(default — 0 extra tokens on calm chit-chat)*, `Always On (From Turn 1)`, or `Off`.
* **Hot-Reload Live:** Edit either JSON file directly from **Gwendolyn Studio → Tab 3 → `Edit Exemplars JSON`**; changes take effect on the very next turn with no restart required.

### 2. Rotating Narration Seeds, Anti-Folding & Anti-Rut Cadence Pivots (`patches/authors_note.py`, `patches/dual_voice.py`)
* **Rotating Narration Seed Intents:** Cycles a compact 1-line improv spark (`Command` → `Teasing Question` → `Sensory Reaction`) so real-time spoken turns naturally vary register instead of monologuing.
* **Anti-Folding Frame Anchor (`[Hold Frame]`):** Keeps Gwendolyn's composure and playful authority when the user pleads or pushes back in character (including `"don't stop"`), while **never** overriding real `stop`, `pause`, `exit`, `red`, or `back to normal` safety cues.
* **Anti-Rut Cadence Pivot (`[Cadence Pivot]`):** Detects retry phases, repeated 2-word assistant openings, or high turn-to-turn lexical overlap and nudges a fresh opening anchored in a live detail.
* **Dual-Voice Bounce Anti-Rut:** Tracks the last 6 `dual-voice-bounce` replies and injects an explicit opener guard + 1-line heat cadence reference directly into bounce turns, eliminating repetitive `"Such ..."` and `"You heard her..."` loops.

### 3. Prompt Diet & KV-Cache Latency Pass (`patches/prompt_diet.py`, `patches/dual_voice.py`)
* **KV-Cache Prefix Preservation:** Moved `dual_voice`'s alternating lead-speaker cue off `messages[0]` to a trailing system message so `llama-server` keeps the static top system prompt cached across turns instead of re-evaluating the full prefix from scratch.
* **Spoken-Turn Token Cap:** Caps `max_tokens` / `num_predict` on spoken non-tool turns (`220` for standard turns, `360` when asking for a brief/plan/summary/story, `160` for short cues) to eliminate wasted 350+ token generations that get trimmed before TTS. Tool calls, `care`, and JSON/cue phases are never capped.
* **History Windowing & Compact Foresight:** Windows spoken dialogue history to the last 14 messages (preserving `messages[0]` and all trailing steering notes) and compacts raw JSON `COMING UP NEXT` foresight blocks into concise bullet lines while retaining all visual/audio quotes.

### 4. Real-Time Click-Through Transparent Caption Overlay (`patches/caption_overlay.py`, `patches/overlay_captions.json`)
* **Zero-VRAM Desktop Overlay:** Opt-in borderless, topmost, **click-through** (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`) transparent overlay running in a dedicated lightweight subprocess.
* **Auto-Positioned Over MPC-HC:** Automatically locates a visible MPC-HC window (ignoring minimized windows) and centers captions in its lower third, with primary-screen fallback.
* **Hardware & Voice Synced:** Flashes pack-matched (`velvet` or `full_on`) short visual cues on Civet transitions (crimson/amber/teal), Vector events (violet), and throttled heated turns—holding clearly for 8 s and smoothly fading out over 2 s (10 s total), with a 1 s voice lead-in delay so flashes land as Gwendolyn starts speaking.
* **Studio Controls:** Toggle in **Tab 3**, edit `overlay_captions.json` live, or click **`Test Overlay`** to preview immediately.

### 5. Real-Time Stereo Binaural Audio Bed (`patches/binaural_bed.py`)
* **Headphone Immersion (Zero VRAM):** Opt-in continuous `numpy` + `sounddevice` stereo sine bed (`160 Hz` warm carrier) routed to your configured `speaker_device`, smoothly gliding beat frequency with live session heat:
  * `warm_up`: **10.0 Hz** (Alpha) → `escalation`: **7.5 Hz** → `denial_edge`: **5.5 Hz** (Theta) → `afterglow`: **11.0 Hz**.
* **Volume Control in Studio Tab 3:** Selectable **Binaural Level** from `-36 dB (Whisper)` to `-12 dB (Strong)` (default `-18 dB`).

### 6. Pre-TTS Speech Hygiene & Studio Discoverability (`patches/speech_text.py`, `patches/user_prefs.py`, `gwendolyn_studio.py`)
* Expanded `speech_text.for_speech()` to strip leaked bracketed stage/control tags (`[voice: ...]`, `[civet: ...]`, `[Cadence Pivot]`), `<thought>...</thought>` / XML tags, and standalone `*stage actions*`, while unwrapping `**bold**` / `*emphasis*` and preserving numeric ranges (`10–20` → `10 to 20`).
* Added all new preference keys to `user_prefs.PERSIST_KEYS` so Studio Tab 3 settings persist cleanly across relaunches.
* Updated **Gwendolyn Studio Tab 3** and [GWENDOLYN_STUDIO_GUIDE.md](GWENDOLYN_STUDIO_GUIDE.md) with one-click editors for `voice_exemplars*.json`, `lorebook.json`, and `overlay_captions.json`.

---

## Verification
* Added `test_cozplay_concepts.py`, `test_prompt_diet.py`, and `test_pmv_concepts.py` covering all new modules, hot-reloading, anti-folding safety precedence, KV-cache prefix preservation, overlay trigger classification, and stereo binaural waveform synthesis.
