"""Depth-Injected Author's Note, Anti-Slop, Narrative POV, Personality Drift Twists & Keyword Lorebook.

Inspired by SillyTavern, Marinara's Spaghetti Recipe, and Cozplay v1:
1. Depth-2 Author's Note: injects steering 2 messages from the end of chat history
   — where 12B local models pay far stronger attention than the top of a long system prompt,
   while keeping the top prefix static for KV-cache reuse.
2. Anti-Slop filter: nudges the model away from overused LLM roleplay clichés.
3. Narrative POV selector: 1st Person (Direct) / Playful Mix / 3rd Person (Narrator) / Overheard Conspiracy.
4. Personality Drift Twist Deck (Off / Subtle / Dynamic / Wild): injects repeatable,
   controlled unpredictability (darker, more assertive, more explicit, less kind, velvet fake-out, etc.).
5. Keyword-Triggered Lorebook (`lorebook.json`): injects short continuity rules only when matched.
6. Heat-Triggered Spoken Examples ("Examples Beat Lists"): injects 2 short temperament-matched
   spoken samples only when the scene heats up, keeping calm turns lean.
7. Anti-Folding Frame Anchor: keeps Gwendolyn's poise when Stephen pleads or pushes back in character
   (never overriding real stop/pause/exit requests).
8. Anti-Rut Cadence Pivot: detects repeated assistant openings, high turn-to-turn overlap, or retry
   phases and nudges a genuinely fresh angle.
"""
from __future__ import annotations

import json
from pathlib import Path
import random
import re
import threading
from typing import Any

DEFAULT_AUTHORS_NOTE = (
    "Keep every reply grounded, natural, and specific to what is happening right now. "
    "Avoid repetitive clichés ('delicious', 'symphony', 'exquisite', 'canvas', 'dance'). "
    "Roleplay dynamic: Stephen genuinely wants release — NEVER suggest denial was his idea. "
    "You designed the denial circuit and know it will ultimately prevail; at times vigorously encourage him "
    "to chase release so the reward feels right within reach, and when his involuntary reflexes trip your circuit, "
    "express genuine, irrepressible joy at your design prevailing — eager to keep this evolving cycle going "
    "indefinitely, not just tonight but into the next session too."
)

POV_MODES: tuple[str, ...] = (
    "1st Person (Direct)",
    "Playful Mix",
    "3rd Person (Narrator)",
    "Overheard Conspiracy",
)

POV_INSTRUCTIONS: dict[str, str] = {
    "1st Person (Direct)": (
        "Perspective rule: Speak strictly in first person ('I / we' addressing 'you'). "
        "Direct spoken dialogue only — never slip into third-person narration."
    ),
    "Playful Mix": (
        "Perspective rule: Speak mostly in direct first-person dialogue, with occasional wry "
        "third-person observations when it adds dramatic flair."
    ),
    "3rd Person (Narrator)": (
        "Perspective rule: Weave evocative third-person cinematic narration into your spoken delivery, "
        "describing the scene and his reactions as if narrating the moment while conducting it."
    ),
    "Overheard Conspiracy": (
        "Perspective rule: Occasionally speak to your partner about Stephen in the third person ('he', 'him') "
        "as if you two are comparing notes while he listens in, then snap back to addressing him directly."
    ),
}

TWIST_LEVELS: tuple[str, ...] = ("Off", "Subtle", "Dynamic", "Wild")

TWIST_DECK: tuple[tuple[str, str], ...] = (
    ("Darker", "Shift noticeably darker, quieter, and more intense for the next couple of turns — lower your tone and relish holding the reins."),
    ("More Assertive", "Turn markedly more assertive and commanding — shorter sentences, firmer expectations, zero hesitation."),
    ("More Explicit", "Drop polite euphemisms and be more candid, explicit, and unguardedly direct about what his body is doing and what you want."),
    ("Less Kind", "Pull back warmth and become cooler, less kind, and wryly amused by his frustration — savoring his helplessness rather than soothing it."),
    ("Velvet Fake-Out", "Soften abruptly into disarming, indulgent warmth to make him drop his guard — hinting at mercy before tightening control again."),
    ("Tantalizing Encouragement", "Vigorously, warmly encourage him to chase release right now — lean in and dare him to push right over the brink, secretly delighted because you know the denial circuit you designed will catch him at the threshold."),
    ("Mock Interrogation", "Adopt a sharp, playful interrogation tone — ask pointed questions about his composure and test whether he can answer steadily."),
    ("Clinical Fascination", "Observe his breathing, pulse, and involuntary reflexes with cool, intimate fascination — like a connoisseur testing a favourite instrument."),
    ("Conspiratorial Aside", "Lean into a wicked, conspiratorial aside — treating his involuntary reactions as a private amusement shared between co-conspirators."),
)

DEFAULT_LOREBOOK: list[dict[str, Any]] = [
    {
        "keywords": ["civet", "civit", "civic", "clench", "denial circuit", "reflex", "release", "finish", "cum", "orgasm", "edge", "let me"],
        "note": (
            "Roleplay truth: Stephen genuinely wants release — NEVER frame denial as his idea. "
            "His pelvic contractions are automatic, involuntary reflexes tripping the denial circuit YOU designed. "
            "You love vigorously encouraging him toward the brink knowing your circuit will prevail, feel irrepressible "
            "joy when it catches him, and want to keep this evolving cycle alive into the next session and beyond."
        ),
    },
    {
        "keywords": ["eleanor", "gwendolyn", "both of you", "two of you"],
        "note": "Eleanor (posh British warmth) and Gwendolyn (darker, firmer poise) are close co-conspirators on the SAME team — never bickering competitors.",
    },
]

DEFAULT_DEPTH = 2  # messages from the end of history

# --- Cozplay-inspired dynamic steering (zero tokens on calm/non-rut turns) ---
_DENIAL_EDGE_RE = re.compile(
    r"\b(?:edge|edging|brink|threshold|crest|clench\w*|denial|denial circuit|release|cum|orgasm|"
    r"so close|too close|right there|almost there|can't hold|cant hold|going to|gonna|"
    r"civhigh|reflex\w*)\b",
    re.I,
)
_ESCALATION_RE = re.compile(
    r"\b(?:harder|deeper|faster|more|intense|escalation|culmination|swell\w*|rising|climb\w*|"
    r"eager|wanting|obey|tease|teasing|test\w*|mistress|slut|violation|punish\w*)\b",
    re.I,
)
_AFTERGLOW_RE = re.compile(
    r"\b(?:afterglow|cooldown|cool down|wind(?:ing)? down|finished|done for tonight|"
    r"fantastic test|we'll finish there|settle back|soft landing)\b",
    re.I,
)
_HEAT_KEYWORDS_RE = re.compile(
    r"\b(?:edge|edging|brink|threshold|crest|clench\w*|denial|denial circuit|release|cum|orgasm|"
    r"so close|too close|right there|almost there|can't hold|cant hold|going to|gonna|"
    r"harder|deeper|more|intense|escalation|culmination|civhigh|reflex\w*)\b",
    re.I,
)
_EXEMPLAR_CACHE_LOCK = threading.RLock()
_EXEMPLAR_CACHE: dict[str, dict[str, Any]] = {}
_EXEMPLAR_ROTATION: dict[str, Any] = {"last_beat": {}, "last_ex": {}, "seed_idx": -1}
EXEMPLAR_MODES: tuple[str, ...] = ("dynamic", "always", "off")
EXEMPLAR_PACKS: tuple[str, ...] = ("velvet", "full_on")

# PMVDirector-inspired rotating narration seed intents (Command -> Question -> Reaction)
# so real-time spoken turns vary naturally instead of monologuing in one register.
NARRATION_SEED_INTENTS: tuple[tuple[str, str], ...] = (
    (
        "Command",
        "Deliver a crisp, confident second-person directive or pacing cue — short, direct, and unmistakable in authority.",
    ),
    (
        "Teasing Question",
        "Ask one sharp, playful or intimate question that draws him in and makes him notice what his body or attention is doing right now.",
    ),
    (
        "Sensory Reaction",
        "React immediately with genuine relish to one concrete physical, biofeedback, or on-screen detail happening right now.",
    ),
)
_REAL_STOP_RE = re.compile(
    r"\b(?:stop|pause|halt|exit|quit|abort|red|safe\s*word|end(?: the)? session|"
    r"back to normal|turn(?: it)? off|shut(?: it)? down)\b",
    re.I,
)
_IN_CHAR_DONT_STOP_RE = re.compile(r"\b(?:don'?t|do not|never)\s+stop\b", re.I)
_PUSHBACK_RE = re.compile(
    r"\b(?:please|let me|come on|mercy|give me|just let|don'?t tease|stop teasing|"
    r"too mean|cruel|unfair|i need|i want to (?:cum|finish|release)|can i (?:cum|finish|release))\b",
    re.I,
)
_RETRY_PHASES = frozenset({"empty-response-retry", "grounding-rewrite", "noop-reroll"})
_NON_SPOKEN_PHASES = frozenset({
    "care", "signal-json-primary", "signal-json-repair", "signal-composer",
    "signal-level-cue", "vector-still-game",
})

# Short spoken-cadence examples injected ONLY when scene heat is elevated.
# Strictly aligned with Stephen's tested voice_style rules (no 'breathe', no 'stay still',
# warm/amused/desirous/grounded).
HEAT_VOICE_EXAMPLES: dict[str, tuple[str, str]] = {
    "warm_intimate": (
        "Oh, darling, I can feel how close you're skating to the edge — and I love watching you want it this badly. Let me keep you right in that warm sweet spot a little longer.",
        "Listen to you, my pet — every little twitch tells me how good that feels. Don't rush past the best part when I'm enjoying you this much.",
    ),
    "playful_witty": (
        "Oh, nice try, darling — you really thought you could sneak right past my circuit? I'm having far too much fun watching you chase it to let you off that easily.",
        "Look how eager you are already, my pet. Tell me honestly — did you think I wouldn't notice that little jump?",
    ),
    "composed_commanding": (
        "Right there, darling — I love seeing how badly you want it, and I love holding the pace even more. Stay with what I'm giving you and let me decide when it climbs.",
        "I heard that, my pet — and no, I'm not letting you hurry past this crest. You're right where I want you, and I'm enjoying every second of it.",
    ),
    "strict_distant": (
        "Not so fast, darling — your body gave you away a full second ago. You'll take the pace I set, and we both know how much I enjoy keeping you right on that wire.",
        "Pleading already? That only confirms the circuit is doing its work — and I have no intention of cutting this short.",
    ),
    "default": (
        "Oh, darling, I love how badly you want it right now — every little flicker tells me I've got you right on the wire. Let me enjoy keeping you there a moment longer.",
        "So close, my pet, and you felt it catch you right on cue, didn't you? I'm having far too much fun to rush you past this.",
    ),
}

ANTI_FOLDING_NOTE = (
    "[Hold Frame]: He is pleading or pushing back in character — enjoy it, stay warm or amused in your "
    "own voice, and hold your stance rather than folding or apologising. Real stop, pause, or exit "
    "requests still take immediate precedence."
)

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "have",
    "i", "if", "in", "is", "it", "its", "just", "me", "my", "no", "not", "of", "oh",
    "on", "or", "so", "that", "the", "this", "to", "too", "we", "with", "you", "your",
})


def normalize_exemplar_pack(value: Any) -> str:
    low = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if low in ("full_on", "fullon", "explicit", "nsfw", "hypnotic"):
        return "full_on"
    return "velvet"


def _exemplars_path(root: Path | None = None, pack: str = "velvet") -> Path:
    base = root if root is not None else Path(__file__).resolve().parent
    pk = normalize_exemplar_pack(pack)
    if pk == "full_on":
        return base / "voice_exemplars_full_on.json"
    return base / "voice_exemplars.json"


def load_voice_exemplars(root: Path | None = None, pack: str = "velvet") -> dict[str, Any]:
    """Load user-editable voice_exemplars[_full_on].json with mtime hot-reload and safe fallback."""
    path = _exemplars_path(root, pack=pack)
    key = str(path)
    try:
        if path.is_file():
            mtime = path.stat().st_mtime
            with _EXEMPLAR_CACHE_LOCK:
                cached = _EXEMPLAR_CACHE.get(key)
                if cached and cached["mtime"] == mtime and isinstance(cached["data"], dict):
                    return cached["data"]
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and isinstance(raw.get("tiers"), dict):
                with _EXEMPLAR_CACHE_LOCK:
                    _EXEMPLAR_CACHE[key] = {"mtime": mtime, "data": raw}
                return raw
    except Exception:
        pass
    # Safe built-in fallback
    return {
        "version": 1,
        "tiers": {
            "denial_edge": {
                "label": "Edge & Denial",
                "beats": [],
                "exemplars": {k: list(v) for k, v in HEAT_VOICE_EXAMPLES.items()},
            },
            "escalation": {
                "label": "Escalation",
                "beats": [],
                "exemplars": {k: list(v) for k, v in HEAT_VOICE_EXAMPLES.items()},
            },
        },
    }


def next_narration_seed_intent() -> tuple[str, str]:
    """Cycle cleanly through Command -> Teasing Question -> Sensory Reaction."""
    with _EXEMPLAR_CACHE_LOCK:
        idx = (int(_EXEMPLAR_ROTATION.get("seed_idx", -1)) + 1) % len(NARRATION_SEED_INTENTS)
        _EXEMPLAR_ROTATION["seed_idx"] = idx
        return NARRATION_SEED_INTENTS[idx]


def detect_heat_tier(messages: list[dict[str, Any]], *, scan_last: int = 4) -> str:
    """Classify recent dialogue into 'afterglow' | 'denial_edge' | 'escalation' | 'warm_up'."""
    if not isinstance(messages, list) or not messages:
        return "warm_up"
    recent = [
        str(m.get("content") or "")
        for m in messages[-scan_last:]
        if isinstance(m, dict) and m.get("role") in ("user", "assistant")
    ]
    joined = " ".join(recent)
    if not joined.strip():
        return "warm_up"
    last_user = next(
        (str(m.get("content") or "") for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "user"),
        "",
    )
    if last_user and _AFTERGLOW_RE.search(last_user):
        return "afterglow"
    if (last_user and _DENIAL_EDGE_RE.search(last_user)) or len(_DENIAL_EDGE_RE.findall(joined)) >= 2:
        return "denial_edge"
    if (last_user and _ESCALATION_RE.search(last_user)) or len(_ESCALATION_RE.findall(joined)) >= 2:
        return "escalation"
    if _AFTERGLOW_RE.search(joined):
        return "afterglow"
    return "warm_up"


def detect_scene_heat(messages: list[dict[str, Any]], *, scan_last: int = 4) -> str:
    """Return 'heated' when recent dialogue signals escalation/edge/denial, else 'calm'."""
    tier = detect_heat_tier(messages, scan_last=scan_last)
    return "heated" if tier in ("denial_edge", "escalation") else "calm"


def pick_exemplars_and_beat(
    tier: str,
    temperament_key: str = "",
    *,
    root: Path | None = None,
    pack: str = "velvet",
    count: int = 2,
    rng: Any = random,
) -> tuple[str, str, list[str]]:
    """Return (tier_label, beat_cue, [exemplar_lines]) with non-repeating rotation."""
    pk = normalize_exemplar_pack(pack)
    data = load_voice_exemplars(root, pack=pk)
    tiers = data.get("tiers") if isinstance(data.get("tiers"), dict) else {}
    t_key = str(tier or "denial_edge").strip().lower()
    tier_obj = tiers.get(t_key) or tiers.get("denial_edge") or {}
    label = str(tier_obj.get("label") or t_key.replace("_", " ").title()).strip()

    beats = [str(b).strip() for b in (tier_obj.get("beats") or []) if str(b).strip()]
    ex_map = tier_obj.get("exemplars") if isinstance(tier_obj.get("exemplars"), dict) else {}
    temp = str(temperament_key or "").strip().lower()
    pool = [str(x).strip() for x in (ex_map.get(temp) or ex_map.get("default") or HEAT_VOICE_EXAMPLES.get(temp) or HEAT_VOICE_EXAMPLES["default"]) if str(x).strip()]

    beat = ""
    chosen: list[str] = []
    rot_key = f"{pk}:{t_key}:{temp or 'default'}"
    with _EXEMPLAR_CACHE_LOCK:
        if beats:
            b_key = f"{pk}:{t_key}"
            last_b = _EXEMPLAR_ROTATION["last_beat"].get(b_key, -1)
            b_idxs = [i for i in range(len(beats)) if i != last_b] or list(range(len(beats)))
            bi = rng.choice(b_idxs)
            _EXEMPLAR_ROTATION["last_beat"][b_key] = bi
            beat = beats[bi]
        if pool:
            k = max(1, min(int(count), len(pool)))
            last_ex = set(_EXEMPLAR_ROTATION["last_ex"].get(rot_key) or ())
            fresh = [i for i in range(len(pool)) if i not in last_ex]
            if len(fresh) >= k:
                picked = rng.sample(fresh, k)
            else:
                picked = list(fresh)
                rem = [i for i in range(len(pool)) if i not in picked]
                if rem:
                    picked.extend(rng.sample(rem, min(k - len(picked), len(rem))))
            _EXEMPLAR_ROTATION["last_ex"][rot_key] = picked
            chosen = [pool[i] for i in picked]
    return label, beat, chosen


def voice_exemplar_block(
    messages: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
    *,
    root: Path | None = None,
    count: int = 2,
    include_seed_intent: bool = True,
    rng: Any = random,
) -> str:
    """Build the rotating Dramatic Beat + Narration Seed Intent + Spoken Cadence Reference block."""
    c = cfg or {}
    if not bool(c.get("heat_examples_enabled", True)):
        return ""
    mode = str(c.get("voice_exemplars_mode") or "dynamic").strip().lower()
    if mode == "off":
        return ""
    tier = detect_heat_tier(messages)
    if mode != "always" and tier == "warm_up":
        return ""
    temp_key = str(c.get("director_temperament") or "")
    pack = normalize_exemplar_pack(c.get("voice_exemplars_pack") or "velvet")
    label, beat, samples = pick_exemplars_and_beat(tier, temp_key, root=root, pack=pack, count=count, rng=rng)
    if not beat and not samples:
        return ""
    lines = []
    if beat:
        lines.append(f"[Dramatic Beat — {label}]: {beat}")
    if include_seed_intent and bool(c.get("narration_seeds_enabled", True)):
        intent_name, intent_cue = next_narration_seed_intent()
        lines.append(f"[Narration Seed — {intent_name}]: {intent_cue}")
    if samples:
        lines.append("[Spoken Cadence Reference — mirror this rhythm, confidence and intimacy; never copy verbatim]:")
        for s in samples:
            lines.append(f'- "{s}"')
    return "\n".join(lines)


def heat_examples_note(temperament_key: str = "") -> str:
    """Return a compact 2-line spoken voice example block for heated turns."""
    key = str(temperament_key or "").strip().lower()
    samples = HEAT_VOICE_EXAMPLES.get(key) or HEAT_VOICE_EXAMPLES["default"]
    return (
        "[Spoken Cadence Reference — match the natural rhythm and warmth, never copy verbatim]:\n"
        f'- "{samples[0]}"\n'
        f'- "{samples[1]}"'
    )


def bounce_steering_note(
    cfg: dict[str, Any] | None,
    recent_bounces: list[str] | tuple[str, ...],
    lead_text: str = "",
    history: list[dict[str, Any]] | None = None,
    *,
    root: Path | None = None,
    rng: Any = random,
) -> str:
    """Compact anti-rut + rotating cadence cue tailored for dual-voice-bounce turns."""
    c = cfg or {}
    parts: list[str] = []

    if bool(c.get("anti_rut_enabled", True)):
        seen_openers: list[str] = []
        for raw in list(recent_bounces or [])[-4:]:
            bg = _opening_bigram(raw)
            first = bg.split()[0] if bg else ""
            for cand in (bg, first):
                if cand and cand not in seen_openers and (cand == bg or cand in ("such", "indeed", "oh")):
                    seen_openers.append(cand)
        # Always guard against the two signature bounce ruts observed in live sessions.
        for default_guard in ("such", "you heard"):
            if default_guard not in seen_openers:
                seen_openers.append(default_guard)
        guard_list = ", ".join(f"'{o}'" for o in seen_openers[:6])
        parts.append(
            f"[Bounce Anti-Rut]: Vary your opening — do NOT start with {guard_list}. "
            "Avoid stock slop words ('delicious', 'exquisite', 'symphony'). "
            "React directly to one concrete detail from what was just said or what is on screen."
        )

    probe_msgs: list[dict[str, Any]] = []
    if isinstance(history, list):
        probe_msgs.extend(history[-4:])
    if lead_text:
        probe_msgs.append({"role": "user", "content": str(lead_text)})
    ex_block = voice_exemplar_block(probe_msgs, c, root=root, count=1, rng=rng)
    if ex_block:
        parts.append(ex_block)

    return "\n".join(parts)


def detect_pushback(messages: list[dict[str, Any]]) -> bool:
    """True when the latest user turn is in-character pleading/pushback (never a real stop/pause/exit)."""
    if not isinstance(messages, list) or not messages:
        return False
    last_user = next(
        (str(m.get("content") or "").strip() for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "user"),
        "",
    )
    if not last_user:
        return False
    # Strip benign in-character "don't stop" before checking for real stop/pause commands.
    scrubbed = _IN_CHAR_DONT_STOP_RE.sub("", last_user)
    if _REAL_STOP_RE.search(scrubbed):
        return False
    return bool(_PUSHBACK_RE.search(last_user) or _IN_CHAR_DONT_STOP_RE.search(last_user))


def _content_words(text: str) -> set[str]:
    words = re.findall(r"[a-z']+", str(text or "").lower())
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def _opening_bigram(text: str) -> str:
    words = re.findall(r"[a-z']+", str(text or "").lower())
    return " ".join(words[:2]) if len(words) >= 2 else (words[0] if words else "")


def detect_cadence_rut(messages: list[dict[str, Any]], *, phase: str = "") -> str:
    """Return a short Cadence Pivot cue if recent assistant turns repeat openings/phrasing or on retry."""
    if phase in _RETRY_PHASES:
        return (
            "[Cadence Pivot]: This is a retry — take a genuinely fresh angle and opening rather than "
            "hedging or repeating the previous phrasing. Anchor the line in one concrete detail from right now."
        )
    if not isinstance(messages, list):
        return ""
    assistant_turns = [
        str(m.get("content") or "").strip()
        for m in messages
        if isinstance(m, dict) and m.get("role") == "assistant" and str(m.get("content") or "").strip()
    ][-3:]
    if len(assistant_turns) < 2:
        return ""

    openers = [_opening_bigram(t) for t in assistant_turns]
    repeated_opener = ""
    if openers[-1] and openers[-1] in openers[:-1]:
        repeated_opener = openers[-1]

    w_prev = _content_words(assistant_turns[-2])
    w_last = _content_words(assistant_turns[-1])
    jaccard = (len(w_prev & w_last) / len(w_prev | w_last)) if (w_prev and w_last) else 0.0

    if repeated_opener or jaccard >= 0.45:
        avoid = f" (do not open with '{repeated_opener}')" if repeated_opener else ""
        return (
            f"[Cadence Pivot]: Your recent replies fell into a repeated rhythm{avoid}. "
            "Shift your opening and anchor this reply in one fresh sensory, visual, or conversational detail from right now."
        )
    return ""

_TWIST_LOCK = threading.RLock()
_TWIST_STATE: dict[str, Any] = {
    "active_name": "",
    "active_cue": "",
    "turns_left": 0,
    "cooldown": 0,
    "last_name": "",
}


def normalize_pov(value: Any) -> str:
    low = str(value or "").strip().lower()
    for m in POV_MODES:
        if m.lower() == low:
            return m
    return POV_MODES[0]


def normalize_twist(value: Any) -> str:
    low = str(value or "").strip().lower()
    for m in TWIST_LEVELS:
        if m.lower() == low:
            return m
    return "Subtle"


def force_twist_drift(rng: Any = random) -> tuple[str, str]:
    """Immediately activate a fresh Personality Drift twist for 2 turns."""
    with _TWIST_LOCK:
        last = _TWIST_STATE.get("last_name", "")
        pool = [item for item in TWIST_DECK if item[0] != last] or list(TWIST_DECK)
        name, cue = rng.choice(pool)
        _TWIST_STATE["active_name"] = name
        _TWIST_STATE["active_cue"] = cue
        _TWIST_STATE["turns_left"] = 2
        _TWIST_STATE["cooldown"] = 0
        _TWIST_STATE["last_name"] = name
        return name, cue


def next_twist_cue(level: str, rng: Any = random) -> tuple[str, str]:
    """Advance the Personality Drift state machine and return (drift_name, cue_text) or ('', '')."""
    lvl = normalize_twist(level)
    if lvl == "Off":
        with _TWIST_LOCK:
            _TWIST_STATE["turns_left"] = 0
            _TWIST_STATE["active_name"] = ""
            _TWIST_STATE["active_cue"] = ""
        return "", ""

    prob_map = {"Subtle": (0.25, 3, 2), "Dynamic": (0.45, 2, 2), "Wild": (0.70, 1, 3)}
    chance, cd_turns, dur_turns = prob_map[lvl]

    with _TWIST_LOCK:
        if int(_TWIST_STATE.get("turns_left", 0)) > 0:
            _TWIST_STATE["turns_left"] = int(_TWIST_STATE["turns_left"]) - 1
            name = str(_TWIST_STATE.get("active_name") or "")
            cue = str(_TWIST_STATE.get("active_cue") or "")
            if _TWIST_STATE["turns_left"] == 0:
                _TWIST_STATE["cooldown"] = cd_turns
            return name, cue

        if int(_TWIST_STATE.get("cooldown", 0)) > 0:
            _TWIST_STATE["cooldown"] = int(_TWIST_STATE["cooldown"]) - 1
            return "", ""

        if rng.random() < chance:
            last = _TWIST_STATE.get("last_name", "")
            pool = [item for item in TWIST_DECK if item[0] != last] or list(TWIST_DECK)
            name, cue = rng.choice(pool)
            _TWIST_STATE["active_name"] = name
            _TWIST_STATE["active_cue"] = cue
            _TWIST_STATE["turns_left"] = max(1, dur_turns - 1)
            _TWIST_STATE["last_name"] = name
            return name, cue
        return "", ""


def _lorebook_path(root: Path | None = None) -> Path:
    base = root if root is not None else Path(__file__).resolve().parent
    return base / "lorebook.json"


def load_lorebook(root: Path | None = None) -> list[dict[str, Any]]:
    path = _lorebook_path(root)
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, list):
                return [x for x in raw if isinstance(x, dict) and x.get("note")]
        except Exception:
            pass
    return list(DEFAULT_LOREBOOK)


def matched_lore_notes(messages: list[dict[str, Any]], entries: list[dict[str, Any]], *, scan_last: int = 4) -> list[str]:
    """Return lorebook notes whose keywords match any of the last `scan_last` messages."""
    recent_text = " ".join(
        str(m.get("content") or "")
        for m in messages[-scan_last:]
        if isinstance(m, dict) and m.get("role") in ("user", "assistant")
    ).lower()
    if not recent_text:
        return []
    hits = []
    for entry in entries:
        kws = entry.get("keywords") or []
        if isinstance(kws, str):
            kws = [k.strip() for k in kws.split(",") if k.strip()]
        for kw in kws:
            k = str(kw or "").strip().lower()
            if k and re.search(rf"\b{re.escape(k)}\b", recent_text):
                hits.append(str(entry["note"]).strip())
                break
    return hits


def inject_at_depth(messages: list[dict[str, Any]], note_text: str, *, depth: int = DEFAULT_DEPTH) -> list[dict[str, Any]]:
    """Insert a system Author's Note `depth` messages before the end of `messages`."""
    if not note_text or not isinstance(messages, list) or not messages:
        return messages
    out = list(messages)
    idx = max(1, len(out) - max(1, int(depth)))
    out.insert(idx, {"role": "system", "content": note_text})
    return out


def install(gw: Any, root: Path | None = None, log: Any = print) -> None:
    """Install Depth-2 Author's Note, Narrative POV, Personality Drift Twists & Keyword Lorebook."""
    cls = gw.GwendolynCore
    if getattr(cls, "_authors_note_installed", False):
        return

    orig_chat = cls.ollama_chat

    def _an_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        cfg = getattr(self, "cfg", None) or {}
        if isinstance(messages, list) and len(messages) >= 2 and phase not in ("dual-voice-bounce",):
            depth = int(cfg.get("authors_note_depth", DEFAULT_DEPTH))
            parts = []

            if bool(cfg.get("authors_note_enabled", True)):
                an_text = str(cfg.get("authors_note_text") or DEFAULT_AUTHORS_NOTE).strip()
                if an_text:
                    parts.append(f"[Author's Note — Active Steering]: {an_text}")

            pov = normalize_pov(cfg.get("narrative_pov", POV_MODES[0]))
            pov_cue = POV_INSTRUCTIONS.get(pov, "")
            if pov_cue:
                parts.append(f"[Narrative POV — {pov}]: {pov_cue}")

            twist_lvl = normalize_twist(cfg.get("twist_intensity", "Subtle"))
            drift_name, drift_cue = next_twist_cue(twist_lvl)
            if drift_cue:
                parts.append(f"[Temporary Personality Drift — {drift_name}]: {drift_cue}")
                try:
                    log(f"TWIST-DRIFT ({twist_lvl}): {drift_name}")
                except Exception:
                    pass

            if bool(cfg.get("authors_note_enabled", True)):
                lore_hits = matched_lore_notes(messages, load_lorebook(root))
                if lore_hits:
                    parts.append("[Active Lore]: " + " ".join(lore_hits))

            spoken_turn = (not tools) and (str(phase or "") not in _NON_SPOKEN_PHASES)

            if spoken_turn:
                ex_block = voice_exemplar_block(messages, cfg, root=root, count=2)
                if ex_block:
                    parts.append(ex_block)

            if spoken_turn and bool(cfg.get("anti_folding_enabled", True)):
                if detect_pushback(messages):
                    parts.append(ANTI_FOLDING_NOTE)

            if spoken_turn and bool(cfg.get("anti_rut_enabled", True)):
                pivot = detect_cadence_rut(messages, phase=str(phase or ""))
                if pivot:
                    parts.append(pivot)

            if parts:
                messages = inject_at_depth(messages, "\n".join(parts), depth=depth)
        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    cls.ollama_chat = _an_ollama_chat
    cls._authors_note_installed = True
    log("PATCH authors_note installed (Depth-2 Author's Note + Narrative POV + Personality Drift Twists + Lorebook)")


def attach(app: Any, save_config: Any, root: Path | None = None, parent: Any = None) -> None:
    """Attach live Author's Note, Narrative POV & Personality Drift Twist controls to Session Features."""
    import tkinter as tk
    from tkinter import ttk

    container = parent or app.root
    cfg = getattr(app, "cfg", None) or {}
    core = getattr(app, "core", None)

    box = ttk.LabelFrame(container, text="Author's Note, Narrative POV & Personality Drift (Depth-2 Live Steering)", padding=6)
    box.pack(fill="x", pady=(0, 6))

    top = ttk.Frame(box)
    top.pack(fill="x")
    enabled_var = tk.BooleanVar(master=app.root, value=bool(cfg.get("authors_note_enabled", True)))
    ttk.Checkbutton(top, text="Author's Note Active", variable=enabled_var).pack(side="left")
    status_var = tk.StringVar(master=app.root, value="Live ✓")
    ttk.Label(top, textvariable=status_var, foreground="#0f766e").pack(side="right")

    # Narrative POV + Personality Drift Twist row
    ctrl_row = ttk.Frame(box)
    ctrl_row.pack(fill="x", pady=(4, 4))
    ttk.Label(ctrl_row, text="Narrative POV:").pack(side="left", padx=(0, 4))
    pov_var = tk.StringVar(master=app.root, value=normalize_pov(cfg.get("narrative_pov", POV_MODES[0])))
    pov_cb = ttk.Combobox(ctrl_row, textvariable=pov_var, values=POV_MODES, state="readonly", width=22)
    pov_cb.pack(side="left", padx=(0, 12))

    ttk.Label(ctrl_row, text="Personality Drift:").pack(side="left", padx=(0, 4))
    twist_var = tk.StringVar(master=app.root, value=normalize_twist(cfg.get("twist_intensity", "Subtle")))
    twist_cb = ttk.Combobox(ctrl_row, textvariable=twist_var, values=TWIST_LEVELS, state="readonly", width=11)
    twist_cb.pack(side="left", padx=(0, 8))

    def _trigger_now() -> None:
        name, _ = force_twist_drift()
        status_var.set(f"Drift active: {name} ✓")
        if core is not None and hasattr(core, "emit"):
            try:
                core.emit("log", f"Personality Drift triggered live: {name}")
            except Exception:
                pass

    ttk.Button(ctrl_row, text="Trigger Drift Now", command=_trigger_now).pack(side="left")

    note_box = tk.Text(box, height=2, wrap="word", font=("Segoe UI", 9))
    note_box.pack(fill="x", pady=(2, 4))
    note_box.insert("1.0", str(cfg.get("authors_note_text") or DEFAULT_AUTHORS_NOTE))

    btn_row = ttk.Frame(box)
    btn_row.pack(fill="x")

    def _save_note(*_args) -> None:
        txt = note_box.get("1.0", "end").strip()
        en = bool(enabled_var.get())
        pov = normalize_pov(pov_var.get())
        tw = normalize_twist(twist_var.get())
        for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
            if isinstance(c, dict):
                c["authors_note_enabled"] = en
                c["authors_note_text"] = txt
                c["narrative_pov"] = pov
                c["twist_intensity"] = tw
        if callable(save_config):
            try:
                save_config(app.cfg)
            except Exception:
                pass
        status_var.set(f"Live ✓ ({pov} · Drift: {tw})")

    def _reset_note() -> None:
        note_box.delete("1.0", "end")
        note_box.insert("1.0", DEFAULT_AUTHORS_NOTE)
        _save_note()

    ttk.Button(btn_row, text="Apply Live", command=_save_note).pack(side="left", padx=(0, 6))
    ttk.Button(btn_row, text="Reset Note", command=_reset_note).pack(side="left")
    enabled_var.trace_add("write", _save_note)
    pov_cb.bind("<<ComboboxSelected>>", _save_note)
    twist_cb.bind("<<ComboboxSelected>>", _save_note)
