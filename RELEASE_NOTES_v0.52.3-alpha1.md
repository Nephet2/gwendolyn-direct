# Gwendolyn Direct v0.52.3-alpha1 — Easy Mode, Session Features Startup & AI Setup Helper

`v0.52.3-alpha1` makes Gwendolyn Direct much cleaner for new users by starting in **Easy Mode** right on the **Session Features** tab and adding a 1-click **Copy AI Setup Guide** button.

---

## What's New

### 1. Easy Mode by Default & Session Features Startup (`patches/easy_mode.py`, `gwendolyn_vector.py`, `config.example.json`)
- New **Quick Start & Easy Mode** bar at the top of **Session Features**, enabled by default (`"gwendolyn_easy_mode": true`) so newcomers immediately see only **Scenario Packs**, **Persona & Brief Presets**, and **Interactive Voice Games** instead of a wall of advanced tuning cards.
- Gwendolyn now opens directly on the **Session Features** tab on launch so Scenario Packs, Persona Presets, and Voice Games are front and centre.
- Uncheck **`Easy Mode (hide advanced cards)`** anytime to reveal all advanced cards (Strategy, Arc Memory, Care Advisor, Dynamic Conductor, Hold-Still Game, Flight Recorder).

### 2. AI Assistant Setup Helper (`AI_SETUP_HELPER.md`)
- Added **`Copy AI Setup Guide (Claude / ChatGPT)`** right inside the Quick Start bar + standalone `AI_SETUP_HELPER.md` so newcomers can paste the 3-piece local setup context into any AI assistant for guided step-by-step setup.

---

## Verification & Compatibility
- `test_core.py` + **32/32** unit & smoke tests pass.
- Recommended with **Vector 1A `v1.6.0-alpha115`**.
