"""Signal Lab: one voice (Gwendolyn-Turn-AB, 2026-12-07). Signal mode only; runtime patches.

The live session 20261207-183823 had 64 lines from her. Only 15 were replies to him; the other 49 came
from three timers that never spoke to each other. The user's five fixes:

1. Her words for the conductor's changes. The app spoke the settings list ("I raised the carrier
   frequency on both lanes, the vibration rate on the right lane, ...") in place of the narration Gemma
   had written for each autonomous change. Now her narration is spoken. If it doesn't name the lane
   that changed, a short plain sentence is added. The list never reaches her voice or her memory.
2. Rein in her replies. During a conducted session, a reply to him keeps at most one change of her
   own. "I raised ..." receipts she invents and claims that the intensity moves are dropped, and the
   reply is capped at 100 words (200 when he asks for a story, plan or explanation).
3. One clock. Lines she starts herself (conductor, intensity cues, the band's timer lines) keep a
   floor between them. The level band makes no move in the last minute of a raised period. The line
   that ends a lowered period says the level is coming back up. Her lines avoid recently used openings.
4. Hear the finish. "We might wrap it up there", "see you soon" and similar start the app's own close.
   While he is closing, the conductor and narration are quiet, and the band's timer moves happen
   without a line.
5. The start offer says what the conductor really does: several settings at a time, not one.
"""
import re
import sys
import threading
import time
from collections import deque

TAG = 'PATCH signal_voice'
MAX_WORDS = 100
ASKED_WORDS = 200
FLOOR_GAP = 75.0       # seconds from one line she starts herself to the next
AFTER_VOICE = 20.0     # and this long after any of her speech has ended
LATE_MARGIN = 60.0     # no intensity move in the last minute of a raised period
OPENINGS = 6
OPENING_WORDS = 5
INITIATED = ('CONDUCT', 'OVERLAY-CUE', 'NARRATION', 'OPEN', 'BRIEF')

ASKED_FOR_MORE = re.compile(r"\b(?:brief|plan|summar\w*|explain|story|describe|tell me (?:about|more))\b", re.I)
_SENTENCES = re.compile(r"(?<=[.!?…])\s+")

# "I raised the vibration rate on the right lane." In a reply to him nothing has run yet, so a
# past-tense change of hers is never true there.
PAST_CHANGE = re.compile(
    r"^\W*(?:and\s+|so\s+|there\W+)?I(?:'ve|’ve| have)?\s+(?:just\s+|now\s+)?(?:raised|lowered|increased|decreased|"
    r"reduced|eased|turned|brought|set|changed|adjusted|dialled|dialed|shifted|deepened|intensified)\b", re.I)
# A change she says she is making: "I'm raising...", "I'll lower...", "I want to deepen...".
CHANGE = re.compile(
    r"\bI(?:'m|’m| am|'ll|’ll| will)?\s+(?:now\s+|just\s+)?(?:going to\s+|about to\s+|want to\s+|"
    r"intend to\s+|(?:am\s+)?gonna\s+)?(?:rais|lower|increas|decreas|reduc|eas|dial|turn|bring|push|shift|"
    r"introduc|deepen|intensif|sharpen|soften|adjust|chang|strip|heighten|escalat|tighten|slow|speed|"
    r"build|take|draw|pull)\w*", re.I)
INTENSITY = re.compile(r"\b(?:intensity|level|volume)\b", re.I)
# The settings list's own words: a sentence with these and a past-tense change is a copied receipt.
SETTINGS = re.compile(r"\b(?:carrier|frequency|vibration (?:rate|depth)|secondary|FM|AM|modulation)\b", re.I)

FINISH_EXTRA = re.compile(
    r"\bwrap(?:ped|ping)?\s+(?:it\s+|that\s+|this\s+|things\s+|us\s+)?up\b"
    r"|\bcan we (?:finish|stop|end)\b(?!\s+(?:me|you|him|it|the\s+(?!session)))"
    r"|\blet(?:'|’)?s (?:finish|stop|end|leave it) (?:there|here|now|for (?:today|tonight))\b"
    r"|\bsee you (?:soon|later|next time|tomorrow|again)\b"
    r"|\bthat(?:'|’)?s (?:us|it) for (?:today|tonight|now)\b",
    re.I)

ONE_CHANGE = 'one considered change at a time'
SEVERAL_CHANGES = 'changing several settings at a time when I choose'

PROMPT_CHAR_BUDGET = 48000   # ~12,000 tokens at 4 chars/token; server holds 16,384
MIN_KEEP_MESSAGES = 6
_LIST_NUMBER = re.compile(r"(?:(?<=\n)|^|(?<=[:.!?] )|(?<=\*\* ))[ \t]*\d{1,2}[.)]\s+(?=\*\*|__)|(?:(?<=\n)|^)[ \t]*\d{1,2}[.)]\s+")
_BULLET = re.compile(r"(?:(?<=\n)|^)[ \t]*[-*•]\s+")
HANDOFF_TALK = re.compile(
    r"\s*I(?:'|’)ve prepared a read-only Hermes handoff named \S+?\.json\.\s*It contains [^;]*;\s*Hermes has not "
    r"been launched\.|\s*I couldn(?:'|’)t prepare the Hermes handoff, so no snapshot was created\.", re.I)


def plain_speech(text):
    """Strip markdown headings, bold/italic markers, bullets and list numbers before TTS."""
    value = str(text or '')
    if not any(ch in value for ch in ('*', '#', '\n', '•')):
        return value
    value = re.sub(r"(?m)^[ \t]*#{1,6}[ \t]*", '', value)
    value = _BULLET.sub('', value)
    value = _LIST_NUMBER.sub('', value)
    value = re.sub(r"(\*\*|__)(.+?)\1", r"\2", value)
    value = value.replace('**', '')
    lines = [line.strip() for line in value.split('\n') if line.strip()]
    joined = ''
    for line in lines:
        if joined and not re.search(r"[.!?:…][\"'’”)]*$", joined):
            joined += '.'
        joined = f'{joined} {line}'.strip()
    return joined


def quiet_handoff(reply):
    return re.sub(r'\s{2,}', ' ', HANDOFF_TALK.sub(' ', str(reply or ''))).strip()


def _msg_chars(messages):
    return sum(len(str(m.get('content') or '')) for m in messages)


def trim_to_budget(messages, budget=PROMPT_CHAR_BUDGET):
    total = _msg_chars(messages)
    if total <= budget:
        return messages, 0
    system = [m for m in messages if m.get('role') == 'system']
    rest = [m for m in messages if m.get('role') != 'system']
    dropped = 0
    while total > budget and len(rest) > MIN_KEEP_MESSAGES:
        total -= len(str(rest.pop(0).get('content') or ''))
        dropped += 1
    while len(rest) > MIN_KEEP_MESSAGES and rest[0].get('role') != 'user':
        rest.pop(0)
        dropped += 1
    return system + rest, dropped

# The end of a lowered period always brings the level back up to the baseline.
UP_FROM_LOW_LINES = (
    "Back up to where you were. The reprieve is over.",
    "And back up to your usual. Don't get comfortable.",
    "Breather over. I'm bringing you back up to where you started.",
    "Back up to your baseline. That's all the rest you get.",
    "I'm bringing it back up to where you were. Holiday's over.",
    "Up you come, back to your usual.",
    "That's your rest done. Back up to where we started.",
    "Back up where you were. I haven't finished with you.",
)
PLAIN_CLAUSES = {
    'both': ("I've reshaped both lanes.", "Both lanes have a new character now.",
             "I've changed the character of both lanes."),
    'left': ("I've reshaped the left lane.", "The left lane has a new character now.",
             "I've changed the character of the left lane."),
    'right': ("I've reshaped the right lane.", "The right lane has a new character now.",
              "I've changed the character of the right lane."),
}
OVERUSED = ("You're getting comfortable", "remind you who is in charge", "Since you've settled")
REPLY_NOTE = ("THIS REPLY: talk to him in character, under about 100 words. Mention at most one change of your own, "
              "once, in plain words. Never list settings and never say what you raised or lowered. The intensity "
              "only ever moves at your own check-ins, never in a reply.")
OPENINGS_NOTE = ("VARY YOUR LINES: don't open with any of these recent openings: {openings}. Don't lean on these "
                 "worn phrases either: {worn}. Use different imagery from your recent lines.")
PRESENCE = threading.local()


# ---- pure helpers -------------------------------------------------------------------------------
def sentences(text):
    return [s.strip() for s in _SENTENCES.split(str(text or '').strip()) if s.strip()]


def cap_words(text, limit):
    """Ends at the last sentence end within `limit` words; the first sentence is always kept whole."""
    kept, count = [], 0
    for sentence in sentences(text):
        n = len(sentence.split())
        if kept and count + n > limit:
            break
        kept.append(sentence)
        count += n
    return ' '.join(kept)


def is_change(sentence):
    return bool(CHANGE.search(sentence) or PAST_CHANGE.search(sentence))


def tidy_reply(text, asked=False):
    """A reply to him in a conducted session: invented receipts and intensity claims out, at most one
    change of hers, capped. Returns (text, dropped count)."""
    parts = sentences(text)
    kept, dropped, announced = [], 0, False
    for s in parts:
        if PAST_CHANGE.search(s):
            dropped += 1
            continue
        if CHANGE.search(s):
            if INTENSITY.search(s) or announced:
                dropped += 1
                continue
            announced = True
        kept.append(s)
    if not kept:
        return (parts[0] if parts else ''), dropped
    return cap_words(' '.join(kept), ASKED_WORDS if asked else MAX_WORDS), dropped


def tidy_narration(text):
    """Her narration of a conductor change: no intensity claims (the band alone moves the level),
    no copied settings-list sentences, capped. Her own past tense ("I've deepened the left lane") stays:
    here a change really did just happen."""
    parts = sentences(text)
    kept = [s for s in parts
            if not (is_change(s) and INTENSITY.search(s)) and not (PAST_CHANGE.search(s) and SETTINGS.search(s))]
    if not kept:
        return ''
    return cap_words(' '.join(kept), MAX_WORDS)


def receipt_lanes(receipt):
    """'both', 'left', 'right' or None, from the app's settings list."""
    r = str(receipt or '').lower()
    left = 'left lane' in r or 'both lanes' in r
    right = 'right lane' in r or 'both lanes' in r
    return 'both' if left and right else 'left' if left else 'right' if right else None


_LEFT = re.compile(r"\bleft\b", re.I)
_RIGHT = re.compile(r"\bright (?:lane|one|side)\b|\bon the right\b|\bthe right\b(?! (?:to|now|moment|thing|way|word))", re.I)
_BOTH = re.compile(r"\bboth (?:lanes|sides)\b|\beach lane\b", re.I)


def names_lanes(text, lanes):
    """Does her text name the lane(s) that changed?"""
    t = str(text or '')
    if lanes is None:
        return True
    if _BOTH.search(t):
        return True
    left, right = bool(_LEFT.search(t)), bool(_RIGHT.search(t))
    return {'both': left and right, 'left': left, 'right': right}[lanes]


class Rotation:
    """Picks from a pool, never one of the last few picked for that pool."""
    def __init__(self):
        self.recent = {}

    def pick(self, key, pool):
        recent = self.recent.setdefault(key, deque(maxlen=max(1, len(pool) - 1)))
        fresh = [p for p in pool if p not in recent] or list(pool)
        line = fresh[0]
        recent.append(line)
        return line


_ROTATION = Rotation()


def plain_clause(lanes):
    return _ROTATION.pick('clause:' + lanes, PLAIN_CLAUSES[lanes]) if lanes else ''


def opening(line, words=OPENING_WORDS):
    return ' '.join(str(line or '').split()[:words])


FINISH_FALSE_THANK = re.compile(
    r"\b(?:thank you|thanks|cheers|ta)\b(?![^.!?\n]{0,60}\b(?:for (?:the|this|our) session|for today|for tonight|goodbye|good\s*night)\b)",
    re.I,
)
FINISH_CANCEL = re.compile(
    r"\b(?:don(?:'|’)?t\s+(?:finish|stop|close|end)|do not\s+(?:finish|stop|close|end)|"
    r"keep\s+going|carry\s+on|not\s+yet|continue(?:\s+the\s+session)?|"
    r"didn(?:'|’)?t\s+mean\s+to\s+(?:stop|finish|end|close)|just\s+thanking|cancel\s+(?:close|closing|stop))\b",
    re.I,
)


def looks_like_finish(text):
    return bool(FINISH_EXTRA.search(str(text or '')))


# ---- per-session state ------------------------------------------------------------------------------
def _state(core):
    sv = getattr(core, '_signal_voice', None)
    if sv is None:
        sv = core._signal_voice = {'last_initiated': None, 'last_voice_end': None, 'openings': deque(maxlen=OPENINGS),
                                   'his': '', 'lock': threading.RLock()}
    return sv


def _cfg(core, key, default):
    try:
        return type(default)((getattr(core, 'cfg', None) or {}).get(key, default))
    except (TypeError, ValueError):
        return default


def _conducted(core):
    return bool(getattr(core, 'conducted_session_active', False))


def _director(core):
    return getattr(getattr(core, 'director_thread', None), 'generation', None) is not None


def closing(core):
    return bool(getattr(core, 'session_finish_pending', False) or getattr(core, 'session_finish_stage', ''))


def floor_open(core, now=None):
    """May she start a line of her own now? Not within FLOOR_GAP of her last one, nor within
    AFTER_VOICE of the end of anything she said."""
    now = time.monotonic() if now is None else now
    sv = _state(core)
    gap = _cfg(core, 'signal_voice_floor_seconds', FLOOR_GAP)
    after = _cfg(core, 'signal_voice_after_voice_seconds', AFTER_VOICE)
    last, end = sv['last_initiated'], sv['last_voice_end']
    return (last is None or now - last >= gap) and (end is None or now - end >= after)


def openings_note(core):
    seen = [o for o in _state(core)['openings'] if o]
    return OPENINGS_NOTE.format(openings='; '.join(f'«{o}»' for o in seen) or 'none yet',
                                worn='; '.join(f'«{w}»' for w in OVERUSED))


# ---- install --------------------------------------------------------------------------------------
def install(gw, log=print, lo=None, narration=None):
    """Wrap the core (outermost: install after balance_trial and the other Signal Lab patches) and
    adjust the level overlay and narration modules balance_trial loaded."""
    cls = gw.GwendolynCore
    lo = lo or sys.modules.get('level_overlay')
    narration = narration or sys.modules.get('session_narration')
    names = []

    # 1 + 5: her words, not the settings list; the start offer says several settings.
    original_publish = cls._publish_reply

    def publish_reply(self, text):
        value = str(text or '')
        changed = value
        if ONE_CHANGE in changed:
            changed = changed.replace(ONE_CHANGE, SEVERAL_CHANGES)
        presence = getattr(PRESENCE, 'pending', False)
        PRESENCE.pending = False
        conductor = getattr(self, 'conductor', None)
        try:
            pending = (conductor.pending_text() or '').strip() if conductor is not None else ''
        except Exception:
            pending = ''
        interrupted = False
        try:
            interrupted = bool(self._autonomous_interrupted())
        except Exception:
            pass
        if pending and changed.strip() and not interrupted:
            with conductor.lock:
                conductor.announcements = []  # spoken as her words; the list stays in the journal and log
            if presence and not names_lanes(changed, receipt_lanes(pending)):
                changed = f'{changed} {plain_clause(receipt_lanes(pending))}'.strip()
            log(f'{TAG} her words in place of the settings list')
        if changed != value:
            history = getattr(self, 'history', None)
            if history and history[-1] == {'role': 'assistant', 'content': value}:
                history[-1]['content'] = changed
        cleaned = plain_speech(changed)
        if cleaned != changed:
            history = getattr(self, 'history', None)
            if history and history[-1] == {'role': 'assistant', 'content': changed}:
                history[-1]['content'] = cleaned
            changed = cleaned
        out = original_publish(self, changed)
        if out:
            _state(self)['openings'].append(opening(out))
        return out
    cls._publish_reply = publish_reply
    names.append('own_words')

    # 2 + 3: notes for her lines; replies and narration tidied.
    original_chat = cls.ollama_chat

    def ollama_chat(self, messages, tools=None, phase='turn'):
        conducted = _conducted(self)
        reply_turn = phase == 'first-pass' and conducted and not _director(self)
        if phase in ('signal-presence', 'signal-level-cue', 'signal-narration') or reply_turn:
            extra = [{'role': 'system', 'content': openings_note(self)}]
            if reply_turn:
                extra.append({'role': 'system', 'content': REPLY_NOTE})
            messages = list(messages) + extra
        result = original_chat(self, messages, tools, phase=phase)
        if not isinstance(result, dict) or result.get('tool_calls'):
            return result
        content = str(result.get('content') or '')
        if reply_turn and content:
            asked = bool(ASKED_FOR_MORE.search(_state(self)['his']))
            tidy, dropped = tidy_reply(content, asked)
            if tidy != content.strip():
                log(f'{TAG} reply tidied dropped={dropped} words={len(tidy.split())}')
                result = dict(result, content=tidy)
        elif phase == 'signal-presence' and content:
            tidy = tidy_narration(content)
            if tidy != content.strip():
                log(f'{TAG} narration tidied words={len(tidy.split())}')
                result = dict(result, content=tidy)
            PRESENCE.pending = conducted
        return result
    cls.ollama_chat = ollama_chat
    names.append('replies')

    original_handle = cls.handle_text

    def handle_text(self, text, timings=None):
        _state(self)['his'] = str(text or '')
        return original_handle(self, text, timings)
    cls.handle_text = handle_text

    # 3: the floor between lines she starts herself.
    original_enqueue = cls.enqueue_voice

    def enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        if str(voice_id or '').startswith(INITIATED):
            _state(self)['last_initiated'] = time.monotonic()
        return original_enqueue(self, text, timings, voice_id, *args, **kwargs)
    cls.enqueue_voice = enqueue_voice

    original_speak = cls._speak_now

    def speak_now(self, *args, **kwargs):
        try:
            return original_speak(self, *args, **kwargs)
        finally:
            _state(self)['last_voice_end'] = time.monotonic()
    cls._speak_now = speak_now

    original_decision = cls._run_conducted_signal_decision

    def run_conducted_signal_decision(self):
        if closing(self):
            return None  # 4: he is closing; the app's close sequence runs
        if not floor_open(self):
            return None  # 3: too soon after her last line; the next check-in tries again
        return original_decision(self)
    cls._run_conducted_signal_decision = run_conducted_signal_decision
    names.append('floor')

    # 4: finish phrases & false-close guard / cancellation.
    original_finish = getattr(cls, '_looks_like_finish_request', None)
    if original_finish is not None and not getattr(original_finish, '_signal_voice', False):
        def looks_like_finish_request(text):
            t = str(text or '')
            if FINISH_CANCEL.search(t):
                return False
            # "Thank you. Feels really good, Gwendolyn." is appreciation, not a session-close request.
            if FINISH_FALSE_THANK.search(t) and not FINISH_EXTRA.search(t) and not re.search(
                r"\b(?:finish|end|close|wrap up)\s+(?:the|this|our)?\s*session\b|\b(?:goodbye|good\s*night)\b",
                t, re.I,
            ):
                return False
            return bool(original_finish(t) or looks_like_finish(t))
        looks_like_finish_request._signal_voice = True
        cls._looks_like_finish_request = staticmethod(looks_like_finish_request)
        names.append('finish')

    original_handle_finish = getattr(cls, '_handle_session_finish', None)
    if callable(original_handle_finish) and not getattr(original_handle_finish, '_signal_voice', False):
        def _handle_session_finish(self, text, timings):
            if getattr(self, 'session_finish_pending', False) and FINISH_CANCEL.search(str(text or '')):
                self.session_finish_pending = False
                self.session_finish_stage = ''
                self.session_closure_reflection = ''
                if hasattr(self, '_emit_local_turn'):
                    self._emit_local_turn(text, "Of course. We'll keep the session running.", timings, "CLOSE")
                return True
            return original_handle_finish(self, text, timings)
        _handle_session_finish._signal_voice = True
        cls._handle_session_finish = _handle_session_finish

    if narration is not None and not getattr(narration.session_state, '_signal_voice', False):
        original_session_state = narration.session_state

        def session_state(core):
            reason = original_session_state(core)
            if reason is None and closing(core):
                return 'closing'
            if reason is None and not floor_open(core):
                return 'floor'
            return reason
        session_state._signal_voice = True
        narration.session_state = session_state
        names.append('narration')

    if lo is not None:
        _install_overlay(lo, log)
        names.append('overlay')

    # 6: parity with Vector — context budget guard & quiet handoff farewell.
    prepare = getattr(cls, '_prepare_openai_messages', None)
    if prepare is not None and not getattr(prepare, '_signal_voice', False):
        def prepare_openai_messages(messages, strict_alternation):
            out = prepare(messages, strict_alternation)
            before = _msg_chars(out)
            out, dropped = trim_to_budget(out, PROMPT_CHAR_BUDGET)
            if dropped:
                log(f'{TAG} context_budget left out {dropped} oldest messages (chars {before} -> {_msg_chars(out)})')
            return out
        prepare_openai_messages._signal_voice = True
        cls._prepare_openai_messages = staticmethod(prepare_openai_messages)
        names.append('context_budget')

    emit = getattr(cls, '_emit_local_turn', None)
    if emit is not None and not getattr(emit, '_signal_voice', False):
        def emit_local_turn(self, user_text, reply, timings, voice_prefix='TURN', *args, **kwargs):
            if voice_prefix == 'HANDOFF':
                quiet = quiet_handoff(reply)
                if quiet != reply:
                    log(f'{TAG} handoff file not read out')
                    reply = quiet or 'Goodbye for now.'
            return emit(self, user_text, reply, timings, voice_prefix, *args, **kwargs)
        emit_local_turn._signal_voice = True
        cls._emit_local_turn = emit_local_turn
        names.append('quiet_handoff')

    log(f"{TAG} installed {' '.join(names)}")
    return names


def _install_overlay(lo, log):
    if getattr(lo, '_signal_voice', False):
        return
    lo._signal_voice = True
    # 3: the end of a lowered period says the level is coming back up.
    lo.RED_END_LINES = UP_FROM_LOW_LINES
    lo.RED_END = UP_FROM_LOW_LINES[0]

    # 3: the timer lines wait for the floor too (their backstop still applies).
    original_idle = lo._game_idle

    def game_idle(core):
        return bool(original_idle(core) and floor_open(core))
    lo._game_idle = game_idle

    # 3: no move in the last minute of a raised period (live 19:20:15: a re-adjust, then the forced
    # drop 12 seconds later).
    original_allowed = lo._move_allowed_for

    def move_allowed_for(core, ov, raises, now):
        phase = ov.get('phase') or {}
        if phase.get('name') == 'green' and phase.get('since') is not None:
            scale = lo._scale(core)
            if lo.GREEN_MAX_SECONDS * scale - (now - float(phase['since'])) < LATE_MARGIN * scale:
                return False
        return original_allowed(core, ov, raises, now)
    lo._move_allowed_for = move_allowed_for

    # 4: while he is closing, the band's timer moves happen without a line.
    original_announce = lo.announce
    timer_lines = set(lo.FORCED_RED_LINES) | set(UP_FROM_LOW_LINES)

    def announce(core, cue, line, log_fn, offset=None, label=None, right=None):
        if line in timer_lines and closing(core):
            return _quiet_move(lo, core, cue, log_fn, offset=offset, label=label, right=right)
        return original_announce(core, cue, line, log_fn, offset=offset, label=label, right=right)
    lo.announce = announce


def _quiet_move(lo, core, cue, log_fn, offset=None, label=None, right=None):
    ov = lo._state(core)
    offset = lo.CUE_OFFSET.get(cue, 0.0) if offset is None else offset
    label = label or lo.CUE_SHORT.get(cue, lo.BASELINE_LABEL)
    generation = core.current_voice_generation()
    with ov['lock']:
        ov['cue_out'] = True
        ov['cue_generation'] = generation
        overlay_id = ov['id']
    action = {'overlay_cue': cue, 'offset': float(offset), 'overlay_id': overlay_id, 'cue': label}
    if right is not None:
        action.update(left=float(offset), right=float(right))
    log_fn(f'{TAG} closing: {cue} without a line')
    return lo.apply_overlay_cue(core, 'CLOSING-QUIET', generation, action, log_fn)
