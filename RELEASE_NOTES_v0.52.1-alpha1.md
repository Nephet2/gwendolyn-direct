# Gwendolyn Direct v0.52.1-alpha1 — Compact Low-VRAM Mode, Expanded Creative Suite & Bulgarian Multilingual Routing

`v0.52.1-alpha1` brings **Compact Prompt / Low-VRAM Mode** for 8B / 8 GB VRAM GPUs, expands Gwendolyn's creative suite to **8 Temperaments**, **8 Scenario Packs**, and **5 Interactive Voice Games**, and introduces **Multilingual Routing** starting with full **Bulgarian (Cyrillic & mixed BG/EN)** safety, command, and diagnostic support.

---

## What's New

### 1. Compact Prompt / Low-VRAM Mode (`gwendolyn_direct.py`, `config.example.json`)
- Added `_slim_live_for_prompt()` to strip verbose `capabilities` docs, `activity_rules.rules`, and `l0_shaping` metadata from LLM prompts without altering `self.last_live_state`.
- Added **`compact_prompt_mode`** toggle in **Director Setup** for 8B / 8 GB VRAM GPUs: tighter 2600-char live JSON budget, 8-message history window, concise timeline note, and 320-token reply cap.

### 2. Creative Expansion (`patches/temperament.py`, `patches/scenarios.py`, `patches/voice_games.py`)
- **2 New Temperaments (now 8 total)**, each with anti-repeat stock pools and full `SENSORY_SIGNATURES`:
  - **Tender & Firm** — protective, warmly authoritative guidance that praises composure while holding clear expectations.
  - **Poetic & Dramatic** — evocative, theatrical storytelling with vivid imagery, suspenseful hushes, and sweeping crescendos.
- **3 New Built-in 4-Act Scenario Packs (now 8 total)**, all JSON import/exportable:
  - **Iron & Velvet — Strict Discipline** (`strict_distant`)
  - **The Guiding Hand — Tender & Firm** (`tender_firm`)
  - **Midnight Overture — Poetic Crescendo** (`poetic_dramatic`)
- **2 New Interactive Voice Games (now 5 total)**, zero extra sensors required:
  - ***"Deeper or Brighter?"*** — two-way sensory contrast game (`deeper`/`brighter`, `upper`/`lower`, `faster`/`slower`) with Temperament-aware follow or playful flip.
  - ***"Hold Still (Composure)"*** — stillness & endurance challenge with bounded `mcb_tease` / `mcb_throb` / `mcb_intensity_build` waves and live `mcb_calm` mercy breather.

### 3. Multilingual Routing — Bulgarian First (`multilingual_routing.py`, `gwendolyn_direct.py`, `dialogue_policy.py`)
- Unicode-safe normalization and routing so Cyrillic / Bulgarian utterances (including mixed Bulgarian + English Vector profile names like *"Моля превключи на Prostate Focus"*) are never stripped by ASCII-only regexes.
- Full Bulgarian **read-only & prohibition safety enforcement** across `is_read_only_or_prohibited_request()`, `direct_vector_action()`, `select_tools_for_turn()`, `dialogue_policy.control_intent()`, and `_deterministic_diagnostic_reply()`.
- Deterministic Bulgarian fast-paths for Stop, Resume, Neutral, Top/Bottom Focus, Spatial Gain, Tempo Window, Stroke Range, Rolling Variety, Primary Spatial, Texture, Variation, and Symphony Mix, plus Bulgarian approval & presence detection.

---

## Verification
- All **27 unit & smoke tests** pass (including `test_core.py`, `test_temperament.py`, `test_vector_patches.py`, `test_public_build.py`, `test_restim_sensor_bridge.py`, and `test_vector_heart_tempo.py`).
- Recommended with **Vector 1A `v1.6.0-alpha113`**.
