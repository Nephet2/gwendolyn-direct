# Gwendolyn Direct v0.52.0-alpha1 — Scenario Packs, Personality Sensory Signatures & Interactive Voice Games

`v0.52.0-alpha1` expands Gwendolyn's creative and interactive heart — pairing her voice and narrative presence with **Personality Sensory Signatures**, one-click **Scenario Packs** (with custom `.json` import/export for community sharing), and **3 Interactive Voice Games** that require no extra sensors.

---

## What's New

### 1. Personality Sensory Signatures & 2 New Temperaments (`patches/temperament.py`)
- Expanded from 4 to **6 selectable Temperaments**:
  - **Warm & Intimate**
  - **Playful & Witty**
  - **Composed & Commanding**
  - **Strict & Distant**
  - **Sensual & Hypnotic** *(new)* — unhurried, melodic, trance-leaning cadence with breath cues and slow swells
  - **Clinical & Curious** *(new)* — calm, observant, faintly amused researcher exploring sensory contrast
- Every temperament now carries a **Sensory Signature** (preferred Symphony Mix, Prostate Harmony, Focus, Stroke Shaping, and Curated Events) fed into `dynamic_conductor.py` so Gwendolyn conducts *in character*.

### 2. Scenario Packs & Multi-Act Narrative Framing (`patches/scenarios.py`)
- New **Scenario Packs & Personality Signatures** panel in **Session Features** with **5 built-in scenarios** (plus `None (Freeform)`), each bundling a Temperament, Narrative Arc, 4-act story beats (Overture Promise → Escalation → Culmination Callback → Afterglow), mood drift, and preferred Vector controls:
  1. **The Quiet Study** — Slow Burn & Endurance
  2. **The Velvet Tease** — Playful Cat & Mouse
  3. **The Calibration Lab** — Clinical Curiosity
  4. **Deep Focus** — Hypnotic Breath & Counterpoint
  5. **After Hours** — Warm & Unhurried
- **Community-Shareable JSON Packs:** Use **Import…** / **Export…** in Session Features (or drop `.json` packs into `scenarios/`) to create, tweak, and share custom scenarios without touching code.

### 3. Three Interactive Voice Games — No Extra Sensors Required (`patches/voice_games.py`)
- New **Interactive Voice Games** panel in **Session Features** (also launchable by voice, and cleanly stopped anytime with *"end the game"*, `Stop`, or `Neutral`):
  1. ***"Where Do You Feel It?"*** — Tell Gwendolyn where sensation is pulling hardest right now; depending on your chosen mode (**Her choice / follows Temperament**, **Follow & deepen**, or **Mischievous contrast**), she locks focus onto that spot or mischievously pulls your attention away to a contrasting spot.
  2. ***Breathing Cadence*** — Guided hypnotic breath pacing layered over Vector's `breath` curated wave.
  3. ***Verbal Red Light / Green Light*** — Playful endurance rounds paired with Vector's bounded `tease_return` / `build_release` passage sequence and live reaction to mercy/begging.

---

## Verification & Compatibility
- All **19 unit & smoke tests** pass (including new tests for the 2 new temperaments, all 6 sensory signatures, all 5 scenario packs, JSON import/export round-trip, and all 3 voice games).
- Recommended with **Vector 1A `v1.6.0-alpha113`**.
