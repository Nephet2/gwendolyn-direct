"""vector_voice (2026-12-05): one voice, several advisors, in Vector + Omni.

The user's live test (2026-12-05) had 96 of her 115 lines from timers (intensity cues, rotation changes,
Pawprints, the hold-still game) and only 19 replies to him; her own replies were the best lines. So:
- one floor: at most one unsolicited line per FLOOR_GAP, none within HIS_ROOM of his last turn. Safety,
  stop, mercy and closing lines and replies to him are not asked. A change that has waited
  FLOOR_GAP + HIS_ROOM gets the floor anyway, so he can't hold changes off for ever by talking;
- advisors (Civet, Pawprints, still-game results, physiology) post short notes instead of speaking when
  the floor is closed; the next model-written line may mention one, or none;
- her recent openings are listed so she starts differently.
Config: vector_voice_enabled, vector_voice_gap, vector_voice_his_room.
Design: Gwendolyn-Turn-AB/docs/2026-12-05-one-voice-design.md. Logs carry tags only.
"""
import re
import threading
import time
from collections import deque

TAG = 'PATCH vector_voice'
FLOOR_GAP = 90.0   # 2026-12-05 later: 70 s still felt dense in the live test
HIS_ROOM = 40.0
NOTE_TTL = 90.0
NOTES_MAX = 4
OPENINGS = 6
OPENING_WORDS = 5
KINDS = ('change', 'remark', 'game')
STALE_WAIT_EXTRA = 60.0                              # a change still waiting after this much more has lapsed
STALE_WAIT = FLOOR_GAP + HIS_ROOM + STALE_WAIT_EXTRA   # (190 s with the shipped values)
# 2026-12-05 evening (live 20:25): lines 1-3 s apart, and "delicious" in 15 lines.
JUST_SPOKE = 20.0     # a line written while another started waits (or is dropped) this long
LEANED_LINES, LEANED_IN, LEANED_MAX = 10, 3, 5
EVERYDAY = frozenset('''
about after again also always another anything around away back been before being both came come could
does doing done down each even ever every feel feels felt find from give going gone good have here into
just keep know last least left less like little long look made make many more most much must need never
next once only other over really right same seen should show since some something still such sure take
than that their them then there these they thing think this those through time told under until upon very
want wants well were what when where which while will with without word words would your yours yourself
primary prostate spatial focus texture variation intensity vector session output outputs
'''.split())


def _cfg(core, key, default):
    try:
        return (getattr(core, 'cfg', None) or {}).get(key, default)
    except Exception:
        return default


def _closing(core):
    try:
        import vector_band
        return vector_band.LO.closing_reason(core) is not None
    except Exception:
        return False


def _now(now):
    return time.monotonic() if now is None else float(now)


def _state(core):
    vs = getattr(core, '_voice', None)
    if vs is None:
        vs = core._voice = {'lock': threading.RLock(), 'last_line': None, 'last_his': None,
                            'change_since': None, 'notes': {}, 'openings': deque(maxlen=OPENINGS)}
    return vs


def enabled(core):
    return bool(_cfg(core, 'vector_voice_enabled', True))


def gap(core):
    return float(_cfg(core, 'vector_voice_gap', FLOOR_GAP))


def his_room(core):
    return float(_cfg(core, 'vector_voice_his_room', HIS_ROOM))


def floor_open(core, kind, now=None):
    """(True, 'ok') when an unsolicited line of this kind may start now, else (False, reason)."""
    if not enabled(core):
        return True, 'off'
    now = _now(now)
    if _closing(core):
        return False, 'closing'
    vs = _state(core)
    with vs['lock']:
        waiting = vs['change_since']
        if waiting is not None and now - waiting > gap(core) + his_room(core) + STALE_WAIT_EXTRA:
            vs['change_since'] = waiting = None   # its clock stopped (session held or ended): let go
        if kind != 'change' and waiting is not None:
            return False, 'change_due'
        if kind == 'change' and waiting is not None and now - waiting >= gap(core) + his_room(core):
            return True, 'ok'   # waited long enough: he can't hold changes off for ever
        last, his = vs['last_line'], vs['last_his']
        if last is not None and now - last < gap(core):
            return False, 'gap'
        if his is not None and now - his < his_room(core):
            return False, 'his_room'
        return True, 'ok'


def wait_for(core, now=None):
    """Seconds until the floor opens for a change, at most FLOOR_GAP + HIS_ROOM."""
    if not enabled(core):
        return 0.0
    now = _now(now)
    vs = _state(core)
    with vs['lock']:
        last, his = vs['last_line'], vs['last_his']
        left = 0.0
        if last is not None:
            left = max(left, gap(core) - (now - last))
        if his is not None:
            left = max(left, his_room(core) - (now - his))
        return max(0.0, min(left, gap(core) + his_room(core)))


def spoke(core, kind, now=None):
    vs = _state(core)
    with vs['lock']:
        vs['last_line'] = _now(now)
        if kind == 'change':
            vs['change_since'] = None


def heard(core, now=None):
    vs = _state(core)
    with vs['lock']:
        vs['last_his'] = _now(now)


def set_change_waiting(core, waiting, now=None):
    """A change is due but waiting for the floor (remarks and games hold back meanwhile)."""
    vs = _state(core)
    with vs['lock']:
        if not waiting:
            vs['change_since'] = None
        elif vs['change_since'] is None:
            vs['change_since'] = _now(now)


def change_waiting(core):
    return _state(core)['change_since'] is not None


def note(core, source, text, now=None):
    """An advisor's short fact for her next line. One per source; the newest NOTES_MAX are kept."""
    text = str(text or '').strip()
    if not text:
        return
    vs = _state(core)
    with vs['lock']:
        notes = vs['notes']
        notes.pop(source, None)
        notes[source] = (text, _now(now))
        while len(notes) > NOTES_MAX:
            notes.pop(next(iter(notes)))


def take_notes(core, now=None):
    """The notes that haven't expired, oldest first; the queue is then cleared. [] while closing."""
    vs = _state(core)
    now = _now(now)
    with vs['lock']:
        notes, vs['notes'] = vs['notes'], {}
    if _closing(core):
        return []
    return [text for text, at in notes.values() if now - at <= NOTE_TTL]


def notes_block(core, now=None):
    notes = take_notes(core, now)
    if not notes:
        return ''
    return ('THINGS YOU MAY MENTION (at most one, or none; in your own words, never as a report): '
            + ' '.join(f'- {n}' for n in notes))


def remember_opening(core, line):
    words = str(line or '').split()[:OPENING_WORDS]
    if words:
        vs = _state(core)
        with vs['lock']:
            vs['openings'].append(' '.join(words))


def just_spoke(core, within=None, now=None):
    """True when an unsolicited line started less than JUST_SPOKE s ago (or after `now`: while this one
    was being written). 2026-12-05 evening: a second line must not land on top of the first."""
    last = _state(core)['last_line']
    return last is not None and _now(now) - last < (JUST_SPOKE if within is None else float(within))


def leaned_words(core):
    """Words in at least LEANED_IN of her last LEANED_LINES lines (lowercase words only, not everyday ones)."""
    lines = [m.get('content') for m in list(getattr(core, 'history', None) or [])
             if isinstance(m, dict) and m.get('role') == 'assistant' and m.get('content')][-LEANED_LINES:]
    counts = {}
    for line in lines:
        for word in set(re.findall(r"(?<![\w'’])[a-z]{4,}(?![\w'’])", str(line))):
            if word not in EVERYDAY:
                counts[word] = counts.get(word, 0) + 1
    ranked = sorted((w for w, n in counts.items() if n >= LEANED_IN), key=lambda w: (-counts[w], w))
    return ranked[:LEANED_MAX]


def openings_block(core):
    openings = list(_state(core)['openings'])
    parts = []
    if openings:
        parts.append("Don't start the way you started these recent lines: " + '; '.join(f'«{o}»' for o in openings))
    leaned = leaned_words(core)
    if leaned:
        parts.append("Words you've leaned on lately, find others: " + ', '.join(leaned))
    return '\n'.join(parts)
