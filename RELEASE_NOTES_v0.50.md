# Gwendolyn Direct v0.50.0-alpha1

This is a public, Vector-only build of the Gwendolyn used day to day during development, from v0.46.11 through December 2026. The app has been brought up to date, and every Vector feature patch now ships in `patches/`. `gwendolyn_vector.py` loads them in the order they were tested.

## Model and voice

- Tuned for **Gemma 4 12B StyleTune** (Q4_K_M) on llama.cpp. `START_MODEL.bat` runs it with the tested settings. See `docs/MODEL_SERVER_SETUP.md`.
- **Voice style.** Her speaking style comes from blind taste tests: her own reactions, play and teasing rather than body commands.
- **One voice.** Narration, changes and replies come from one voice. Nothing is spoken twice, no stock sentences are added after her own, and finish and goodbye phrases close the session properly.
- **Voice runtime.** Speech capture is continuous, with echo rejection, speech pre-roll and pacing that avoids breaks mid-sentence.

## Vector (needs v1.6.0-alpha107 or newer)

- **Level band.** She sets the level within ±15% of your baseline. She raises it when you are settled and lowers it when it is working hard. Mercy and "turn it down" are always honoured.
- **Library effects.** She can play 14 curated effects, chosen from **the script lookahead**:
  - building effects into a build;
  - calmer ones into a lull;
  - nothing during a rest.

  When Vector holds or declines an effect, she says which.
- **Pulse feel.** She can set restless (4 levels) and duty cycle.
- **Stroke shaping.** She can choose between 4 modes for incoming L0 strokes.
- **Mixes.** Symphony mixes and the Prostate Harmony styles.
- **Variety.** She changes texture and focus more often and avoids repeating herself.
- **Narration.** She narrates the session, with callbacks to what you said and to the session brief.
- **Sensors.** She reacts to Civet pressure and Pawprints movement, and runs a hold-still game. Narration only; sensors never control output.
- **Conversation fixes.** Honest receipts, natural approvals, your counter-suggestion treated as your request, heard-only memory, and stop claims made only when Vector really stopped.
- **Level cues.** Her level cues are strict JSON, enforced by a schema on llama-server.

## Care and continuity

- **Care advisor.** She keeps life notes you can review, checks in when things look strained, eases off for you and offers aftercare.
- **Memory.** Cross-session memory and narrative arcs, plus next-session planning from the director profile.

## Setup and privacy

- The example profile, lexicon and voices are neutral. The README and docs explain how to make them yours.
- A voice with no reference file (such as Kokoro) is allowed. A missing `director_voices.json` is created from the example.
- `.gitignore` now covers every file the app and patches write, including memories, care notes, preferences, logs and session data.
- The out-of-date source-string tests were replaced by `test_public_build.py`.

## Not included

- Signal Lab
- video vision and camera sight
- the Session Desk launcher
- the cloned development voice
