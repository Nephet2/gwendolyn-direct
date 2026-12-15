# Using Gwendolyn with Vector

This build of Gwendolyn is matched to **[Vector 1A v1.6.0-alpha107](https://github.com/Nephet2/restim-vector-live/releases/tag/v1.6.0-alpha107)** or newer. Older Vector releases are missing some of what she uses:

- the level band
- the library effects
- stroke shaping
- the script lookahead

Without them she still talks, but those features stay quiet.

## Vector settings

Make these settings on Vector's **Automation & Input** tab, then click **Save Director settings**.

| Setting | Why |
|---|---|
| **Enable local Director API** | Gwendolyn reads `GET /v1/state` and sends her bounded actions here. The default port is `11436`, which matches `vector_base` in `config.json`. |
| **Allow curated Director custom events** | Lets her play the curated library effects. These are short, named recipes layered over the script, never longer than 60 s. Leave it off if you don't want effects. |
| **Auto-level intensity (±15% Gwendolyn band)** | Optional. Lets her raise or lower the level within ±15% of the baseline you set. She never goes past Vector's own limits. |
| **Lock remote during Gwendolyn/Director session** | Optional, for the tablet remote. STOP stays live. |

Set and test Vector's output limits, Neutral and Stop **before** you let any director act.

## How she uses the script

When Vector has a locked funscript timeline, Gwendolyn reads what is coming up:

- She picks effects that suit the moment: building, peak, calm, steady or resting.
- She leaves rests alone. Vector holds an effect asked for during a rest (up to 10 s) until the script moves again, or declines it when the lookahead shows no movement. She says which happened.

### SexLikeReal and other players without a public script (MultiFunPlayer)

When the script only reaches Vector live through MultiFunPlayer, give Vector a look ahead:

1. In MultiFunPlayer, add an output axis **A1**.
2. Link A1 to **L0**.
3. Give A1 an offset of **−60 s**. MultiFunPlayer's global offset adds to the axis offset.
4. In Vector, set **Lookahead axis** (MFP card) to **A1**.
5. Wait until Vector shows `Lookahead: A1 verified, … s ahead of L0`. Gwendolyn then has the same view of upcoming movement as with a loaded funscript.

The v107 release notes have more detail.

## Start a session

Start things in this order:

1. `START_MODEL.bat` (the language model)
2. `START_KOKORO.bat` (her voice; optional)
3. Vector, ReStim and your devices
4. `CHECK_SETUP.bat`: the Model server and Vector Director API lines should both pass
5. `START_GWENDOLYN_VECTOR.bat`

## First session

1. Start with Vector at Neutral and the physical output low.
2. Type first. Ask her what Vector is doing and check her answer against Vector's display.
3. Ask for one harmless change, such as a focus or texture, and check that Vector shows it.
4. If effects are allowed, ask for a short calm one and watch it start and end in Vector.
5. Test "stop" and Neutral, by typing and by voice.
6. Leave autonomous control off until the reactive workflow behaves as you expect.

## Your hardware and words

Gwendolyn's prompts read your electrode setup from `director_profile.json`. Fill in these fields so she knows where each electrode sits and what you call it:

- `top_electrode_name` and `top_electrode_map`
- `bottom_electrode_name` and `bottom_electrode_map`

The shipped wording assumes the usual Vector layout: **Primary** on the penis and a **Prostate** output. If your setup is different, describe it in those fields. She follows your descriptions.

`private_lexicon.json` holds optional vocabulary:

- anatomy terms
- your own sensation words
- associations between signals and language

It starts empty. She treats anything there as your words, not as telemetry.

## Optional sensors

Gwendolyn can talk about these when Vector reports them. Neither one controls output.

- **Civet** pressure readings
- **DG-Lab Pawprints** movement, including the hold-still game

## Troubleshooting

- **Vector API not reachable:** check that Vector is open, the Director API is enabled, and the port matches `vector_base`.
- **She describes a change that Vector didn't make:** trust Vector's display. Watch the console window (`START_GWENDOLYN_VECTOR_CONSOLE.bat`) for the failed request.
- **An effect is refused with "resting":** working as intended. The script is in a rest, so the effect would hardly register.
- **Replies contain JSON or tool syntax:** the model server is missing `--jinja` or uses an unsuitable model.
