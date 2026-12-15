"""Vector's curated custom events, chosen by her (Gwendolyn-Turn-AB, 2026-12-05).

The user (2026-12-05): add the six gentle events plus Throb and Intensity build, allow up to 60 s,
and Base volume is now 80% so the +/-15% band plus an event stay within a +/-20% envelope.

Before this, Vector (alpha77+) and the app already had the tool vector_trigger_event, but:
- the autonomous rotation (gwendolyn_dual_restim) only changes texture/focus/spatial/variation;
- Delegated proposals were dropped: delegated_vector.BOUNDED leaves events out on purpose;
- a verified event could not be confirmed: _verified_control has no branch for it;
- she was never told which effects exist, so she invented a "special mode" once.

This module:
- autonomous: an event beat beside the rotation, every 4-8 min, on the shared voice floor, never while
  closing, never over another event; the event starts first, then she names it (her line, or a template);
- Delegated: lets apply_proposal run an event she proposes, at least DELEGATED_GAP apart, one at a time;
- verifies an event from Vector's own acceptance; limits the tool to these eight, up to 60 s;
- a short note in her prompts naming the eight effects, and that there are no others.
Vector still enforces its own catalogue, 2-60 s, the operator box, Stop/Neutral clearing, and the band.
Runtime patch only; install after vector_band (it wraps the outermost conduct_tick).
"""
import random
import re
import threading
import time
from collections import deque

TAG = 'PATCH vector_events'
EVENTS = {   # Vector catalogue id: (the name she says, what it is like)
    'mcb_tease': ('Tease', 'slow teasing waves over a steady, moderate pulse'),
    'mcb_calm': ('Calm', 'gentle waves with a slower pulse'),
    'mcb_release': ('Release', 'a gradual, temporary easing off with a lower pulse'),
    'clutch_tranquil': ('Tranquil', 'slow, smooth waves'),
    'clutch_pulse_wobble': ('Pulse wobble', 'the pulse width wobbling back and forth'),
    'pulse_width_shift': ('Pulse-width shift', 'a short change in the feel of each pulse'),
    'mcb_throb': ('Throb', 'pronounced, slow throbbing'),
    'mcb_intensity_build': ('Intensity build', 'a gradual, temporary build'),
}
MIN_SECONDS, MAX_SECONDS = 15.0, 60.0      # her autonomous picks; Vector itself allows 2-60 s
FIRST_DELAY = (150.0, 300.0)               # first event after the session's autonomous start
INTERVAL = (240.0, 480.0)                  # between autonomous events
RETRY = 60.0                               # after a refusal or an event already running
ROTATION_ROOM = 90.0                       # no settings change straight after an event
DELEGATED_GAP = 120.0
RECENT = 3
EVENT_PROMPT = ("EFFECT LINE, unprompted. You have just started a temporary Vector effect called {label} "
                "({what}). It lasts about {seconds} seconds and then fades back on its own. Say so in one or two "
                "short sentences in character, naming it as {label}. Give your own reason, or none. Name no other "
                "setting or effect.")
TEMPLATES = ("{Label}, for the next {seconds} seconds or so.",
             "I'm giving you a little {label} now. It fades on its own in about {seconds} seconds.",
             "Let's have some {label}. About {seconds} seconds of it.",
             "{Label} now. Just for a while.")
NOTE = ("VECTOR EFFECTS: besides its settings, Vector has exactly eight short effects, each lasting at most a "
        "minute before it fades back by itself: {names}. There are no other effects, modes or special settings; "
        "never claim or promise one. Say an effect is happening only once it has actually started.")
_LOG = [print]
_lock = threading.RLock()


def _cfg(core, key, default):
    try:
        return (getattr(core, 'cfg', None) or {}).get(key, default)
    except Exception:
        return default


def enabled(core):
    return bool(_cfg(core, 'vector_events_enabled', True))


def _st(core, now):
    st = getattr(core, '_vector_events', None)
    if st is None:
        st = core._vector_events = {'due': None, 'last_at': None, 'recent': deque(maxlen=RECENT)}
    return st


def pick(core, rng=random):
    recent = set(_st(core, 0.0)['recent'])
    choices = [e for e in EVENTS if e not in recent] or list(EVENTS)
    event = rng.choice(choices)
    seconds = float(round(rng.uniform(MIN_SECONDS, MAX_SECONDS) / 5.0) * 5)
    return event, min(MAX_SECONDS, max(MIN_SECONDS, seconds))


def record(core, event, now=None):
    st = _st(core, now)
    st['recent'].append(event)
    st['last_at'] = time.monotonic() if now is None else float(now)


def verified(name, args, result):
    """True when Vector accepted exactly this event."""
    if name != 'vector_trigger_event' or not isinstance(result, dict) or not result.get('ok') or result.get('error'):
        return False
    acc = result.get('accepted')
    if not isinstance(acc, dict):
        return False
    return bool(acc.get('ok') and acc.get('accepted') is True and acc.get('event') == (args or {}).get('event'))


def _events_state(core):
    try:
        state = core.vector_get('/v1/state', timeout=1)
    except Exception:
        return None, {}
    return state, (state.get('custom_events') or {}) if isinstance(state, dict) else {}


def _clean(core, text):
    text = str(text or '').strip()
    sanitize = getattr(core, '_sanitize_model_text', None)
    if sanitize is not None:
        try:
            text = sanitize(text)
        except Exception:
            pass
    text = text.strip().strip('"“”').strip()
    if not text or re.search(r'[㐀-鿿{}<>]', text):
        return ''
    return ' '.join(re.split(r'(?<=[.!?])\s+', text)[:3]).strip()


def _names(line, event):
    label = EVENTS[event][0]
    words = [w for w in re.split(r'[\s-]+', label) if w]
    return bool(re.search(r'\b' + r'[\s-]*'.join(map(re.escape, words)) + r'\b', line, re.I))


def write_line(core, event, seconds, rng=random):
    label, what = EVENTS[event]
    secs = int(round(seconds))
    chat = getattr(core, 'ollama_chat', None)
    if chat is not None:
        try:
            extra = []
            try:
                import vector_voice
                extra = [vector_voice.notes_block(core), vector_voice.openings_block(core)]
            except Exception:
                pass
            prompt = EVENT_PROMPT.format(label=label, what=what, seconds=secs) + ''.join(
                '\n' + x for x in extra if x)
            system = str(getattr(core, 'system_prompt', '') or '')
            messages = ([{'role': 'system', 'content': system}] + list(getattr(core, 'history', []) or [])[-8:]
                        + [{'role': 'user', 'content': prompt}])
            line = _clean(core, (chat(messages, None, phase='vector-event-line') or {}).get('content'))
            if line and _names(line, event):
                return line
        except Exception:
            pass
    return rng.choice(TEMPLATES).format(Label=label, label=label.lower(), seconds=secs)


def _closing(core):
    try:
        import vector_band
        return vector_band.LO.closing_reason(core) is not None
    except Exception:
        return bool(getattr(core, 'session_finish_pending', False) or getattr(core, 'session_finish_stage', ''))


def _floor(core):
    try:
        import vector_voice
        return vector_voice.floor_open(core, 'change')
    except Exception:
        return True, 'off'


def event_tick(core, timings, speak, eligible, now=None, rng=random, floor=_floor, closing=_closing):
    """One autonomous event beat when due. True when an event started and she named it."""
    now = time.monotonic() if now is None else float(now)
    if not enabled(core) or not getattr(core, 'vector_autonomous_active', False):
        return False
    rotation = getattr(core, '_dual_restim_rotation', None)
    if rotation is None or getattr(rotation, 'pending', None) is not None:
        return False
    with _lock:
        st = _st(core, now)
        if st['due'] is None:
            st['due'] = now + rng.uniform(*FIRST_DELAY)
            return False
        if now < st['due'] or closing(core) or not floor(core)[0]:
            return False
        if getattr(core, 'recording', False) or getattr(core, 'current_state', 'READY') != 'READY':
            return False
        state, events = _events_state(core)
        if state is None or not eligible(core, state):
            return False
        if not events.get('enabled'):
            st['due'] = now + 300.0
            _LOG[0](f'{TAG} skipped: custom events are off in Vector')
            return False
        if events.get('active'):
            st['due'] = now + RETRY
            return False
        event, seconds = pick(core, rng)
        args = {'event': event, 'duration_seconds': seconds}
        try:
            result = core.execute_tool('vector_trigger_event', args)
        except Exception as error:
            result = {'ok': False, 'error': str(error)}
        if not verified('vector_trigger_event', args, result):
            st['due'] = now + RETRY
            _LOG[0](f'{TAG} autonomous event not accepted: {event}')
            return False
        st['due'] = now + rng.uniform(*INTERVAL)
    record(core, event, now)
    try:
        core._journal_event('vector_event_played', {'event': event, 'seconds': seconds, 'source': 'autonomous'})
    except Exception:
        pass
    line = write_line(core, event, seconds, rng)
    _LOG[0](f'{TAG} autonomous event {event} {seconds:g}s')
    speak(core, line, timings)
    try:
        import vector_voice
        vector_voice.spoke(core, 'change')
        vector_voice.remember_opening(core, line)
    except Exception:
        pass
    clock = getattr(rotation, 'clock', None)
    if clock is not None:
        rotation.due = max(float(getattr(rotation, 'due', 0.0) or 0.0), clock() + ROTATION_ROOM)
    return True


# ---- Delegated (her proposals, auto-applied) ------------------------------------------------------
_SECONDS = re.compile(r'\b(?:for\s+)?(\d+(?:\.\d+)?)\s*(?:seconds?|secs?)\b', re.I)


def seconds_in(text):
    match = _SECONDS.search(str(text or ''))
    if not match:
        return None
    seconds = float(match.group(1))
    return seconds if 2.0 <= seconds <= MAX_SECONDS else None


def delegated_ok(core, args, now=None):
    now = time.monotonic() if now is None else float(now)
    if not enabled(core):
        return False, 'off'
    if (args or {}).get('event') not in EVENTS:
        return False, 'not one of the eight'
    last = _st(core, now)['last_at']
    if last is not None and now - last < DELEGATED_GAP:
        return False, 'too soon after the last event'
    _state, events = _events_state(core)
    if events.get('active'):
        return False, 'an event is already running'
    return True, 'ok'


def receipt(ledger):
    """The app has no receipt for an event; None for anything else."""
    items = (ledger or {}).get('executed') or []
    if not items or items[-1].get('name') != 'vector_trigger_event':
        return None
    item = items[-1]
    event = (item.get('args') or {}).get('event')
    if event not in EVENTS or not verified(item['name'], item.get('args'), item.get('result')):
        return None
    seconds = ((item.get('result') or {}).get('accepted') or {}).get('duration_seconds')
    span = f'for about {int(round(float(seconds)))} seconds' if seconds else 'for a little while'
    return f'Done. {EVENTS[event][0]} is running {span}, then it fades back on its own.'


def prompt_note():
    return NOTE.format(names=', '.join(label for label, _ in EVENTS.values()))


def patch_tools(gw):
    for tool in list(getattr(gw, 'TOOLS', []) or []):
        fn = tool.get('function') or {}
        if fn.get('name') != 'vector_trigger_event':
            continue
        props = (fn.get('parameters') or {}).get('properties') or {}
        if 'event' in props:
            props['event']['enum'] = list(EVENTS)
        if 'duration_seconds' in props:
            props['duration_seconds']['maximum'] = int(MAX_SECONDS)
        fn['description'] = (str(fn.get('description') or '') + ' Effects: ' + ', '.join(
            f'{k} ({v[0]})' for k, v in EVENTS.items()) + '.').strip()
        return True
    return False


def install(gw, log=print):
    """Install after vector_band. Returns the applied names."""
    _LOG[0] = log
    cls = gw.GwendolynCore
    if getattr(cls, '_vector_events_installed', False):
        return []
    cls._vector_events_installed = True
    patch_tools(gw)

    verify = cls._verified_control

    def _verified_control(self, name, args, result):
        if name == 'vector_trigger_event':
            return verified(name, args, result)
        return verify(self, name, args, result)
    cls._verified_control = _verified_control

    confirm = cls._grounded_confirmation

    def _grounded_confirmation(self, ledger=None):
        text = receipt(self.last_action_ledger if ledger is None else ledger)
        return text if text is not None else confirm(self, ledger)
    cls._grounded_confirmation = _grounded_confirmation

    execute = cls.execute_tool

    def execute_tool(self, name, args, *a, **k):
        result = execute(self, name, args, *a, **k)
        if name == 'vector_trigger_event' and verified(name, args, result):
            record(self, (args or {}).get('event'))
        return result
    cls.execute_tool = execute_tool

    chat = cls.ollama_chat

    def ollama_chat(self, messages, tools=None, phase='turn'):
        note = prompt_note()
        if (getattr(gw, 'SESSION_MODE', 'vector') == 'vector' and messages and enabled(self)
                and messages[0].get('role') == 'system' and note not in str(messages[0].get('content') or '')):
            messages = [dict(messages[0], content=str(messages[0].get('content') or '') + '\n\n' + note)] + list(
                messages[1:])
        return chat(self, messages, tools, phase=phase)
    cls.ollama_chat = ollama_chat

    try:
        import delegated_vector as DV
        DV.BOUNDED = set(DV.BOUNDED) | {'vector_trigger_event'}
        apply = DV.apply_proposal

        def apply_proposal(core, text, parse, allowed, has_cue):
            try:
                action = parse(text, vector_stopped=False)
            except Exception:
                action = None
            if action and action[0] == 'vector_trigger_event':
                ok, why = delegated_ok(core, action[1])
                if not ok:
                    log(f'{TAG} Delegated event held back ({why}): {action[1].get("event")}')
                    return text
                seconds = seconds_in(text)

                def parse_event(t, **kw):
                    found = parse(t, **kw)
                    if found and found[0] == 'vector_trigger_event' and seconds is not None:
                        found = (found[0], dict(found[1], duration_seconds=seconds))
                    return found
                return apply(core, text, parse_event, allowed, has_cue)
            return apply(core, text, parse, allowed, has_cue)
        DV.apply_proposal = apply_proposal
    except ImportError:
        log(f'{TAG}: no delegated_vector; Delegated events stay off')

    try:
        import gwendolyn_dual_restim as DR
    except ImportError:
        log(f'{TAG}: no gwendolyn_dual_restim; autonomous events off')
        return ['vector_events:delegated']
    original = DR.conduct_tick

    def conduct_tick(core, timings):
        handled = original(core, timings)
        if handled:
            try:
                event_tick(core, timings, DR.speak, DR.eligible)
            except Exception as error:
                log(f'{TAG} autonomous event tick failed: {error}')
        return handled
    DR.conduct_tick = conduct_tick
    log(f'{TAG} installed: {len(EVENTS)} events, up to {MAX_SECONDS:g} s')
    return ['vector_events:delegated', 'vector_events:autonomous']
