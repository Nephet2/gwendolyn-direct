"""care_advisor (2026-12-08): Gwendolyn notices him and looks after him, in Signal Lab and Vector + Omni.

The user's experiment: make it feel as though she genuinely cares. Four parts (all switchable, default on):
1. life notes (care_notes.py): something he told her last time, brought up once near the start;
2. strain check-ins: his body (heart well above his own early level and rising, ragged breathing, a long
   clench) or his words ("ow", "it hurts"); at most one per 8 min, none in the first 3 min or while closing;
3. easing off for him: strain still there 60 s after a check-in he didn't wave off; the level overlay's own
   ease-off (back to baseline, never below), at most one per 15 min; with the ±15% box off she only offers;
4. aftercare: after a confirmed stop, she slows down, asks how he feels, tells him to drink water; his answer
   becomes a life note.
An advisor in the "one voice" pattern: her own words from one short prompt, under each mode's floor.
Config: care_enabled, care_life_notes, care_checkins, care_ease, care_aftercare.
Design: Gwendolyn-Turn-AB/docs/2026-12-08-care-advisor-design.md. Logs carry tags and numbers only.
"""
import re
import statistics

# ---- pure: strain ------------------------------------------------------------------------------
EARLY_SECONDS = 180.0      # his own level comes from the first 3 minutes
HEART_ABOVE = 25.0         # bpm above his early level, and still rising
BREATH_ABOVE = 8.0         # breaths/min above his early level, or a 'variable' trend ...
BREATH_HOLD = 60.0         # ... for this long
CLENCH_SECONDS = 20.0      # one Civet squeeze held this long


def _reading(trends, key):
    item = (trends or {}).get(key) if isinstance(trends, dict) else None
    if not isinstance(item, dict) or not item.get('available'):
        return None, None
    value = item.get('recent_average')
    return (float(value) if isinstance(value, (int, float)) else None), item.get('trend')


class Strain:
    """Strain reasons from his body, relative to his own early level. [] until that level is known."""

    def __init__(self):
        self.started = None
        self.early = {'heart_rate': [], 'respiration_rate': []}
        self.breath_since = None

    def start(self, now):
        self.__init__()
        self.started = float(now)

    def _early(self, key):
        values = self.early[key]
        return statistics.median(values) if values else None

    def update(self, now, trends, clench_open_seconds):
        if self.started is None:
            self.start(now)
        heart, heart_trend = _reading(trends, 'heart_rate')
        breath, breath_trend = _reading(trends, 'respiration_rate')
        if now - self.started < EARLY_SECONDS:
            if heart is not None:
                self.early['heart_rate'].append(heart)
            if breath is not None:
                self.early['respiration_rate'].append(breath)
            return []
        reasons = []
        early_heart = self._early('heart_rate')
        if heart is not None and early_heart is not None and heart >= early_heart + HEART_ABOVE \
                and heart_trend == 'rising':
            reasons.append('heart')
        early_breath = self._early('respiration_rate')
        ragged = breath is not None and early_breath is not None and (
            breath_trend == 'variable' or breath >= early_breath + BREATH_ABOVE)
        if ragged:
            if self.breath_since is None:
                self.breath_since = float(now)
            if now - self.breath_since >= BREATH_HOLD:
                reasons.append('breathing')
        else:
            self.breath_since = None
        if clench_open_seconds is not None and clench_open_seconds >= CLENCH_SECONDS:
            reasons.append('clench')
        return reasons


_NEGATED = r"(?<!not )(?<!n't )(?<!no )"
_HURT_WORDS = re.compile(
    r"\bow+\b|\bouch\b|" + _NEGATED + r"\b(?:it|that|this) hurts\b|\bi can(?:'|’)?t (?:take|bear|stand|handle|cope|do this|"
    r"go on|keep going|anymore|any more)\b|\bi can(?:'|’)?t\W*$", re.I)
_MERCY_WORDS = re.compile(_NEGATED + r"\btoo much\b|\bmercy\b", re.I)
_FINE = re.compile(r"\bi(?:'|’| a)?m (?:fine|ok|okay|good|alright|all right)\b|\bkeep going\b|\bdon(?:'|’)?t stop\b", re.I)
_MORE = re.compile(r"(?<!no )(?<!any )\bmore\b|\bharder\b|\bstronger\b|\bfaster\b|\bhigher\b|\bturn it up\b|"
                   r"\braise (?:it|the)\b", re.I)


def strain_words(text, overlay_active):
    """His words say it hurts. "Too much" / "mercy" belong to the overlay's mercy while it is active."""
    t = str(text or '')
    if _HURT_WORDS.search(t):
        return True
    return not overlay_active and bool(_MERCY_WORDS.search(t))


def waved_off(text):
    t = str(text or '')
    if _HURT_WORDS.search(t):        # "I can't keep going", "I can't take much more" (final review)
        return False
    return bool(_FINE.search(t)) or asked_more(t)


def asked_more(text):
    t = str(text or '')
    return not _HURT_WORDS.search(t) and bool(_MORE.search(t))


# ---- pure: when she acts ------------------------------------------------------------------------
QUIET_START = 180.0        # no body check-in in the first 3 minutes (his early level isn't known yet)
CHECKIN_GAP = 480.0        # at most one check-in every 8 minutes
EASE_AFTER = 60.0          # strain still there this long after a check-in
EASE_GAP = 900.0           # at most one ease every 15 minutes
WAVED_OFF = 900.0          # "I'm fine": no ease for 15 minutes
ASKED_MORE = 120.0         # "harder": no ease for 2 minutes
WORDS_FRESH = 30.0         # his words count for the next decision within this long


class Care:
    """Decides check-in / ease / offer from strain reasons and what he said. Time is always injected."""

    def __init__(self):
        self.started = None
        self.last_checkin = None
        self.checkin_open = None    # a check-in whose strain hasn't passed yet
        self.offered = False
        self.last_ease = None
        self.waved_until = 0.0
        self.asked_more_at = None
        self.words_at = None

    def start(self, now):
        self.__init__()
        self.started = float(now)

    def heard(self, text, now, overlay_active, game_on):
        if strain_words(text, overlay_active):
            self.words_at = float(now)
        if waved_off(text):
            self.waved_until = float(now) + WAVED_OFF
        if asked_more(text):
            self.asked_more_at = float(now)

    def did(self, kind, now):
        self.words_at = None          # his words were answered (final review I2: kept until then)
        if kind == 'checkin':
            self.last_checkin, self.checkin_open, self.offered = float(now), float(now), False
        elif kind == 'ease':
            self.last_ease, self.checkin_open = float(now), None
        elif kind == 'offer':
            self.offered = True

    def _ease_ok(self, now, game_on):
        return (not game_on and now >= self.waved_until
                and (self.asked_more_at is None or now - self.asked_more_at >= ASKED_MORE)
                and (self.last_ease is None or now - self.last_ease >= EASE_GAP))

    def _checkin_ok(self, now, words=False):
        if self.started is None:
            self.start(now)
        return ((words or now - self.started >= QUIET_START)
                and (self.last_checkin is None or now - self.last_checkin >= CHECKIN_GAP))

    def decide(self, now, reasons, closing, game_on, can_ease):
        """('checkin' | 'ease' | 'offer', reason) or None."""
        if closing:
            self.words_at = None
            return None
        words = self.words_at is not None and 0 <= now - self.words_at <= WORDS_FRESH
        if not words:
            self.words_at = None
        else:
            if can_ease and self._ease_ok(now, game_on):
                return ('ease', 'words')
            return ('checkin', 'words') if self._checkin_ok(now, words=True) else None
        if not reasons:
            self.checkin_open = None    # it passed: the next strain starts with a new check-in
            return None
        reason = reasons[0]
        if self.checkin_open is not None and now - self.checkin_open >= EASE_AFTER and self._ease_ok(now, game_on) \
                and not self.offered:   # final review I3: one ease-or-offer per check-in
            return ('ease', reason) if can_ease else ('offer', reason)
        return ('checkin', reason) if self._checkin_ok(now) else None


# ---- runtime: her care lines --------------------------------------------------------------------
import collections   # noqa: E402
import sys           # noqa: E402
import time          # noqa: E402

TAG = 'PATCH care_advisor'
PHASE = 'care'
VOICE_PREFIX = 'CARE'
SN = None            # the narration module of this mode (Vector: vector_narration.SN); set by install
PLAIN = {'heart': 'his heart is racing', 'breathing': 'his breathing is ragged',
         'clench': 'he has been clenched a long while', 'words': 'what he just said'}
KIND_NOTES = {
    'life': "Last time he mentioned: \u201c{note}\u201d ({days}). Ask about it naturally, once, or leave it.",
    'checkin': "He seems strained ({plain}). Check on him gently, in your own words.",
    'eased': ("You have just eased it for him because he seemed strained ({plain}). Say why, warmly, as your own "
              "choice: you would rather look after him than wear him out."),
    'offer': "He still seems strained ({plain}). Offer to ease it if he wants; do not say you changed anything.",
    'aftercare': ("The session is over and everything is stopped. Slow down and be warm: ask how he feels now, and "
                  "tell him to drink some water."),
}
CARE_PROMPT = ("A MOMENT OF CARE, unprompted. {kind_note} Speak to him as someone who genuinely cares about him. "
               "One or two sentences, at most forty words. Never give figures or readings; never clinical. "
               "No guilt, no jealousy, nothing about needing him or about him staying longer or coming back.")
WORD_CAP = 40
_DAYS = {0: 'earlier today', 1: 'yesterday'}
_NUMBER_WORDS = {2: 'two', 3: 'three', 4: 'four', 5: 'five', 6: 'six'}


def _sn():
    global SN
    if SN is None:
        import session_narration
        SN = session_narration
    return SN


SETTINGS = {}   # care_* keys from VectorOmni settings.json (the launcher doesn't pass them into the session config)


def _cfg_on(core, key):
    cfg = getattr(core, 'cfg', None) or {}
    value = cfg[key] if key in cfg else SETTINGS.get(key, True)
    return value is not False and str(value).strip().lower() not in ('false', '0', 'no', 'off')


def days_words(days):
    days = max(0, int(days))
    return _DAYS.get(days, f'{_NUMBER_WORDS[days]} days ago' if days in _NUMBER_WORDS else 'a little while ago')


def write_line(core, kind, **words):
    """One model call in her voice for a care moment."""
    sn = _sn()
    if 'days' in words:
        words['days'] = days_words(words['days'])
    note = KIND_NOTES[kind].format(**{k: v for k, v in words.items()})
    try:
        live = sn.LIVE_HEADING + "\n" + sn.live_state(core)
    except Exception:
        live = ''
    _beat, narrative = core.narrative_context(proactive=True)
    system = "\n\n".join(x for x in (str(getattr(core, 'system_prompt', '') or ''), live, narrative) if x)
    messages = ([{'role': 'system', 'content': system}] + list(getattr(core, 'history', [])[-8:])
                + [{'role': 'user', 'content': CARE_PROMPT.format(kind_note=note)}])
    msg = core.ollama_chat(messages, None, phase=PHASE)
    return str((msg or {}).get('content') or '')


def _cap(text, limit=WORD_CAP):
    out, count = [], 0
    for sentence in re.split(r"(?<=[.!?])\s+", str(text or '').strip()):
        n = len(sentence.split())
        if out and count + n > limit:
            break
        out.append(sentence)
        count += n
    return ' '.join(out).strip()


# Final review: no figures, readings or device settings in any care line (the clinical anti-goal).
_NO_GO = re.compile(r"\d|\bbpm\b|\bpercent|%|\bheart ?rate\b|\breadings?\b|\btexture\b|\bfocus\b|\bstroke\b|"
                    r"\btempo\b|\bcarrier\b|\bfrequenc|\bvariation\b|\b(?:red|green) light\b", re.I)
# Life-note follow-ups may include everyday times/dates/distances (e.g. "9am meeting", "5k run"),
# while still blocking clinical readings, percentages, and device settings.
_NO_GO_LIFE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:bpm|%|percent|hz|khz|ms|kpa|beats|breaths)\b|"
                         r"\bbpm\b|\bpercent|%|\bheart ?rate\b|\breadings?\b|\btexture\b|\bfocus\b|\bstroke\b|"
                         r"\btempo\b|\bcarrier\b|\bfrequenc|\bvariation\b|\b(?:red|green) light\b", re.I)


def clean(core, kind, text):
    """Her line, sentence by sentence. Every kind: no cue words, figures or settings. 'eased' may say she
    eased it (she just did); 'offer' may offer; 'life' permits everyday numbers (times/dates) while blocking
    clinical readings/settings; the rest get narration's own filters. Never a stock fallback."""
    sn = _sn()
    no_go = _NO_GO_LIFE if kind == 'life' else _NO_GO
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", str(text or '').strip()):
        s = sentence.strip()
        if not s or sn.CUE_WORDS.search(s) or no_go.search(s):
            continue
        if kind != 'eased' and core._contains_unexecuted_action_claim(s):
            continue
        if kind not in ('eased', 'offer') and (sn.INTENSITY_TALK.search(s) or not sn.line_ok(core, s)):
            continue
        kept.append(s)
    line = _cap(' '.join(kept))
    return core._finalize_reply(line, fallback='', max_chars=400) if line else ''


RETRY_AFTER = 60.0   # final review I4: a failed or empty line is not rewritten for a minute


def speak(core, kind, voice, log, now, held=False, urgent=False, **words):
    """Write and speak one care line under the mode's floor (aftercare: only once the voice is quiet).
    held: the caller already holds the proactive flag. urgent: verbal strain words bypass his_room/gap
    via voice.urgent_floor when provided. Returns the line, or None (logged with its reason, never its words)."""
    sn, rt = _sn(), _rt(core)
    if now < rt['retry'].get(kind, float('-inf')):
        return None
    if kind != 'aftercare':
        floor_fn = (getattr(voice, 'urgent_floor', None) or voice.floor) if urgent else voice.floor
        ok, why = floor_fn(core, now)
        if not ok:
            if rt['noted'].get(kind) != why:      # once per reason, not every 5 s (smoke run 2026-12-08)
                rt['noted'][kind] = why
                log(f'{TAG} {kind} noted ({why})')
            return None
        rt['noted'].pop(kind, None)
    if not held and (sn._busy(core) or not sn._claim_flag(core)):
        log(f'{TAG} {kind} waiting (busy)')
        return None
    try:
        try:
            line = clean(core, kind, write_line(core, kind, **words))
        except Exception as error:
            rt['retry'][kind] = now + RETRY_AFTER
            log(f'{TAG} {kind} failed ({type(error).__name__.lower()})')
            return None
        if not line:
            rt['retry'][kind] = now + RETRY_AFTER
            log(f'{TAG} {kind} empty')
            return None
        his = rt['his_at']
        if his is not None and his > now:     # final review I1: he spoke while she was writing
            rt['retry'][kind] = now + RETRY_AFTER
            log(f'{TAG} {kind} dropped (his_turn)')
            return None
        if sn._busy(core, own_flag=True):
            rt['retry'][kind] = now + RETRY_AFTER
            log(f'{TAG} {kind} dropped (busy)')
            return None
        core.history.append({'role': 'assistant', 'content': line})
        text = voice.publish(core, line)
        if line not in (text or ''):
            text = f'{text} {line}'.strip() if text else line
            core.history[-1]['content'] = text
        voice.spoke(core, line, now)
        timings = core._game_timings() if hasattr(core, '_game_timings') else None
        core.enqueue_voice(text, timings, voice_id=core.next_voice_tx(VOICE_PREFIX))
        log(f'{TAG} {kind} spoke')
        return line
    finally:
        if not held:
            sn._release_flag(core)


def can_ease(core, lo):
    """She can lower the level herself: easing switched on and the ±15% band active in this session."""
    if lo is None or not _cfg_on(core, 'care_ease'):
        return False
    try:
        return bool(lo.overlay_active(core))
    except Exception:
        return False


def ease(core, lo, log, now):
    """The overlay's own ease-off: raised lanes back to baseline, never below. True when it verified a change."""
    ov = lo._state(core)
    with ov['lock']:
        lo._end_pending(ov)    # final review C1: a queued raise must not land after she eased it
        outcome, _targets, changed = lo._ease_off(core, ov, 'care', log,
                                                  getattr(lo, 'BASELINE_LABEL', 'Back to your baseline.'))
        if changed:
            ov['phase']['mercy_until'] = float(now) + lo.MERCY_PAUSE_SECONDS * lo._scale(core)
    log(f'{TAG} ease {outcome if changed else "nothing_raised"}')
    return bool(changed and outcome == 'verified')


# ---- runtime: turns, journal, the loop ----------------------------------------------------------
import threading     # noqa: E402
from pathlib import Path   # noqa: E402

LIFE_AFTER_HIS = 60.0      # the life-note moment waits this long after his first turn ...
LIFE_WINDOW = 300.0        # ... and must come within 5 minutes of the session's start
AFTERCARE_ANSWER = 600.0   # his reply within 10 minutes of the aftercare line is kept as a note
LOOP_SECONDS = 5.0
AFTERCARE_EVENTS = ('session_closure_summary_received',)
# Final review: a command after the close is not his answer to "how do you feel".
_COMMAND = re.compile(r"\b(?:finish|stop|end|wrap|goodbye|bye|summary|export|start|resume|signal|intensity|level|"
                      r"texture|vector|session|output)\b", re.I)
RUNNING_GRACE = 30.0       # final review I6: one failed state read is not the end of the session   # the app logs it only once the stop is confirmed


class Adapter:
    def __init__(self, floor, spoke, publish, urgent_floor=None):
        self.floor, self.spoke, self.publish = floor, spoke, publish
        self.urgent_floor = urgent_floor or floor


_RUNTIME = {'voice': None, 'lo': None, 'store': None, 'mode': 'vector', 'running': lambda core: False,
            'trends': lambda: {}, 'clench': lambda core, now: None, 'game_on': lambda core: False,
            'closing': lambda core: False}


def configure(**parts):
    """Set the mode's glue (install does this; tests pass fakes)."""
    _RUNTIME.update({k: v for k, v in parts.items() if k in _RUNTIME})


def _rt(core):
    rt = getattr(core, '_care', None)
    if rt is None:
        rt = core._care = {'lock': threading.RLock(), 'strain': Strain(), 'care': Care(), 'live': False,
                           'session_at': None, 'first_his_at': None, 'life_done': False, 'aftercare_due': False,
                           'aftercare_done': False, 'answer_until': None, 'thread': None, 'failed': False,
                           'his_at': None, 'retry': {}, 'off_since': None, 'noted': {}}
    return rt


def _overlay_active(core):
    lo = _RUNTIME['lo']
    try:
        return bool(lo is not None and lo.overlay_active(core))
    except Exception:
        return False


def on_text(core, text, now):
    """His turn: life notes, "forget that", his aftercare answer, words for the strain rules."""
    if not _cfg_on(core, 'care_enabled'):
        return
    rt, store = _rt(core), _RUNTIME['store']
    with rt['lock']:
        if rt['first_his_at'] is None:
            rt['first_his_at'] = float(now)
        rt['his_at'] = float(now)
        answer = rt['answer_until'] is not None and now <= rt['answer_until'] and not _COMMAND.search(str(text or ''))
        if answer:
            rt['answer_until'] = None
    forgot = None
    if store is not None and _cfg_on(core, 'care_life_notes'):
        try:
            import care_notes
            topic = care_notes.forget_request(text)
            if topic is not None:
                removed = store.forget(topic)
                forgot = (topic, removed)
            elif answer and str(text or '').strip():
                store.add(str(text).strip()[:care_notes.MAX_CHARS], 'aftercare', _RUNTIME['mode'])
            else:
                note = care_notes.capture(text)
                if note:
                    store.add(note, 'life', _RUNTIME['mode'])
        except Exception:
            pass
    try:
        game = bool(_RUNTIME['game_on'](core))
    except Exception:
        game = False
    with rt['lock']:
        rt['care'].heard(text, now, _overlay_active(core), game)
    return forgot


def on_journal(core, event, payload, now):
    """The app's own events: a confirmed stop (finish) or a neutral timed end makes aftercare due."""
    if not (_cfg_on(core, 'care_enabled') and _cfg_on(core, 'care_aftercare')):
        return
    confirmed = event in AFTERCARE_EVENTS or (
        event == 'conducted_session_completed' and bool((payload or {}).get('neutral_confirmed')))
    if confirmed:
        rt = _rt(core)
        with rt['lock']:
            if not rt['aftercare_done']:
                rt['aftercare_due'] = True


def _safe(name, *args, default=None):
    try:
        return _RUNTIME[name](*args)
    except Exception:
        return default


def tick(core, log, now):
    """One pass: aftercare first, then the life-note moment, then strain."""
    if not _cfg_on(core, 'care_enabled'):
        return
    rt, voice = _rt(core), _RUNTIME['voice']
    if voice is None:
        return
    if rt['aftercare_due'] and not rt['aftercare_done']:
        if speak(core, 'aftercare', voice, log, now):
            with rt['lock']:
                rt['aftercare_done'], rt['aftercare_due'] = True, False
                rt['answer_until'] = float(now) + AFTERCARE_ANSWER
        return
    running = bool(_safe('running', core, default=False))
    with rt['lock']:
        if running:
            rt['off_since'] = None
            if not rt['live']:
                words = rt['care'].words_at
                rt['strain'].start(now)
                rt['care'].start(now)
                rt['care'].words_at = words
                if rt['session_at'] is None:
                    rt['session_at'] = float(now)
                rt['live'] = True
        else:
            if rt['off_since'] is None:
                rt['off_since'] = float(now)
            if now - rt['off_since'] >= RUNNING_GRACE:
                rt['live'] = False
    if not running:
        return
    closing = bool(_safe('closing', core, default=False))
    if not closing and not rt['life_done'] and rt['first_his_at'] is not None:
        _life_moment(core, rt, voice, log, now)
    reasons = rt['strain'].update(now, _safe('trends', default={}) or {}, _safe('clench', core, now))
    game = bool(_safe('game_on', core, default=False))
    lo = _RUNTIME['lo']
    easable = can_ease(core, lo)
    with rt['lock']:
        choice = rt['care'].decide(now, reasons, closing, game, easable)
    if choice is None:
        return
    kind, reason = choice
    plain = PLAIN.get(reason, PLAIN['words'])
    urgent = (reason == 'words')
    if kind == 'ease':
        _ease_and_say(core, rt, voice, lo, log, now, plain, urgent=urgent)
        return
    if not _cfg_on(core, 'care_checkins'):
        return
    if speak(core, kind, voice, log, now, urgent=urgent, plain=plain):
        rt['care'].did(kind, now)


def _ease_and_say(core, rt, voice, lo, log, now, plain, urgent=False):
    """Final review I2: only with a quiet voice and the flag held, so the eased line is never lost."""
    sn = _sn()
    if sn._busy(core) or not sn._claim_flag(core):
        return
    try:
        if ease(core, lo, log, now):
            rt['care'].did('ease', now)
            speak(core, 'eased', Adapter(lambda c, n: (True, 'ok'), voice.spoke, voice.publish), log, now,
                  held=True, plain=plain)
            return
        if _cfg_on(core, 'care_checkins'):
            if speak(core, 'offer', voice, log, now, held=True, urgent=urgent, plain=plain):
                rt['care'].did('offer', now)
        else:
            rt['care'].did('offer', now)      # nothing was raised: she can only offer, once (review I3)
    finally:
        sn._release_flag(core)


def _life_moment(core, rt, voice, log, now):
    store = _RUNTIME['store']
    anchor = rt['session_at'] if rt['session_at'] is not None else rt['first_his_at']
    if store is None or not _cfg_on(core, 'care_life_notes') or now - anchor > LIFE_WINDOW:
        rt['life_done'] = True
        return
    if now - rt['first_his_at'] < LIFE_AFTER_HIS:
        return
    note = store.pick()
    if note is None:
        rt['life_done'] = True
        return
    days = max(0, int((time.time() - float(note.get('at') or time.time())) // 86400))
    if speak(core, 'life', voice, log, now, note=note['text'], days=days):
        store.mark_used(note['id'])
        rt['life_done'] = True


def _ensure_loop(core, log):
    rt = _rt(core)
    with rt['lock']:
        thread = rt['thread']
        if thread is not None and thread.is_alive():
            return
        thread = rt['thread'] = threading.Thread(target=_loop, args=(core, log), name='care-advisor', daemon=True)
    thread.start()


def _loop(core, log):
    while True:
        try:
            tick(core, log, time.monotonic())
        except Exception as error:
            rt = _rt(core)
            if not rt['failed']:
                rt['failed'] = True
                log(f'{TAG} tick failed ({type(error).__name__.lower()})')
        time.sleep(LOOP_SECONDS)


# ---- install ------------------------------------------------------------------------------------
def _read_config(gw):
    import json
    try:
        return json.loads(open(getattr(gw, 'CONFIG_PATH'), encoding='utf-8').read())
    except Exception:
        return {}


def _vector_glue(lo):
    import vector_narration
    import vector_pressure
    import vector_voice
    global SN
    SN = vector_narration.SN

    def spoke(core, line, now):
        vector_voice.spoke(core, 'remark', now)
        vector_voice.remember_opening(core, line)

    def clench(core, now):
        episodes = vector_pressure._ps(core)['detector'].episodes
        return (now - float(episodes[-1][0])) if episodes and episodes[-1][1] is None else None

    def game_on(core):
        try:
            import vector_still_game
            if vector_still_game.round_of(core) is not None:
                return True
        except Exception:
            pass
        return bool(lo is not None and lo._state(core).get('invited'))

    def urgent_floor(core, now):
        if lo is not None and lo.closing_reason(core):
            return False, 'closing'
        return True, 'ok'

    return dict(voice=Adapter(lambda core, now: vector_voice.floor_open(core, 'remark', now), spoke,
                              vector_narration.publish, urgent_floor=urgent_floor),
                running=vector_narration.session_running, clench=clench, game_on=game_on)


def _signal_glue(lo):
    import signal_voice
    global SN
    SN = sys.modules.get('session_narration') or _sn()
    if VOICE_PREFIX not in signal_voice.INITIATED:
        signal_voice.INITIATED = tuple(signal_voice.INITIATED) + (VOICE_PREFIX,)

    def spoke(core, line, now):
        signal_voice._state(core)['openings'].append(signal_voice.opening(line))

    def urgent_floor(core, now):
        if signal_voice.closing(core) or (lo is not None and lo.closing_reason(core)):
            return False, 'closing'
        return True, 'ok'

    return dict(voice=Adapter(lambda core, now: (True, 'ok') if signal_voice.floor_open(core, now) else (False, 'gap'),
                              spoke, SN.publish, urgent_floor=urgent_floor),
                running=lambda core: bool(getattr(core, 'conducted_session_active', False)),
                clench=lambda core, now: None,
                game_on=lambda core: bool(lo is not None and lo._state(core).get('invited')))


def _read_settings(path):
    import json
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        return {k: v for k, v in data.items() if str(k).startswith('care_')} if isinstance(data, dict) else {}
    except Exception:
        return {}


def install(gw, log=print, lo=None, mode='vector', store_path=None, config=None, settings=None):
    """Care advisor for this mode; install last in its branch. [] when care_enabled is off in the session config
    or in VectorOmni settings.json (next to this file)."""
    import care_notes
    SETTINGS.clear()
    SETTINGS.update(_read_settings(settings or Path(__file__).with_name('settings.json')))
    config = dict(SETTINGS, **(_read_config(gw) if config is None else config))
    if config.get('care_enabled', True) is False or str(config.get('care_enabled', '')).lower() == 'false':
        log(f'{TAG} disabled')
        return []
    lo = lo if lo is not None else sys.modules.get('level_overlay')
    glue = _vector_glue(lo) if mode == 'vector' else _signal_glue(lo)
    store = care_notes.NoteStore(store_path or care_notes.STORE_PATH)
    store.begin_session()
    configure(lo=lo, store=store, mode=mode, trends=lambda: lo.read_trends() if hasattr(lo, 'read_trends') else {},
              closing=lambda core: bool(lo is not None and lo.closing_reason(core)), **glue)
    sn = _sn()
    for name in ('INITIATED_PREFIXES', 'SPACING_ONLY_PREFIXES'):
        prefixes = getattr(sn, name, None)
        if prefixes is not None and VOICE_PREFIX not in prefixes:
            setattr(sn, name, tuple(prefixes) + (VOICE_PREFIX,))
    cls = gw.GwendolynCore
    if getattr(cls.handle_text, '_care', False):
        log(f'{TAG} already installed')
        return ['care_advisor']
    original_text = cls.handle_text

    def handle_text(self, text, timings=None):
        forgot = None
        try:
            forgot = on_text(self, text, time.monotonic())
        except Exception as error:
            log(f'{TAG} turn failed ({type(error).__name__.lower()})')
        if forgot is not None and hasattr(self, '_emit_local_turn'):
            topic, removed = forgot
            if removed > 0:
                reply = f"Done. I've forgotten what you mentioned about {topic}." if topic else "Done. I've forgotten that."
            else:
                reply = "I didn't have a note saved for that, so nothing's kept."
            log(f'{TAG} forget confirmed count={removed}')
            self._emit_local_turn(str(text or '').strip(), reply, timings or gw.Timings(), VOICE_PREFIX)
            return None
        return original_text(self, text, timings)
    handle_text._care = True
    cls.handle_text = handle_text

    original_journal = getattr(cls, '_journal_event', None)

    def _journal_event(self, event, payload=None, *args, **kwargs):
        result = original_journal(self, event, payload, *args, **kwargs) if original_journal else None
        try:
            on_journal(self, event, payload, time.monotonic())
        except Exception as error:
            log(f'{TAG} journal failed ({type(error).__name__.lower()})')
        return result
    _journal_event._care = True
    cls._journal_event = _journal_event

    tick_original = cls.proactive_tick

    def proactive_tick(self):
        try:
            return tick_original(self)
        finally:
            _ensure_loop(self, log)
    proactive_tick._care = True
    cls.proactive_tick = proactive_tick
    try:
        import gwendolyn_dual_restim as DR
        original = DR.conduct_tick
        if not getattr(original, '_care', False):
            def conduct_tick(core, timings):
                try:
                    return original(core, timings)
                finally:
                    _ensure_loop(core, log)
            conduct_tick._care = True
            for name in dir(original):
                if name.startswith('_') and not name.startswith('__') and getattr(original, name) is True:
                    setattr(conduct_tick, name, True)
            DR.conduct_tick = conduct_tick
    except ImportError:
        pass
    log(f'{TAG} installed ({mode})')
    return ['care_advisor']


def attach(app, save_config, parent=None):
    """Care Advisor & Breathing Lab convenience switches inside Session Features."""
    from tkinter import ttk
    container = parent or app.root
    box = ttk.LabelFrame(container, text='Care advisor & session convenience', padding=6)
    box.pack(fill='x', pady=(0, 6) if parent is not None else 0)
    row1 = ttk.Frame(box); row1.pack(fill='x')
    items = (
        ('care_enabled', 'Care advisor'),
        ('care_life_notes', 'Life notes'),
        ('care_checkins', 'Strain check-ins'),
        ('care_ease', 'Auto ease-off'),
        ('care_aftercare', 'Aftercare'),
    )
    vars_ = {}
    for key, label in items:
        cur = app.cfg[key] if key in app.cfg else SETTINGS.get(key, True)
        val = cur is not False and str(cur).strip().lower() not in ('false', '0', 'no', 'off')
        var = app.tk.BooleanVar(master=app.root, value=val)
        vars_[key] = var
        def changed(k=key, v=var):
            for cfg in (app.cfg, getattr(getattr(app, 'core', None), 'cfg', app.cfg)):
                cfg[k] = bool(v.get())
            save_config(app.cfg)
        ttk.Checkbutton(row1, text=label, variable=var, command=changed).pack(side='left', padx=(0, 10))
    row2 = ttk.Frame(box); row2.pack(fill='x', pady=(4, 0))
    auto_lab = app.tk.BooleanVar(master=app.root, value=bool(app.cfg.get('breathing_lab_auto_open', True)))
    def changed_lab():
        for cfg in (app.cfg, getattr(getattr(app, 'core', None), 'cfg', app.cfg)):
            cfg['breathing_lab_auto_open'] = bool(auto_lab.get())
        save_config(app.cfg)
    ttk.Checkbutton(row2, text='Auto-open Breathing Lab browser tab on launch (when no strap is streaming)',
                    variable=auto_lab, command=changed_lab).pack(side='left')
    app._care_vars = vars_
    return box
