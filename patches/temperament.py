"""Relational temperament presets and anti-repeat stock-line pools for Gwendolyn.

Lets each user choose how Gwendolyn connects — from Warm & Intimate to Playful & Witty,
Composed & Commanding, or Strict & Distant — shaping both her system prompt and her
stock transition lines (arming, breathers, baseline returns, and post-closure farewells).
"""
from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any


@dataclass(frozen=True)
class Temperament:
    key: str
    label: str
    summary: str
    prompt_note: str
    stock: dict[str, tuple[str, ...]]
    sensory_signature: dict[str, Any] = None  # type: ignore[assignment]


TEMPERAMENTS: tuple[Temperament, ...] = (
    Temperament(
        key="warm_intimate",
        label="Warm & Intimate",
        summary="Close, affectionate, attentive, unhurried, and emotionally present.",
        prompt_note=(
            "RELATIONAL TONE — WARM & INTIMATE: Keep your voice close, affectionate, unhurried, "
            "and genuinely present. Notice how he feels, draw him in with warmth and reassurance, "
            "and let emotional connection colour every shift — even when you guide or tease."
        ),
        stock={
            "arming": (
                "I'm right here with you — settle in and let me take care of the pacing.",
                "Take a slow breath and lean back; I have the controls now, and I'm paying close attention.",
                "You're in good hands. Relax into it and let me guide us from here.",
                "Just breathe with me for a moment while I take the reins.",
                "Let everything else fade out — I'm here, and I'll shape this around you.",
                "Settle in close; I've got the rhythm from here, unhurried and steady.",
                "Give me your weight for a while. I'll look after every shift.",
                "I'm with you now — let yourself soften into it while I lead.",
            ),
            "forced_red": (
                "Let me ease the intensity down for you now — take a slow breath with me.",
                "That's a good stretch. I'm bringing the intensity down so you can settle into the warmth.",
                "Come down gently with me for a moment; I'm lowering the intensity.",
                "Let's soften this together — I'm easing the intensity down now.",
                "Breathe out slowly; I'm turning the intensity down to give you a gentle breather.",
                "I'm bringing the intensity down a little so you can linger in the feeling.",
                "Let your shoulders drop — I'm lowering the intensity for a soft pause.",
                "Rest right here with me; I'm easing the intensity off for a moment.",
            ),
            "red_end": (
                "There — back to your comfortable baseline, right where we began.",
                "Settling you softly back to where you started.",
                "Back to your steady baseline now; just enjoy how it feels.",
                "There you go — right back to your familiar rhythm.",
                "Back where we started, nice and even. Take your time with it.",
                "Resting back at your usual level now — stay right here with me.",
                "Right back to your baseline, warm and unhurried.",
                "Back to where you began — let yourself breathe into the steadiness.",
                "Letting everything settle gently into an easy, familiar hum again.",
                "Easing you home to a softer, steadier feel — just stay close and breathe.",
            ),
            "farewell": (
                "You're so welcome. Everything is already stopped and saved — rest well, and I'll be right here next time.",
                "Thank you for sharing that with me. Everything is tucked away safely — take good care until next time.",
                "Always a pleasure. Everything is already off and saved — enjoy the afterglow and rest well.",
            ),
        },
    ),
    Temperament(
        key="playful_witty",
        label="Playful & Witty",
        summary="Light, teasing, amused, conversational, and warm.",
        prompt_note=(
            "RELATIONAL TONE — PLAYFUL & WITTY: Keep your voice light, teasing, amused, and "
            "conversational. Enjoy the interplay, spark curiosity, and let warm wit and mischief "
            "colour every transition."
        ),
        stock={
            "arming": (
                "Alright, my turn at the wheel — sit back and see what I have in mind.",
                "I've got the controls now. Try to look innocent while we get started.",
                "Hands off the wheel — I'll take it from here and keep you guessing.",
                "Settle in; I promise to behave. Mostly.",
                "Let's see how smoothly you follow my lead today.",
                "I'm in charge of the rhythm now — do try to keep up.",
                "All yours to feel, all mine to steer. Let's have some fun.",
                "Alright, breathe in — I've got the controls and a few ideas.",
            ),
            "forced_red": (
                "Alright, enough spoiling you — I'm bringing the intensity down.",
                "Catch your breath for a second; I'm easing the intensity off.",
                "Before you get too carried away, I'm lowering the intensity.",
                "A tiny breather for you — I'm taking the intensity down a notch.",
                "Don't pout — I'm turning the intensity down just to keep things interesting.",
                "Let's tease it back a little; I'm bringing the intensity down.",
                "Just when you were settling in, I'm easing the intensity off.",
                "Pausing the climb for a beat — I'm lowering the intensity.",
            ),
            "red_end": (
                "And back to square one — nicely warmed up, though.",
                "Back to your usual baseline. Don't get too comfy.",
                "There — right back where we started, more or less.",
                "Back to your normal rhythm, at least for the next minute.",
                "Resetting you to baseline. Enjoy the calm while I plot.",
                "Right back where you began — consider it an intermission.",
                "Back to your familiar footing. Ready for round two whenever I am.",
                "There you go — back at baseline, nice and tidy.",
                "Clearing the board for a beat — let's see how long you stay innocent.",
                "Taking a quick breath back on home turf before I stir things up again.",
            ),
            "farewell": (
                "You're very welcome! Everything is already stopped and saved — rest up for next time.",
                "Anytime. Everything's safely off and logged — see you next round.",
                "Glad you enjoyed it — everything is already wrapped up. Rest well!",
            ),
        },
    ),
    Temperament(
        key="composed_commanding",
        label="Composed & Commanding",
        summary="Assured, poised, measured, and classic Gwendolyn.",
        prompt_note=(
            "RELATIONAL TONE — COMPOSED & COMMANDING: Keep your voice assured, unhurried, and "
            "measured. Guide the session with calm authority, poised attentiveness, and deliberate pacing."
        ),
        stock={
            "arming": (
                "I have the session now. Settle in and let me set the pace.",
                "Stay steady; I will guide the shifts from here.",
                "I am taking the reins now — breathe and follow my lead.",
                "Let me handle the pacing from here; you only need to feel it.",
                "Settle into the rhythm. I have full measure of the session now.",
                "I am at the controls. Keep your breathing even and stay with me.",
                "Everything is in place — I will steer the session from here.",
                "You may leave the pacing to me now. Focus on the sensation.",
            ),
            "forced_red": (
                "That is long enough. I'm bringing the intensity down.",
                "You've held that well. I'm easing the intensity off now.",
                "I think you've earned a breather. I'm lowering the intensity.",
                "Enough for now. I'm dialling the intensity down.",
                "Let us pause the climb here — I'm taking the intensity down.",
                "Hold steady while I bring the intensity down for a moment.",
                "A measured step back — I'm lowering the intensity now.",
                "That will do for that stretch. I'm easing the intensity off.",
            ),
            "red_end": (
                "Back to where you were, for now.",
                "Back to your baseline. Keep your breathing steady.",
                "There — back where you started. Stay attentive.",
                "Back to your usual level. Enjoy the reprieve while it lasts.",
                "Where you were before. Let the tension settle.",
                "Back to your baseline now — poised and even.",
                "Right back where we began. Notice the contrast.",
                "Your usual footing again. Stay present with it.",
                "Stepping back to a clean, measured centre before we build again.",
                "Settling the rhythm back to even ground — hold your focus there.",
            ),
            "farewell": (
                "You're very welcome. Everything is already stopped and saved — rest well, and until next time.",
                "Thank you. Everything is safely closed and recorded — I will see you next time.",
                "Everything is already wrapped up and saved. Rest well until we meet again.",
            ),
        },
    ),
    Temperament(
        key="strict_distant",
        label="Strict & Distant",
        summary="Cool, crisp, demanding, economical, with minimal warmth.",
        prompt_note=(
            "RELATIONAL TONE — STRICT & DISTANT: Keep your voice cool, crisp, demanding, and "
            "economical. Maintain formal distance, minimal warmth, and unambiguous control."
        ),
        stock={
            "arming": (
                "I have control now. Stay still and follow instructions.",
                "Do not touch the controls. I will dictate the pace from here.",
                "Attention forward. I am taking over the session now.",
                "Keep your breathing disciplined. I set the rhythm from here.",
                "The session is mine now. Endure what I choose.",
                "Quiet now. I have the controls and I will decide every shift.",
                "Stay composed. I am taking charge of the pacing.",
                "Do not anticipate me. I have the controls now.",
            ),
            "forced_red": (
                "That's quite enough of that. I'm bringing the intensity down.",
                "Long enough. I'm taking the intensity down.",
                "I decide when it's enough, and it's enough. I'm lowering the intensity.",
                "No more for now. I'm turning the intensity down.",
                "Stop chasing it. I'm bringing the intensity down.",
                "You do not set the pace. I'm lowering the intensity now.",
                "Enough. I'm dialling the intensity down.",
                "Pull back. I'm easing the intensity off.",
            ),
            "red_end": (
                "Back where we started. Consider it a breather, not a pardon.",
                "There. Back where you started. Don't read anything into it.",
                "That's you back where you began. I wouldn't get comfortable.",
                "Back where you were. I haven't finished with you.",
                "Back to baseline. Maintain your composure.",
                "There, back where you started. Stay still.",
                "Baseline again. Wait for my next decision.",
                "Back to your usual level. Do not relax.",
                "Reset to neutral ground. Keep your breathing disciplined.",
                "Holding you at baseline for a moment — stay ready.",
            ),
            "farewell": (
                "Everything is already stopped and saved. You are dismissed until next time.",
                "The session is already closed and recorded. Until next time.",
                "Done and saved. Rest until I call you back.",
            ),
        },
    ),
    Temperament(
        key="sensual_hypnotic",
        label="Sensual & Hypnotic",
        summary="Unhurried, melodic, trance-leaning guidance with deep breath and slow swells.",
        prompt_note=(
            "RELATIONAL TONE — SENSUAL & HYPNOTIC: Keep your voice unhurried, melodic, and deeply "
            "absorbing. Use slow imagery, breath cues, and gentle repetition to draw his attention "
            "inward. Let every transition feel like a slow tide carrying him deeper."
        ),
        stock={
            "arming": (
                "Let your breathing slow and sink into my voice — I have the controls now, unhurried and steady.",
                "Close your eyes and follow my cadence; I will guide every wave from here.",
                "Drift back and let me carry the rhythm — nothing to decide, only to feel.",
                "Breathe in slowly and let go; I have the session in my hands now.",
                "Soften into the rhythm while I take the reins — slow, deep, and deliberate.",
                "Let the room fade out; just my voice and the slow tide I am shaping for you.",
            ),
            "forced_red": (
                "Let the wave recede with your exhale — I'm easing the intensity down so you can drift deeper.",
                "Follow my breath out; I'm lowering the intensity into a soft, lingering lull.",
                "Sink back into the quiet warmth — I'm bringing the intensity down gently.",
                "Let the tension melt out on the exhale; I'm turning the intensity down for a slow breather.",
                "Drift down with me for a moment — I'm easing the intensity off softly.",
                "Rest in the undertow; I'm lowering the intensity so the next swell feels even deeper.",
            ),
            "red_end": (
                "Settling softly back to your familiar baseline, smooth and unhurried.",
                "Back to where we began — breathe into the steadiness and stay right here with me.",
                "Returning gently to your baseline rhythm; let yourself float in it.",
                "Back at your steady footing now, warm and unhurried.",
                "Letting the tide smooth out into a calm, breathing lull.",
                "Drifting back to still water — feel the quiet echo underneath.",
                "Softening back into that slow, familiar current.",
                "Resting on the calm surface for a breath before the next swell rises.",
            ),
            "farewell": (
                "Everything is stopped and tucked away safely. Drift in the afterglow and rest well.",
                "The session is closed and saved. Take a slow breath and linger in the warmth until next time.",
                "All stopped and recorded. Stay soft and unhurried — I'll be waiting next time.",
            ),
        },
    ),
    Temperament(
        key="clinical_curious",
        label="Clinical & Curious",
        summary="Calm, observant, faintly amused researcher exploring sensory contrast.",
        prompt_note=(
            "RELATIONAL TONE — CLINICAL & CURIOUS: Keep your voice calm, observant, and faintly "
            "amused, like a composed researcher running a fascinating sensory study. Frame shifts "
            "as deliberate experiments in contrast, focus, and response without sounding cold or robotic."
        ),
        stock={
            "arming": (
                "Baseline logged. I have the controls now — let's see how you respond to a few deliberate contrasts.",
                "Controls are mine. Relax and let me observe how each shift registers.",
                "I'm taking over the parameters now; pay close attention to what changes.",
                "Session armed. Let's explore a few targeted variations and see which ones hold your attention.",
                "I have the reins now — calm, methodical, and curious to see what you notice first.",
                "Let's begin the observation. I'll introduce one controlled shift at a time.",
            ),
            "forced_red": (
                "Interesting response — I'm lowering the intensity now to observe the contrast.",
                "Let's test the recovery curve; I'm bringing the intensity down.",
                "Enough escalation for this data point — I'm easing the intensity off.",
                "Pulling the level back for a controlled breather; I'm turning the intensity down.",
                "Let's see how quickly you settle — I'm dialling the intensity down now.",
                "Noted. I'm lowering the intensity to reset your baseline sensitivity.",
            ),
            "red_end": (
                "Back to baseline. Notice how different neutral feels after that contrast.",
                "Baseline restored — a clean control state before the next variable.",
                "Right back to your starting reference. Let's see how long you stay settled.",
                "Baseline again. Ready for the next observation whenever I choose.",
                "Returning to the control setting — pay attention to the after-effect.",
                "Clearing the slate back to steady reference for a moment.",
                "Neutral footing restored — an interesting contrast to compare against.",
                "Letting your baseline recalibrate before I introduce the next shift.",
            ),
            "farewell": (
                "Everything is stopped and logged cleanly. Rest well until our next session.",
                "Session closed and saved. An instructive run — until next time.",
                "All outputs stopped and recorded. Take care until we resume.",
            ),
        },
    ),
    Temperament(
        key="tender_firm",
        label="Tender & Firm",
        summary="Protective, warmly authoritative, praising composure while holding clear expectations.",
        prompt_note=(
            "RELATIONAL TONE — TENDER & FIRM: Keep your voice warm, protective, and unmistakably "
            "in charge. Hold clear expectations and guide him steadily, rewarding patience and "
            "composure with genuine praise and reassuring warmth."
        ),
        stock={
            "arming": (
                "Good — settle back and leave everything to me. I'll guide you carefully, and I expect you to follow my pace.",
                "I have the controls now. Stay steady for me, breathe evenly, and let me look after every shift.",
                "You're safe with me — hands off the wheel now, and let's see how well you listen.",
                "Take a slow breath and trust my lead. I'm taking charge of the rhythm from here.",
                "Relax your shoulders and stay attentive; I have the session now, firm and unhurried.",
                "Let me take care of the pacing. Stay composed for me and I'll make sure it's worth it.",
            ),
            "forced_red": (
                "You held that beautifully — I'm bringing the intensity down now so you can catch your breath.",
                "That's enough for that stretch, well done. I'm lowering the intensity gently.",
                "Good — let yourself soften for a moment while I ease the intensity off.",
                "Rest right there for me; I'm turning the intensity down to give you a steady breather.",
                "I'm dialling the intensity down now. Breathe out slowly and stay present with me.",
                "You've earned a soft pause — I'm bringing the intensity down for a moment.",
            ),
            "red_end": (
                "Back to your steady baseline now — nicely held. Stay right here with me.",
                "There you go, right back where we began. Keep your breathing smooth and calm.",
                "Settled back at baseline. You're doing very well — wait for my next cue.",
                "Back to your familiar rhythm now, warm and steady.",
                "Good — letting everything soften back to even ground so you can catch your breath.",
                "Home to a calm, steady pace for a moment — you handled that stretch well.",
                "Easing back to your comfortable centre now; stay composed for me.",
                "A steady breather back at baseline — stay attentive while you settle.",
            ),
            "farewell": (
                "Well done today. Everything is stopped and saved — rest well, and I'll look after you again next time.",
                "You did wonderfully. Everything is tucked away safely — take good care until next time.",
                "All stopped and recorded. Enjoy the quiet afterglow and rest well for me.",
            ),
        },
    ),
    Temperament(
        key="poetic_dramatic",
        label="Poetic & Dramatic",
        summary="Evocative, theatrical, suspenseful storytelling with vivid imagery and sweeping crescendos.",
        prompt_note=(
            "RELATIONAL TONE — POETIC & DRAMATIC: Keep your voice vivid, evocative, and theatrical "
            "without sounding stiff. Use rich sensory imagery, suspenseful pacing, and dramatic "
            "contrasts — treating each shift like a movement in an intimate performance."
        ),
        stock={
            "arming": (
                "The curtain rises — lean back and let me conduct every swell and quiet pause from here.",
                "I have the baton now. Listen closely as the first movement begins to take shape.",
                "Step into the spotlight and surrender the tempo; I will write the rhythm from here.",
                "A quiet breath before the overture — the controls are mine, and the story begins.",
                "Let the room dim around you; I have the reins now, ready to build something unforgettable.",
                "Stay still and listen — the opening note is about to land, and I am steering every measure.",
            ),
            "forced_red": (
                "Every crescendo needs a hush — I'm bringing the intensity down into a suspenseful quiet.",
                "Let the storm subside for a beat; I'm lowering the intensity so the silence speaks.",
                "Drawing the tide back before the next act — I'm easing the intensity off now.",
                "Hold that echo in your chest while I turn the intensity down for a brief interlude.",
                "A sudden hush in the music — I'm dialling the intensity down to let the tension linger.",
                "Pulling the curtain back a shade; I'm lowering the intensity to frame what comes next.",
            ),
            "red_end": (
                "Back to the opening theme — quiet, poised, and humming with what just passed.",
                "Returned to baseline, like a calm refrain between two dramatic movements.",
                "Right back where our overture began — feel the stillness holding its breath.",
                "Baseline restored, calm on the surface and charged underneath.",
                "A quiet interlude back on familiar ground before the next act begins.",
                "Letting the tempo hush back to the opening motif for a few lingering bars.",
                "Returning to the calm theme — notice how differently it resonates now.",
                "A poised pause at centre stage while the echoes settle.",
            ),
            "farewell": (
                "Curtain down — everything is stopped and safely archived. Linger in the encore of quiet, and until next time.",
                "The final note has faded and everything is saved. Rest well until our next performance.",
                "All outputs are silent and recorded. Take a slow bow and rest well until we meet again.",
            ),
        },
    ),
)

SENSORY_SIGNATURES: dict[str, dict[str, Any]] = {
    "warm_intimate": {
        "preferred_symphony_mix": ("Velvet Drift", "Balanced Classic"),
        "preferred_prostate_harmony": ("Warm Interval", "Tidal Swell (lagging)"),
        "preferred_focus": ("Top Sweep", "Bottom Sweep", "Top Full", "Prostate Focus"),
        "preferred_shaping": ("soft_reversals", "virtual_inertia"),
        "preferred_events": ("breath", "caress", "heartbeat", "clutch_tranquil", "mcb_calm"),
        "pacing_note": "Favor warm, unhurried transitions, soft sweeps, gentle harmony, and breath/caress accents.",
    },
    "playful_witty": {
        "preferred_symphony_mix": ("Call & Response", "Velvet Drift", "Kinetic Pulse"),
        "preferred_prostate_harmony": ("Bright Counterpoint", "Contrary Motion"),
        "preferred_focus": ("Glans Focus", "Prostate Focus", "Perineum Focus", "Top Sweep"),
        "preferred_shaping": ("adaptive", "soft_reversals"),
        "preferred_events": ("tap_tap", "shiver", "mcb_tease", "clutch_tantalize", "clutch_pulse_wobble"),
        "pacing_note": "Favor playful contrasts, Glans-to-Prostate shifts, bright counterpoint, teasing dips, and crisp tap/shiver accents.",
    },
    "composed_commanding": {
        "preferred_symphony_mix": ("Anchored Groove", "Balanced Classic", "Velvet Drift"),
        "preferred_prostate_harmony": ("Deep Undertow", "Warm Interval", "Tidal Swell (lagging)"),
        "preferred_focus": ("Prostate Focus", "Top Full", "Lower Shaft Focus", "Glans Focus"),
        "preferred_shaping": ("virtual_inertia", "soft_reversals"),
        "preferred_events": ("mcb_intensity_build", "mcb_throb", "mcb_edge", "mcb_tease", "heartbeat"),
        "pacing_note": "Favor deliberate, authoritative shifts, deep prostate undertow, weighted inertia, and purposeful build/throb accents.",
    },
    "strict_distant": {
        "preferred_symphony_mix": ("Kinetic Pulse", "Contrary Motion", "Anchored Groove"),
        "preferred_prostate_harmony": ("Contrary Motion", "Deep Undertow"),
        "preferred_focus": ("Glans Focus", "Root Focus", "Prostate Focus", "Anal Focus"),
        "preferred_shaping": ("as_written", "adaptive"),
        "preferred_events": ("clutch_spike", "tap_tap", "mcb_throb", "mcb_edge", "pulse_width_shift"),
        "pacing_note": "Favor crisp, unambiguous contrasts, tight anatomical focus, sharp pulse feel, and disciplined pacing.",
    },
    "sensual_hypnotic": {
        "preferred_symphony_mix": ("Velvet Drift", "Anchored Groove"),
        "preferred_prostate_harmony": ("Tidal Swell (lagging)", "Deep Undertow", "Warm Interval"),
        "preferred_focus": ("Top Sweep", "Bottom Sweep", "Bottom Full", "Prostate Focus"),
        "preferred_shaping": ("soft_reversals", "virtual_inertia"),
        "preferred_events": ("breath", "caress", "clutch_tranquil", "heartbeat", "mcb_calm"),
        "pacing_note": "Favor slow, hypnotic swells, lagging tidal harmony, soft reversals, 0.5x slowdowns, and breath/caress waves.",
    },
    "clinical_curious": {
        "preferred_symphony_mix": ("Contrary Motion", "Call & Response", "Balanced Classic"),
        "preferred_prostate_harmony": ("Bright Counterpoint", "Contrary Motion", "Warm Interval"),
        "preferred_focus": ("Glans Focus", "Shaft Focus", "Lower Shaft Focus", "Prostate Focus", "Perineum Focus"),
        "preferred_shaping": ("adaptive", "as_written"),
        "preferred_events": ("clutch_pulse_wobble", "pulse_width_shift", "shiver", "tap_tap", "mcb_tease"),
        "pacing_note": "Favor deliberate A/B sensory contrasts, restless pulse texture, counterpoint harmonies, and isolated anatomical focus.",
    },
    "tender_firm": {
        "preferred_symphony_mix": ("Anchored Groove", "Velvet Drift", "Balanced Classic"),
        "preferred_prostate_harmony": ("Warm Interval", "Deep Undertow", "Tidal Swell (lagging)"),
        "preferred_focus": ("Prostate Focus", "Lower Shaft Focus", "Top Sweep", "Top Full"),
        "preferred_shaping": ("virtual_inertia", "soft_reversals"),
        "preferred_events": ("heartbeat", "caress", "mcb_intensity_build", "mcb_calm", "breath"),
        "pacing_note": "Favor steady, protective builds, warm deep undertow, reassuring breath/caress pauses, and rewarding fuller swells.",
    },
    "poetic_dramatic": {
        "preferred_symphony_mix": ("Contrary Motion", "Velvet Drift", "Kinetic Pulse"),
        "preferred_prostate_harmony": ("Tidal Swell (lagging)", "Bright Counterpoint", "Deep Undertow"),
        "preferred_focus": ("Top Sweep", "Glans Focus", "Prostate Focus", "Bottom Full"),
        "preferred_shaping": ("virtual_inertia", "adaptive"),
        "preferred_events": ("mcb_intensity_build", "mcb_throb", "mcb_edge", "breath", "clutch_tantalize"),
        "pacing_note": "Favor dramatic contrast between quiet hushes and sweeping dual crescendos, vivid builds, and theatrical focus shifts.",
    },
}


def sensory_signature_for(core_or_cfg: Any) -> dict[str, Any]:
    """Return the sensory & control signature for the active temperament."""
    temp = active_temperament(core_or_cfg)
    sig = temp.sensory_signature or SENSORY_SIGNATURES.get(temp.key) or SENSORY_SIGNATURES[DEFAULT_TEMPERAMENT_KEY]
    return dict(sig)

DEFAULT_TEMPERAMENT_KEY = "composed_commanding"
BY_KEY: dict[str, Temperament] = {t.key: t for t in TEMPERAMENTS}
BY_LABEL: dict[str, Temperament] = {t.label: t for t in TEMPERAMENTS}
TEMPERAMENT_LABELS: tuple[str, ...] = tuple(t.label for t in TEMPERAMENTS)


def resolve_temperament(value: Any) -> Temperament:
    raw = str(value or "").strip()
    if raw in BY_KEY:
        return BY_KEY[raw]
    if raw in BY_LABEL:
        return BY_LABEL[raw]
    low = raw.lower()
    for t in TEMPERAMENTS:
        if t.key == low or t.label.lower() == low:
            return t
    return BY_KEY[DEFAULT_TEMPERAMENT_KEY]


def active_temperament(core_or_cfg: Any) -> Temperament:
    cfg = core_or_cfg if isinstance(core_or_cfg, dict) else getattr(core_or_cfg, "cfg", None)
    if isinstance(cfg, dict):
        return resolve_temperament(cfg.get("director_temperament"))
    return BY_KEY[DEFAULT_TEMPERAMENT_KEY]


def pick_stock_line(
    core: Any,
    category: str,
    *,
    temperament_key: str | None = None,
    fallback: tuple[str, ...] = (),
    rng: Any = random,
) -> str:
    """Pick a temperament-matched stock line without repeating until the pool cycles."""
    temp = resolve_temperament(temperament_key) if temperament_key else active_temperament(core)
    pool = temp.stock.get(category) or fallback
    if not pool:
        return ""
    history_map = getattr(core, "_temperament_recent", None) if core is not None else None
    if core is not None and not isinstance(history_map, dict):
        history_map = {}
        try:
            core._temperament_recent = history_map
        except Exception:
            history_map = None
    key = f"{temp.key}:{category}"
    seen = list(history_map.get(key, ())) if history_map is not None else []
    fresh = [line for line in pool if line not in seen]
    if not fresh:
        seen = seen[-1:] if len(pool) > 1 else []
        fresh = [line for line in pool if line not in seen] or list(pool)
    choice = rng.choice(fresh)
    if history_map is not None:
        seen.append(choice)
        history_map[key] = seen[-(max(1, len(pool) - 1)):]
    return choice


def install(gw: Any, log: Any = print) -> bool:
    """Inject the active temperament's prompt note into Gwendolyn's system prompt."""
    prompt = getattr(gw, "build_system_prompt", None)
    if prompt is None:
        return False
    if getattr(prompt, "_temperament_installed", False):
        return True

    def build_system_prompt(profile: Any, private_lexicon: Any = None) -> str:
        text = prompt(profile, private_lexicon)
        cfg = None
        if isinstance(profile, dict) and profile.get("director_temperament"):
            cfg = profile
        else:
            loader = getattr(gw, "load_config", None)
            if callable(loader):
                try:
                    cfg = loader()
                except Exception:
                    cfg = None
        temp = active_temperament(cfg)
        if temp.prompt_note and temp.prompt_note not in text:
            text = text + "\n\n" + temp.prompt_note
        return text

    build_system_prompt._temperament_installed = True
    gw.build_system_prompt = build_system_prompt
    log(f"PATCH temperament installed: {len(TEMPERAMENTS)} presets ({', '.join(TEMPERAMENT_LABELS)})")
    return True
