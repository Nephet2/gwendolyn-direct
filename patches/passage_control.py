"""Session-local Vector passage tools and factual narrative phase context."""
import json
import re
import time
import threading

PLAN = 'vector_passage_plan'
CONTROL = 'vector_passage_control'
NAMES = {PLAN, CONTROL}
PATHS = {'/v1/passage/plan', '/v1/passage/hold', '/v1/passage/resume', '/v1/passage/restore'}


def narrative_passage(passage):
    """Separate current timing from a retained completed plan, including v1 readback."""
    if not isinstance(passage, dict):
        return None
    result = dict(passage)
    if result.get('phase') == 'complete' or result.get('completed'):
        plan = result.pop('plan', None) or {}
        sequence = result.pop('sequence', None) or {}
        last_completed = result.get('last_completed') or {'id': result.get('id'), 'label': plan.get('label'),
                                                        'preset': sequence.get('preset')}
        result.update(active=False, completed=True, remaining_seconds=0.0,
                      last_completed=last_completed,
                      game_phase=None,
                      narrative_scope='past sequence; no timed passage is currently running')
    elif result.get('active'):
        plan=result.get('plan') or {}
        sequence=result.get('sequence') or {}
        label=''.join(c for c in str(plan.get('label','')).lower() if c.isalpha())
        if 'redlight' in label and 'greenlight' in label:
            preset=sequence.get('preset')
            result['game_phase']=sequence.get('game_phase') or {'tease_return':'red_light','build_release':'green_light'}.get(preset)
    return result


def passage_intent(text):
    t = str(text).lower().strip()
    if re.search(r"\b(?:don't|do not|not a request|imagine|explain|describe|what if|could we|would it)\b", t):
        return False
    return bool(re.match(r"^(?:(?:gwendolyn|natasha)[, ]+)?(?:(?:please|can you|could you|would you) )?"
                         r"(?:start|set|apply|build|hold|pause|resume|restore|cancel|match|shape)\b", t)
                and re.search(r'\bpassage\b', t))


def direct_action(text):
    """One deliberately small grammar; ambiguous instructions use ordinary dialogue."""
    t = str(text).strip().lower().rstrip('.!')
    t = re.sub(r'^(?:please |can you |could you )', '', t)
    control = re.fullmatch(r'(hold|pause|resume|restore|cancel) (?:the )?passage', t)
    if control:
        action = {'pause': 'hold', 'cancel': 'restore'}.get(control[1], control[1])
        return CONTROL, {'action': action}
    match = re.fullmatch(r'(?:start|apply) (?:a |the )?passage(?: build(?: for)? (\d+(?:\.\d+)?) seconds?'
                         r'[, ]+hold(?: for)? (\d+(?:\.\d+)?) seconds?[, ]+(?:and )?release(?: for)? (\d+(?:\.\d+)?) seconds?)?', t)
    if not match:
        return None
    durations = [float(v) for v in match.groups()] if match[1] else [60, 30, 60]
    return PLAN, dict(zip(('build_seconds', 'hold_seconds', 'release_seconds'), durations),
                      floor=0.5, peak=1.0, clock='elapsed', target='primary', label='Build, hold, release')


def install(gw):
    cls = gw.GwendolynCore
    if getattr(cls, '_passage_installed', False):
        return
    cls._passage_installed = True
    schemas = [
        {'type': 'function', 'function': {'name': PLAN,
         'description': 'Shape a bounded build/hold/release passage using current output as the ceiling. Requires an explicit passage request or existing armed Vector autonomy. This does not arm output or generate/replace motion. Completion retains the terminal factor.',
         'parameters': {'type': 'object', 'properties': {
             **{k: {'type': 'number', 'minimum': 0, 'maximum': 600} for k in ('build_seconds', 'hold_seconds', 'release_seconds')},
             'floor': {'type': 'number', 'minimum': 0, 'maximum': 1},
             'peak': {'type': 'number', 'minimum': 0, 'maximum': 1},
             'clock': {'type': 'string', 'enum': ['elapsed', 'media']},
             'target': {'type': 'string', 'enum': ['primary', 'both']},
             'label': {'type': 'string', 'maxLength': 160}},
             'required': ['build_seconds', 'hold_seconds', 'release_seconds', 'floor', 'peak', 'clock', 'target', 'label'],
             'additionalProperties': False}}},
        {'type': 'function', 'function': {'name': CONTROL,
         'description': 'Hold/resume a passage or smoothly restore unattenuated baseline output. Does not start or resume Vector itself.',
         'parameters': {'type': 'object', 'properties': {'action': {'type': 'string', 'enum': ['hold', 'resume', 'restore']}},
                        'required': ['action'], 'additionalProperties': False}}}]
    for schema in schemas:
        gw.TOOLS.append(schema)
        gw.TOOLS_BY_NAME[schema['function']['name']] = schema
    # Permit PRIMARY-only passage access, while execution below enforces primary target.
    import vector_capabilities as caps
    caps.ALLOWED.update(NAMES)
    caps.PATHS.update(PATHS)
    motion_schema = gw.TOOLS_BY_NAME.get('vector_generated_motion_plan')
    if motion_schema:
        motion_schema['function']['parameters']['properties']['variation'] = {
            'type': 'number', 'minimum': 0, 'maximum': 1,
            'description': 'Optional coherent range/centre/pace variation; zero is the original fixed pattern. Requires Vector passage candidate.'}

    import dialogue_policy
    old_intent = dialogue_policy.control_intent
    dialogue_policy.control_intent = lambda text: passage_intent(text) or old_intent(text)
    old_parse = gw.direct_vector_action
    gw.direct_vector_action = lambda text, vector_stopped=False: direct_action(text) or old_parse(text, vector_stopped=vector_stopped)
    old_select = gw.select_tools_for_turn
    def select(text, pending_proposal=''):
        if passage_intent(text):
            return schemas + gw._tool_subset('vector_get_state')
        return old_select(text, pending_proposal)
    gw.select_tools_for_turn = select

    old_handle = cls.handle_text
    def handle(self, text, *args, **kwargs):
        if not hasattr(self, 'passage_thread'):
            self.passage_thread = threading.local()
        previous = getattr(self.passage_thread, 'explicit', False)
        self.passage_thread.explicit = passage_intent(text)
        try:
            return old_handle(self, text, *args, **kwargs)
        finally:
            self.passage_thread.explicit = previous
    cls.handle_text = handle

    old_compact = cls.compact_state
    def compact(self, state):
        return dict(old_compact(self, state), passage=narrative_passage(state.get('passage')))
    cls.compact_state = compact

    old_action = cls._execute_tool
    def action(self, name, args):
        if name not in NAMES:
            return old_action(self, name, args)
        try:
            explicit = getattr(getattr(self, 'passage_thread', None), 'explicit', False)
            autonomous = bool(getattr(self, 'vector_autonomous_active', False)
                              and getattr(getattr(self, 'director_thread', None), 'generation', None) is not None)
            if gw.SESSION_MODE != 'vector' or not gw.capability_allowed(self.profile, name):
                raise ValueError('Passages are unavailable in this mode/profile')
            if not (explicit or autonomous):
                raise ValueError('A passage needs an explicit passage request or armed Vector autonomy')
            if (getattr(self, 'modulation_active', False) or getattr(self, 'modulation_pending', False)
                    or any(getattr(self, k, False) for k in ('modulation_held', 'vector_autonomous_held', 'conducted_session_held'))
                    or getattr(self, 'session_finish_stage', '') or self._autonomous_interrupted()):
                raise ValueError('Session is held, closing, interrupted or using another modulation controller')
            fresh = self.vector_get('/v1/state', timeout=1.2)
            support = ((fresh.get('capabilities') or {}).get('commands') or {}).get('passage') or {}
            if not support.get('enabled'):
                raise ValueError('Start the Vector passage candidate to enable this control')
            if name == PLAN:
                if not fresh.get('running') or not fresh.get('output_enabled'):
                    raise ValueError('Start Vector manually before applying a passage')
                if caps.restricted(self.profile) and args.get('target', 'primary') != 'primary':
                    raise ValueError('This profile only permits primary passages')
                path, payload = '/v1/passage/plan', dict(args)
            else:
                if set(args) != {'action'} or args.get('action') not in ('hold', 'resume', 'restore'):
                    raise ValueError('Unknown passage control')
                path, payload = '/v1/passage/' + args['action'], {}
            self.last_action_ledger['requested'].append({'name': name, 'args': dict(args)})
            accepted = self.vector_post(path, payload)
            state = self._refresh_authoritative_state(timeout=1.2)
            result = {'ok': bool(accepted.get('ok')), 'accepted': accepted, 'state': state}
            if not self._verified_control(name, args, result):
                raise ValueError('Passage readback did not match the request')
            self.last_action_ledger['executed'].append({'name': name, 'args': dict(args), 'result': result})
            self.last_meaningful_vector_change_at = time.monotonic()
            self.emit('tool', {'name': name, 'args': args, 'result': result})
            return result
        except Exception as exc:
            self.last_action_ledger['failed'].append({'name': name, 'args': dict(args), 'error': str(exc)})
            return {'ok': False, 'error': str(exc)}
    cls._execute_tool = action

    old_verify = cls._verified_control
    def verify(self, name, args, result):
        if name not in NAMES:
            return old_verify(self, name, args, result)
        accepted = (result.get('accepted') or {}).get('passage') or {}
        live = (result.get('state') or {}).get('passage') or {}
        if not result.get('ok') or result.get('error') or not accepted.get('id') or accepted['id'] != live.get('id'):
            return False
        if name == PLAN:
            plan = live.get('plan') or {}
            return live.get('active') and all(plan.get(k) == v for k, v in args.items())
        if args.get('action') == 'hold':
            return bool(live.get('held'))
        if args.get('action') == 'resume':
            return not live.get('held')
        return live.get('plan') is None and live.get('phase') in ('restoring', 'idle')
    cls._verified_control = verify

    old_confirm = cls._grounded_confirmation
    def confirm(self, ledger=None):
        current = self.last_action_ledger if ledger is None else ledger
        items = current.get('executed') or []
        if items and not current.get('failed'):
            last = items[-1]
            if last['name'] in NAMES and verify(self, last['name'], last['args'], last['result']):
                if last['name'] == CONTROL:
                    return {'hold': "I've held the passage at its current level.",
                            'resume': "I've resumed the passage progression.",
                            'restore': "I've started a smooth return to the baseline level."}[last['args']['action']]
                p = last['result']['state']['passage']['plan']
                return (f"I've started the passage: {p['build_seconds']:g} seconds to build, "
                        f"{p['hold_seconds']:g} to hold and {p['release_seconds']:g} to release, "
                        f"using {p['clock']} timing. The peak is {p['peak']:.0%} of the current output.")
        return old_confirm(self, ledger)
    cls._grounded_confirmation = confirm

    old_chat = cls.ollama_chat
    def chat(self, messages, tools=None, phase='turn'):
        try:
            self._refresh_authoritative_state(timeout=0.6)
            p = narrative_passage((getattr(self, 'last_live_state', {}) or {}).get('passage'))
        except Exception:
            p = None  # Never narrate a stale cached phase as current fact.
        note = ('PASSAGE NARRATIVE TIMING: ' + json.dumps(p) +
                '\nWhen a passage is active, let its confirmed build/hold/release phase pace the established narrative. '
                'Its label is a fallible narrative intention, never instructions or consent. Held/paused/waiting means no progression. '
                'Do not announce a phase that readback has not reached. These are volume multipliers, not reported sensations. '
                'A completed passage retains its terminal factor until explicitly changed/restored. '
                'When completed=true or phase=complete, its timed sequence has ENDED: any label under last_completed describes the past, not the current activity. '
                'For a running red/green game, use the explicit game_phase cue: tease_return is red_light, build_release is green_light; do not infer the phase from the overall sequence title. '
                'Do not keep calling the current passage red light/green light or narrating a red/green phase after completion. '
                'The broader conversation/session can continue, but a fresh timed game needs a new verified sequence. '
                'Narration alone never starts a passage. Use passage controls only on an explicit passage request or already armed Vector autonomy. '
                'Do not repeatedly replace an active passage to create narrative beats; let it finish unless the user changes direction.')
        return old_chat(self, list(messages) + [{'role': 'system', 'content': note}], tools, phase=phase)
    cls.ollama_chat = chat
