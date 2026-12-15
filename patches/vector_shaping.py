"""Vector alpha101's incoming L0 shaping, for her (Gwendolyn-Turn-AB, 2026-12-14).

Vector smooths the live MFP stroke signal before it drives anything (POST /v1/semantic/l0-shaping, reported as
semantic.l0_shaping in /v1/state and listed under capabilities.commands.semantic.l0_shaping). Four modes:
as written (off), soft reversals, virtual inertia, adaptive (One-Euro); strength 0-100 % with
gentle 25 / medium 50 / strong 85. It only smooths movement and never raises a level.

This module (runtime patch only; the app source is unchanged):
- a tool, vector_set_l0_shaping (mode and/or strength), run through the app's gates (modulation, control
  profile), its own no-op check (mode and strength), the POST reply as readback, the ledger and the
  intervention record;
- phrases: "virtual inertia", "soften the reversals", "turn the stroke shaping off", "make the smoothing
  stronger"... with a command or proposal cue. Bare "smooth" stays the texture;
- prompt note, control context (active + meaningful alternatives), proposal and confirmation wording,
  Delegated's bounded list, the Vector panel (a "Stroke shaping:" row and "Shaping:" in the status line);
- allowed in the Primary three-phase only profile (it shapes the stroke signal, not an output);
- an older Vector that doesn't advertise l0_shaping is never offered it, and a call is refused unsent.
Not in the autonomous rotation, "surprise me" or recovery: it's a feel preference, changed when asked or
proposed. Install after vector_harmony.
"""
import re

TAG = 'PATCH vector_shaping'
TOOL = 'vector_set_l0_shaping'
KEY = 'l0_shaping'
PATH = '/v1/semantic/l0-shaping'
MODES = (   # Vector key, Vector label, the name she says, what it does
    ('as_written', 'As written', 'as written', 'off: the strokes exactly as the script sends them'),
    ('soft_reversals', 'Soft reversals', 'soft reversals', 'rounds sharp turnarounds into smooth curves; a few ms of delay'),
    ('virtual_inertia', 'Virtual inertia', 'virtual inertia', 'moves like a heavy physical stroker: takes out sudden spikes and jerks, keeps the full stroke'),
    ('adaptive', 'Adaptive (One-Euro)', 'adaptive smoothing', 'irons out jitter on slow strokes, stays sharp on fast ones'),
)
KEYS = tuple(k for k, _l, _s, _w in MODES)
LABEL = {k: label for k, label, _s, _w in MODES}
SPOKEN = {k: said for k, _l, said, _w in MODES}
STRENGTHS = {'gentle': 25, 'medium': 50, 'strong': 85}
IDLE_BG = '#e9eef5'

_CONTEXT = re.compile(r'\b(?:shaping|smoothing|inertia|reversals?|turnarounds?|one euro|jerk(?:y|iness)?|spik(?:es|y))\b')
_CUE = re.compile(
    r'\b(?:please|set|change|switch|move|shift|use|make|select|choose|put|drop|return|restore|try|give|bring|turn|'
    r'soften|smooth|go (?:to|with|for|back)|can (?:you|we)|could (?:you|we)|would you|shall (?:i|you|we)|should i|'
    r'how about|let s|let me|i propose|i suggest|i want (?:you )?to|i d like (?:you )?to|i ll|i will)\b')
_MODE_PHRASES = (
    ('as_written', r'(?:turn|switch|take) (?:the )?(?:stroke )?(?:shaping|smoothing) off|(?:shaping|smoothing) off|'
                   r'no (?:stroke )?(?:shaping|smoothing)|(?:shaping|smoothing) to as written|as written|raw strokes'),
    ('virtual_inertia', r'(?:virtual )?inertia'),
    ('soft_reversals', r'soft(?:en)?(?:ed|er)? (?:the )?(?:reversals|turnarounds)|soft reversals'),
    ('adaptive', r'adaptive(?: smoothing| shaping)?|one euro'),
)
_STRENGTH_PHRASES = (('gentle', r'gentle|gentler|light(?:er)?|subtle'), ('medium', r'medium|moderate'),
                     ('strong', r'strong(?:er)?|heav(?:y|ier)|more smoothing|firm(?:er)?'))
_TOOL_WORDS = re.compile(r'\b(?:stroke shaping|shaping|smoothing|inertia|soft reversals|one euro|jerky|spiky)\b')
NOTE = ("STROKE SHAPING: `vector_set_l0_shaping` smooths the incoming stroke signal (from the funscript player) "
        "before Vector uses it. Modes: {modes}. Strength: gentle, medium or strong. It changes only how smooth "
        "the movement feels and never makes anything stronger. It is not the texture (Smooth/Rough is the "
        "texture). Suggest it when he says strokes feel jerky, spiky or harsh at the turns. One change at a "
        "time; choose only from meaningful_alternatives.")


def norm(text):
    return re.sub(r'[^a-z0-9&]+', ' ', str(text or '').lower()).strip()


def key_for(value):
    """Vector's key for a mode given by key, label or the name she says; None if unknown."""
    raw = norm(value)
    if isinstance(value, dict):
        raw = norm(value.get('key') or value.get('mode'))
    for key, label, said, _what in MODES:
        if raw in (key.replace('_', ' '), norm(label), norm(said)):
            return key
    if raw in ('off', 'none', 'raw', 'adaptive', 'one euro', 'inertia'):
        return {'off': 'as_written', 'none': 'as_written', 'raw': 'as_written', 'adaptive': 'adaptive',
                'one euro': 'adaptive', 'inertia': 'virtual_inertia'}[raw]
    return None


def strength_name(percent):
    for name, value in STRENGTHS.items():
        if percent == value:
            return name
    return None


def describe(args):
    """'virtual inertia, strong' style wording for a tool call's args."""
    mode = key_for(args.get(KEY)) if args.get(KEY) is not None else None
    strength = args.get('strength')
    parts = [SPOKEN[mode]] if mode else []
    if strength in STRENGTHS:
        parts.append(f'{strength} ({STRENGTHS[strength]}%)' if mode else f'{strength}')
    return ', '.join(parts)


def parse(text):
    """(tool, args) for a clear shaping command or proposal; None otherwise."""
    t = norm(text)
    if not t or not _CUE.search(t) or not _CONTEXT.search(t):
        return None
    args = {}
    for key, pattern in _MODE_PHRASES:
        if re.search(r'\b(?:' + pattern + r')\b', t):
            args[KEY] = key
            break
    for name, pattern in _STRENGTH_PHRASES:
        if re.search(r'\b(?:' + pattern + r')\b', t):
            args['strength'] = name
            break
    if args.get(KEY) == 'as_written':
        args.pop('strength', None)
    return (TOOL, args) if args else None


def tool_schema():
    modes = '; '.join(f'{key}: {what}' for key, _l, _s, what in MODES)
    return {'type': 'function', 'function': {
        'name': TOOL,
        'description': ('Set incoming stroke (L0) shaping: smooths the funscript movement before Vector uses it. '
                        'Never raises intensity. ' + modes + '. Send l0_shaping, strength, or both.'),
        'parameters': {'type': 'object', 'properties': {
            KEY: {'type': 'string', 'enum': list(KEYS)},
            'strength': {'type': 'string', 'enum': list(STRENGTHS)}}}}}


def live_entry(state):
    """Vector's reported shaping ({key, strength_percent, ...}) or None."""
    semantic = (state or {}).get('semantic') if isinstance(state, dict) else None
    entry = (semantic or {}).get(KEY) if isinstance(semantic, dict) else None
    return entry if isinstance(entry, dict) and entry.get('key') in KEYS else None


def supported(state):
    """False only when Vector's state lists its semantic commands without l0_shaping (an older Vector)."""
    semantic = (((state or {}).get('capabilities') or {}).get('commands') or {}).get('semantic')
    if not isinstance(semantic, dict):
        return True
    return isinstance(semantic.get(KEY), dict)


def usable(gw, profile):
    return getattr(gw, 'SESSION_MODE', 'vector') == 'vector' and gw.capability_allowed(profile or {}, TOOL)


def install(gw, log=print):
    """Install after vector_harmony. Returns the applied names."""
    cls = gw.GwendolynCore
    if getattr(cls, '_vector_shaping_installed', False):
        return []
    cls._vector_shaping_installed = True
    if TOOL not in gw.TOOLS_BY_NAME:
        schema = tool_schema()
        gw.TOOLS.append(schema)
        gw.TOOLS_BY_NAME[TOOL] = schema
    applied = ['vector_shaping:tools']
    try:   # it shapes the stroke signal, not an output: fine in Primary three-phase only
        import vector_capabilities as VC
        VC.ALLOWED.add(TOOL)
        VC.PATHS.add(PATH)
    except ImportError:
        pass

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
            text += '\n\n' + NOTE.format(modes='; '.join(f'{said} ({what})' for _k, _l, said, what in MODES))
        return text
    gw.build_system_prompt = build_system_prompt

    # ---- state ----------------------------------------------------------------------------------------
    snapshot = cls._semantic_snapshot_from_state

    def _semantic_snapshot_from_state(self, state):
        out = snapshot(self, state)
        entry = live_entry(state)
        if entry:
            out[KEY] = LABEL[entry['key']]
        return out
    cls._semantic_snapshot_from_state = _semantic_snapshot_from_state

    key_value = cls._action_state_key_value

    def _action_state_key_value(self, name, args):
        if name == TOOL:
            mode = key_for((args or {}).get(KEY))
            return (KEY, LABEL[mode]) if mode and not (args or {}).get('strength') else (None, None)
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
            active[KEY] = LABEL[entry['key']]
            active['l0_shaping_strength_percent'] = entry.get('strength_percent')
            alternatives[KEY] = [LABEL[k] for k in KEYS if k != entry['key']]
        else:
            alternatives.pop(KEY, None)
            active.pop(KEY, None)
        return out
    cls.director_control_context = director_control_context

    # ---- the tool -----------------------------------------------------------------------------------
    execute = cls._execute_tool

    def _execute_tool(self, name, args):
        if name != TOOL:
            return execute(self, name, args)
        return run_shaping(self, dict(args or {}))
    cls._execute_tool = _execute_tool

    def refuse(self, args, error, **extra):
        result = dict({'ok': False, 'error': error}, **extra)
        self.last_action_ledger['failed'].append({'name': TOOL, 'args': dict(args), 'error': error})
        self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
        return result

    def run_shaping(self, args):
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
        if args.get(KEY) is not None:
            mode = key_for(args.get(KEY))
            if mode is None:
                return refuse(self, args, 'Unknown stroke shaping mode', modes=list(KEYS))
            payload[KEY] = mode
        if args.get('strength') is not None:
            strength = str(args.get('strength')).strip().lower()
            if strength not in STRENGTHS:
                return refuse(self, args, 'Strength must be gentle, medium or strong')
            payload['strength'] = strength
        if not payload:
            return refuse(self, args, 'Say a shaping mode, a strength, or both')
        try:
            fresh = self._refresh_authoritative_state(timeout=1.0)
        except Exception:
            fresh = None
        if isinstance(fresh, dict) and not supported(fresh):
            log(f'{TAG} refused: this Vector has no stroke shaping')
            return refuse(self, args, 'This Vector version has no stroke shaping control')
        entry = live_entry(fresh)
        if entry and payload.get(KEY, entry['key']) == entry['key'] and (
                'strength' not in payload or STRENGTHS[payload['strength']] == entry.get('strength_percent')):
            result = {'ok': True, 'noop': True, 'already': True}
            self.last_action_ledger['executed'].append({'name': TOOL, 'args': dict(args), 'result': result})
            gw.log(f'STATE ARC no-op suppressed {TOOL} {args}')
            self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
            return result
        try:
            accepted = self.vector_post(PATH, payload)
            if not isinstance(accepted, dict) or accepted.get('ok') is False or accepted.get('error'):
                raise RuntimeError(str((accepted or {}).get('error') or 'Vector rejected the stroke shaping'))
            reported = accepted.get(KEY) if isinstance(accepted.get(KEY), dict) else {}
            if KEY in payload and reported.get('key') not in (None, payload[KEY]):
                raise RuntimeError('Vector reported a different shaping mode')
            result = {'ok': True, 'accepted': accepted}
        except Exception as error:
            return refuse(self, args, str(error))
        if reported.get('key') in KEYS:
            self.current_vector_semantic[KEY] = LABEL[reported['key']]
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
            if key_for(args.get(KEY)) == 'as_written':
                return 'How about I turn the stroke shaping off, so you feel the strokes exactly as written?'
            if args.get(KEY) is None:
                return f"How about I make the stroke shaping {args.get('strength')}?"
            return f'How about I set the stroke shaping to {describe(args)}?'
        return phrase(self, action)
    cls._safe_proposal_phrase = _safe_proposal_phrase

    confirm = cls._grounded_confirmation

    def _grounded_confirmation(self, ledger=None):
        ledger = self.last_action_ledger if ledger is None else ledger
        executed = (ledger or {}).get('executed') or []
        if executed and executed[-1].get('name') == TOOL:
            item = executed[-1]
            args = item.get('args') or {}
            said = describe(args)
            if (item.get('result') or {}).get('noop'):
                return f'The stroke shaping is already {said}, so I’ve left it there.'
            if key_for(args.get(KEY)) == 'as_written':
                return 'Done. The stroke shaping is off: you’re feeling the strokes exactly as written.'
            if args.get(KEY) is None:
                return f'Done. I’ve made the stroke shaping {said}.'
            return f'Done. I’ve set the stroke shaping to {said}.'
        return confirm(self, ledger)
    cls._grounded_confirmation = _grounded_confirmation
    applied += ['vector_shaping:phrases', 'vector_shaping:tool', 'vector_shaping:wording']

    try:
        import delegated_vector as DV
        DV.BOUNDED = set(DV.BOUNDED) | {TOOL}
        applied.append('vector_shaping:delegated')
    except ImportError:
        log(f'{TAG}: no delegated_vector; Delegated shaping stays off')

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
            ttk.Label(row, text='Stroke shaping:').pack(side='left', padx=(0, 6))
            for key, label, _said, _what in MODES:
                button = self.tk.Button(
                    row, text=label.split(' (')[0], padx=9, pady=5, relief='raised', borderwidth=1,
                    bg=IDLE_BG, activebackground='#d7e2ef',
                    command=lambda k=key: self.manual_vector_action(TOOL, {KEY: k}))
                button.pack(side='left', padx=(0, 6), pady=2)
                self.vector_control_buttons[(KEY, label)] = button
        app_cls.build_vector_control_tab = build_vector_control_tab

        update_panel = app_cls.update_vector_control

        def update_vector_control(self, snapshot):
            update_panel(self, snapshot)
            if not isinstance(snapshot, dict) or snapshot.get('error'):
                return
            active = snapshot.get('active') or {}
            on = KEY in (snapshot.get('meaningful_alternatives') or {})
            if on and active.get(KEY):
                percent = active.get('l0_shaping_strength_percent')
                extra = '' if active[KEY] == LABEL['as_written'] or percent is None else f' {percent}%'
                self.vector_control_status.set(self.vector_control_status.get()
                                               + f'  ·  Shaping: {active[KEY].split(" (")[0]}{extra}')
            if not on:
                for (dimension, _value), button in getattr(self, 'vector_control_buttons', {}).items():
                    if dimension == KEY:
                        button.configure(bg=IDLE_BG, fg='black', disabledforeground='#9a9a9a', relief='raised',
                                         font=('Segoe UI', 9, 'normal'), state='disabled')
        app_cls.update_vector_control = update_vector_control
        applied.append('vector_shaping:panel')

    log(f'{TAG} installed: {len(MODES)} stroke shaping modes')
    return applied
