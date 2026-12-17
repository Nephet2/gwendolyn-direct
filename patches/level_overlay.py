"""Red light, green light as a narrative overlay (Gwendolyn-Turn-AB, 2026-11-25). Signal mode only.

Spec: docs/2026-11-25-level-overlay-design.md. Inside a normal conducted session, Gwendolyn calls
green light (+15%) and red light (-15%) in character, from heart, breathing and dialogue cues or
her own choice. Code keeps her honest: her words and the level agree, red light ends by itself,
green light is cut off at 5 minutes, and "stop" and "mercy" always win, before any model call.
Deploys to VectorOmni beside balance_trial.py, which installs it.

2026-12-05 (docs/2026-12-05-phrase-variety-and-closing-design.md):
- phrase variety: her timer lines (back to baseline, "that's long enough") and the plain lane sentence
  added to her cue lines come from pools, never repeating one of the last few (pick_line).
- closing: closing_reason(core) says when the session is being closed (he asked to finish) or winding
  down (the last stretch of a timed script). Sensor input (heart and breathing here; Civet, Pawprints
  and the hold-still game in the Vector modules) is ignored then and never moves the intensity.
"""
import json
import random
import re
import threading
import time
import uuid
from collections import deque
from urllib.request import urlopen


# ---- phrase variety (2026-12-05) ------------------------------------------------------------------
LINE_MEMORY = 6          # a pooled line is not repeated within this many picks of its pool
_SAID = {}               # pool key -> deque of its recent picks


def pick_line(key, pool, rng=random, core=None):
    """One line from `pool`, never one of the last few picked for `key` (the memory is one shorter
    than the pool, at most LINE_MEMORY, so a small pool still varies)."""
    if core is not None and key in ('red_end', 'forced_red'):
        try:
            import temperament as _temp
            picked = _temp.pick_stock_line(core, key, fallback=tuple(pool), rng=rng)
            if picked:
                return picked
        except Exception:
            pass
    pool = [p for p in pool if p]
    if not pool:
        return ''
    recent = _SAID.get(key)
    size = max(1, min(LINE_MEMORY, len(pool) - 1))
    if recent is None or recent.maxlen != size:
        recent = _SAID[key] = deque(recent or (), maxlen=size)
    fresh = [p for p in pool if p not in recent] or pool
    line = rng.choice(fresh)
    recent.append(line)
    return line


# ---- closing (2026-12-05) -------------------------------------------------------------------------
CLOSING_STAGES = ('denouement',)   # the app's arc stage for the last 8% of a timed script


def closing_reason(core):
    """'finish' while he is closing the session (the app's reflection -> summary -> stop sequence),
    'winding_down' in the last stretch of a timed script, else None. Sensor reactions wait meanwhile."""
    if getattr(core, 'session_finish_pending', False) or getattr(core, 'session_finish_stage', ''):
        return 'finish'
    timeline = (getattr(core, 'last_live_state', None) or {}).get('timeline') if isinstance(
        getattr(core, 'last_live_state', None), dict) else None
    if isinstance(timeline, dict) and timeline.get('loaded'):
        try:
            if core._narrative_arc_stage() in CLOSING_STAGES:
                return 'winding_down'
        except Exception:
            pass
    return None

CUE_OFFSET = {'green': 15.0, 'red': -15.0}
# 2026-11-30 (the user's call): she never says "green light" or "red light". Her cue line works the
# change into the conversation and says plainly that the intensity is going up or coming down.
def _target(names=('left', 'right'), plural='lanes', article=True):
    lanes = '|'.join(re.escape(n) for n in names)
    own = (r"the (?:" + lanes + r") (?:lane|one)") if article else (r"(?:" + lanes + r")")
    return (r"(?:both " + re.escape(plural) + r"|both|" + own + r"|it|this|that|things|the intensity|the level"
            r"|the signal|the sensation|you|everything)")


def _cue_phrases(_TARGET):
    return {
    'green': re.compile(
        r"\b(?:increas\w*|rais(?:e|es|ed|ing)|heighten\w*|intensif\w*|stronger|more intense|higher)\b"
        r"|\b(?:ris(?:e|es|ing)|climb\w*|grow\w*|swell\w*|build\w*)\b"
        r"|\b(?:turn\w*|push\w*|nudg\w*|bring\w*|let\w*)\W+" + _TARGET + r"\W+(?:\w+\W+){0,2}?up\b", re.I),
    'red': re.compile(
        r"\b(?:decreas\w*|lower(?:s|ed|ing)?|reduc\w*|soften\w*|softer|weaker|gentler|less intense)\b"
        r"|\b(?:fall(?:s|ing)?|drop\w*|reced\w*|ebb\w*|fad(?:e|es|ing))\b"
        r"|\b(?:eas\w*|back\w*)\W+(?:" + _TARGET + r"\W+)?off\b"
        r"|\bpull\w*\W+(?:\w+\W+){0,5}?back\b"  # 2026-12-13: "pulling the depth of your Prostate back"
        r"|\b(?:turn\w*|bring\w*|tak\w*|dial\w*|let\w*|eas\w*|settl\w*)\W+(?:" + _TARGET
        + r"\W+)?(?:\w+\W+){0,2}?down\b", re.I),
    }


_TARGET = _target()
CUE_PHRASE = _cue_phrases(_TARGET)
CUE_FALLBACK = {'green': "I'm turning the intensity up a little.", 'red': "I'm bringing the intensity down a little."}
CUE_SHORT = {'green': 'Intensity up.', 'red': 'Intensity down.'}  # labels for receipts and "did that happen?"
GAME_WORDS = re.compile(r"\b(?:green light|red light|hold your nerve|game)\b", re.I)

GAME_START = {
    'red_light_green_light': re.compile(r"\bred light\W{0,3}(?:and\W{0,2})?green light\b", re.I),
    'hold_your_nerve': re.compile(r"\bhold your nerve\b", re.I),
}
GAME_VERB = re.compile(r"\b(?:play|playing|game|start|begin|let'?s|try|do|again|how about|fancy)\b", re.I)
NOT_STOP = re.compile(r"\b(?:don'?t|do not|never|not)\s+(?:stop|end|finish|quit|pause)\b", re.I)
MERCY_WORD = re.compile(r"\bmercy\b|\btoo much\b", re.I)
# A negation counts only when it governs the mercy word directly ("no mercy", "not too much"), and not
# when it is itself pleading ("no, no, mercy", "no please mercy"). A false mercy is the safe direction.
NEGATES_NEXT = re.compile(r"\b(?:no|not|without|never)\W*$", re.I)
PLEADING = re.compile(r"\b(?:no|please)\W+(?:no|not|without|never)\W*$", re.I)
STOP_GAME = re.compile(r"\b(?:stop|end|finish|quit)\s+(?:the|this)\s+game\b|\bthat'?s enough\b|\benough now\b", re.I)
STOP = re.compile(r"\bstop\b", re.I)
_LEVEL_WORD = r"(?:more|less|stronger|harder|louder|softer|gentler|weaker|higher|lower)"
LEVEL_REQUEST = re.compile(
    r"^\W*(?:please\W+)?(?:just\W+)?" + _LEVEL_WORD + r"(?:\W+please)?(?:\W+now)?\W*$"
    r"|\b(?:make|turn) it\W+(?:a (?:little|bit)\W+)?" + _LEVEL_WORD + r"\b"
    r"|\bgive me\W+(?:a (?:little|bit)\W+)?" + _LEVEL_WORD + r"\W*$"
    r"|\b(?:stronger|harder|louder|softer|gentler)\W+please\b"
    r"|\bturn it\W+(?:up|down)\b|\bease\W+(?:off|up)\b|\bharder\W*$", re.I)
# Spoken requests about the level in plain words (2026-11-29: "can you reduce the volume?" was missed).
_LEVEL_NOUN = r"(?:volume|level|intensity|strength|power|signal)"
_OBJECT = r"(?:(?:the|your|my|this|that|a|bit|little|tiny)\W+){0,3}"
LEVEL_DOWN_PLAIN = re.compile(
    r"\b(?:reduce|lower|decrease|lessen|soften|drop|dial back|dial down|turn down|bring down|take down)\W+"
    + _OBJECT + _LEVEL_NOUN + r"\b"
    r"|\b(?:reduce|lower|decrease|lessen|soften|dial back|dial down|turn down|bring down|take down)\W+(?:it|that|this)\b"
    r"|\b(?:turn|bring|dial|take)\W+(?:(?:the|it|that|this|volume|level|intensity|signal)\W+){1,2}down\b", re.I)
LEVEL_UP_PLAIN = re.compile(
    r"\b(?:increase|raise|boost|turn up|bring up|crank up|push up)\W+" + _OBJECT + _LEVEL_NOUN + r"\b"
    r"|\b(?:increase|raise|boost|turn up|bring up|crank up)\W+(?:it|that|this)\b"
    r"|\b(?:turn|bring|crank|push)\W+(?:(?:the|it|that|this|volume|level|intensity|signal)\W+){1,2}up\b", re.I)
LEVEL_DOWN_WORD = re.compile(r"\b(?:less|softer|gentler|weaker|lower)\b|\bturn it\W+down\b|\bease\W+(?:off|up)\b", re.I)
NEGATED_REQUEST = re.compile(r"\b(?:don'?t|do not|never|not|no need to)\W+(?:\w+\W+)?(?:reduce|lower|decrease|"
                             r"lessen|soften|drop|dial|turn|bring|take|increase|raise|boost|crank|push|ease)\b", re.I)
TOO_GOOD = re.compile(r"\b(?:feels?|feeling)\s+(?:really\s+|so\s+|very\s+)?(?:good|amazing|incredible|intense)\b|"
                      r"\bso good\b|\bincredible\b|\bamazing\b", re.I)
SETTLED = re.compile(r"\b(?:relaxing|relaxed|comfortable|calm|calming|peaceful|soothing)\b", re.I)


def read_trends():
    """The breathing lab's trend summary, or {} when it isn't running. The harness replaces this."""
    try:
        with urlopen('http://127.0.0.1:8787/v1/trends', timeout=0.35) as response:
            data = json.loads(response.read(16384))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def physiology_cues(trends, hr_threshold=55.0, resp_threshold=10.0):
    """Cues the heart and breathing readings give, using fresh readings only."""
    cues = []
    heart = (trends or {}).get('heart_rate') or {}
    average = heart.get('recent_average')
    if heart.get('available') and isinstance(average, (int, float)) and average < float(hr_threshold) \
            and heart.get('trend') in ('steady', 'falling'):
        cues.append('heart_rate_low')
    breath = (trends or {}).get('respiration_rate') or {}
    average = breath.get('recent_average')
    if breath.get('available') and ((isinstance(average, (int, float)) and average <= float(resp_threshold))
                                    or breath.get('trend') == 'falling'):
        cues.append('breathing_slow')
    return cues


def dialogue_cue(text):
    t = str(text or '')
    if TOO_GOOD.search(t):
        return 'too_good'
    if SETTLED.search(t):
        return 'settled'
    return None


def _is_mercy(t):
    for match in MERCY_WORD.finditer(t):
        before = t[:match.start()]
        if not NEGATES_NEXT.search(before) or PLEADING.search(before):
            return True
    return False


def request_kind(text):
    """What a user turn asks of the overlay, checked in priority order (mercy and stop first)."""
    t = str(text or '')
    if _is_mercy(t):
        return 'mercy'
    if STOP_GAME.search(t) and not NOT_STOP.search(t):
        return 'stop_game'
    if STOP.search(t) and not NOT_STOP.search(t):
        return 'stop'
    if GAME_VERB.search(t) and any(p.search(t) for p in GAME_START.values()):
        return 'invite'
    if NEGATED_REQUEST.search(t):
        return None
    if LEVEL_REQUEST.search(t):
        return 'level_down' if LEVEL_DOWN_WORD.search(t) else 'level_request'
    if LEVEL_DOWN_PLAIN.search(t):
        return 'level_down'
    if LEVEL_UP_PLAIN.search(t):
        return 'level_request'
    return None


def cue_allowed(phase, cue, now, scale, too_good_at=None, green_min=180.0):
    """Green only from baseline (and not during a mercy pause). Red from baseline, or after green has
    lasted green_min seconds; sooner only when he said it feels really good during this green, within 60 s."""
    name = phase.get('name', 'baseline')
    if cue == 'green':
        return name == 'baseline' and now >= float(phase.get('mercy_until') or 0.0)
    if cue == 'red':
        if name == 'baseline':
            return True
        if name != 'green':
            return False
        since = float(phase.get('since') or 0.0)
        if now - since >= float(green_min) * scale:
            return True
        return too_good_at is not None and float(too_good_at) >= since and now - float(too_good_at) <= 60.0 * scale
    return False


AFTER_MINIMUM_SECONDS = 5.0


def _schedule_after_minimum(core, ov, now):
    """After a fresh raise, her next check-in comes just after the minimum (The user, 2026-11-30): with
    check-ins every 3 minutes the next one otherwise lands seconds before a re-adjust is allowed, and
    the one after that past the ceiling. Signal Lab: the conducted session's decision clock."""
    green_min = float(_cfg(core, 'signal_overlay_green_min_seconds', 180.0))
    target = float(ov['phase']['since']) + (green_min + AFTER_MINIMUM_SECONDS) * _scale(core)
    core.last_conducted_decision_at = target - core.conducted_interval_seconds()


def _move_allowed_for(core, ov, raises, now):
    last = ov.get('last_dialogue_cue')
    too_good_at = last[1] if last and last[0] == 'too_good' else None
    return move_allowed(ov['phase'], raises, now, _scale(core), too_good_at=too_good_at,
                        green_min=float(_cfg(core, 'signal_overlay_green_min_seconds', 180.0)))


def _cue_allowed_for(core, ov, cue, now):
    last = ov.get('last_dialogue_cue')
    too_good_at = last[1] if last and last[0] == 'too_good' else None
    return cue_allowed(ov['phase'], cue, now, _scale(core), too_good_at=too_good_at,
                       green_min=float(_cfg(core, 'signal_overlay_green_min_seconds', 180.0)))


def names_cue(text, cue):
    """True when the text says the intensity is moving in the cue's direction."""
    return bool(CUE_PHRASE[cue].search(str(text or '')))


def ensure_phrase(line, cue):
    """Her line, minus any sentence with game words, always says which way the intensity is going:
    a short plain sentence is added when she left it out (or said only the other direction)."""
    pieces = re.split(r"(?<=[.!?])\s+|\n+", str(line or '').strip())
    line = " ".join(p.strip() for p in pieces if p.strip() and not GAME_WORDS.search(p))
    if names_cue(line, cue):
        return line
    return (line + ' ' + CUE_FALLBACK[cue]).strip()


# ---- per-lane intensity (2026-11-30, docs/2026-11-30-per-lane-intensity-design.md) --------------
# She chooses a direction and strength for each lane; code picks the exact value inside the band.
LANES = ('left', 'right')
LIMIT = 15.0
MIN_MOVE = 3.0
STRENGTHS = {'touch': (3.0, 6.0), 'noticeably': (7.0, 11.0), 'fully': None}
DIRECTIONS = ('up', 'down', 'same')
_SAME = ('same', 'noticeably')
_LANE_WORD = {lane: re.compile(r"\b" + lane + r"\b", re.I) for lane in LANES}
_BOTH_WORD = re.compile(r"\b(?:both|everything|the intensity|all of it)\b", re.I)
# What each internal lane is called aloud. Internal keys stay 'left' and 'right' everywhere.
NAMES = {'left': 'left', 'right': 'right'}
KEYS = {'left': 'left', 'right': 'right'}  # JSON keys in her cue answer
PLURAL, SINGULAR, ARTICLE = 'lanes', 'lane', True


def set_lane_names(names, plural='lanes', article=True):
    """Call the two lanes something else aloud (Vector: {'left': 'Primary', 'right': 'Prostate'},
    plural 'outputs', no article). Rebuilds the phrases, honesty checks and the cue prompt."""
    global PLURAL, SINGULAR, ARTICLE, _TARGET, CUE_PHRASE, CUE_PROMPT
    NAMES.update({lane: str(names[lane]) for lane in LANES})
    KEYS.update({lane: NAMES[lane].lower() for lane in LANES})
    PLURAL, SINGULAR, ARTICLE = str(plural), str(plural).rstrip('s'), bool(article)
    for lane in LANES:
        _LANE_WORD[lane] = re.compile(r"\b" + re.escape(NAMES[lane]) + r"\b", re.I)
    _TARGET = _target(tuple(NAMES[lane] for lane in LANES), PLURAL, ARTICLE)
    CUE_PHRASE = _cue_phrases(_TARGET)
    CUE_PROMPT = _cue_prompt()


def _ref(lane, second=False):
    """'the left lane' / 'the right one' (Signal Lab), or the name itself ('Primary')."""
    if not ARTICLE:
        return NAMES[lane]
    return f"the {NAMES[lane]} {'one' if second else SINGULAR}"


def _spoken(lane):
    """'the left lane' (Signal Lab) or 'Primary' (Vector), for the cue prompt."""
    return f"{NAMES[lane]} {SINGULAR}" if ARTICLE else NAMES[lane]
_CLAUSE = re.compile(r",|;|\s+(?:and|while|but|as|whilst)\s+", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_UP_WORD = re.compile(r"\bup(?:wards?)?\b", re.I)  # 2026-12-13: "draw your Primary upward"
_DOWN_WORD = re.compile(r"\bdown(?:wards?)?\b", re.I)
# 2026-12-13: words that say a direction only loosely ("deepening the fire within your prostate"). They count
# when they match the real move, so no stock sentence repeats her words; they never drop her sentence.
_SOFT_WORD = {'up': re.compile(r"\b(?:deepen\w*|sharpen\w*)\b", re.I),
              'down': re.compile(r"\b(?:lighten\w*|loosen\w*)\b", re.I)}


def _soft_claims(sentence):
    """{lane: 'up' or 'down'} for clauses naming one lane with only a loose direction word."""
    claims = {}
    for clause in _CLAUSE.split(sentence):
        named = [lane for lane in LANES if _LANE_WORD[lane].search(clause)]
        if len(named) != 1 or _direction(clause):
            continue
        up, down = bool(_SOFT_WORD['up'].search(clause)), bool(_SOFT_WORD['down'].search(clause))
        if up != down:
            claims[named[0]] = 'up' if up else 'down'
    return claims


def _lane_choice(raw):
    if isinstance(raw, str):
        raw = {'direction': raw}
    if not isinstance(raw, dict):
        return _SAME
    direction = str(raw.get('direction') or 'same').strip().lower()
    strength = str(raw.get('strength') or 'noticeably').strip().lower()
    return (direction if direction in DIRECTIONS else 'same',
            strength if strength in STRENGTHS else 'noticeably')


def shape_from_cue(cue, line):
    """A legacy whole-band cue as a shape: both lanes fully up (green) or down (red)."""
    direction = 'up' if cue == 'green' else 'down'
    return {'left': (direction, 'fully'), 'right': (direction, 'fully'), 'reason': '', 'line': str(line or '')}


def parse_shape(text):
    """Her per-lane choice from the cue reply, or None for no move. Accepts the legacy
    {"level_cue": "green" | "red"} form as both lanes fully up or down."""
    match = re.search(r'\{.*\}', str(text or ''), re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    line = str(data.get('line') or '').strip()
    legacy = str(data.get('level_cue') or '').strip().lower()
    if legacy in CUE_OFFSET and 'left' not in data and 'right' not in data:
        return shape_from_cue(legacy, line)
    if str(data.get('move') or 'change').strip().lower() == 'none':
        return None
    shape = {lane: _lane_choice(data.get(KEYS[lane], data.get(lane))) for lane in LANES}
    if all(shape[lane][0] == 'same' for lane in LANES):
        return None
    shape.update(reason=str(data.get('reason') or '').strip().lower(), line=line)
    return shape


def shape_to_targets(current, shape, rng=random):
    """(left, right) targets: each lane moves from where it is now by an amount drawn from its strength
    band (fully: to the limit), clamped to +/-LIMIT and rounded to 0.1. A lane that would move under
    MIN_MOVE stays put; None when no lane moves."""
    targets, moved = [], False
    for lane, now in zip(LANES, current):
        now = float(now or 0.0)
        direction, strength = shape.get(lane, _SAME)
        target = now
        if direction in ('up', 'down'):
            sign = 1.0 if direction == 'up' else -1.0
            band = STRENGTHS.get(strength, STRENGTHS['noticeably'])
            raw = sign * LIMIT if band is None else now + sign * rng.uniform(*band)
            target = round(max(-LIMIT, min(LIMIT, raw)), 1)
            if abs(target - now) < MIN_MOVE:
                target = now
        moved = moved or target != now
        targets.append(target)
    return tuple(targets) if moved else None


def phase_for_levels(left, right):
    """green: some lane above baseline; red: none above, some below; else baseline."""
    levels = (float(left or 0.0), float(right or 0.0))
    if max(levels) > 0.01:
        return 'green'
    if min(levels) < -0.01:
        return 'red'
    return 'baseline'


def move_allowed(phase, raises, now, scale, too_good_at=None, green_min=180.0):
    """The design's table. Baseline: any move (no raise during a mercy pause). Raised: from green_min
    any move; before it, only a move that raises nothing, within 60 s of "feels really good" said
    during this phase. Lowered: none."""
    name = phase.get('name', 'baseline')
    if name == 'baseline':
        return not raises or now >= float(phase.get('mercy_until') or 0.0)
    if name != 'green':
        return False
    since = float(phase.get('since') or 0.0)
    if now - since >= float(green_min) * scale:
        return True
    return (not raises and too_good_at is not None and float(too_good_at) >= since
            and now - float(too_good_at) <= 60.0 * scale)


def lane_deltas(current, targets):
    return {lane: round(float(t) - float(c or 0.0), 1) for lane, c, t in zip(LANES, current, targets)}


def _moved(deltas):
    return {lane: d for lane, d in deltas.items() if abs(d) >= MIN_MOVE}


def _direction(text):
    up = names_cue(text, 'green') or bool(_UP_WORD.search(text))
    down = names_cue(text, 'red') or bool(_DOWN_WORD.search(text))
    return 'up' if up and not down else 'down' if down and not up else None


def _lane_claims(sentence):
    """{lane: direction or None} for each lane the sentence names, read clause by clause."""
    claims = {}
    for clause in _CLAUSE.split(sentence):
        named = [lane for lane in LANES if _LANE_WORD[lane].search(clause)]
        if len(named) == 1:
            direction = _direction(clause)
            if direction or named[0] not in claims:
                claims[named[0]] = direction
    return claims


def _amount(deltas, targets=None):
    moved = _moved(deltas)
    if targets is not None and moved and all(abs(abs(float(targets[LANES.index(l)])) - LIMIT) < 0.05 for l in moved):
        return ' all the way'
    if moved and all(abs(d) < 7.0 for d in moved.values()):
        return ' a little'
    return ''


# 2026-12-05: spoken variants of the plain sentence (the first of each is the original wording, which
# fallback_sentence keeps when not asked to vary). Every variant names the lane and its direction in a
# way both _lane_claims and names_cue read, so every honesty check covers them (tests check each one).
FALLBACK_VARIANTS = {
    'both_up': ("I'm turning both {plural} up{amount}.", "I'm raising both {plural}{amount}.",
                "I'm pushing both {plural} up{amount}.", "I'm increasing both {plural}{amount}."),
    'both_down': ("I'm bringing both {plural} down{amount}.", "I'm lowering both {plural}{amount}.",
                  "I'm easing both {plural} down{amount}.", "I'm dialling both {plural} down{amount}.",
                  "I'm taking both {plural} down{amount}."),
    'one_up': ("I'm raising {ref}{amount}.", "I'm turning {ref} up{amount}.", "I'm nudging {ref} up{amount}.",
               "I'm pushing {ref} up{amount}.", "I'm increasing {ref}{amount}."),
    'one_up_full': ("I'm turning {ref} up all the way.", "I'm pushing {ref} up all the way.",
                    "I'm raising {ref} as far as it goes.", "I'm increasing {ref} all the way."),
    'one_down': ("I'm bringing {ref} down{amount}.", "I'm lowering {ref}{amount}.", "I'm easing {ref} down{amount}.",
                 "I'm dialling {ref} down{amount}.", "I'm taking {ref} down{amount}."),
    'split_up': ("raising {ref}", "turning {ref} up", "pushing {ref} up"),
    'split_down': ("easing {ref} down", "bringing {ref} down", "lowering {ref}"),
}


def _variant(key, vary, rng=random, **words):
    pool = FALLBACK_VARIANTS[key]
    template = pick_line('fallback:' + key, pool, rng) if vary else pool[0]
    return template.format(plural=PLURAL, **words)


def fallback_sentence(deltas, targets=None, vary=False, rng=random):
    """A plain sentence saying what each moved lane does. With `vary`, a spoken variant not used in
    the last few (the live announce paths); without, the original wording (tests, receipts)."""
    moved = _moved(deltas)
    amount = _amount(deltas, targets)
    if len(moved) == 2 and (moved['left'] > 0) == (moved['right'] > 0):
        return _variant('both_up' if moved['left'] > 0 else 'both_down', vary, rng, amount=amount)
    if len(moved) == 1:
        lane, d = next(iter(moved.items()))
        if d > 0:
            if amount == ' all the way':
                return _variant('one_up_full', vary, rng, ref=_ref(lane))
            return _variant('one_up', vary, rng, ref=_ref(lane), amount=amount)
        return _variant('one_down', vary, rng, ref=_ref(lane), amount=amount)
    parts = []
    for i, lane in enumerate(LANES):
        ref = _ref(lane, second=i > 0)
        parts.append(_variant('split_up' if moved[lane] > 0 else 'split_down', vary, rng, ref=ref))
    return f"I'm {parts[0]} and {parts[1]}."


def says_direction(text):
    """True when a line says the intensity is going up or down, overall or for a named lane."""
    text = str(text or '')
    if names_cue(text, 'green') or names_cue(text, 'red'):
        return True
    return any(direction for sentence in _SENTENCE.split(text)
               for direction in _lane_claims(sentence).values())


def ensure_lane_phrase(line, deltas, targets=None, vary=False):
    """Her line with game-word sentences and wrong lane claims dropped (a lane named with the other
    direction, or named as moving when it did not); a plain sentence is added when a moved lane is
    not named with its direction."""
    moved = _moved(deltas)
    want = {lane: ('up' if d > 0 else 'down') for lane, d in moved.items()}
    kept, covered = [], set()
    for sentence in _SENTENCE.split(str(line or '').strip()):
        sentence = sentence.strip()
        if not sentence or GAME_WORDS.search(sentence):
            continue
        claims = _lane_claims(sentence)
        if any(direction and want.get(lane) != direction for lane, direction in claims.items()):
            continue
        if not claims and _BOTH_WORD.search(sentence):
            # "both lanes" / "everything" / "the intensity" with a direction claims both lanes (review I1)
            both = _direction(sentence)
            if both and not (len(want) == 2 and set(want.values()) == {both}):
                continue
        covered.update(lane for lane, direction in claims.items() if direction and want.get(lane) == direction)
        covered.update(lane for lane, direction in _soft_claims(sentence).items()
                       if claims.get(lane) is None and want.get(lane) == direction)
        if len(set(want.values())) == 1 and len(want) == 2 and not claims:
            if _BOTH_WORD.search(sentence) or names_cue(sentence, 'green' if 'up' in want.values() else 'red'):
                if _direction(sentence) == next(iter(want.values())):
                    covered.update(want)
        kept.append(sentence)
    text = ' '.join(kept)
    if set(want) - covered:
        text = (text + ' ' + fallback_sentence(deltas, targets, vary=vary)).strip()
    return text


def shape_label(deltas):
    """'Left up, right down.', 'Both up.' or 'Right down.' for receipts and "did that happen?"."""
    moved = _moved(deltas)
    if len(moved) == 2 and (moved['left'] > 0) == (moved['right'] > 0):
        return f"Both {'up' if moved['left'] > 0 else 'down'}."
    words = [f"{NAMES[lane]} {'up' if d > 0 else 'down'}" for lane, d in moved.items()]
    text = ', '.join(words) or 'no change'
    return text[0].upper() + text[1:] + '.'


# ---- helpers from the balance_trial module that installs this overlay -------------------------
HELPERS = ('_cfg', '_game_idle', '_game_live', '_game_record', '_post_level', 'GAME_BAND_OFF', 'GAME_NO_BAND',
           'GAME_NOT_PLAYING', 'GAME_STOPPED', 'GAME_STOP_UNVERIFIED')


def bind(helpers):
    """Use the level helpers of the balance_trial module that installs this overlay (a dict of its
    globals), so the harness copy under test never mixes with a deployed copy."""
    globals().update({name: helpers[name] for name in HELPERS})


try:  # default binding for direct imports (unit tests); install() rebinds to its caller
    import balance_trial as _default_helpers
    bind(vars(_default_helpers))
except ImportError:
    pass


# ---- per-thread note for the model (never by editing the shared system prompt) ---------------
_NOTE = threading.local()


def current_note():
    return getattr(_NOTE, 'text', '') or ''


class _note:
    def __init__(self, text):
        self.text = text

    def __enter__(self):
        self.saved = current_note()
        _NOTE.text = self.text
        return self

    def __exit__(self, *exc):
        _NOTE.text = self.saved
        return False


# ---- state, decision and announce-then-apply --------------------------------------------------
BASELINE_LABEL = 'Back to your baseline.'
RED_END = "Back to where you were, for now."
FORCED_RED = "That's long enough. I'm bringing the intensity down."
# 2026-12-05: in one live session these two were said 83 and 53 times word for word. They are now
# pools (the originals first), picked by pick_line. RED_END lines claim no direction; every
# FORCED_RED line says the intensity is coming down (names_cue 'red'); tests check both.
RED_END_LINES = (
    RED_END,
    "There. Back where you started. Don't read anything into it.",
    "Back to your usual. Enjoy the reprieve while it lasts.",
    "That's you back where you began. I wouldn't get comfortable.",
    "Back where we started. Consider it a breather, not a pardon.",
    "Where you were before. For now, anyway.",
    "Back to normal, or what passes for it tonight.",
    "There, back where you started. Try to look grateful.",
    "Back where you were. I haven't finished with you.",
    "Your usual again. Make the most of it.",
)
FORCED_RED_LINES = (
    FORCED_RED,
    "That's quite enough of that. I'm bringing the intensity down.",
    "You've had your fun. I'm easing it off now.",
    "Long enough. I'm taking the intensity down.",
    "I think you've earned a breather. I'm lowering the intensity.",
    "Let's not get greedy. I'm bringing it down.",
    "That was generous of me. I'm turning the intensity down.",
    "Enough for now. I'm dialling it down.",
    "Don't look so disappointed. I'm easing the intensity off.",
    "I decide when it's enough, and it's enough. I'm lowering the intensity.",
)
GREEN_MAX_SECONDS = 300.0
BACKSTOP_SECONDS = 60.0  # past the limit plus this, the timer line is queued even while he talks
BRING_FORWARD_SECONDS = 15.0
PHYSIO_FORWARD_EVERY = 120.0
_CUE_PROMPT_TEMPLATE = (
    "INTENSITY CHANGES. You may change the intensity now as part of the conversation, or not. You control "
    "The user's [[A]] and [[B]] separately, each within 15% above or below his baseline. Choose a "
    "direction for each [[S]] (up, down or same) and how strongly: 'touch' (slight), 'noticeably', or 'fully' "
    "(to the limit). Move both [[PL]] together, or one only, or one up and one down to draw his attention to "
    "where it rises, to sharpen the contrast between them, or just because you feel like it, to show you are "
    "in control. Raise it when he is settled: a low heart rate, slow breathing, or him saying it is relaxing "
    "or comfortable. Lower it when it is working too well, for example when he says it feels really good, or "
    "simply because you choose to draw out the ache and remind him who is in charge. The heart and breathing "
    "trends may justify only these changes, nothing else. They are an element of the session, not its focus: "
    "do not change it at every opportunity.\n"
    "Current state: {state}\n"
    "Allowed now: {allowed}.\n"
    "Return ONLY one JSON object: {{\"move\": \"change\" | \"none\", \"[[KA]]\": {{\"direction\": \"up\" | "
    "\"down\" | \"same\", \"strength\": \"touch\" | \"noticeably\" | \"fully\"}}, \"[[KB]]\": {{...the same...}}, "
    "\"reason\": \"attention\" | \"contrast\" | \"control\" | \"settled\" | \"too good\", \"line\": \"one to "
    "three sentences in character that carry on the conversation and, as part of it, say plainly which [[S]] "
    "goes up and which comes down ([[TA]], [[TB]], or both). Never say 'green light' or 'red "
    "light' or call it a game\"}}.")


def _cue_prompt():
    the = (lambda lane: f'the {_spoken(lane)}') if ARTICLE else _spoken
    return (_CUE_PROMPT_TEMPLATE.replace('[[TA]]', the('left')).replace('[[TB]]', the('right'))
            .replace('[[A]]', _spoken('left')).replace('[[B]]', _spoken('right'))
            .replace('[[KA]]', KEYS['left']).replace('[[KB]]', KEYS['right'])
            .replace('[[PL]]', PLURAL).replace('[[S]]', SINGULAR))


CUE_PROMPT = _cue_prompt()
HELD_NOTE = ("LEVEL HELD: you are holding the intensity ({phase} now). This decision changes texture "
             "only: do not describe, promise or narrate any change of level, volume or intensity.")


def _scale(core):
    return max(0.001, float(_cfg(core, 'signal_overlay_time_scale', 1.0)))


def _fresh_state(marker):
    return {'id': uuid.uuid4().hex, 'phase': {'name': 'baseline', 'since': time.monotonic(), 'mercy_until': 0.0},
            'invited': False, 'stopped': False, 'cue_out': False, 'held': False, 'red_len': None,
            'last_dialogue_cue': None, 'last_physio': (), 'forward_for': None, 'physio_forward_at': None,
            'band_enabled': None, 'session': marker, 'lock': threading.RLock(), 'thread': None,
            'levels': (0.0, 0.0)}


def _state(core):
    """The overlay's state; a new conducted session (a new conductor start) starts it fresh."""
    marker = getattr(getattr(core, 'conductor', None), 'started_at', None)
    ov = getattr(core, '_overlay', None)
    if ov is None:
        ov = core._overlay = _fresh_state(marker)
    elif marker is not None and ov.get('session') != marker:
        if ov.get('session') is None:
            ov['session'] = marker
        else:
            fresh = _fresh_state(marker)
            fresh['lock'], fresh['thread'] = ov['lock'], ov.get('thread')
            ov = core._overlay = fresh
    return ov


def _band_of(live):
    band = (live or {}).get('level_band')
    return band if isinstance(band, dict) else {}


def _session_active(core):
    """Is a session running in which she may move the level? Signal Lab: a conducted session."""
    return bool(getattr(core, 'conducted_session_active', False))


def _session_held(core):
    return bool(getattr(core, 'conducted_session_held', False))


def overlay_active(core, live=None):
    ov = _state(core)
    if ov['stopped'] or not _session_active(core):
        return False
    live = _game_live(core) if live is None else live
    return bool(_band_of(live).get('enabled'))


def cue_context(core, ov, now):
    phase = ov['phase']
    cue = ov.get('last_dialogue_cue')
    since = now if phase.get('since') is None else float(phase['since'])
    return {'phase': phase['name'], 'seconds_in_phase': round(now - since, 1),
            'physiology_cues': [] if closing_reason(core) else physiology_cues(
                read_trends(), _cfg(core, 'signal_overlay_hr_threshold', 55.0),
                _cfg(core, 'signal_overlay_resp_threshold', 10.0)),
            'dialogue_cue': cue[0] if cue and now - cue[1] <= 180.0 * _scale(core) else None,
            'invited': bool(ov['invited'])}


def _parse_cue(text):
    match = re.search(r'\{.*\}', str(text or ''), re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    cue = str(data.get('level_cue') or '').strip().lower()
    line = str(data.get('line') or '').strip()
    if cue not in CUE_OFFSET:
        return None
    return {'cue': cue, 'line': line}


def _allowed_words(allowed):
    words = []
    if allowed.get('raise'):
        words.append(f'raising either {SINGULAR}')
    if allowed.get('lower'):
        words.append(f'lowering either {SINGULAR}')
    if not allowed.get('raise'):
        words.append(f'no {SINGULAR} may go up yet')
    return ', '.join(words) or 'nothing'


def choose_level_cue(core, context, allowed=None):
    """The supervisor seam: one small model call that may pick a per-lane shape and her line
    (parse_shape). A cleverer supervisor model can replace this one function later."""
    allowed = allowed or {'raise': True, 'lower': True}
    _, narrative = core.narrative_context(proactive=True)
    prompt = CUE_PROMPT.format(state=json.dumps(context, ensure_ascii=False), allowed=_allowed_words(allowed))
    messages = ([{'role': 'system', 'content': core.system_prompt + '\n\n' + narrative}]
                + list(core.history[-8:]) + [{'role': 'user', 'content': prompt}])
    result = core.ollama_chat(messages, None, phase='signal-level-cue')
    return parse_shape((result or {}).get('content'))


def announce(core, cue, line, log, offset=None, label=None, right=None):
    """Speak her line; the level moves only after it has played (post_signal_action). With `right`,
    `offset` is the left lane's target and the lanes are set apart."""
    ov = _state(core)
    offset = CUE_OFFSET.get(cue, 0.0) if offset is None else offset
    label = label or CUE_SHORT.get(cue, BASELINE_LABEL)
    with ov['lock']:
        ov['cue_out'] = True
        ov['cue_generation'] = core.current_voice_generation()
        overlay_id = ov['id']
    _game_record(core, label, offset, 'cancelled', right=right)  # provisional until it applies
    core.history.append({'role': 'assistant', 'content': line})
    text = core._publish_reply(line)
    if line not in (text or ''):
        # The app puts queued conductor receipts in place of an autonomous reply; the cue line is
        # always spoken in full after them, so her words and the level agree.
        text = f'{text} {line}'.strip() if text else line
        if core.history and core.history[-1].get('role') == 'assistant':
            core.history[-1]['content'] = text
        else:
            core.history.append({'role': 'assistant', 'content': text})
    lanes = f' right={right:+g}%' if right is not None else ''
    log(f'PATCH trial_overlay announced {cue} offset={offset:+g}%{lanes}: {text!r}')
    action = {'overlay_cue': cue, 'offset': float(offset), 'overlay_id': overlay_id, 'cue': label}
    if right is not None:
        action.update(left=float(offset), right=float(right))
    core.enqueue_voice(text, core._game_timings(), voice_id=core.next_voice_tx('OVERLAY-CUE'),
                       post_signal_action=action)


def _release_stale_cue(core, ov):
    """Cutting into a line that is already playing calls neither apply nor cancel: when the voice
    generation has moved on since it was announced, the line was cut off and its change never happens."""
    if ov['cue_out'] and ov.get('cue_generation') is not None \
            and core.current_voice_generation() != ov['cue_generation']:
        ov['cue_out'] = False  # "did that happen?" already says no: recorded as cancelled when announced
        return True
    return False


def _set_phase(core, ov, name, now, levels=None):
    """Enter a phase. A raised (green) phase that stays raised keeps its start, so a re-adjust never
    restarts the 3- and 5-minute clocks. `levels` defaults to the phase's whole-band level."""
    phase = ov['phase']
    keep = name == 'green' and phase.get('name') == 'green' and phase.get('since') is not None
    ov['phase'] = dict(phase, name=name, since=phase['since'] if keep else now)
    if levels is None:
        levels = (CUE_OFFSET.get(name, 0.0),) * 2
    ov['levels'] = (float(levels[0]), float(levels[1]))
    ov['red_len'] = random.uniform(30.0, 90.0) * _scale(core) if name == 'red' else None


def _phase_for_offset(offset):
    offset = float(offset or 0.0)
    return 'green' if offset > 0.01 else 'red' if offset < -0.01 else 'baseline'


def _sync_from_readback(core, ov, now, log):
    """After an unverified or failed post, believe the player: phase and hold follow its readback."""
    band = _band_of(_game_live(core))
    if not band.get('enabled'):
        _set_phase(core, ov, 'baseline', now)
        ov['held'] = False
        return
    levels = (float(band.get('left_offset_percent') or 0.0), float(band.get('right_offset_percent') or 0.0))
    name = phase_for_levels(*levels)
    if name != ov['phase']['name']:
        log(f"PATCH trial_overlay phase {ov['phase']['name']} -> {name} from the readback")
        _set_phase(core, ov, name, now, levels=levels)
    ov['levels'] = levels
    ov['held'] = bool(band.get('hold'))


def _session_guards_pass(core, live, now):
    """The app's own conductor guards (deadline, final wave, audible signal) come before any cue."""
    ends_at = float(getattr(core, 'conducted_session_ends_at', 0.0) or 0.0)
    if ends_at:
        if now >= ends_at:
            return False
        started = getattr(getattr(core, 'conductor', None), 'started_at', None)
        if started is not None and (now - started) / max(1.0, ends_at - started) >= 0.8:
            return False
    return bool(live.get('playing') and (live.get('headphone_monitor') or {}).get('audible'))


def decide(core, original, log):
    """The wrapped conductor decision: maybe a level cue, otherwise the normal texture decision."""
    now = time.monotonic()
    ov = _state(core)
    _release_stale_cue(core, ov)
    live = _game_live(core)
    band = _band_of(live)
    if not overlay_active(core, live) or _session_held(core) \
            or now < float(getattr(core, 'conducted_user_priority_until', 0.0) or 0.0):
        return original(core)
    if not band.get('hold'):
        # The overlay alone decides the level: (re)hold it at the current phase, e.g. after a re-tick.
        # Re-hold at what the player reports (review I3): after a quick Stop/Resume or untick/re-tick the
        # stored levels are stale, and re-posting them would put the level back up.
        if band.get('left_offset_percent') is not None:
            reported = (float(band.get('left_offset_percent') or 0.0), float(band.get('right_offset_percent') or 0.0))
            if reported != tuple(ov.get('levels') or (0.0, 0.0)):
                with ov['lock']:
                    _set_phase(core, ov, phase_for_levels(*reported), now, levels=reported)
        left, right = ov.get('levels') or (0.0, 0.0)
        outcome = _post_level(core, left, 'hold', log, hold=True, right=right)
        ov['held'] = outcome == 'verified'
    else:
        ov['held'] = True
    allowed = {'raise': _move_allowed_for(core, ov, True, now), 'lower': _move_allowed_for(core, ov, False, now)}
    if ov['cue_out'] or not any(allowed.values()) or not _session_guards_pass(core, live, now):
        with _note(HELD_NOTE.format(phase=ov['phase']['name'])):
            return original(core)
    revision = getattr(core, 'signal_user_revision', 0)
    try:
        choice = choose_level_cue(core, cue_context(core, ov, now), allowed)
    except Exception as error:  # never let the overlay break the conductor
        log(f'PATCH trial_overlay cue decision failed: {error}')
        choice = None
    if revision != getattr(core, 'signal_user_revision', 0):
        log('PATCH trial_overlay dropped a cue: the user spoke while it was being chosen')
        return None
    with ov['lock']:
        # Re-check: the timer or a turn may have changed things while she was choosing.
        current = tuple(ov.get('levels') or (0.0, 0.0))
        targets = shape_to_targets(current, choice) if choice else None
        raises = bool(targets) and any(t > c + 0.01 for t, c in zip(targets, current))
        ok = bool(targets and not ov['cue_out'] and not ov['stopped']
                  and _move_allowed_for(core, ov, raises, time.monotonic()))
        if ok:
            deltas = lane_deltas(current, targets)
            line = ensure_lane_phrase(choice['line'], deltas, targets, vary=True)
            announce(core, phase_for_levels(*targets), line, log, offset=targets[0], label=shape_label(deltas),
                     right=targets[1])
    if not ok:
        with _note(HELD_NOTE.format(phase=ov['phase']['name'])):
            return original(core)
    core.last_conducted_decision_at = now
    return None


def apply_overlay_cue(core, voice_id, generation, args, log=print):
    ov = getattr(core, '_overlay', None)
    if ov is None:
        return None
    with ov['lock']:
        current = bool(ov['id'] == args.get('overlay_id') and not ov['stopped'])
        if current:
            ov['cue_out'] = False
        if generation != core.current_voice_generation() or not current \
                or not _session_active(core):
            if current:
                _game_record(core, args.get('cue'), args.get('offset'), 'cancelled', right=args.get('right'))
            log(f'PATCH trial_overlay cue cancelled before the level moved voice={voice_id}')
            return None
        now = time.monotonic()
        left = float(args['offset'])
        right = float(args['right']) if args.get('right') is not None else None
        outcome = _post_level(core, left, 'overlay', log, hold=True, right=right)
        _game_record(core, args.get('cue'), args.get('offset'), 'verified' if outcome == 'verified' else 'unverified',
                     right=right)
        log(f"PATCH trial_overlay {args.get('cue')!r} -> {outcome}")
        if outcome == 'verified':
            ov['held'] = True
            was = ov['phase']['name']
            _set_phase(core, ov, args['overlay_cue'], now, levels=(left, left if right is None else right))
            if ov['phase']['name'] == 'green' and was != 'green':
                _schedule_after_minimum(core, ov, now)
        else:
            _sync_from_readback(core, ov, now, log)
    return None


def cancel_overlay_cue(core, action):
    ov = getattr(core, '_overlay', None)
    if ov and ov['id'] == action.get('overlay_id'):
        ov['cue_out'] = False
        _game_record(core, action.get('cue'), action.get('offset'), 'cancelled', right=action.get('right'))


# ---- the overlay's own clock ------------------------------------------------------------------
def _bring_forward(core, now):
    """Move the next check-in earlier (to about 15 s from now), never later."""
    interval = core.conducted_interval_seconds()
    target = now + BRING_FORWARD_SECONDS * _scale(core)
    due = float(getattr(core, 'last_conducted_decision_at', 0.0) or 0.0) + interval
    if target < due:
        core.last_conducted_decision_at = target - interval
        return True
    return False


def overlay_tick(core, now, log=print):
    """One pass of the overlay's own clock. Returns what it did, or None. It decides under the overlay
    lock, so a cue being applied (level post in flight) finishes and sets the phase first."""
    ov = getattr(core, '_overlay', None)
    if ov is None or ov['stopped']:
        return None
    ov = _state(core)
    # Read the player and the trends first: mercy and stop must never wait behind a slow read (review I4).
    band = _band_of(_game_live(core))
    trends = read_trends()
    with ov['lock']:
        return _overlay_tick_locked(core, ov, now, log, band, trends)


def _overlay_tick_locked(core, ov, now, log, band, trends):
    phase = ov['phase']
    if not band.get('enabled'):
        ov['band_enabled'] = False
        ov['held'] = False  # the player dropped its hold with the box
        if phase['name'] != 'baseline':
            # Unticking the box put the player back at its baseline; follow it without posting.
            _set_phase(core, ov, 'baseline', now)
            log('PATCH trial_overlay level box unticked: back to baseline')
            return 'band_off'
        return None
    ov['band_enabled'] = True
    _release_stale_cue(core, ov)
    if ov['cue_out']:
        return None
    if not _session_active(core):
        if phase['name'] != 'baseline' or band.get('hold'):
            # The session ended mid-phase: back to an unheld baseline, so nothing stays off it.
            with ov['lock']:
                outcome = _post_level(core, 0.0, 'session-end', log, hold=False)
                _game_record(core, 'stop', 0.0, 'verified' if outcome == 'verified' else 'unverified')
                _set_phase(core, ov, 'baseline', now)
                ov['held'] = False
            log(f'PATCH trial_overlay session ended: baseline {outcome}')
            return 'session_ended'
        return None
    scale = _scale(core)
    since = now if phase.get('since') is None else float(phase['since'])
    if phase['name'] == 'red':
        red_len = float(ov.get('red_len') or 60.0 * scale)
        if now - since >= red_len and (_game_idle(core) or now - since >= red_len + BACKSTOP_SECONDS * scale):
            announce(core, 'baseline', pick_line('red_end', RED_END_LINES, core=core), log, offset=0.0, label=BASELINE_LABEL)
            return 'red_end'
        return None
    if phase['name'] == 'green' and now - since >= GREEN_MAX_SECONDS * scale:
        if _game_idle(core) or now - since >= (GREEN_MAX_SECONDS + BACKSTOP_SECONDS) * scale:
            announce(core, 'red', pick_line('forced_red', FORCED_RED_LINES, core=core), log)
            return 'forced_red'
        return None
    # 2026-12-05: closing or winding down: heart and breathing readings are not acted on.
    physio = () if closing_reason(core) else tuple(physiology_cues(
        trends, _cfg(core, 'signal_overlay_hr_threshold', 55.0), _cfg(core, 'signal_overlay_resp_threshold', 10.0)))
    last_physio_forward = ov.get('physio_forward_at')
    fresh_physio = (bool(physio) and physio != tuple(ov.get('last_physio') or ())
                    and (last_physio_forward is None or now - last_physio_forward >= PHYSIO_FORWARD_EVERY * scale))
    ov['last_physio'] = physio
    cue = ov.get('last_dialogue_cue')
    fresh_dialogue = bool(cue and ov.get('forward_for') != cue and now - cue[1] <= 60.0 * scale)
    if fresh_dialogue:
        ov['forward_for'] = cue
    if fresh_physio:
        ov['physio_forward_at'] = now
    if (fresh_physio or fresh_dialogue) and _bring_forward(core, now):
        log(f'PATCH trial_overlay brought the check-in forward (physiology={physio}, dialogue={cue})')
        return 'brought_forward'
    return None


def _overlay_loop(core, log):
    while not (getattr(core, '_overlay', None) or {}).get('stopped'):
        try:
            overlay_tick(core, time.monotonic(), log)
        except Exception as error:  # the clock must never take the session down
            log(f'PATCH trial_overlay tick failed: {error}')
        time.sleep(0.5)


def _ensure_thread(core, log):
    ov = _state(core)
    thread = ov.get('thread')
    if thread is None or not thread.is_alive():
        ov['thread'] = threading.Thread(target=_overlay_loop, args=(core, log), daemon=True, name='TrialOverlay')
        ov['thread'].start()


# ---- stop, mercy, invitation and making him wait ----------------------------------------------
MERCY = "Mercy, then. Back to your baseline. We'll go on."
MERCY_UNVERIFIED = ("Mercy, then. I've asked for your baseline, but Signal Lab didn't confirm it. "
                    "Please check the trial window.")
MERCY_PAUSE_SECONDS = 180.0
TURNED_DOWN = "All right. I'll bring you back down to your baseline. Breathe."
TURNED_DOWN_UNVERIFIED = ("All right. I've asked for your baseline, but Signal Lab didn't confirm it. "
                          "Please check the trial window.")
TURN_DOWN_PAUSE_SECONDS = 60.0
# Mercy and "turn it down" clear the raised part of a move and keep any reduction (The user, 2026-11-30,
# from Vector's builder's review): +9 / -7 becomes 0 / -7, then the lowered phase ends as usual.
MERCY_EASING = "Mercy, then. I'm easing off."
MERCY_EASING_UNVERIFIED = ("Mercy, then. I've asked to ease off, but Signal Lab didn't confirm it. "
                           "Please check the trial window.")
MERCY_LOW = "Mercy, then. I'll keep it low for a while."
TURNED_DOWN_EASING = "All right. I'm easing off. Breathe."
TURNED_DOWN_EASING_UNVERIFIED = TURNED_DOWN_UNVERIFIED
EASE_OFF_LABEL = 'Ease off.'


def _ease_off(core, ov, tag, log, baseline_label, band=None):
    """Clear every raised lane to the baseline and keep reductions. Returns (outcome, targets, changed);
    changed is False when nothing was above the baseline (nothing is posted). The player's readback,
    when there is one, is the truth for where the lanes are. Call under ov['lock']."""
    current = tuple(ov.get('levels') or (0.0, 0.0))
    if band is None:
        band = _band_of(_game_live(core))  # fresh, under the lock: a cue post may have just finished
    if isinstance(band, dict) and band.get('enabled') and band.get('left_offset_percent') is not None:
        current = (float(band.get('left_offset_percent') or 0.0), float(band.get('right_offset_percent') or 0.0))
    targets = (min(current[0], 0.0), min(current[1], 0.0))
    if targets == current:
        return 'verified', targets, False
    now = time.monotonic()
    if targets == (0.0, 0.0):
        outcome = _post_level(core, 0.0, tag, log, hold=True)
        _game_record(core, baseline_label, 0.0, 'verified' if outcome == 'verified' else 'unverified')
    else:
        outcome = _post_level(core, targets[0], tag, log, hold=True, right=targets[1])
        _game_record(core, EASE_OFF_LABEL, targets[0], 'verified' if outcome == 'verified' else 'unverified',
                     right=targets[1])
    if outcome == 'verified':
        _set_phase(core, ov, phase_for_levels(*targets), now, levels=targets)
    else:
        _sync_from_readback(core, ov, now, log)
    return outcome, targets, True
INVITED = "Very well, dear. I'll decide when it rises and when it falls."
NEEDS_SESSION = "Start the conducted session first, then I'll decide when it rises and falls."
WAIT_FALLBACK = "Not yet. You'll wait until I say so."
WAIT_PROMPT = ("The user has just asked you to change the level, but you are in control of when the intensity "
               "rises and falls, and you make him wait. Reply in character in one or two sentences: refuse, tease, keep him "
               "waiting. Do not change anything, call any tool, mention numbers or promise when it will change. "
               "If he says mercy or stop, that is handled elsewhere.")
OVERLAY_NOTE = ("LEVEL OVERLAY: you are in control of when the intensity rises and falls in this session. "
                "Current phase: {phase}. Intensity changes are only ever made at your conductor check-ins, so in "
                "this reply do not announce an intensity change or claim the level changed. Never say 'green "
                "light' or 'red light'. If he asks for "
                "more, he waits. Asking to turn it down during green, mercy and stop are handled for you at once.")


def _end_pending(ov):
    """A queued or playing cue no longer applies (its overlay id no longer matches)."""
    ov['id'] = uuid.uuid4().hex
    ov['cue_out'] = False


def _wait_reply(core, raw):
    _, narrative = core.narrative_context(proactive=False)
    messages = ([{'role': 'system', 'content': core.system_prompt + '\n\n' + narrative}]
                + list(core.history[-6:]) + [{'role': 'user', 'content': raw},
                                               {'role': 'system', 'content': WAIT_PROMPT}])
    try:
        reply = str((core.ollama_chat(messages, None, phase='overlay-wait') or {}).get('content') or '')
    except Exception:
        reply = ''
    sanitize = getattr(core, '_sanitize_model_text', None)
    reply = (sanitize(reply) if callable(sanitize) else reply).strip()
    if not reply or reply.startswith('{'):
        return WAIT_FALLBACK
    return reply[:400]


def route_turn(core, text, timings, log):
    """Overlay requests, before any model call. True when the overlay answered the turn."""
    raw = str(text or '').strip()
    kind = request_kind(raw)
    if kind is None:
        return False
    ov = _state(core)
    live = _game_live(core)
    active = overlay_active(core, live)
    if kind == 'mercy':
        if not active:
            return False
        with ov['lock']:
            _end_pending(ov)
            outcome, targets, changed = _ease_off(core, ov, 'mercy', log, 'mercy')
            ov['phase']['mercy_until'] = time.monotonic() + MERCY_PAUSE_SECONDS * _scale(core)
        if not changed:
            reply = MERCY_LOW
        elif targets == (0.0, 0.0):
            reply = MERCY if outcome == 'verified' else MERCY_UNVERIFIED
        else:
            reply = MERCY_EASING if outcome == 'verified' else MERCY_EASING_UNVERIFIED
        core._journal_event('overlay_mercy', {'baseline': outcome, 'levels': targets, 'user_text': raw})
        log(f'PATCH trial_overlay mercy; levels {targets} {outcome}')
        core._emit_local_turn(raw, reply, timings, 'OVERLAY')
        return True
    if kind in ('stop_game', 'stop'):
        if not (active or ov['phase']['name'] != 'baseline'):
            return False
        with ov['lock']:
            _end_pending(ov)
            ov['stopped'] = True
            # Held at the baseline for the rest of the session: stop means no level changes at all.
            outcome = _post_level(core, 0.0, 'stop', log, hold=True)
            _game_record(core, 'stop', 0.0, 'verified' if outcome == 'verified' else 'unverified')
            _set_phase(core, ov, 'baseline', time.monotonic())
        core._journal_event('overlay_stopped', {'baseline': outcome, 'user_text': raw})
        log(f'PATCH trial_overlay stopped ({kind}); baseline {outcome}')
        if kind == 'stop':
            return False  # the app's own stop still runs
        core._emit_local_turn(raw, GAME_STOPPED if outcome == 'verified' else GAME_STOP_UNVERIFIED, timings, 'OVERLAY')
        return True
    if kind == 'invite':
        band = live.get('level_band')
        if not isinstance(band, dict):
            reply = GAME_NO_BAND
        elif not band.get('enabled'):
            reply = GAME_BAND_OFF
        elif not (live.get('playing') and (live.get('headphone_monitor') or {}).get('audible')):
            reply = GAME_NOT_PLAYING
        elif not _session_active(core):
            reply = NEEDS_SESSION
        else:
            ov['stopped'] = False  # asking again after a stop starts it again
            ov['invited'] = True
            _bring_forward(core, time.monotonic())
            _ensure_thread(core, log)
            reply = INVITED
        log(f'PATCH trial_overlay invitation: {reply!r}')
        core._emit_local_turn(raw, reply, timings, 'OVERLAY')
        return True
    if kind == 'level_down' and active and ov['phase']['name'] == 'green':
        # The user's call (2026-11-29): asking to turn it down ends a green light, like mercy but with only
        # a short pause, so the next check-in can't put green straight back.
        with ov['lock']:
            _end_pending(ov)
            # recorded like the end of a red light when both lanes reach the baseline, so "did that
            # happen?" says both lanes are at the baseline; otherwise per lane ("Ease off.")
            outcome, targets, _changed = _ease_off(core, ov, 'turn-down', log, 'Back to your baseline.')
            ov['phase']['mercy_until'] = time.monotonic() + TURN_DOWN_PAUSE_SECONDS * _scale(core)
        if targets == (0.0, 0.0):
            reply = TURNED_DOWN if outcome == 'verified' else TURNED_DOWN_UNVERIFIED
        else:
            reply = TURNED_DOWN_EASING if outcome == 'verified' else TURNED_DOWN_EASING_UNVERIFIED
        core._journal_event('overlay_turn_down', {'baseline': outcome, 'levels': targets, 'user_text': raw})
        log(f'PATCH trial_overlay turned down from green; levels {targets} {outcome}')
        core._emit_local_turn(raw, reply, timings, 'OVERLAY')
        return True
    if kind in ('level_request', 'level_down') and active and ov['phase']['name'] in ('green', 'red'):
        reply = _wait_reply(core, raw)
        log(f"PATCH trial_overlay made him wait during {ov['phase']['name']}")
        core._emit_local_turn(raw, reply, timings, 'TURN')
        return True
    return False


def note_turn(core, text):
    cue = dialogue_cue(text)
    if cue:
        _state(core)['last_dialogue_cue'] = (cue, time.monotonic())


def turn_note(core):
    ov = getattr(core, '_overlay', None)
    if (not ov or ov['stopped'] or not _session_active(core) or not ov.get('held')
            or ov.get('band_enabled') is False):
        return ''
    return OVERLAY_NOTE.format(phase=ov['phase']['name'])


# ---- install ----------------------------------------------------------------------------------
def install(gw, cls, log=print, decision='_run_conducted_signal_decision',
            command='_handle_conducted_session_command'):
    """Wrap the app's check-in (`decision`), announce-then-apply, speaking and turn handling. Methods
    the app does not have are skipped and logged (the Vector-mode app has no cancel hook)."""
    def missing(name):
        if hasattr(cls, name):
            return False
        log(f'PATCH trial_overlay skipped {name}: not on {cls.__name__}')
        return True
    cls._overlay = None
    cls._game_speaking = 0
    cls._game_turns = 0
    cls._game_timings = staticmethod(lambda: gw.Timings())

    original_chat = cls.ollama_chat

    def ollama_chat(self, messages, tools=None, phase='turn'):
        note = current_note()
        if note:  # this thread's overlay note, added per call
            messages = list(messages) + [{'role': 'system', 'content': note}]
        return original_chat(self, messages, tools, phase=phase)
    cls.ollama_chat = ollama_chat

    if not missing(decision):
        original_decision = getattr(cls, decision)

        def run_decision(self, _original=original_decision):
            _ensure_thread(self, log)
            return decide(self, _original, log)
        setattr(cls, decision, run_decision)

    original_announced = cls._execute_announced_signal_action

    def execute_announced_signal_action(self, voice_id, generation, args):
        if args and 'overlay_cue' in args:
            return apply_overlay_cue(self, voice_id, generation, args, log)
        return original_announced(self, voice_id, generation, args)
    cls._execute_announced_signal_action = execute_announced_signal_action

    if not missing('_cancel_voice_announcement'):
        original_cancel = cls._cancel_voice_announcement

        def cancel_voice_announcement(self, generation, action):
            if action and 'overlay_cue' in action:
                cancel_overlay_cue(self, action)
            return original_cancel(self, generation, action)
        cls._cancel_voice_announcement = cancel_voice_announcement

    if not missing('_speak_now'):
        original_speak = cls._speak_now

        def speak_now(self, *a, **k):
            self._game_speaking = getattr(self, '_game_speaking', 0) + 1
            try:
                return original_speak(self, *a, **k)
            finally:
                self._game_speaking -= 1
        cls._speak_now = speak_now

    if command and not missing(command):
        original_command = getattr(cls, command)

        def handle_command(self, text, timings, _original=original_command):
            if route_turn(self, text, timings, log):
                return True
            return _original(self, text, timings)
        setattr(cls, command, handle_command)

    original_handle = cls.handle_text

    def handle_text(self, text, timings=None):
        self._game_turns = getattr(self, '_game_turns', 0) + 1
        try:
            note_turn(self, text)
            with _note(turn_note(self)):
                return original_handle(self, text, timings)
        finally:
            self._game_turns -= 1
    cls.handle_text = handle_text
