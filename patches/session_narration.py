"""Proactive narration in a conducted session (Gwendolyn-Turn-AB, 2026-11-26). Signal mode only.

Gwendolyn starts about 30% of turns herself. The code decides when (her share of the last turns, a quiet
gap, spacing, no monologue) and what about (a callback to one of his recent comments, or part of the
session brief). One model call writes the words. Narration never changes the signal and never says the
overlay's cue words. Design: docs/2026-11-25-session-narration-design.md.
"""
import contextlib
import json
import re
import threading
import time
from collections import deque

import level_overlay as LO

CUE_WORDS = re.compile(r"\b(?:green light|red light|hold your nerve)\b", re.I)
# 2026-11-30: her cue lines now say the intensity is going up or coming down, so narration must never
# sound like one. Only talk tied to the intensity (or "turn it up/down") counts; scene words stay.
_MOVE = r"(?:up|down|ris\w*|rais\w*|fall\w*|increas\w*|decreas\w*|lower\w*|climb\w*|drop\w*|build\w*|reduc\w*|eas\w*|grow\w*)"
INTENSITY_TALK = re.compile(
    r"\b(?:intensity|level|signal|stimulation|lanes?)\b[^.!?]{0,40}?\b" + _MOVE + r"\b"
    r"|\b" + _MOVE + r"\W+(?:the\W+|your\W+|both\W+)?(?:(?:left|right)\W+)?"
    r"(?:intensity|level|signal|stimulation|lanes?)\b"
    r"|\b(?:turn\w*|bring\w*|dial\w*|push\w*|tak\w*)\W+(?:it|this|things)\W+(?:\w+\W+){0,2}?(?:up|down)\b", re.I)
# Turns that are about control, not conversation: never material for a callback.
CONTROL = re.compile(
    r"^\W*(?:(?:ok|okay|alright|right|well|then|so|mm+)\W+)*"
    r"(?:yes|yeah|yep|sure|please|go ahead|do it|go on|begin|start|proceed|let'?s (?:begin|start|go))\b|"
    r"\bwhat(?:'s| has| have)? changed\b|\bdid (?:that|it) (?:happen|work|change|take)\b|"
    r"\b(?:green light|red light|hold your nerve)\b", re.I)
WINDOW = 10
SPLIT_AT = 400
MIN_PASSAGE = 40
INITIATED_PREFIXES = ('OVERLAY-CUE', 'CONDUCT', 'OPEN', 'BRIEF', 'NARRATION')
SPACING_ONLY_PREFIXES = ('CONDUCT',)  # signal-change reports: spacing yes, share no


# ---- helpers from the balance_trial module that installs this module --------------------------
def bind(helpers):
    """Use _cfg from the installing balance_trial (a dict of its globals)."""
    globals()['_cfg'] = helpers['_cfg']


try:  # default binding for direct imports (unit tests); balance_trial rebinds to itself
    import balance_trial as _default_helpers
    bind(vars(_default_helpers))
except ImportError:
    pass


# ---- hooks a host may replace (Vector + Omni loads its own copy and rebinds these, 2026-11-30) ----
PHASE = 'signal-narration'
LOG_TAG = 'trial_narration'
LIVE_HEADING = 'LIVE SIGNAL LAB STATE NOW:'


def session_running(core):
    return bool(getattr(core, 'conducted_session_active', False))


def session_state(core):
    """None when a narration beat may start, else why not: 'off', 'no_session' or 'held'."""
    if not bool(_cfg(core, 'signal_narration_enabled', True)):
        return 'off'
    if not session_running(core):
        return 'no_session'
    if getattr(core, 'conducted_session_held', False):
        return 'held'
    return None


def live_state(core):
    try:
        live = core.signal_lab_get('/v1/state')
    except Exception:
        live = {}
    return json.dumps(live, ensure_ascii=False, separators=(',', ':'))


def line_ok(core, sentence):
    return True


def publish(core, line):
    return core._publish_reply(line)


# ---- pure rules -------------------------------------------------------------------------------
def share(window):
    window = list(window)
    return (sum(1 for r in window if r == 'hers') / len(window)) if window else 0.0


def is_substantive(text):
    t = str(text or '').strip()
    if len(re.findall(r"[\w']+", t)) < 6:
        return False
    return LO.request_kind(t) is None and not CONTROL.search(t)


def pick_callback(his_turns, used):
    """One of his last 3 turns, preferring the one before his latest ('a turn or two earlier')."""
    recent = list(his_turns)[-3:]
    order = []
    if len(recent) >= 2:
        order.append(recent[-2])
    if recent:
        order.append(recent[-1])
    if len(recent) >= 3:
        order.append(recent[0])
    for text in order:
        if text not in used and is_substantive(text):
            return text
    return None


def brief_passages(brief):
    passages = []
    for para in re.split(r"\n\s*\n", str(brief or '')):
        para = " ".join(para.split())
        if len(para) <= SPLIT_AT:
            chunks = [para]
        else:
            chunks, current = [], ''
            for sentence in re.split(r"(?<=[.!?])\s+", para):
                if current and len(current) + 1 + len(sentence) > SPLIT_AT:
                    chunks.append(current)
                    current = sentence
                else:
                    current = f"{current} {sentence}".strip()
            if current:
                chunks.append(current)
            chunks = [c[:SPLIT_AT] for c in chunks]
        passages.extend(c for c in chunks if len(c) >= MIN_PASSAGE)
    return passages


def _current_phase(core):
    due = list(core.conductor.due(time.monotonic()) or [])
    flexible = [m for m in due if m.get('flexible_phase')]
    return flexible[-1] if flexible else (due[0] if due else None)


INTRODUCTION = re.compile(r'^(?:\d+[.)]\s*)?introduction\b', re.I)  # the app's heading form


def pick_brief(core, used):
    """(key, passage) for a part of the brief she hasn't touched recently, or None."""
    used = list(used)
    milestones = list(getattr(core.conductor, 'milestones', None) or [])
    if milestones:
        phase = _current_phase(core)
        if not phase:
            return None
        label = str(phase.get('label') or 'Session phase')
        if INTRODUCTION.match(label):
            return None  # the opening turn covers the introduction; bringing it back re-greets him
        detail = str(phase.get('detail') or '').strip()
        # Each passage of the phase once, then nothing: never the same text twice (review I3).
        passages = brief_passages(detail) or [detail[:SPLIT_AT] or label]
        for i, passage in enumerate(passages):
            key = f'{label}#{i}'
            if key not in used:
                return key, passage
        return None
    for i, passage in enumerate(brief_passages((getattr(core, 'profile', None) or {}).get('session_brief') or '')):
        key = f'brief#{i}'
        if key not in used:
            return key, passage
    return None


def next_source(last):
    return 'brief' if last == 'callback' else 'callback'


def clean_line(core, text):
    pieces = re.split(r"(?<=[.!?])\s+|\n+", str(text or '').strip())
    kept = [p.strip() for p in pieces
            if p.strip() and not CUE_WORDS.search(p) and not INTENSITY_TALK.search(p)
            and not core._contains_unexecuted_action_claim(p) and line_ok(core, p)]
    return core._finalize_reply(" ".join(kept), max_chars=650) if kept else ''


# ---- state ------------------------------------------------------------------------------------
def _fresh_state(marker, window):
    return {'window': deque(maxlen=window), 'his_turns': [], 'used_callbacks': set(), 'used_brief': [],
            'in_a_row': 0, 'last_initiated_at': None, 'last_his_at': None, 'last_voice_end_at': None,
            'last_source': None, 'beats': [], 'session': marker, 'lock': threading.RLock(), 'thread': None}


def _state(core):
    """Narration state; a new conducted session (a new conductor start) starts it fresh."""
    marker = getattr(getattr(core, 'conductor', None), 'started_at', None)
    nar = getattr(core, '_narration', None)
    if nar is None or nar['session'] != marker:
        fresh = _fresh_state(marker, int(_cfg(core, 'signal_narration_window', WINDOW)))
        if nar is not None:
            fresh['lock'], fresh['thread'] = nar['lock'], nar['thread']
        nar = fresh
        core._narration = nar
    return nar


def record_his(core, text, now):
    nar = _state(core)
    with nar['lock']:
        nar['window'].append('his')
        nar['his_turns'].append(str(text or ''))
        del nar['his_turns'][:-6]
        nar['in_a_row'] = 0
        nar['last_his_at'] = now


def record_hers(core, now, share=True):
    """An initiated line of hers. share=False (conductor change reports, the user's call 2026-11-26) still
    counts for spacing and in-a-row, but not toward her share of the conversation."""
    nar = _state(core)
    with nar['lock']:
        if share:
            nar['window'].append('hers')
        nar['in_a_row'] += 1
        nar['last_initiated_at'] = now


# ---- when she speaks ----------------------------------------------------------------------------
BUSY_STATES = ('READY',)


def _busy(core, own_flag=False):
    """own_flag: narration holds proactive_inflight itself, so it doesn't count as busy."""
    queue = getattr(core, 'voice_queue', None)
    overlay = getattr(core, '_overlay', None) or {}
    return bool(getattr(core, 'current_state', 'READY') not in BUSY_STATES or getattr(core, 'recording', False)
                or (queue is not None and getattr(queue, 'unfinished_tasks', 0))
                or getattr(core, '_game_turns', 0) or getattr(core, '_game_speaking', 0)
                or (not own_flag and getattr(core, 'proactive_inflight', False)) or overlay.get('cue_out'))


def _session_still_open(core):
    return session_state(core) is None


def _claim_flag(core):
    """Test-and-set proactive_inflight under the host's own lock, as its proactive_tick does."""
    with (getattr(core, 'proactive_lock', None) or contextlib.nullcontext()):
        if getattr(core, 'proactive_inflight', False):
            return False
        core.proactive_inflight = True
        return True


def _release_flag(core):
    with (getattr(core, 'proactive_lock', None) or contextlib.nullcontext()):
        core.proactive_inflight = False


def gates_pass(core, nar, now):
    """(True, 'ok') when a narration beat may start now, else (False, reason). All timing is in code."""
    scale = LO._scale(core)
    reason = session_state(core)
    if reason:
        return False, reason
    if nar['last_his_at'] is None:
        return False, 'no_turn_yet'
    if share(nar['window']) >= float(_cfg(core, 'signal_narration_share', 0.30)):
        return False, 'share'
    if nar['in_a_row'] >= int(_cfg(core, 'signal_narration_max_in_a_row', 2)):
        return False, 'in_a_row'
    quiet = float(_cfg(core, 'signal_narration_quiet_seconds', 25.0)) * scale
    if nar['last_voice_end_at'] is not None and now - nar['last_voice_end_at'] < quiet:
        return False, 'quiet_her'
    if now - nar['last_his_at'] < quiet:
        return False, 'quiet_his'
    gap = float(_cfg(core, 'signal_narration_min_gap_seconds', 60.0)) * scale
    if nar['last_initiated_at'] is not None and now - nar['last_initiated_at'] < gap:
        return False, 'gap'
    if now < float(getattr(core, 'conducted_user_priority_until', 0.0) or 0.0):
        return False, 'priority'
    if _busy(core):
        return False, 'busy'
    return True, 'ok'


# ---- the beat -----------------------------------------------------------------------------------
RULES = ("Follow the selected response verbosity. Do not propose anything. Never claim that you changed, started, "
         "adjusted or stopped the signal, and never say the intensity is going up, coming down, rising or falling. "
         "Never say 'green light', 'red light' or 'hold your nerve'. Never mention "
         "timers, numbers, percentages, levels or internal state. No generic wellbeing questions.")
NARRATION_PROMPT = {
    'callback': ("SESSION NARRATION, unprompted. Earlier the user said: «{item}». Pick that thread back up in "
                 "character, as if returning to it naturally ('getting back to...', 'you said...'), and build on it. "
                 "Don't quote him word for word. " + RULES),
    'brief': ("SESSION NARRATION, unprompted. The session is already under way: don't greet him, welcome him in "
              "or set the scene from the start again. Bring one aspect of this part of tonight's plan into the "
              "conversation, in character: «{item}».{used} Don't announce it as a plan. " + RULES),
}
USED_NOTE = " You have already brought up: {items}. Pick an aspect you haven't touched yet."


def _used_brief_items(nar):
    return [str(b.get('item') or '') for b in nar.get('beats', []) if b.get('source') == 'brief'][-4:]


def _short(text, words=6):
    return " ".join(str(text or '').split()[:words])


def choose_words(core, source, item, used=()):
    """The seam: one model call writes her line. A cleverer supervisor model could replace it."""
    _beat, narrative = core.narrative_context(proactive=True)
    system = (str(getattr(core, 'system_prompt', '') or '') + "\n\n" + LIVE_HEADING + "\n"
              + live_state(core) + "\n\n" + narrative)
    note = LO.turn_note(core) if getattr(core, '_overlay', None) else ''
    if note:
        system += "\n\n" + note
    messages = ([{'role': 'system', 'content': system}] + list(getattr(core, 'history', [])[-8:])
                + [{'role': 'user', 'content': NARRATION_PROMPT[source].format(
                    item=item, used=USED_NOTE.format(items='; '.join(f'«{_short(u, 12)}»' for u in used)) if used else '')}])
    msg = core.ollama_chat(messages, None, phase=PHASE)
    return str((msg or {}).get('content') or '')


def _pick(core, nar):
    first = next_source(nar['last_source'])
    for source in (first, next_source(first)):
        if source == 'callback':
            item = pick_callback(nar['his_turns'], nar['used_callbacks'])
            if item:
                return source, item, item
        else:
            picked = pick_brief(core, nar['used_brief'])
            if picked:
                return source, picked[0], picked[1]
    return None


def narrate_once(core, log, now=None):
    """One narration beat if the gates pass: pick, write, clean, speak. Returns the line, or None."""
    nar = _state(core)
    with nar['lock']:
        now = time.monotonic() if now is None else now
        if not gates_pass(core, nar, now)[0]:
            return None
        picked = _pick(core, nar)
        if not picked:
            return None
        source, key, item = picked
        used = _used_brief_items(nar) if source == 'brief' else ()
        if not _claim_flag(core):  # the conductor or presence moment got there first
            return None
    try:
        return _write_and_speak(core, nar, log, now, source, key, item, used)
    finally:
        _release_flag(core)  # only after her line is queued, so nothing stacks behind it (review I1)


def _write_and_speak(core, nar, log, now, source, key, item, used):
    try:
        line = clean_line(core, choose_words(core, source, item, used))
    except Exception as error:
        log(f'PATCH {LOG_TAG} failed: {error}')
        line = ''
    with nar['lock']:
        nar['last_source'] = source
        if source == 'callback':
            nar['used_callbacks'].add(key)
        else:
            nar['used_brief'].append(key)
        # Re-check: he may have spoken, or another line been queued, while she was writing.
        if (not line or nar['last_his_at'] is None or nar['last_his_at'] > now or _busy(core, own_flag=True)
                or not _session_still_open(core)
                or time.monotonic() < float(getattr(core, 'conducted_user_priority_until', 0.0) or 0.0)):
            nar['last_initiated_at'] = now  # an attempt still counts for spacing
            return None
        core.history.append({'role': 'assistant', 'content': line})
        text = publish(core, line)
        if line not in (text or ''):  # queued conductor receipts replace autonomous replies; keep her line
            text = f'{text} {line}'.strip() if text else line
            core.history[-1]['content'] = text
        record_hers(core, now)
        nar['beats'].append({'source': source, 'key': key, 'item': item, 'line': line, 'at': now})
        label = key if source == 'brief' else _short(item)
        log(f'PATCH {LOG_TAG} {source} key={label!r}')
        core.enqueue_voice(text, core._game_timings(), voice_id=core.next_voice_tx('NARRATION'))
        return line


def count_initiated(core, voice_id):
    """Lines she started herself count toward her share; NARRATION is counted by narrate_once."""
    vid = str(voice_id or '')
    if vid.startswith('NARRATION') or not vid.startswith(INITIATED_PREFIXES):
        return
    record_hers(core, time.monotonic(), share=not vid.startswith(SPACING_ONLY_PREFIXES))


# ---- timer thread and install ---------------------------------------------------------------------
INACTIVE_EXIT_SECONDS = 5.0


def _narration_loop(core, log):
    inactive_since = None
    while not getattr(core, '_narration_stopped', False):
        now = time.monotonic()
        if session_running(core):
            inactive_since = None
            try:
                nar = _state(core)
                if gates_pass(core, nar, now)[0]:
                    narrate_once(core, log)
            except Exception as error:  # narration must never take the session down
                log(f'PATCH {LOG_TAG} tick failed: {error}')
        else:
            inactive_since = inactive_since or now
            if now - inactive_since >= INACTIVE_EXIT_SECONDS:
                return
        time.sleep(max(0.05, min(1.0, 1.0 * LO._scale(core))))


def _ensure_thread(core, log):
    nar = _state(core)
    with nar['lock']:
        thread = nar.get('thread')
        if thread is None or not thread.is_alive():
            nar['thread'] = threading.Thread(target=_narration_loop, args=(core, log), daemon=True,
                                             name='TrialNarration')
            nar['thread'].start()


def install(gw, cls, log=print, decision='_run_conducted_signal_decision'):
    cls._narration = None
    cls._narration_stopped = False

    original_handle = cls.handle_text

    def handle_text(self, text, timings=None):
        record_his(self, text, time.monotonic())
        return original_handle(self, text, timings)
    cls.handle_text = handle_text

    original_enqueue = cls.enqueue_voice

    def enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        result = original_enqueue(self, text, timings, voice_id, *args, **kwargs)
        count_initiated(self, voice_id)
        return result
    cls.enqueue_voice = enqueue_voice

    original_speak = cls._speak_now

    def speak_now(self, *args, **kwargs):
        try:
            return original_speak(self, *args, **kwargs)
        finally:
            _state(self)['last_voice_end_at'] = time.monotonic()
    cls._speak_now = speak_now

    original_decision = getattr(cls, decision)

    def run_decision(self):
        _ensure_thread(self, log)
        return original_decision(self)
    setattr(cls, decision, run_decision)
