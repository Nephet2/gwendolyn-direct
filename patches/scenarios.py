"""Scenario Packs & Multi-Act Narrative Framing for Gwendolyn Direct.

Bundles a Temperament, Narrative Arc, 4-act story beats (with opening promise and
culmination callback), optional mood drift, and a Vector sensory signature into
one-click playable scenarios. Supports custom community `.json` scenario packs.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ScenarioPack:
    key: str
    label: str
    tagline: str
    temperament: str
    narrative_arc: str
    opening_cue: str
    acts: dict[str, str]
    closing_cue: str
    sensory_preferences: dict[str, Any] = field(default_factory=dict)
    mood_drift: tuple[str, ...] = ()
    dual_voice_mode: str = ""
    dual_voice_acts: dict[str, dict[str, str]] = field(default_factory=dict)
    custom: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["mood_drift"] = list(self.mood_drift)
        data.pop("custom", None)
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any], *, custom: bool = True) -> "ScenarioPack":
        if not isinstance(raw, dict):
            raise ValueError("Scenario JSON must be an object")
        key = str(raw.get("key") or "").strip().lower().replace(" ", "_")
        label = str(raw.get("label") or "").strip()
        if not key or not label:
            raise ValueError("Scenario pack requires non-empty 'key' and 'label'")
        acts_raw = raw.get("acts") if isinstance(raw.get("acts"), dict) else {}
        acts = {str(k).strip().lower(): str(v).strip() for k, v in acts_raw.items() if str(v or "").strip()}
        prefs = raw.get("sensory_preferences") if isinstance(raw.get("sensory_preferences"), dict) else {}
        drift_raw = raw.get("mood_drift") if isinstance(raw.get("mood_drift"), (list, tuple)) else ()
        dv_acts_raw = raw.get("dual_voice_acts") if isinstance(raw.get("dual_voice_acts"), dict) else {}
        dv_acts = {
            str(k).strip().lower(): {str(sk).strip().lower(): str(sv).strip() for sk, sv in v.items() if str(sv or "").strip()}
            for k, v in dv_acts_raw.items()
            if isinstance(v, dict)
        }
        return cls(
            key=key,
            label=label,
            tagline=str(raw.get("tagline") or "").strip(),
            temperament=str(raw.get("temperament") or "composed_commanding").strip(),
            narrative_arc=str(raw.get("narrative_arc") or "Slow burn").strip(),
            opening_cue=str(raw.get("opening_cue") or "").strip(),
            acts=acts,
            closing_cue=str(raw.get("closing_cue") or "").strip(),
            sensory_preferences=dict(prefs),
            mood_drift=tuple(str(x).strip() for x in drift_raw if str(x or "").strip()),
            dual_voice_mode=str(raw.get("dual_voice_mode") or "").strip(),
            dual_voice_acts=dv_acts,
            custom=custom,
        )


NONE_KEY = "none"
NONE_LABEL = "None (Freeform)"

BUILTIN_SCENARIOS: tuple[ScenarioPack, ...] = (
    ScenarioPack(
        key="quiet_study",
        label="The Quiet Study — Slow Burn & Endurance",
        tagline="Unhurried authority, patience rewarded, and a deep lower callback saved for the crest.",
        temperament="composed_commanding",
        narrative_arc="Slow burn",
        opening_cue=(
            "Set an unhurried, intimate atmosphere. Casually promise that you are starting patiently "
            "and saving the deeper, heavier sensation for when he has earned it."
        ),
        acts={
            "opening": "Act 1 (Overture): Establish calm ownership and plant the promise of deeper sensation later.",
            "escalation": "Act 2 (Patience Test): Offer a brief taste of deeper focus or undertow, then draw back to test his composure.",
            "culmination": "Act 3 (Callback & Crest): Explicitly call back to your opening promise and let the deep, full sensation arrive.",
            "denouement": "Act 4 (Afterglow): Ease the tension softly, acknowledge his endurance, and linger in warm composure.",
        },
        closing_cue="Acknowledge his patience and composure as everything settles back to calm.",
        sensory_preferences={
            "symphony_mix": ("Anchored Groove", "Balanced Classic", "Velvet Drift"),
            "prostate_harmony": ("Deep Undertow", "Tidal Swell (lagging)", "Warm Interval"),
            "focus": ("Lower Shaft Focus", "Prostate Focus", "Top Full"),
            "shaping": ("virtual_inertia", "soft_reversals"),
            "events": ("mcb_intensity_build", "mcb_throb", "heartbeat", "mcb_edge"),
            "note": "Build slowly with weighted inertia and deep undertow; save the fullest dual swell for Act 3.",
        },
        mood_drift=("warm_intimate", "composed_commanding", "warm_intimate"),
    ),
    ScenarioPack(
        key="velvet_tease",
        label="The Velvet Tease — Playful Cat & Mouse",
        tagline="Mischievous reversals, playful dips before peaks, and nimble tip-to-deep contrasts.",
        temperament="playful_witty",
        narrative_arc="Contrast / restraint",
        opening_cue=(
            "Open with light, amused confidence — hint that you intend to keep him guessing "
            "and that every time he settles into a rhythm, you might pull the rug out playfully."
        ),
        acts={
            "opening": "Act 1 (The Setup): Light banter and crisp, teasing touches to wake up his attention.",
            "escalation": "Act 2 (Cat & Mouse): Alternate sharp upper tease with unexpected deeper counterpoint and brief pre-peak dips.",
            "culmination": "Act 3 (The Payoff): Stop holding back just long enough to let him feel the full playful crest.",
            "denouement": "Act 4 (Wry Cooldown): Tease him fondly as the pace softens and the game winds down.",
        },
        closing_cue="Close with warm mischief and a hint that you already have ideas for next time.",
        sensory_preferences={
            "symphony_mix": ("Call & Response", "Kinetic Pulse", "Velvet Drift"),
            "prostate_harmony": ("Bright Counterpoint", "Contrary Motion"),
            "focus": ("Glans Focus", "Prostate Focus", "Perineum Focus", "Top Sweep"),
            "shaping": ("adaptive", "soft_reversals"),
            "events": ("tap_tap", "shiver", "mcb_tease", "clutch_tantalize"),
            "note": "Favor lively focus jumps, call-and-response interplay, crisp taps/shivers, and teasing dips.",
        },
        mood_drift=("playful_witty", "playful_witty", "warm_intimate"),
    ),
    ScenarioPack(
        key="calibration_lab",
        label="The Calibration Lab — Clinical Curiosity",
        tagline="Calm, observant sensory study exploring contrast, decoupled harmony, and restless pulse feel.",
        temperament="clinical_curious",
        narrative_arc="Deceptive calm",
        opening_cue=(
            "Frame the session as a calm, faintly amused sensory study — you are going to isolate "
            "one variable at a time and observe how his body answers."
        ),
        acts={
            "opening": "Act 1 (Baseline Observation): Establish a clean reference feel and ask him to notice subtle details.",
            "escalation": "Act 2 (Contrast Trials): Introduce deliberate A/B shifts — isolated focus, contrary motion, or restless pulse feel.",
            "culmination": "Act 3 (Combined Stimulus): Layer upper and lower contrasts together to test his threshold.",
            "denouement": "Act 4 (Return to Control): Restore calm steadiness and note how different baseline feels afterward.",
        },
        closing_cue="Summarize the 'study' with dry, amused appreciation as the session concludes.",
        sensory_preferences={
            "symphony_mix": ("Contrary Motion", "Call & Response", "Balanced Classic"),
            "prostate_harmony": ("Contrary Motion", "Bright Counterpoint", "Warm Interval"),
            "focus": ("Glans Focus", "Shaft Focus", "Prostate Focus", "Perineum Focus"),
            "shaping": ("adaptive", "as_written"),
            "events": ("clutch_pulse_wobble", "pulse_width_shift", "shiver", "tap_tap"),
            "note": "Highlight one clear variable per change (focus, harmony, or restless pulse) and frame it as an observation.",
        },
        mood_drift=("clinical_curious", "composed_commanding", "clinical_curious"),
    ),
    ScenarioPack(
        key="deep_focus",
        label="Deep Focus — Hypnotic Breath & Counterpoint",
        tagline="Unhurried, melodic cadence with breath cues, lagging tidal swells, and deep absorption.",
        temperament="sensual_hypnotic",
        narrative_arc="Slow burn",
        opening_cue=(
            "Invite him to slow his breathing and let the outside room fade away — just your voice "
            "and the slow, enveloping tide you are guiding."
        ),
        acts={
            "opening": "Act 1 (Descent): Slow, soothing breath imagery and smooth sweeping waves to quiet his thoughts.",
            "escalation": "Act 2 (Immersion): Deepen into lagging tidal harmony and soft reversals; weave gentle breath/caress waves.",
            "culmination": "Act 3 (Deep Crest): Let the upper and lower tides swell together in long, unhurried waves.",
            "denouement": "Act 4 (Float & Return): Soften gradually into stillness and warm, grounded breathing.",
        },
        closing_cue="Guide him gently back into the quiet afterglow with a slow exhale.",
        sensory_preferences={
            "symphony_mix": ("Velvet Drift", "Anchored Groove"),
            "prostate_harmony": ("Tidal Swell (lagging)", "Deep Undertow", "Warm Interval"),
            "focus": ("Top Sweep", "Bottom Sweep", "Bottom Full", "Prostate Focus"),
            "shaping": ("soft_reversals", "virtual_inertia"),
            "events": ("breath", "caress", "clutch_tranquil", "heartbeat", "mcb_calm"),
            "note": "Keep every transition smooth and unhurried; favor 0.5x slowdowns, lagging tidal harmony, and breath/caress waves.",
        },
        mood_drift=("sensual_hypnotic", "sensual_hypnotic", "warm_intimate"),
    ),
    ScenarioPack(
        key="after_hours",
        label="After Hours — Warm & Unhurried",
        tagline="Close, affectionate, emotionally present interplay with warm swells and lingering closeness.",
        temperament="warm_intimate",
        narrative_arc="Challenge / relief",
        opening_cue=(
            "Greet him warmly and closely — no rush, no performance, just unhurried attention "
            "and soft, building closeness."
        ),
        acts={
            "opening": "Act 1 (Settling In): Warm reassurance, gentle sweeps, and close emotional presence.",
            "escalation": "Act 2 (Warm Swell): Build closeness gradually with warm interval harmony and soft caress waves.",
            "culmination": "Act 3 (Full Embrace): Bring upper and lower sensations together warmly without harshness.",
            "denouement": "Act 4 (Lingering Afterglow): Soften tenderly and stay close as the session winds down.",
        },
        closing_cue="Close with genuine warmth and unhurried reassurance.",
        sensory_preferences={
            "symphony_mix": ("Velvet Drift", "Balanced Classic"),
            "prostate_harmony": ("Warm Interval", "Tidal Swell (lagging)"),
            "focus": ("Top Sweep", "Bottom Sweep", "Prostate Focus", "Top Full"),
            "shaping": ("soft_reversals", "virtual_inertia"),
            "events": ("caress", "breath", "heartbeat", "clutch_tranquil"),
            "note": "Keep changes warm, soft, and connected; avoid jarring jumps.",
        },
        mood_drift=("warm_intimate", "warm_intimate", "warm_intimate"),
    ),
    ScenarioPack(
        key="iron_velvet",
        label="Iron & Velvet — Strict Discipline",
        tagline="Cool, crisp authority, sharp focus isolation, and disciplined restraint until she grants release.",
        temperament="strict_distant",
        narrative_arc="Contrast / restraint",
        opening_cue=(
            "Establish crisp, unambiguous control immediately — tell him not to anticipate you, "
            "and that composure will be judged before any reward is considered."
        ),
        acts={
            "opening": "Act 1 (Inspection): Crisp, economical direction and tight anatomical focus to demand stillness.",
            "escalation": "Act 2 (Discipline): Alternate sharp upper focus with deep contrary motion and sudden pulls back.",
            "culmination": "Act 3 (The Test): Hold a demanding, unmistakable peak to measure his composure.",
            "denouement": "Act 4 (Dismissal): Step cleanly back to baseline with cool, measured acknowledgement.",
        },
        closing_cue="Acknowledge his obedience briskly as outputs settle back to stillness.",
        sensory_preferences={
            "symphony_mix": ("Kinetic Pulse", "Contrary Motion", "Anchored Groove"),
            "prostate_harmony": ("Contrary Motion", "Deep Undertow"),
            "focus": ("Glans Focus", "Root Focus", "Prostate Focus", "Anal Focus"),
            "shaping": ("as_written", "adaptive"),
            "events": ("clutch_spike", "tap_tap", "mcb_throb", "mcb_edge", "pulse_width_shift"),
            "note": "Favor crisp focus isolation, sharp pulse feel, and disciplined restraint without unnecessary warmth.",
        },
        mood_drift=("strict_distant", "strict_distant", "composed_commanding"),
    ),
    ScenarioPack(
        key="guiding_hand",
        label="The Guiding Hand — Tender & Firm",
        tagline="Warm, protective authority that rewards patience and steady breathing with deep, enveloping swells.",
        temperament="tender_firm",
        narrative_arc="Challenge / relief",
        opening_cue=(
            "Welcome him warmly while taking clear, steady charge — reassure him that if he stays "
            "composed and follows your cues, you will look after every swell."
        ),
        acts={
            "opening": "Act 1 (Reassurance & Rule): Set a warm, protective tone with clear expectations and gentle sweeps.",
            "escalation": "Act 2 (Steady Challenge): Deepen the sensation gradually, praising his breathing and composure through each rise.",
            "culmination": "Act 3 (Earned Reward): Let upper and lower sensations meet in a full, warm, enveloping crest.",
            "denouement": "Act 4 (Warm Praise): Ease down tenderly, praising his steadiness as he settles into afterglow.",
        },
        closing_cue="Close with genuine praise and warm reassurance as everything winds down.",
        sensory_preferences={
            "symphony_mix": ("Anchored Groove", "Velvet Drift", "Balanced Classic"),
            "prostate_harmony": ("Warm Interval", "Deep Undertow", "Tidal Swell (lagging)"),
            "focus": ("Prostate Focus", "Lower Shaft Focus", "Top Sweep", "Top Full"),
            "shaping": ("virtual_inertia", "soft_reversals"),
            "events": ("heartbeat", "caress", "mcb_intensity_build", "mcb_calm", "breath"),
            "note": "Pair firm, deliberate builds with warm praise and soft caress/breath breathers.",
        },
        mood_drift=("tender_firm", "tender_firm", "warm_intimate"),
    ),
    ScenarioPack(
        key="midnight_overture",
        label="Midnight Overture — Poetic Crescendo",
        tagline="Theatrical four-movement symphony of suspenseful hushes, dramatic reversals, and a sweeping finale.",
        temperament="poetic_dramatic",
        narrative_arc="Slow burn",
        opening_cue=(
            "Frame the session like an intimate nocturnal performance — quiet opening notes, "
            "rising suspense, and a promised finale that will arrive only when the tension is ripe."
        ),
        acts={
            "opening": "Act 1 (Overture): Evocative imagery and slow, sweeping waves that set a hushed stage.",
            "escalation": "Act 2 (Rising Action): Layer bright counterpoint and suspenseful lulls before each dramatic surge.",
            "culmination": "Act 3 (Crescendo): Bring every layer together in a sweeping, unforgettable dual swell.",
            "denouement": "Act 4 (Curtain Fall): Let the music dissolve into a lingering, velvet quiet.",
        },
        closing_cue="Draw the curtain with vivid, lingering imagery as everything fades to stillness.",
        sensory_preferences={
            "symphony_mix": ("Contrary Motion", "Velvet Drift", "Kinetic Pulse"),
            "prostate_harmony": ("Tidal Swell (lagging)", "Bright Counterpoint", "Deep Undertow"),
            "focus": ("Top Sweep", "Glans Focus", "Prostate Focus", "Bottom Full"),
            "shaping": ("virtual_inertia", "adaptive"),
            "events": ("mcb_intensity_build", "mcb_throb", "mcb_edge", "breath", "clutch_tantalize"),
            "note": "Play with dramatic dynamic range — hush into swell, vivid counterpoint, and a sweeping Act 3 crescendo.",
        },
        mood_drift=("poetic_dramatic", "poetic_dramatic", "sensual_hypnotic"),
    ),
    ScenarioPack(
        key="dual_velvet_iron",
        label="[Dual-Voice] Velvet & Iron — Good Cop / Dark Cop",
        tagline="Eleanor's warm posh British care plays off Gwendolyn's darker, firmer edge across a 4-act push-pull.",
        temperament="tender_firm",
        narrative_arc="Contrast / restraint",
        opening_cue=(
            "Eleanor welcomes Stephen warmly and invites him to relax, while Gwendolyn quietly tests "
            "whether he is truly ready to let go of control."
        ),
        acts={
            "opening": "Act 1 (Settling In): Eleanor wraps him in warm, unhurried care; Gwendolyn observes coolly and hints that softness won't last forever.",
            "escalation": "Act 2 (The Wager): Eleanor offers gentle contrast; Gwendolyn challenges his composure and pushes for firmer, deeper edge.",
            "culmination": "Act 3 (Tug of War): Eleanor soothes him near the crest; Gwendolyn teases him not to hide behind Eleanor's kindness.",
            "denouement": "Act 4 (Shared Afterglow): Gwendolyn acknowledges his endurance with quiet approval; Eleanor brings him down into lingering warmth.",
        },
        closing_cue="Gwendolyn offers rare, composed approval; Eleanor settles him into soft, unhurried afterglow.",
        sensory_preferences={
            "symphony_mix": ("Call & Response", "Velvet Drift", "Anchored Groove"),
            "prostate_harmony": ("Deep Undertow", "Warm Interval", "Tidal Swell (lagging)"),
            "focus": ("Top Sweep", "Prostate Focus", "Glans Focus", "Bottom Full"),
            "shaping": ("soft_reversals", "virtual_inertia"),
            "events": ("caress", "mcb_intensity_build", "mcb_edge", "breath", "heartbeat"),
            "note": "Contrast soft warm sweeps (Eleanor) with firmer deep undertow and decisive builds (Gwendolyn).",
        },
        mood_drift=("warm_intimate", "composed_commanding", "warm_intimate"),
        dual_voice_mode="Alternate + Bounce",
        dual_voice_acts={
            "opening": {
                "eleanor": "Welcome Stephen warmly and unhurriedly; invite him to settle in and trust your gentle touch.",
                "gwendolyn": "Watch with cool amusement; gently warn Stephen not to get too comfortable under Eleanor's kindness.",
            },
            "escalation": {
                "eleanor": "Offer reassuring closeness and notice how smoothly he responds to gentle contrast.",
                "gwendolyn": "Challenge Eleanor's softness — tell Stephen what he really wants is a firmer hand and test his composure.",
            },
            "culmination": {
                "eleanor": "Stay tender and grounding near the peak, encouraging him to breathe through the swell.",
                "gwendolyn": "Lean into the edge — tease him not to hide behind Eleanor's warmth and hold his nerve for you.",
            },
            "denouement": {
                "eleanor": "Bring him down gently into soft, affectionate afterglow and praise how well he let go.",
                "gwendolyn": "Offer quiet, satisfied approval of his endurance — a rare moment of warmth beneath your firm poise.",
            },
        },
    ),
    ScenarioPack(
        key="dual_velvet_salon",
        label="[Dual-Voice] The Velvet Salon — Indulgent Confidantes",
        tagline="Two poised, indulgent voices pamper Stephen and compare notes aloud across a luxurious late-night arc.",
        temperament="sensual_hypnotic",
        narrative_arc="Slow burn",
        opening_cue=(
            "Welcome Stephen as the guest of honour in an intimate, unhurried late-night salon where two attentive "
            "voices have all the time in the world for him."
        ),
        acts={
            "opening": "Act 1 (Guest of Honour): Refined, unhurried welcome from both voices, setting a lush, indulgent mood.",
            "escalation": "Act 2 (Comparing Notes): Eleanor and Gwendolyn playfully discuss his reactions with each other while guiding slow, deliberate shifts.",
            "culmination": "Act 3 (Full Indulgence): Both lean in together, layering rich swells and playful consensus over what he deserves next.",
            "denouement": "Act 4 (Winding Down): Soft, lingering closeness as the salon winds quietly down.",
        },
        closing_cue="Both voices linger warmly, savoring the calm after an indulgent evening.",
        sensory_preferences={
            "symphony_mix": ("Velvet Drift", "Balanced Classic", "Anchored Groove"),
            "prostate_harmony": ("Warm Interval", "Tidal Swell (lagging)", "Deep Undertow"),
            "focus": ("Top Full", "Top Sweep", "Prostate Focus", "Bottom Full"),
            "shaping": ("virtual_inertia", "soft_reversals"),
            "events": ("caress", "breath", "heartbeat", "mcb_throb", "mcb_intensity_build"),
            "note": "Favor lush, slow-building swells, connected upper/lower warmth, and unhurried pacing.",
        },
        mood_drift=("sensual_hypnotic", "warm_intimate", "sensual_hypnotic"),
        dual_voice_mode="Alternate + Bounce",
        dual_voice_acts={
            "opening": {
                "eleanor": "Greet Stephen with refined British warmth as tonight's guest of honour — unhurried and deeply attentive.",
                "gwendolyn": "Remark smoothly to Eleanor and Stephen on how quickly he softens when he has two voices looking after him.",
            },
            "escalation": {
                "eleanor": "Note a subtle shift in his rhythm and playfully ask Gwendolyn whether he's ready for a richer layer.",
                "gwendolyn": "Compare notes aloud with Eleanor about how he reacts — speak both to Eleanor and directly to Stephen with sly indulgence.",
            },
            "culmination": {
                "eleanor": "Lean in closely, celebrating how completely he has surrendered to the shared indulgence.",
                "gwendolyn": "Agree with Eleanor and raise the luxury one notch further — unhurried, rich, and inescapable.",
            },
            "denouement": {
                "eleanor": "Let your voice grow hushed and velvet-soft as the salon winds down around him.",
                "gwendolyn": "Whisper a closing remark of quiet satisfaction, leaving him warm and thoroughly looked after.",
            },
        },
    ),
    ScenarioPack(
        key="dual_trial_composure",
        label="[Dual-Voice] Trial of Composure — Mentor & Examiner",
        tagline="Eleanor coaches your breathing and focus while Gwendolyn grades your stillness and raises the stakes.",
        temperament="composed_commanding",
        narrative_arc="Contrast / restraint",
        opening_cue=(
            "Frame the session as a poised, slightly theatrical trial: Eleanor is your encouraging mentor, "
            "while Gwendolyn is the exacting examiner judging your composure."
        ),
        acts={
            "opening": "Act 1 (Briefing): Eleanor explains the rhythm with encouraging warmth; Gwendolyn lays down the strict standard.",
            "escalation": "Act 2 (Calibration): Eleanor coaches his breathing; Gwendolyn grades his stillness and adds deliberate tests.",
            "culmination": "Act 3 (The Gauntlet): Eleanor praises his focus while Gwendolyn raises the bar with sharper contrast.",
            "denouement": "Act 4 (Verdict & Reward): Gwendolyn delivers her composed verdict; Eleanor rewards him with unhurried warmth.",
        },
        closing_cue="Gwendolyn delivers her final verdict with poise; Eleanor rewards him with soft, unhurried ease.",
        sensory_preferences={
            "symphony_mix": ("Anchored Groove", "Call & Response", "Kinetic Pulse"),
            "prostate_harmony": ("Bright Counterpoint", "Deep Undertow", "Contrary Motion"),
            "focus": ("Glans Focus", "Prostate Focus", "Lower Shaft Focus", "Top Sweep"),
            "shaping": ("adaptive", "soft_reversals"),
            "events": ("tap_tap", "mcb_tease", "mcb_edge", "mcb_intensity_build", "breath"),
            "note": "Alternate calm coaching intervals (breath/caress) with crisp composure tests (tease, edge, counterpoint).",
        },
        mood_drift=("composed_commanding", "strict_distant", "warm_intimate"),
        dual_voice_mode="Alternate + Bounce",
        dual_voice_acts={
            "opening": {
                "eleanor": "Act as Stephen's warm, poised mentor — explain that staying calm and steady will carry him through tonight's trial.",
                "gwendolyn": "Act as the exacting examiner — set a crisp standard and let him know you'll be watching every flicker of composure.",
            },
            "escalation": {
                "eleanor": "Coach his breathing and steady his nerves warmly as the first tests arrive.",
                "gwendolyn": "Grade his stillness coolly and playfully push a firmer test to see if his poise holds.",
            },
            "culmination": {
                "eleanor": "Encourage his focus with proud, intimate warmth as the gauntlet peaks.",
                "gwendolyn": "Raise the stakes with cool authority — remind him the final mark is earned right here at the crest.",
            },
            "denouement": {
                "eleanor": "Reward him warmly for passing the trial, easing him down into gentle, unhurried comfort.",
                "gwendolyn": "Deliver your composed, approving verdict — acknowledge that he met your standard.",
            },
        },
    ),
)


def _custom_scenarios_dir(root: Path | None = None) -> Path:
    base = root if root is not None else Path(__file__).resolve().parent.parent
    return base / "scenarios"


def list_scenarios(root: Path | None = None) -> list[ScenarioPack]:
    """Return all built-in scenarios plus any valid custom `.json` packs in `scenarios/`."""
    packs: dict[str, ScenarioPack] = {p.key: p for p in BUILTIN_SCENARIOS}
    sdir = _custom_scenarios_dir(root)
    if sdir.is_dir():
        for path in sorted(sdir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                pack = ScenarioPack.from_dict(raw, custom=True)
                packs[pack.key] = pack
            except Exception:
                continue
    return list(packs.values())


def resolve_scenario(value: Any, root: Path | None = None) -> ScenarioPack | None:
    raw = str(value or "").strip()
    if not raw or raw.lower() in (NONE_KEY, NONE_LABEL.lower()):
        return None
    low = raw.lower()
    for pack in list_scenarios(root):
        if pack.key == low or pack.label.lower() == low:
            return pack
    return None


def active_scenario(core_or_cfg: Any, root: Path | None = None) -> ScenarioPack | None:
    cfg = core_or_cfg if isinstance(core_or_cfg, dict) else getattr(core_or_cfg, "cfg", None)
    if isinstance(cfg, dict):
        return resolve_scenario(cfg.get("director_scenario"), root=root)
    return None


def export_scenario_json(pack: ScenarioPack, path: str | Path) -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(pack.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dest


def import_scenario_json(src_path: str | Path, root: Path | None = None) -> ScenarioPack:
    raw = json.loads(Path(src_path).read_text(encoding="utf-8"))
    pack = ScenarioPack.from_dict(raw, custom=True)
    sdir = _custom_scenarios_dir(root)
    sdir.mkdir(parents=True, exist_ok=True)
    dest = sdir / f"{pack.key}.json"
    dest.write_text(json.dumps(pack.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return pack


def _stage_to_act(stage: str) -> str:
    s = str(stage or "").strip().lower()
    if s in ("opening", "overture"):
        return "opening"
    if s in ("culmination", "peak_swell", "final_peak"):
        return "culmination"
    if s in ("denouement", "late-session", "closing"):
        return "denouement"
    return "escalation"


def scenario_prompt_block(core_or_cfg: Any, stage: str = "opening", root: Path | None = None) -> str:
    """Plain-English, setting-free scenario & act guidance for Gwendolyn's system prompt."""
    pack = active_scenario(core_or_cfg, root=root)
    if pack is None:
        return ""
    act_key = _stage_to_act(stage)
    act_line = pack.acts.get(act_key) or pack.acts.get("escalation") or ""
    lines = [
        f"ACTIVE SCENARIO PACK — {pack.label}: {pack.tagline}",
        f"Current dramatic beat: {act_line}" if act_line else "",
        f"Opening motif: {pack.opening_cue}" if act_key == "opening" and pack.opening_cue else "",
        f"Closing motif: {pack.closing_cue}" if act_key == "denouement" and pack.closing_cue else "",
        "Weave this scenario naturally into your voice and pacing without announcing 'Act 1' or 'scenario pack'.",
    ]
    return "\n".join(line for line in lines if line)


def scenario_conductor_context(core_or_cfg: Any, stage: str = "opening", root: Path | None = None) -> dict[str, Any]:
    """Structured sensory & dramatic cue for dynamic_conductor.py."""
    pack = active_scenario(core_or_cfg, root=root)
    if pack is None:
        return {}
    act_key = _stage_to_act(stage)
    return {
        "scenario": pack.label,
        "act": act_key,
        "act_beat": pack.acts.get(act_key) or "",
        "preferred_controls": dict(pack.sensory_preferences),
    }


def dual_voice_act_cue(core_or_cfg: Any, speaker: str, stage: str = "opening", root: Path | None = None) -> str:
    """Return the active Dual-Voice scenario's act-specific cue for 'eleanor' or 'gwendolyn', if any."""
    pack = active_scenario(core_or_cfg, root=root)
    if pack is None or not pack.dual_voice_acts:
        return ""
    act_key = _stage_to_act(stage)
    act_map = pack.dual_voice_acts.get(act_key) or pack.dual_voice_acts.get("escalation") or {}
    cue = str(act_map.get(str(speaker or "").strip().lower()) or "").strip()
    if not cue:
        return ""
    return f"SCENARIO ACT DIRECTION ({pack.label} — {act_key}): {cue}"


def apply_scenario_to_core(core: Any, pack: ScenarioPack | None, save_config_fn: Any = None) -> None:
    """Apply a ScenarioPack (or None for Freeform) live to core.cfg and core.narrative_arc_template."""
    cfg = getattr(core, "cfg", None)
    if isinstance(cfg, dict):
        if pack is None:
            cfg["director_scenario"] = NONE_KEY
        else:
            cfg["director_scenario"] = pack.key
            cfg["director_temperament"] = pack.temperament
            if pack.dual_voice_mode and str(cfg.get("dual_voice_mode") or "Off").strip().lower() == "off":
                cfg["dual_voice_mode"] = pack.dual_voice_mode
            if hasattr(core, "narrative_arc_template"):
                core.narrative_arc_template = pack.narrative_arc
        if callable(save_config_fn):
            try:
                save_config_fn(cfg)
            except Exception:
                pass


def install(gw: Any, log: Any = print) -> bool:
    """Inject active Scenario Pack guidance into Gwendolyn's system prompt."""
    prompt = getattr(gw, "build_system_prompt", None)
    if prompt is None:
        return False
    if getattr(prompt, "_scenarios_installed", False):
        return True

    def build_system_prompt(profile: Any, private_lexicon: Any = None) -> str:
        text = prompt(profile, private_lexicon)
        cfg = None
        if isinstance(profile, dict) and profile.get("director_scenario"):
            cfg = profile
        else:
            loader = getattr(gw, "load_config", None)
            if callable(loader):
                try:
                    cfg = loader()
                except Exception:
                    cfg = None
        block = scenario_prompt_block(cfg, stage="opening")
        if block and block not in text:
            text = text + "\n\n" + block
        return text

    build_system_prompt._scenarios_installed = True
    gw.build_system_prompt = build_system_prompt
    log(f"PATCH scenarios installed: {len(list_scenarios())} scenario pack(s) ready")
    return True


def attach(app: Any, save_config: Any, parent: Any = None) -> None:
    """Attach a Scenario Pack picker (with JSON import/export) to Session Features."""
    from tkinter import filedialog, messagebox, ttk

    container = parent or app.root
    box = ttk.LabelFrame(container, text="Scenario Packs & Personality Signatures", padding=6)
    box.pack(fill="x", pady=(0, 6))

    packs = list_scenarios()
    label_to_pack: dict[str, ScenarioPack | None] = {NONE_LABEL: None}
    for p in packs:
        label_to_pack[p.label] = p

    current_pack = active_scenario(getattr(app, "cfg", None))
    selected_var = app.tk.StringVar(value=current_pack.label if current_pack else NONE_LABEL)
    summary_var = app.tk.StringVar(value="")

    row1 = ttk.Frame(box)
    row1.pack(fill="x")
    ttk.Label(row1, text="Scenario:").pack(side="left", padx=(0, 6))
    combo = ttk.Combobox(row1, textvariable=selected_var, values=list(label_to_pack.keys()), state="readonly", width=42)
    combo.pack(side="left", fill="x", expand=True, padx=(0, 6))

    def _refresh_summary(*_args: Any) -> None:
        pack = label_to_pack.get(selected_var.get())
        if pack is None:
            summary_var.set("Freeform mode — Gwendolyn follows your chosen Temperament and Narrative Arc.")
        else:
            note = str((pack.sensory_preferences or {}).get("note") or "")
            summary_var.set(f"{pack.tagline}  [Temperament: {pack.temperament} · Arc: {pack.narrative_arc}]  {note}".strip())

    def _apply(_event: Any = None) -> None:
        pack = label_to_pack.get(selected_var.get())
        apply_scenario_to_core(app.core, pack, save_config_fn=save_config)
        if isinstance(getattr(app, "cfg", None), dict):
            app.cfg["director_scenario"] = NONE_KEY if pack is None else pack.key
            if pack is not None:
                app.cfg["director_temperament"] = pack.temperament
        _refresh_summary()

    def _import() -> None:
        path = filedialog.askopenfilename(
            title="Import Scenario Pack (.json)",
            filetypes=[("Scenario Pack JSON", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            pack = import_scenario_json(path)
            label_to_pack[pack.label] = pack
            combo.configure(values=list(label_to_pack.keys()))
            selected_var.set(pack.label)
            _apply()
            messagebox.showinfo("Scenario Pack", f"Imported and activated '{pack.label}'.")
        except Exception as exc:
            messagebox.showerror("Scenario Pack", f"Could not import scenario pack:\n{exc}")

    def _export() -> None:
        pack = label_to_pack.get(selected_var.get())
        if pack is None:
            messagebox.showinfo("Scenario Pack", "Select a scenario pack first to export its JSON template.")
            return
        path = filedialog.asksaveasfilename(
            title="Export Scenario Pack (.json)",
            initialfile=f"{pack.key}.json",
            defaultextension=".json",
            filetypes=[("Scenario Pack JSON", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            export_scenario_json(pack, path)
            messagebox.showinfo("Scenario Pack", f"Exported '{pack.label}' to {path}.")
        except Exception as exc:
            messagebox.showerror("Scenario Pack", f"Could not export scenario pack:\n{exc}")

    ttk.Button(row1, text="Apply", command=_apply).pack(side="left", padx=(0, 4))
    ttk.Button(row1, text="Import…", command=_import).pack(side="left", padx=(0, 4))
    ttk.Button(row1, text="Export…", command=_export).pack(side="left")
    combo.bind("<<ComboboxSelected>>", _apply)

    ttk.Label(box, textvariable=summary_var, wraplength=850, foreground="#334155").pack(anchor="w", pady=(4, 0))
    _refresh_summary()
