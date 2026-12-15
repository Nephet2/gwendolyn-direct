"""vector_tease (2026-12-05): Gwendolyn's reverse suggestions after a change, in Vector + Omni.

The user's idea: after a change she sometimes adds a "don't think about..." tease ("don't think about how
good that feels, darling, it might undo you"), with a touch of glee that shows she enjoys what she is doing.
User's choices (2026-12-05):
- random, about 1 in 5 changes (vector_tease_share), not every fifth;
- sometimes she gets on a roll: one tease starts a streak and she keeps it up for a few more changes just
  because it amuses her, and may remark on it.

How:
- plan(): rolls once per change. A fresh start is START_SHARE likely (at least MIN_GAP after the last tease);
  then streak_left more changes follow, each STREAK_SHARE likely, inside STREAK_WINDOW.
- Model-written change lines (her intensity cue, her texture/focus proposals) get prompt_note(): the tease,
  a callback to something he said felt good, and, in a streak, leave to remark on it gleefully.
- finish(): every change line passes through it. A planned tease she wrote counts; one she left out (or a
  line written by code: timer lines, the autonomous rotation) gets a fixed line from the pools below.
- glee_note(): while a streak runs, her mood line says she is gleeful (Civet, Pawprints, narration).
- Never while the session is closing (level_overlay.closing_reason) or during a mercy pause.
Design: Gwendolyn-Turn-AB/docs/2026-12-05-reverse-suggestion-tease-design.md. Logs carry tags only.
"""
import random
import re
import threading
import time
from collections import deque

TAG = 'PATCH vector_tease'
START_SHARE = 0.15           # a fresh start; with streaks, about 1 in 5 changes overall get a tease
STREAK_SHARE = 0.85          # in a streak she almost always keeps going
STREAK_LENGTHS = ((0, 0.55), (1, 0.3), (2, 0.15))   # more teases after the first, and how likely (2026-12-05
#   later: at most two more; the live test had two runs of three in 15 minutes)
STREAK_REST = 600.0          # after a run of two or more, no fresh tease for this long
STREAK_WINDOW = 900.0        # a streak lapses if the next change is this long coming
MIN_GAP = 60.0               # outside a streak, at least this long after the last tease
QUIET_AFTER = (1, 2)         # untouched changes before a fresh start: after a single tease, after a streak
PLAN_FRESH = 120.0           # a planned tease is honoured by a line written within this long
GLEE_SECONDS = 300.0         # how long her gleeful mood lasts after her last tease in a streak
LINE_MEMORY = 8

# A sentence that tells him not to think about / dwell on / notice something.
TEASE_RE = re.compile(
    r"\b(?:don'?t|do not|try not to|best not to|no need to|whatever you do|never|stop|forget)\b[^.!?]{0,60}?"
    r"\b(?:think\w*|dwell\w*|imagin\w*|pictur\w*|wonder\w*|notic\w*|focus\w*|consider\w*|count\w*|dream\w*)\b"
    r"|\bforget (?:about )?(?:how|what|where|that|it)\b",
    re.I)
TEASE_DRY = 1200.0   # 2026-12-05 one voice: a stock tease only on a code line, after this long without one
LIKED_RE = re.compile(r"\b(?:love\w*|good|great|amazing|incredible|perfect|favourite|favorite|like|liked|"
                      r"nice|lovely|gorgeous|intense|wow|god|fuck\w*)\b", re.I)
NOT_LIKED_RE = re.compile(r"\b(?:not|don'?t|doesn'?t|no|too much|stop|less|hurts?|ow)\b", re.I)

# Every fixed line: a reverse suggestion, no intensity direction, no game words (tests check them all).
FIRST_LINES = (
    "Don't think about how good that feels, darling. It might undo you.",
    "Whatever you do, don't imagine how this might overwhelm you.",
    "Try not to dwell on how much you're enjoying this, dear.",
    "Don't think about where this is going. Really, don't.",
    "And don't wonder what comes next. That's my department.",
    "Best not to notice how well this suits you.",
    "Don't think about how helpless that makes you. I'll think about it for you.",
    "Try not to picture me smiling. I am, of course.",
    "Don't think about it too hard, darling. It only makes it worse. Better, for me.",
    "Don't focus on it. I'd hate for you to come apart this early.",
    "Whatever you do, don't think about how much more of this there is.",
    "Try not to imagine how this feels from where I'm sitting. It's lovely.",
)
STREAK_LINES = (
    "Oh, I'm enjoying this far too much. Don't think about how long I might keep it up.",
    "Again? Yes, again. Don't wonder why I find this so amusing.",
    "I could do this all night, you know. Try not to dwell on that.",
    "That's another one, isn't it. Don't count them, dear. I am.",
    "I'm having such fun. Don't think about how little say you have in it.",
    "Shall I stop? No, I don't think I shall. Don't think about that either.",
    "You'd think I'd tire of this. Don't think about how unlikely that is.",
    "Mm, this never gets old. Don't think about it, darling.",
)
CALLBACK_LINES = (
    "You did tell me earlier this was what you liked. Don't think about that, dear.",
    "After what you told me earlier, I'd try not to think about how good this is. I really would.",
    "You said you liked this. Silly of you to tell me. Don't dwell on it.",
    "Remember what you said earlier? No, don't think about it. I will.",
)

NOTE = ("REVERSE SUGGESTION: once you have said what changes, finish your line with one short tease that tells "
        "him NOT to think about something: how good it feels, how it might undo or overwhelm him, or what comes "
        "next.{callback} Let your enjoyment show: you find his predicament amusing and you are clearly having "
        "fun.{streak} Keep the tease to one sentence and don't say whether anything goes up or down in it.")
CALLBACK_NOTE = (" Earlier he said «{item}»; you may slyly remind him he told you he likes this, in your own "
                 "words (don't quote him).")
STREAK_NOTE = (" You have teased him like this {n} times in a row now and you're enjoying yourself too much to "
               "stop; you may remark on that, gleefully.")
GLEE_MOOD = ("HER MOOD NOW: gleeful. She is on a roll teasing him with what not to think about, enjoying "
             "herself thoroughly, and it shows.")

GLEE_PROMPT_MOOD = ("gleeful and on a roll; you have been teasing him with what not to think about and you're "
                    "enjoying yourself far too much to stop")

_said = {}


def _cfg(core, key, default):
    try:
        return (getattr(core, 'cfg', None) or {}).get(key, default)
    except Exception:
        return default


def _state(core):
    ts = getattr(core, '_tease', None)
    if ts is None:
        ts = core._tease = {'lock': threading.RLock(), 'streak_left': 0, 'count': 0, 'last_at': None,
                            'planned': None, 'glee_until': None, 'quiet': 99, 'last_run': 0}
    return ts


def _pick(key, pool, rng):
    recent = _said.setdefault(key, deque(maxlen=min(LINE_MEMORY, len(pool) - 1)))
    line = rng.choice([p for p in pool if p not in recent] or list(pool))
    recent.append(line)
    return line


def _closing(core):
    try:
        import vector_band
        return vector_band.LO.closing_reason(core) is not None
    except Exception:
        return False


def _mercy(core, now):
    ov = getattr(core, '_overlay', None) or {}
    phase = ov.get('phase') or {}
    return float(phase.get('mercy_until') or 0.0) > now


def liked_comment(core):
    """His most recent comment saying something felt good, or None."""
    turns = list(getattr(core, '_tease_his_turns', []) or [])   # tests
    try:
        import vector_narration
        turns = list(vector_narration.SN._state(core).get('his_turns') or []) or turns
    except Exception:
        pass
    for text in reversed(turns[-4:]):
        text = str(text or '').strip()
        if text and LIKED_RE.search(text) and not NOT_LIKED_RE.search(text):
            return text
    return None


def _end_streak(ts):
    if ts['count']:
        ts['last_run'] = ts['count']
    ts['streak_left'], ts['count'], ts['planned'] = 0, 0, None


def plan(core, now=None, rng=random):
    """Roll once for a change she is about to announce. Returns the planned tease's number in its run
    (1 = a fresh one, 2+ = she is on a roll), or None."""
    ts = _state(core)
    now = time.monotonic() if now is None else now
    with ts['lock']:
        if not bool(_cfg(core, 'vector_tease_enabled', True)) or _closing(core) or _mercy(core, now):
            _end_streak(ts)
            return None
        last = ts['last_at']
        if ts['streak_left'] > 0 and last is not None and now - last <= STREAK_WINDOW:
            ts['streak_left'] -= 1
            if rng.random() < STREAK_SHARE:
                ts['planned'] = (ts['count'] + 1, now)
                return ts['count'] + 1
            ts['quiet'] += 1
            return None
        _end_streak(ts)
        # A pause between runs, so two runs never join into one long one.
        need = QUIET_AFTER[1] if ts['last_run'] > 1 else QUIET_AFTER[0]
        rest = STREAK_REST if ts['last_run'] > 1 else MIN_GAP
        if (last is not None and now - last < rest) or ts['quiet'] < need or \
                rng.random() >= float(_cfg(core, 'vector_tease_share', START_SHARE)):
            ts['quiet'] += 1
            return None
        lengths, weights = zip(*STREAK_LENGTHS)
        ts['streak_left'] = rng.choices(lengths, weights)[0]
        ts['planned'] = (1, now)
        return 1


def prompt_note(core, now=None, rng=random):
    """The note for a model-written change line when a tease is planned (rolling now), else ''."""
    n = plan(core, now, rng)
    if n is None:
        return ''
    item = liked_comment(core)
    callback = CALLBACK_NOTE.format(item=item[:160]) if item and rng.random() < 0.6 else ''
    return NOTE.format(callback=callback, streak=STREAK_NOTE.format(n=n) if n > 1 else '')


def fixed_line(core, n, rng=random):
    if n > 1:
        return _pick('streak', STREAK_LINES, rng)
    if liked_comment(core) and rng.random() < 0.35:
        return _pick('callback', CALLBACK_LINES, rng)
    return _pick('first', FIRST_LINES, rng)


def _record(core, ts, n, now, log, how):
    ts['count'], ts['last_at'], ts['planned'], ts['quiet'], ts['heard_at'] = n, now, None, 0, now
    if n > 1 or ts['streak_left'] > 0:
        ts['glee_until'] = now + GLEE_SECONDS
    log(f'{TAG} teased ({how}) n={n} streak_left={ts["streak_left"]}')


def finish(core, line, log=print, now=None, rng=random, can_append=True, written_by='code'):
    """Her change line, with the planned tease honoured: counted if she wrote one. 2026-12-05 one voice:
    a line she wrote is never added to; a code-written line gets a fixed tease only when none has been
    heard for TEASE_DRY (and can_append). A line with no plan rolls here."""
    ts = _state(core)
    now = time.monotonic() if now is None else now
    line = str(line or '').strip()
    with ts['lock']:
        planned = ts['planned']
        if planned is not None and now - planned[1] <= PLAN_FRESH:
            n = planned[0]
        else:
            ts['planned'] = None
            n = plan(core, now, rng)
        if n is None:
            return line
        if _closing(core) or _mercy(core, now):
            _end_streak(ts)
            return line
        if TEASE_RE.search(line):
            _record(core, ts, n, now, log, 'hers')
            return line
        heard = ts.get('heard_at')
        dry = heard is None or now - heard >= TEASE_DRY
        if not can_append or written_by == 'her' or not dry:
            ts['planned'] = None
            return line
        _record(core, ts, n, now, log, 'fixed')
        return f'{line} {fixed_line(core, n, rng)}'.strip()


def glee_mood(core, now=None):
    """GLEE_PROMPT_MOOD while she is on a roll, else None (for the Civet and Pawprints line prompts)."""
    return GLEE_PROMPT_MOOD if glee_note(core, now) else None


def glee_note(core, now=None):
    """GLEE_MOOD while she is on a roll (or just was), else ''."""
    ts = getattr(core, '_tease', None)
    if not ts or _closing(core):
        return ''
    now = time.monotonic() if now is None else now
    until = ts.get('glee_until')
    return GLEE_MOOD if until is not None and now < until else ''
