"""Vector v105's pulse feel and effects, for her (Gwendolyn-Turn-AB, 2026-12-14).

The user (2026-12-14): give Gwendolyn the new Vector vocabulary, but NOT the pulse speed curve ("with some
combinations it doesn't feel quite right yet"); duty cycle is fine.

Vector v105 has:
- POST /v1/pulse/texture {"duty_cycle": bool, "restless": off|low|medium|high|0-100} (state: pulse_texture,
  capabilities.commands.pulse_texture);
- five effects in its Director event catalogue: heartbeat, breath, caress, tap_tap, shiver
  (POST /v1/event/trigger, the app's own vector_trigger_event tool).

This module (runtime patch only; the app source is unchanged):
- a tool, vector_set_pulse_feel (restless and/or duty cycle), through the app's gates, its own no-op check, the
  POST reply as readback, the ledger and the intervention record; phrases, prompt note, control context,
  proposal and confirmation wording, Delegated's bounded list and a "Pulse feel:" panel row;
- the five effects join vector_events' list (autonomous effect beat, Delegated, receipts), each with its own
  length, only when this Vector advertises them; phrases such as "give me a heartbeat", "breathe with me",
  "can you caress me", "tap tap", "make me shiver" (a command or proposal cue is needed);
- the speed curve is never offered: no tool, and her note says it is his own experiment.
Pulse feel is not in the autonomous rotation, "surprise me" or recovery: it's a feel preference, changed only
when asked or proposed. Install after vector_shaping (and after vector_events).
"""
import random
import re

TAG = 'PATCH vector_feel'
TOOL = 'vector_set_pulse_feel'
PATH = '/v1/pulse/texture'
KEY = 'pulse_texture'
RESTLESS = {'off': 0, 'low': 25, 'medium': 50, 'high': 80}
RESTLESS_LABEL = {'off': 'Off', 'low': 'Low', 'medium': 'Medium', 'high': 'High'}
DUTY_LABEL = {True: 'Duty on', False: 'Duty off'}
EFFECTS = {   # Vector catalogue id: (the name she says, what it is like, (shortest, longest) seconds)
    'heartbeat': ('Heartbeat', 'a slow lub-dub beat, like a heartbeat', (30.0, 60.0)),
    'breath': ('Breath', 'a slow swell and fade, like breathing in and out together', (40.0, 60.0)),
    'caress': ('Caress', 'the touch travelling slowly across him, like a finger tracing over the skin', (30.0, 60.0)),
    'tap_tap': ('Tap-tap', 'pairs of crisp little taps, to get his attention', (12.0, 12.0)),
    'shiver': ('Shiver', 'three quick shivers, each followed by stillness', (10.0, 10.0)),
    # 2026-12-15: calibrated from Vector's library (the user felt them: "they feel good, all can be deployed")
    'mcb_edge': ('Edge', 'a fast flutter in his strength with a quicker pulse, building in and fading out', (15.0, 25.0)),
    'clutch_spike': ('Spike', 'a sudden, sharp burst of quick throbbing', (8.0, 8.0)),
    'clutch_tantalize': ('Tantalize', 'a light, quick teasing flutter', (10.0, 15.0)),
    'CH_cum_tease': ('Cum tease', 'a build that keeps climbing, with a fast flicker in the pulse', (15.0, 25.0)),
    'cum': ('Cum', 'a strong surge, the pulse quick and wide', (15.0, 15.0)),
    'mcb_orgasm_countdown': ('Countdown', 'five rising steps counting down, a short reward, then a long peak',
                             (46.9, 46.9)),
    'corrupt_4p': ('Scramble', 'the four electrodes pulsing out of step with each other (four-phase only)',
                   (20.0, 30.0)),
    'mcb_denial': ('Denial', 'a sharp drop in strength with a slower pulse for a few seconds, then it comes back',
                   (8.0, 8.0)),
    'ruin': ('Ruin', 'the main sensation fading away to nothing and staying off, then snapping back', (30.0, 30.0)),
}
# Played when he asks, or when she proposes one (Delegated), never as an autonomous pick: Denial and Ruin are
# drops that would feel like a fault at a random moment, and Scramble does nothing on a three-phase setup.
NOT_AUTONOMOUS = frozenset({'mcb_denial', 'ruin', 'corrupt_4p'})
IDLE_BG = '#e9eef5'

_CUE = re.compile(
    r'\b(?:please|set|change|switch|use|make|turn|give|bring|add|try|put|drop|start|play|run|do|let s|let me|'
    r'can (?:you|we|i)|could (?:you|we)|would you|shall (?:i|you|we)|should i|how about|i propose|i suggest|'
    r'i want (?:you )?to|i d like (?:you )?to|i ll|i will)\b')
_FEEL_CONTEXT = re.compile(r'\b(?:restless(?:ness)?|duty cycle|pulse feel|less mechanical|more organic|'
                           r'(?:steady|even|regular|uneven|irregular) pulse)\b')
_RESTLESS_LEVEL = (('off', r'(?:restless(?:ness)?|it) off|no restless(?:ness)?|stop (?:the )?restless(?:ness)?|'
                           r'(?:steady|even|regular) pulse|less restless'),
                   ('high', r'(?:very|really|more|high|much more) restless|restless(?:ness)? (?:to )?high|high restless'),
                   ('low', r'(?:a (?:little|bit|touch)|slightly|low|gently) restless|restless(?:ness)? (?:to )?low|'
                           r'a (?:little|touch of) restless(?:ness)?'),
                   ('medium', r'restless(?:ness)?|less mechanical|more organic|(?:uneven|irregular) pulse'))
_DUTY = (('on', r'duty cycle (?:on|back on)|(?:turn|switch|put) (?:the )?duty cycle on|use (?:the )?duty cycle'),
         ('off', r'duty cycle off|(?:turn|switch|take) (?:the )?duty cycle off|no duty cycle'))
_EFFECT_PHRASES = (
    ('heartbeat', r'(?:a|your|the|some) (?:slow |steady |little )?heart ?beat(?! rate)'),
    ('breath', r'breathe? with me|(?:the |a )?breath(?:ing)? (?:effect|rhythm)|(?:the |a )?breath effect'),
    ('caress', r'caress(?:ing)?'),
    ('tap_tap', r'tap[\s-]?tap|(?:a few |some )?taps'),
    ('shiver', r'shiver(?:s|ing)?'),
    # the new ones need their own name: "edge", "cum" and "ruin" are everyday words in a session
    ('CH_cum_tease', r'(?:the |a )?cum tease'),
    ('mcb_orgasm_countdown', r'(?:the |a |an )?(?:orgasm )?countdown'),
    ('corrupt_4p', r'(?:the |a )?scramble(?: effect| event)?'),
    ('clutch_spike', r'(?:a|the) spike(?: effect| event)?'),
    ('clutch_tantalize', r'tantali[sz]e(?: me| effect| event)?'),
    ('mcb_edge', r'(?:the |an )?edge (?:effect|event)'),
    ('cum', r'(?:the |a )?cum (?:effect|event|surge)'),
    ('mcb_denial', r'(?:the |a )?denial(?: effect| event)?'),
    ('ruin', r'(?:the |a )?ruin (?:effect|event)|ruin (?:it|me)'),
)
_EFFECT_CUE = re.compile(
    r'\b(?:give|play|start|run|do|try|use|trigger|let s have|let me give|can you|could you|would you|will you|'
    r'i want|i d like|how about|shall i|i ll give|i will give|time for)\b')
_NOT_EFFECT = re.compile(r'\b(?:heart ?rate|bpm|pulse rate|check|monitor|sensor|strap|watch|reading)\b')
_TOOL_WORDS = re.compile(r'\b(?:restless(?:ness)?|duty cycle|pulse feel|mechanical|organic)\b')
_EFFECT_WORDS = re.compile(r'\b(?:heart ?beat|breathe?|breathing|caress\w*|tap[\s-]?tap|taps|shiver\w*|'
                           r'edge|spike|tantali[sz]\w*|cum tease|countdown|scramble|denial|ruin)\b')
NOTE = ("PULSE FEEL: `vector_set_pulse_feel` changes how the pulse itself feels, never how strong it is. "
        "Restless (off, low, medium, high) makes a steady pulse less even and less mechanical, like something "
        "alive; off is a perfectly steady pulse. Duty cycle on keeps the pulse's shape the same as its speed "
        "changes. Suggest restless when he says the pulse feels mechanical, monotonous or too regular. One change "
        "at a time; choose only from meaningful_alternatives. Vector's pulse speed curve is his own experiment: "
        "never change it, offer it or claim it.")


def norm(text):
    return re.sub(r'[^a-z0-9&]+', ' ', str(text or '').lower()).strip()


def restless_name(value):
    """off/low/medium/high for a preset name or percent; None if unknown."""
    if isinstance(value, bool):
        return 'medium' if value else 'off'
    raw = str(value) if isinstance(value, (int, float)) else norm(value)   # norm(0) would be ''
    if raw in RESTLESS:
        return raw
    if raw in ('on', 'true', 'yes'):
        return 'medium'
    if raw in ('none', 'false', 'no', 'steady'):
        return 'off'
    try:
        percent = float(raw)
    except ValueError:
        return None
    for name, preset in RESTLESS.items():
        if abs(percent - preset) < 0.5:
            return name
    return None


def duty_value(value):
    if isinstance(value, bool):
        return value
    raw = norm(value)
    if raw in ('on', 'true', 'yes', '1'):
        return True
    if raw in ('off', 'false', 'no', '0'):
        return False
    return None


def describe(args):
    parts = []
    restless = restless_name(args.get('restless')) if args.get('restless') is not None else None
    if restless:
        parts.append('a steady pulse (restless off)' if restless == 'off' else f'restless {restless}')
    duty = duty_value(args.get('duty_cycle')) if args.get('duty_cycle') is not None else None
    if duty is not None:
        parts.append('duty cycle on' if duty else 'duty cycle off')
    return ' and '.join(parts)


def parse(text):
    """(tool, args) for a clear pulse feel command or proposal; None otherwise."""
    t = norm(text)
    if not t or not _CUE.search(t) or not _FEEL_CONTEXT.search(t):
        return None
    args = {}
    for name, pattern in _RESTLESS_LEVEL:
        if re.search(r'\b(?:' + pattern + r')\b', t):
            args['restless'] = name
            break
    for value, pattern in _DUTY:
        if re.search(r'\b(?:' + pattern + r')\b', t):
            args['duty_cycle'] = value
            break
    return (TOOL, args) if args else None


def parse_effect(text):
    """('vector_trigger_event', {'event': ...}) for a clear request to play one of the five effects."""
    t = norm(text)
    if not t or not _EFFECT_CUE.search(t) or _NOT_EFFECT.search(t):
        return None
    for event, pattern in _EFFECT_PHRASES:
        if re.search(r'\b(?:' + pattern + r')\b', t):
            return 'vector_trigger_event', {'event': event}
    return None


def tool_schema():
    return {'type': 'function', 'function': {
        'name': TOOL,
        'description': ('Set how the pulse feels (never its strength). restless: off (perfectly steady), low, '
                        'medium or high (less even, less mechanical). duty_cycle: on keeps the pulse shape the '
                        'same as its speed changes. Send restless, duty_cycle, or both.'),
        'parameters': {'type': 'object', 'properties': {
            'restless': {'type': 'string', 'enum': list(RESTLESS)},
            'duty_cycle': {'type': 'string', 'enum': ['on', 'off']}}}}}


def live_entry(state):
    """Vector's reported pulse texture ({duty_cycle, restless, restless_label, ...}) or None."""
    entry = (state or {}).get(KEY) if isinstance(state, dict) else None
    return entry if isinstance(entry, dict) and 'restless' in entry else None


def supported(state):
    """False only when Vector's state lists its commands without pulse_texture (an older Vector)."""
    commands = ((state or {}).get('capabilities') or {}).get('commands')
    if not isinstance(commands, dict):
        return True
    return isinstance(commands.get(KEY), dict)


def effects_available(state):
    """The effect ids this Vector's catalogue offers; None when the state doesn't say."""
    events = ((state or {}).get('capabilities') or {}).get('custom_events')
    available = (events or {}).get('available') if isinstance(events, dict) else None
    if not isinstance(available, list):
        return None
    ids = {str((item or {}).get('id')) for item in available if isinstance(item, dict)}
    return {e for e in EFFECTS if e in ids}


def usable(gw, profile):
    return getattr(gw, 'SESSION_MODE', 'vector') == 'vector' and gw.capability_allowed(profile or {}, TOOL)


def _install_effects(gw, cls, log):
    """The five effects join vector_events: tool enum, autonomous beat, Delegated, receipts, phrases."""
    try:
        import vector_events as VE
    except ImportError:
        log(f'{TAG}: no vector_events; effects stay off')
        return []
    for event, (label, what, _span) in EFFECTS.items():
        VE.EVENTS[event] = (label, what)
    VE.NOTE = ("VECTOR EFFECTS: besides its settings, Vector has exactly these short effects, each lasting at "
               "most a minute before it fades back by itself: {names}. There are no other effects, modes or "
               "special settings; never claim or promise one. Say an effect is happening only once it has "
               "actually started. Denial and Ruin take sensation away: use them only when he asks, or when "
               "the moment clearly calls for denying him.")
    for tool in list(getattr(gw, 'TOOLS', []) or []):
        fn = tool.get('function') or {}
        if fn.get('name') == 'vector_trigger_event':
            props = (fn.get('parameters') or {}).get('properties') or {}
            if 'event' in props:
                props['event']['enum'] = list(VE.EVENTS)
            fn['description'] = (str(fn.get('description') or '') + ' Body-like effects: ' + ', '.join(
                f'{k} ({v[0]})' for k, v in EFFECTS.items()) + '.').strip()

    # Only what this Vector offers: remember its catalogue each time vector_events reads the state.
    read_state = VE._events_state

    def _events_state(core):
        state, events = read_state(core)
        if isinstance(state, dict):
            found = effects_available(state)
            if found is not None:
                core._vector_effects_available = found
        return state, events
    VE._events_state = _events_state

    pick = VE.pick

    def pick_effect(core, rng=random):
        available = getattr(core, '_vector_effects_available', None)
        saved = dict(VE.EVENTS)
        try:
            for event in EFFECTS:
                if event in NOT_AUTONOMOUS or (available is not None and event not in available):
                    VE.EVENTS.pop(event, None)
            event, seconds = pick(core, rng)
        finally:
            VE.EVENTS.clear()
            VE.EVENTS.update(saved)
        if event in EFFECTS:
            low, high = EFFECTS[event][2]
            seconds = float(round(rng.uniform(low, high) / 5.0) * 5) if high > low else low
            seconds = min(high, max(low, seconds))
        return event, seconds
    VE.pick = pick_effect

    original_parse = gw.direct_vector_action

    def direct_vector_action(text, vector_stopped=False):
        found = None if vector_stopped else parse_effect(text)
        return found or original_parse(text, vector_stopped=vector_stopped)
    gw.direct_vector_action = direct_vector_action

    original_select = gw.select_tools_for_turn

    def select_tools_for_turn(text, pending_proposal=''):
        tools = list(original_select(text, pending_proposal))
        names = [((t or {}).get('function') or {}).get('name') for t in tools]
        if any(str(n).startswith('signal_lab_') for n in names):
            return tools
        if _EFFECT_WORDS.search(norm(f'{pending_proposal} {text}')) and 'vector_trigger_event' not in names:
            tools.append(gw.TOOLS_BY_NAME['vector_trigger_event'])
        return tools
    gw.select_tools_for_turn = select_tools_for_turn

    phrase = cls._safe_proposal_phrase

    def _safe_proposal_phrase(self, action):
        if action and action[0] == 'vector_trigger_event' and (action[1] or {}).get('event') in EFFECTS:
            label = EFFECTS[action[1]['event']][0].lower()
            return {'breath': 'How about we breathe together for a minute?',
                    'heartbeat': 'How about I give you a heartbeat to feel for a while?',
                    'caress': 'How about I caress you for a little while?',
                    'tap_tap': 'Shall I give you a few taps?',
                    'shiver': 'Shall I send a few shivers through you?',
                    'mcb_edge': 'Shall I take you to the edge for a little while?',
                    'clutch_spike': 'Shall I give you a sharp little spike?',
                    'clutch_tantalize': 'How about I tantalize you for a bit?',
                    'CH_cum_tease': 'Shall I tease you with a build that keeps climbing?',
                    'cum': 'Shall I give you a surge?',
                    'mcb_orgasm_countdown': 'Shall I count you down?',
                    'corrupt_4p': 'Shall I scramble things for a while?',
                    'mcb_denial': 'Shall I deny you for a moment?',
                    'ruin': 'Shall I take it all away for a while?'}.get(action[1]['event'],
                                                                           f'How about a little {label}?')
        return phrase(self, action)
    cls._safe_proposal_phrase = _safe_proposal_phrase
    return ['vector_feel:effects']


def install(gw, log=print):
    """Install after vector_shaping. Returns the applied names."""
    cls = gw.GwendolynCore
    if getattr(cls, '_vector_feel_installed', False):
        return []
    cls._vector_feel_installed = True
    if TOOL not in gw.TOOLS_BY_NAME:
        schema = tool_schema()
        gw.TOOLS.append(schema)
        gw.TOOLS_BY_NAME[TOOL] = schema
    applied = ['vector_feel:tools']
    try:
        import vector_capabilities as VC   # it changes the Primary pulse's feel: fine in Primary three-phase only
        VC.ALLOWED.add(TOOL)
        VC.PATHS.add(PATH)
    except ImportError:
        pass
    applied += _install_effects(gw, cls, log)

    # ---- phrases ----------------------------------------------------------------------------------
    original_parse = gw.direct_vector_action

    def direct_vector_action(text, vector_stopped=False):
        return parse(text) or original_parse(text, vector_stopped=vector_stopped)
    gw.direct_vector_action = direct_vector_action

    original_select = gw.select_tools_for_turn

    def select_tools_for_turn(text, pending_proposal=''):
        tools = list(original_select(text, pending_proposal))
        names = [((t or {}).get('function') or {}).get('name') for t in tools]
        if any(str(n).startswith('signal_lab_') for n in names):
            return tools
        if _TOOL_WORDS.search(norm(f'{pending_proposal} {text}')) and TOOL not in names:
            tools.append(gw.TOOLS_BY_NAME[TOOL])
        return tools
    gw.select_tools_for_turn = select_tools_for_turn

    # ---- prompt -------------------------------------------------------------------------------------
    original_prompt = gw.build_system_prompt

    def build_system_prompt(profile, private_lexicon=None):
        text = original_prompt(profile, private_lexicon)
        if usable(gw, profile):
            text += '\n\n' + NOTE
        return text
    gw.build_system_prompt = build_system_prompt

    # ---- state ----------------------------------------------------------------------------------------
    compact = cls.compact_state   # the app keeps only known top-level keys; keep Vector's pulse_texture too

    def compact_state(self, s):
        out = compact(self, s)
        if isinstance(s, dict) and isinstance(s.get(KEY), dict):
            out[KEY] = s[KEY]
        return out
    cls.compact_state = compact_state

    snapshot = cls._semantic_snapshot_from_state

    def _semantic_snapshot_from_state(self, state):
        out = snapshot(self, state)
        entry = live_entry(state)
        if entry:
            name = restless_name(entry.get('restless'))
            out['pulse_restless'] = RESTLESS_LABEL.get(name, f"{entry.get('restless')}%")
            out['pulse_duty_cycle'] = DUTY_LABEL[bool(entry.get('duty_cycle'))]
        return out
    cls._semantic_snapshot_from_state = _semantic_snapshot_from_state

    key_value = cls._action_state_key_value

    def _action_state_key_value(self, name, args):
        if name == TOOL:
            args = args or {}
            if args.get('restless') is not None and args.get('duty_cycle') is None:
                level = restless_name(args.get('restless'))
                return ('pulse_restless', RESTLESS_LABEL[level]) if level else (None, None)
            if args.get('duty_cycle') is not None and args.get('restless') is None:
                duty = duty_value(args.get('duty_cycle'))
                return ('pulse_duty_cycle', DUTY_LABEL[duty]) if duty is not None else (None, None)
            return None, None
        return key_value(self, name, args)
    cls._action_state_key_value = _action_state_key_value

    context = cls.director_control_context

    def director_control_context(self, state=None):
        out = context(self, state)
        live = state if isinstance(state, dict) else (getattr(self, 'last_live_state', None) or {})
        active = out.get('active') if isinstance(out.get('active'), dict) else None
        alternatives = out.get('meaningful_alternatives')
        entry = live_entry(live)
        if not isinstance(alternatives, dict) or active is None:
            return out
        if usable(gw, self.profile) and supported(live) and entry:
            level = restless_name(entry.get('restless'))
            active['pulse_restless'] = RESTLESS_LABEL.get(level, f"{entry.get('restless')}%")
            active['pulse_duty_cycle'] = DUTY_LABEL[bool(entry.get('duty_cycle'))]
            alternatives['pulse_restless'] = [RESTLESS_LABEL[n] for n in RESTLESS if n != level]
            alternatives['pulse_duty_cycle'] = [DUTY_LABEL[not bool(entry.get('duty_cycle'))]]
        else:
            for key in ('pulse_restless', 'pulse_duty_cycle'):
                alternatives.pop(key, None)
                active.pop(key, None)
        return out
    cls.director_control_context = director_control_context

    # ---- the tool -----------------------------------------------------------------------------------
    execute = cls._execute_tool

    def _execute_tool(self, name, args):
        if name != TOOL:
            return execute(self, name, args)
        return run_feel(self, dict(args or {}))
    cls._execute_tool = _execute_tool

    def refuse(self, args, error, **extra):
        result = dict({'ok': False, 'error': error}, **extra)
        self.last_action_ledger['failed'].append({'name': TOOL, 'args': dict(args), 'error': error})
        self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
        return result

    def run_feel(self, args):
        if getattr(self, 'modulation_active', False) or getattr(self, 'modulation_pending', False):
            return {'ok': False, 'error': 'Autonomous modulation preserves source movement; end modulation '
                                          'before using other controls.'}
        if gw.SESSION_MODE == 'signal_lab':
            raise ValueError('Vector controls are unavailable in this Signal Lab session')
        if not gw.capability_allowed(self.profile, TOOL):
            return {'ok': False, 'error': 'Unavailable in this control profile', 'action': TOOL}
        self.last_action_ledger['requested'].append({'name': TOOL, 'args': dict(args)})
        gw.log(f'TOOL {TOOL} {args}')
        payload = {}
        if args.get('restless') is not None:
            level = restless_name(args.get('restless'))
            if level is None:
                return refuse(self, args, 'Restless must be off, low, medium or high', levels=list(RESTLESS))
            payload['restless'] = level
        if args.get('duty_cycle') is not None:
            duty = duty_value(args.get('duty_cycle'))
            if duty is None:
                return refuse(self, args, 'Duty cycle must be on or off')
            payload['duty_cycle'] = duty
        if args.get('speed_curve') is not None or args.get('enabled') is not None:
            return refuse(self, args, 'The pulse speed curve is his own setting; leave it alone')
        if not payload:
            return refuse(self, args, 'Say restless (off, low, medium, high), duty cycle (on, off), or both')
        try:
            fresh = self._refresh_authoritative_state(timeout=1.0)
        except Exception:
            fresh = None
        if isinstance(fresh, dict) and not supported(fresh):
            log(f'{TAG} refused: this Vector has no pulse feel control')
            return refuse(self, args, 'This Vector version has no pulse feel control')
        entry = live_entry(fresh)
        if entry and payload.get('restless', restless_name(entry.get('restless'))) == restless_name(
                entry.get('restless')) and payload.get('duty_cycle', bool(entry.get('duty_cycle'))) == bool(
                entry.get('duty_cycle')):
            result = {'ok': True, 'noop': True, 'already': True}
            self.last_action_ledger['executed'].append({'name': TOOL, 'args': dict(args), 'result': result})
            gw.log(f'STATE ARC no-op suppressed {TOOL} {args}')
            self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
            return result
        try:
            accepted = self.vector_post(PATH, payload)
            if not isinstance(accepted, dict) or accepted.get('ok') is False or accepted.get('error'):
                raise RuntimeError(str((accepted or {}).get('error') or 'Vector rejected the pulse feel'))
            reported = accepted.get(KEY) if isinstance(accepted.get(KEY), dict) else {}
            if 'restless' in payload and 'restless' in reported and \
                    restless_name(reported.get('restless')) != payload['restless']:
                raise RuntimeError('Vector reported a different restless level')
            if 'duty_cycle' in payload and 'duty_cycle' in reported and \
                    bool(reported.get('duty_cycle')) != payload['duty_cycle']:
                raise RuntimeError('Vector reported a different duty cycle')
            result = {'ok': True, 'accepted': accepted}
        except Exception as error:
            return refuse(self, args, str(error))
        if 'restless' in reported:
            self.current_vector_semantic['pulse_restless'] = RESTLESS_LABEL.get(
                restless_name(reported.get('restless')), f"{reported.get('restless')}%")
        if 'duty_cycle' in reported:
            self.current_vector_semantic['pulse_duty_cycle'] = DUTY_LABEL[bool(reported.get('duty_cycle'))]
        self.last_action_ledger['executed'].append({'name': TOOL, 'args': dict(args), 'result': result})
        self.last_meaningful_vector_change_at = gw.time.monotonic()
        self.proactive_snooze_until = 0.0
        self._record_intervention_action(TOOL, payload)
        self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
        return result

    # ---- wording --------------------------------------------------------------------------------------
    phrase = cls._safe_proposal_phrase

    def _safe_proposal_phrase(self, action):
        if action and action[0] == TOOL:
            args = action[1] or {}
            if not usable(gw, self.profile):
                return "I'll leave the current settings as they are."
            if restless_name(args.get('restless')) == 'off' and args.get('duty_cycle') is None:
                return 'How about I make the pulse perfectly steady again?'
            if args.get('restless') is not None and args.get('duty_cycle') is None:
                return f"How about I make the pulse a little restless, {restless_name(args.get('restless'))}?"
            return f'How about I set the pulse feel to {describe(args)}?'
        return phrase(self, action)
    cls._safe_proposal_phrase = _safe_proposal_phrase

    confirm = cls._grounded_confirmation

    def _grounded_confirmation(self, ledger=None):
        ledger = self.last_action_ledger if ledger is None else ledger
        executed = (ledger or {}).get('executed') or []
        if executed and executed[-1].get('name') == TOOL:
            item = executed[-1]
            said = describe(item.get('args') or {})
            if (item.get('result') or {}).get('noop'):
                return f'The pulse is already set to {said}, so I’ve left it there.'
            if restless_name((item.get('args') or {}).get('restless')) == 'off' and \
                    (item.get('args') or {}).get('duty_cycle') is None:
                return 'Done. The pulse is perfectly steady again.'
            return f'Done. I’ve set the pulse to {said}.'
        return confirm(self, ledger)
    cls._grounded_confirmation = _grounded_confirmation
    applied += ['vector_feel:phrases', 'vector_feel:tool', 'vector_feel:wording']

    try:
        import delegated_vector as DV
        DV.BOUNDED = set(DV.BOUNDED) | {TOOL}
        applied.append('vector_feel:delegated')
    except ImportError:
        log(f'{TAG}: no delegated_vector; Delegated pulse feel stays off')

    # ---- the Vector panel ---------------------------------------------------------------------------
    app_cls = getattr(gw, 'App', None)
    if app_cls is not None and hasattr(app_cls, 'build_vector_control_tab'):
        build_tab = app_cls.build_vector_control_tab

        def build_vector_control_tab(self, tab):
            build_tab(self, tab)
            anchor = (getattr(self, 'vector_control_buttons', None) or {}).get(('symphony_mix', 'Anchored Groove'))
            if anchor is None:
                log(f'{TAG}: Vector panel layout not recognised; panel unchanged')
                return
            from tkinter import ttk
            row = ttk.Frame(anchor.master.master)
            row.pack(fill='x', pady=(4, 0))
            ttk.Label(row, text='Pulse feel:').pack(side='left', padx=(0, 6))
            buttons = [('pulse_restless', RESTLESS_LABEL[n], {'restless': n}) for n in RESTLESS]
            buttons += [('pulse_duty_cycle', DUTY_LABEL[v], {'duty_cycle': 'on' if v else 'off'})
                        for v in (True, False)]
            for dimension, label, args in buttons:
                text = f'Restless {label.lower()}' if dimension == 'pulse_restless' else label
                button = self.tk.Button(
                    row, text=text, padx=9, pady=5, relief='raised', borderwidth=1,
                    bg=IDLE_BG, activebackground='#d7e2ef',
                    command=lambda a=args: self.manual_vector_action(TOOL, dict(a)))
                button.pack(side='left', padx=(0, 6), pady=2)
                self.vector_control_buttons[(dimension, label)] = button
        app_cls.build_vector_control_tab = build_vector_control_tab

        update_panel = app_cls.update_vector_control

        def update_vector_control(self, snapshot):
            update_panel(self, snapshot)
            if not isinstance(snapshot, dict) or snapshot.get('error'):
                return
            active = snapshot.get('active') or {}
            on = 'pulse_restless' in (snapshot.get('meaningful_alternatives') or {})
            if on and active.get('pulse_restless'):
                duty = ' · duty cycle' if active.get('pulse_duty_cycle') == DUTY_LABEL[True] else ''
                self.vector_control_status.set(self.vector_control_status.get()
                                               + f"  ·  Restless: {active['pulse_restless']}{duty}")
            if not on:
                for (dimension, _value), button in getattr(self, 'vector_control_buttons', {}).items():
                    if dimension in ('pulse_restless', 'pulse_duty_cycle'):
                        button.configure(bg=IDLE_BG, fg='black', disabledforeground='#9a9a9a', relief='raised',
                                         font=('Segoe UI', 9, 'normal'), state='disabled')
        app_cls.update_vector_control = update_vector_control
        applied.append('vector_feel:panel')

    log(f'{TAG} installed: restless {len(RESTLESS)} levels, duty cycle, {len(EFFECTS)} effects (no speed curve)')
    return applied
