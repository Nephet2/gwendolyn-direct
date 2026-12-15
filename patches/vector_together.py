"""vector_together (2026-12-04, Pawprints step 6): Gwendolyn reads the Civet and the Pawprints together.

Used by vector_pressure (Civet narration) and vector_motion (Pawprints narration); imports neither.
User's choices:
- her clench lines say whether he kept still or moved with it (motion_note), and her movement lines say
  whether he was tensing or relaxed (clench_note); words only, no numbers or device names;
- when both happen within WINDOW seconds she says one line, not two (covered): the narration that speaks
  second drops its event as 'combined', since her first line already read both;
- each narration waits 10 s after the other's line (vector_pressure.AFTER_MOTION, vector_motion.AFTER_PRESSURE).
Design: Gwendolyn-Turn-AB/docs/2026-12-04-civet-pawprints-together-design.md"""

WINDOW = 5.0     # seconds between the two events that make them one moment
FRESH = 2.0      # a reading older than this is not used for a note
RELAXED = 0.98   # loop value at which he counts as relaxed (vector_pressure.RECOVERED_VALUE)
GROUPS = {'squeeze': 'tense', 'squeeze_again': 'tense', 'restless': 'tense', 'vigorous': 'tense',
          'recovered': 'calm', 'settled': 'calm'}

_WHILE_TENSING = {
    'still': "He kept perfectly still while he tensed: it is all happening inside him, his body quiet for you.",
    'shifting': "He shifted a little as he tensed.",
    'moving': "His body moved with it too; he couldn't keep still.",
    'vigorous': "His whole body moved hard with it.",
}
_WHILE_LETTING_GO = {
    'still': "His body has gone still as well.",
    'shifting': "He is still shifting a little.",
    'moving': "His body is still moving, though the tension has gone.",
    'vigorous': "His body is still moving hard, though the tension has gone.",
}
_WHILE_MOVING = {'tensing': "He is tensing as he moves, too.",
                 'easing': "The tension in him is easing even as he moves.",
                 'relaxed': "There is no tension in him: it is only restlessness."}
_WHILE_STILL = {'tensing': "His body is still, but he is tensing inside.",
                'easing': "The tension is leaving him too.",
                'relaxed': "He is relaxed as well."}


def latest(entry, now):
    """entry: (value, at) stored by a poll. The value while it is fresh, else None."""
    if not entry:
        return None
    value, at = entry
    return value if value is not None and 0 <= now - at <= FRESH else None


def covered(event, at, other):
    """True when the other narration's last line (event, spoken_at) already covered this moment."""
    if not other or GROUPS.get(event) is None:
        return False
    other_event, spoken_at = other
    return GROUPS.get(other_event) == GROUPS[event] and abs(at - spoken_at) <= WINDOW


def motion_note(event, state):
    """For a Civet line: what his body did (Pawprints level 'still'..'vigorous', or None)."""
    if state is None:
        return ''
    table = _WHILE_LETTING_GO if event == 'recovered' else _WHILE_TENSING
    return table.get(state, '')


def _tension(loop):
    value = float(loop.get('value', 1.0))
    if value >= RELAXED:
        return 'relaxed'
    return 'easing' if loop.get('decaying') else 'tensing'


def clench_note(event, loop):
    """For a movement line: whether he is tensing (the Civet loop snapshot, or None)."""
    if not isinstance(loop, dict):
        return ''
    try:
        tension = _tension(loop)
    except (TypeError, ValueError):
        return ''
    table = _WHILE_MOVING if event in ('restless', 'vigorous') else _WHILE_STILL
    return table[tension]


def join(*parts):
    return ' '.join(p for p in parts if p)
