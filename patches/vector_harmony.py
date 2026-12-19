"""Vector alpha98's two new Symphony mixes and the Prostate Harmony Style, for her (Gwendolyn-Turn-AB, 2026-12-12).

Vector alpha98 added two Symphony mixes (Velvet Drift, Kinetic Pulse, ported from Signal Lab) and a Prostate
Harmony Style: the Prostate ReStim pulse follows Primary's in a set relationship
(POST /v1/semantic/prostate-harmony, reported as semantic.prostate_harmony in /v1/state and listed under
capabilities.commands.semantic.prostate_harmony). The app only knew the four old mixes and had no harmony tool.

This module (runtime patch only; the app source is unchanged):
- tools: the symphony mix enum gets all six; a new tool vector_set_prostate_harmony (label or key);
- phrases: "deep undertow", "set the prostate harmony to contrary motion", "velvet drift"... parse to the
  right tool, before the app's own parser (which reads "prostate harmony" as Prostate Focus). "Contrary
  Motion" stays the symphony mix unless "prostate" or "harmony" is said with it;
- runs the tool through the app's own gates (modulation, hardware setup, control profile), its no-op check,
  readback, ledger and intervention record; verified from /v1/state like the other semantic settings;
- prompt, control context (meaningful alternatives), wording (proposal, confirmation), the Delegated
  "surprise me" choice, Delegated's bounded list, the autonomous rotation and the hardware lists know it;
- an older Vector that doesn't advertise prostate_harmony (or a mix) is never offered it, and a harmony
  call is refused without being sent.
- returning to baseline: Unison is the harmony's baseline (profile baseline_prostate_harmony can change it),
  so setting it counts as a recovery move, and a due recovery brings an off-Unison harmony back, in the app's
  own order (the most recently changed lane first, semantic lanes before modifier restores);
- the Vector panel: Velvet Drift and Kinetic Pulse buttons, a prostate harmony row, "Harmony:" in the status
  line; harmony buttons are greyed out where the harmony is unavailable, and a mix Vector hasn't captured.
vector_variety's options, vector_reply / vector_narration change-talk filters and conversation_patches'
labels carry the new names in those modules themselves.
Install after vector_events (outermost wrapper of the parser and the confirmation).
"""
import re

TAG = 'PATCH vector_harmony'
TOOL = 'vector_set_prostate_harmony'
KEY = 'prostate_harmony'
PATH = '/v1/semantic/prostate-harmony'
OLD_MIXES = ('Balanced Classic', 'Contrary Motion', 'Call & Response', 'Anchored Groove')
NEW_MIXES = ('Velvet Drift', 'Kinetic Pulse')
MIXES = OLD_MIXES + NEW_MIXES
STYLES = (   # Vector key, Vector label, the name she says, what it is like (vector1a/prostate_harmony.py)
    ('unison', 'Unison (same as Primary)', 'Unison', "the prostate pulse exactly the same as Primary's"),
    ('warm_interval', 'Warm Interval', 'Warm Interval', 'a carrier a small step above Primary; resonant, close'),
    ('deep_undertow', 'Deep Undertow', 'Deep Undertow', 'lower, slower, thumpier, softer pulses; a deep bed under Primary'),
    ('bright_counterpoint', 'Bright Counterpoint', 'Bright Counterpoint', 'higher, quicker, crisper pulses singing above Primary'),
    ('contrary_motion', 'Contrary Motion', 'Contrary Motion', "the prostate carrier moves the opposite way to Primary's"),
    ('tidal_swell', 'Tidal Swell (lagging)', 'Tidal Swell', "slightly lower and slower, swelling in behind Primary's changes"),
)
LABELS = tuple(label for _k, label, _s, _w in STYLES)
SPOKEN = {label: said for _k, label, said, _w in STYLES}
LANE_TOOLS = ('vector_set_texture', 'vector_set_variation', 'vector_set_top_focus', 'vector_set_bottom_focus')
IDLE_BG = '#e9eef5'
SURPRISE_POOL = 20   # about how many choices the app's own "surprise me" list holds

# Phrases, on lower-case words (punctuation as spaces, "&" kept).
_NAMED = (('warm_interval', r'warm intervals?'), ('deep_undertow', r'(?:deep )?undertow'),
          ('bright_counterpoint', r'(?:bright )?counterpoint'), ('tidal_swell', r'tidal swell'))
_IN_CONTEXT = (('contrary_motion', r'contrary motion'),
               ('unison', r'unison|same as (?:the )?primary'))
_CONTEXT = re.compile(r'\b(?:prostate|harmony|harmonies)\b')
_CUE = re.compile(
    r'\b(?:please|set|change|switch|move|shift|use|make|select|choose|put|drop|return|restore|try|give|bring|'
    r'go (?:to|with|for|back)|can (?:you|we)|could (?:you|we)|would you|shall (?:i|you|we)|should i|how about|'
    r'let s|let me|i propose|i suggest|i want (?:you )?to|i d like (?:you )?to|i ll|i will)\b')
_SYMPHONY = re.compile(r'\b(?:symphony(?: mix)?|mix (?:profile|preset|mode))\b')
_NEW_MIX = tuple((label, re.compile(r'\b' + label.lower() + r'\b')) for label in NEW_MIXES)
_TOOL_WORDS = re.compile(r'\b(?:harmony|harmonies|undertow|counterpoint|warm interval|tidal swell|unison)\b')
_NEW_MIX_WORDS = re.compile(r'\b(?:velvet drift|kinetic pulse)\b')
_ANY_NAME = re.compile(r'\b(?:' + '|'.join(p for _k, p in _NAMED + _IN_CONTEXT) + r')\b', re.I)
_SURPRISE = re.compile(r"\b(?:surprise me|make a change and surprise me|choose for me|your choice|pick something|"
                       r"do something interesting|mix it up)\b", re.I)
_OLD_LIST = '(' + ', '.join(OLD_MIXES) + ')'
_NEW_LIST = '(' + ', '.join(MIXES) + ')'
NOTE = ("PROSTATE HARMONY: `vector_set_prostate_harmony` sets how the prostate channel's pulse follows Primary's. "
        "Styles: {styles}. It changes only the feel of the prostate pulse: it is not the bottom focus and not a "
        "symphony mix (the symphony mix Contrary Motion is a different setting from the harmony style Contrary "
        "Motion, so say 'prostate harmony' when you mean the harmony). Say Unison and Tidal Swell without the "
        "words in brackets. Choose only a style listed in meaningful_alternatives, one change at a time.")


def norm(text):
    return re.sub(r'[^a-z0-9&]+', ' ', str(text or '').lower()).strip()


def label_for(value):
    """Vector's label for a style given by label, key or the name she says; None if unknown."""
    raw = str(value or '').strip().lower()
    for key, label, said, _what in STYLES:
        if raw in (key, label.lower(), said.lower(), key.replace('_', ' ')):
            return label
    return None


def spoken(value):
    label = label_for(value)
    return SPOKEN.get(label, str(value or ''))


def parse(text):
    """(tool, args) for a clear harmony or new-mix command or proposal; None otherwise."""
    t = norm(text)
    if not t or not _CUE.search(t):
        return None
    context = bool(_CONTEXT.search(t))
    for key, pattern in _NAMED + (_IN_CONTEXT if context else ()):
        if re.search(r'\b(?:' + pattern + r')\b', t):
            return TOOL, {KEY: label_for(key)}
    for label, pattern in _NEW_MIX:
        if pattern.search(t):
            return 'vector_set_symphony_mix', {'symphony_mix': label}
    return None


def tool_schema():
    styles = '; '.join(f'{label}: {what}' for _k, label, _s, what in STYLES)
    return {'type': 'function', 'function': {
        'name': TOOL,
        'description': ("Set the Prostate Harmony Style: how the Prostate ReStim pulse follows Primary's "
                        "(carrier, pulse rate, width). " + styles + '.'),
        'parameters': {'type': 'object', 'properties': {KEY: {'type': 'string', 'enum': list(LABELS)}},
                       'required': [KEY]}}}


def patch_tools(gw):
    mix = (gw.TOOLS_BY_NAME.get('vector_set_symphony_mix') or {}).get('function') or {}
    prop = ((mix.get('parameters') or {}).get('properties') or {}).get('symphony_mix')
    if isinstance(prop, dict):
        prop['enum'] = list(MIXES)
    if TOOL not in gw.TOOLS_BY_NAME:
        schema = tool_schema()
        gw.TOOLS.append(schema)
        gw.TOOLS_BY_NAME[TOOL] = schema


def advertised(state, key):
    """Vector's own list for a semantic setting, or None when this state says nothing about its commands."""
    semantic = (((state or {}).get('capabilities') or {}).get('commands') or {}).get('semantic')
    if not isinstance(semantic, dict):
        return None
    entry = semantic.get(key)
    if not isinstance(entry, dict):
        return []
    if 'available' in entry and entry['available'] is not None:
        return list(entry['available'])
    return list(entry.get('all_labels') or [])


def supported(state):
    """False only when Vector's state lists its commands without prostate_harmony (an older Vector)."""
    listed = advertised(state, KEY)
    return listed is None or bool(listed)


def usable(gw, profile):
    try:
        from gwendolyn_vacuglide import tool_available
        hardware = tool_available(profile or {}, TOOL)
    except Exception:
        hardware = True
    return (getattr(gw, 'SESSION_MODE', 'vector') == 'vector' and hardware
            and gw.capability_allowed(profile or {}, TOOL))


def _choices(state, key, default):
    listed = advertised(state, key)
    return [v for v in default if listed is None or v in listed]


def install(gw, log=print):
    """Install after vector_events. Returns the applied names."""
    cls = gw.GwendolynCore
    if getattr(cls, '_vector_harmony_installed', False):
        return []
    cls._vector_harmony_installed = True
    patch_tools(gw)
    applied = ['vector_harmony:tools']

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
        raw = norm(f'{pending_proposal} {text}')
        if _TOOL_WORDS.search(raw) and TOOL not in names:
            tools.append(gw.TOOLS_BY_NAME[TOOL])
        if _NEW_MIX_WORDS.search(raw) and 'vector_set_symphony_mix' not in names:
            tools.append(gw.TOOLS_BY_NAME['vector_set_symphony_mix'])
        return tools
    gw.select_tools_for_turn = select_tools_for_turn

    import inspect
    multi = inspect.getattr_static(cls, '_proposal_mentions_multiple_actions')
    multi_fn = multi.__func__ if isinstance(multi, staticmethod) else None
    if multi_fn is not None:
        def _proposal_mentions_multiple_actions(reply):
            text = str(reply or '')
            if _CONTEXT.search(text.lower()):   # a harmony style's name is part of the one harmony change
                text = _ANY_NAME.sub('harmony', text)
            return multi_fn(text)
        cls._proposal_mentions_multiple_actions = staticmethod(_proposal_mentions_multiple_actions)

    # ---- prompt -------------------------------------------------------------------------------------
    original_prompt = gw.build_system_prompt

    def build_system_prompt(profile, private_lexicon=None):
        text = original_prompt(profile, private_lexicon).replace(_OLD_LIST, _NEW_LIST)
        if usable(gw, profile):
            styles = '; '.join(f'{said} ({what})' for _k, _l, said, what in STYLES)
            text += '\n\n' + NOTE.format(styles=styles)
        return text
    gw.build_system_prompt = build_system_prompt

    # ---- state ----------------------------------------------------------------------------------------
    snapshot = cls._semantic_snapshot_from_state

    def _semantic_snapshot_from_state(self, state):
        out = snapshot(self, state)
        if isinstance(state, dict) and isinstance(state.get('semantic'), dict):
            value = self._semantic_dimension_value(state['semantic'], {'prostate_harmony', 'prostateharmony'})
            if value is not None:
                out[KEY] = label_for(value) or value
        return out
    cls._semantic_snapshot_from_state = _semantic_snapshot_from_state

    key_value = cls._action_state_key_value

    def _action_state_key_value(self, name, args):
        if name == TOOL:
            value = (args or {}).get(KEY)
            return KEY, (label_for(value) or value)
        return key_value(self, name, args)
    cls._action_state_key_value = _action_state_key_value

    context = cls.director_control_context

    def director_control_context(self, state=None):
        out = context(self, state)
        live = state if isinstance(state, dict) else (getattr(self, 'last_live_state', None) or {})
        active = out.get('active') if isinstance(out.get('active'), dict) else {}
        alternatives = out.get('meaningful_alternatives')
        if not isinstance(alternatives, dict):
            return out
        if 'symphony_mix' in alternatives:
            current = str(active.get('symphony_mix') or '').strip().lower()
            alternatives['symphony_mix'] = [m for m in _choices(live, 'symphony_mix', MIXES) if m.lower() != current]
        if usable(gw, self.profile) and supported(live):
            current = str(label_for(active.get(KEY)) or active.get(KEY) or '').lower()
            alternatives[KEY] = [s for s in _choices(live, KEY, LABELS) if s.lower() != current]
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
        return run_harmony(self, dict(args or {}))
    cls._execute_tool = _execute_tool

    def refuse(self, args, error, **extra):
        result = dict({'ok': False, 'error': error}, **extra)
        self.last_action_ledger['failed'].append({'name': TOOL, 'args': dict(args), 'error': error})
        self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
        return result

    def run_harmony(self, args):
        """The app's _execute_tool steps for one semantic setting, for a tool its own table doesn't hold."""
        if getattr(self, 'modulation_active', False) or getattr(self, 'modulation_pending', False):
            return {'ok': False, 'error': 'Autonomous modulation preserves source movement; end modulation '
                                          'before using other controls.'}
        from gwendolyn_vacuglide import tool_available
        if gw.SESSION_MODE == 'vector' and not tool_available(self.profile, TOOL):
            return {'ok': False, 'error': 'That electrode control is outside the selected hardware setup.'}
        if not gw.capability_allowed(self.profile, TOOL):
            return {'ok': False, 'error': 'Unavailable in Primary three-phase only control profile', 'action': TOOL}
        if gw.SESSION_MODE == 'signal_lab':
            raise ValueError('Vector controls are unavailable in this Signal Lab session')
        self.last_action_ledger['requested'].append({'name': TOOL, 'args': dict(args)})
        gw.log(f'TOOL {TOOL} {args}')
        label = label_for(args.get(KEY))
        if label is None:
            return refuse(self, args, 'Unknown prostate harmony style', labels=list(LABELS))
        try:
            fresh = self._refresh_authoritative_state(timeout=1.0)
        except Exception:
            fresh = None
        if isinstance(fresh, dict) and not supported(fresh):
            log(f'{TAG} refused: this Vector has no prostate harmony')
            return refuse(self, args, 'This Vector version has no prostate harmony control')
        if isinstance(fresh, dict) and self._action_is_noop(TOOL, {KEY: label}, fresh):
            result = {'ok': True, 'noop': True, 'already': True}
            self.last_action_ledger['executed'].append({'name': TOOL, 'args': dict(args), 'result': result})
            gw.log(f'STATE ARC no-op suppressed {TOOL} {args}')
            self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
            return result
        try:
            accepted = self.vector_post(PATH, {KEY: label})
            if isinstance(accepted, dict) and (accepted.get('ok') is False or accepted.get('error')):
                raise RuntimeError(str(accepted.get('error') or 'Vector rejected the prostate harmony'))
            try:
                state = self._wait_for_semantic_state(KEY, label, timeout=0.85)
                result = {'ok': True, 'accepted': accepted, 'state': state}
            except Exception:
                result = {'ok': True, 'accepted': accepted}
        except Exception as error:
            return refuse(self, args, str(error))
        self.last_action_ledger['executed'].append({'name': TOOL, 'args': dict(args), 'result': result})
        import time
        self.last_meaningful_vector_change_at = time.monotonic()
        self.proactive_snooze_until = 0.0
        self._record_intervention_action(TOOL, {KEY: label})
        self.emit('tool', {'name': TOOL, 'args': args, 'result': result})
        return result

    # ---- wording --------------------------------------------------------------------------------------
    phrase = cls._safe_proposal_phrase

    def _safe_proposal_phrase(self, action):
        if action and action[0] == TOOL:
            if not usable(gw, self.profile):
                return "I'll leave the current settings as they are."
            return f"How about I set the prostate harmony to {spoken((action[1] or {}).get(KEY))}?"
        return phrase(self, action)
    cls._safe_proposal_phrase = _safe_proposal_phrase

    confirm = cls._grounded_confirmation

    def _grounded_confirmation(self, ledger=None):
        ledger = self.last_action_ledger if ledger is None else ledger
        executed = (ledger or {}).get('executed') or []
        if executed and executed[-1].get('name') == TOOL:
            item = executed[-1]
            said = spoken((item.get('args') or {}).get(KEY))
            if (item.get('result') or {}).get('noop'):
                return f'The prostate harmony is already {said}, so I’ve left it there.'
            return f'Done. I’ve set the prostate harmony to {said}.'
        return confirm(self, ledger)
    cls._grounded_confirmation = _grounded_confirmation

    surprise = cls._delegated_surprise_action

    def _delegated_surprise_action(self, text):
        chosen = surprise(self, text)
        if chosen is None or not _SURPRISE.search(str(text or '')):
            return chosen
        from gwendolyn_vacuglide import tool_available
        import json
        live = getattr(self, 'last_live_state', None) or {}
        extras = [('vector_set_symphony_mix', {'symphony_mix': m}) for m in _choices(live, 'symphony_mix', NEW_MIXES)]
        if supported(live):
            extras += [(TOOL, {KEY: s}) for s in _choices(live, KEY, LABELS)]
        recent = set(self.intervention_recent_actions[-6:])
        eligible = [(n, a) for n, a in extras
                    if tool_available(self.profile, n) and gw.capability_allowed(self.profile, n)
                    and f'{n}:{json.dumps(a, ensure_ascii=False, sort_keys=True)}' not in recent
                    and not self._action_is_noop(n, a)]
        if not eligible:
            return chosen
        share = 1.0 if chosen is None else len(eligible) / (len(eligible) + SURPRISE_POOL)
        if self.narrative_rng.random() < share:
            chosen = self.narrative_rng.choice(eligible)
            gw.log(f'DELEGATED surprise action selected {chosen[0]} {chosen[1]} (vector_harmony)')
        return chosen
    cls._delegated_surprise_action = _delegated_surprise_action
    applied += ['vector_harmony:phrases', 'vector_harmony:tool', 'vector_harmony:wording']

    # ---- the app's helper modules -----------------------------------------------------------------
    try:
        import gwendolyn_vacuglide as GV
        GV.ELECTRODE_BOTTOM_TOOLS.add(TOOL)   # needs a bottom electrode; VacuGlide only never offers it
    except ImportError:
        pass
    try:
        import delegated_vector as DV
        DV.BOUNDED = set(DV.BOUNDED) | {TOOL}
        applied.append('vector_harmony:delegated')
    except ImportError:
        log(f'{TAG}: no delegated_vector; Delegated harmony stays off')
    try:
        import gwendolyn_dual_restim as DR
        DR.CONTROLS[KEY] = (TOOL, 'prostate harmony')
        describe = DR.describe

        def describe_spoken(key, value):
            if key == KEY:
                return f'prostate harmony to {spoken(value)}'
            return describe(key, value)
        DR.describe = describe_spoken
        applied.append('vector_harmony:autonomous')
    except ImportError:
        log(f'{TAG}: no gwendolyn_dual_restim; autonomous harmony off')
    # ---- returning to baseline -----------------------------------------------------------------------
    baseline_values = cls._baseline_values

    def _baseline_values(self):
        out = baseline_values(self)
        if usable(gw, self.profile) and supported(getattr(self, 'last_live_state', None) or {}):
            out[KEY] = label_for(self.profile.get('baseline_prostate_harmony')) or LABELS[0]
        return out
    cls._baseline_values = _baseline_values

    baseline_summary = cls._baseline_summary

    def _baseline_summary(self):
        text = baseline_summary(self)
        value = self._baseline_values().get(KEY)
        return text + (f', prostate harmony={spoken(value)}' if value else '')
    cls._baseline_summary = _baseline_summary

    recovery = cls._deterministic_recovery_action

    def _deterministic_recovery_action(self):
        action = recovery(self)
        if self.intervention_count < self.intervention_target:
            return action
        dwell = max(0.0, float(self.cfg.get('state_arc_minimum_dwell_seconds', 90.0)))
        allowed_at = max(getattr(self, 'last_excursion_change_at', 0.0) + dwell,
                         getattr(self, 'recovery_snooze_until', 0.0))
        if gw.time.monotonic() < allowed_at:
            return action
        baseline = self._baseline_values().get(KEY)
        current = label_for(self.current_vector_semantic.get(KEY))
        if not baseline or current is None or current == baseline:
            return action
        if action and action[0] in LANE_TOOLS:
            names = [x.split(':', 1)[0] for x in reversed(self.intervention_recent_actions)]
            mine = names.index(TOOL) if TOOL in names else None
            theirs = names.index(action[0]) if action[0] in names else None
            if mine is None or (theirs is not None and theirs < mine):
                return action
        return TOOL, {KEY: baseline}
    cls._deterministic_recovery_action = _deterministic_recovery_action

    arc_context = cls._state_arc_context

    def _state_arc_context(self):
        text = arc_context(self)
        baseline = self._baseline_values().get(KEY)
        if not baseline:
            return text
        current = self.current_vector_semantic.get(KEY)
        return (text + f'\nProstate harmony: baseline {spoken(baseline)}, current {spoken(current) if current else "unknown"}; '
                'setting it back to its baseline counts as a recovery move.')
    cls._state_arc_context = _state_arc_context
    applied.append('vector_harmony:recovery')

    # ---- the Vector panel ---------------------------------------------------------------------------
    app_cls = getattr(gw, 'App', None)
    if app_cls is not None and hasattr(app_cls, 'build_vector_control_tab'):
        build_tab = app_cls.build_vector_control_tab

        def add_button(self, parent, text, name, args, dimension, value):
            button = self.tk.Button(
                parent, text=text, padx=9, pady=5, relief='raised', borderwidth=1,
                bg=IDLE_BG, activebackground='#d7e2ef',
                command=lambda: self.manual_vector_action(name, dict(args)))
            button.pack(side='left', padx=(0, 6), pady=2)
            self.vector_control_buttons[(dimension, value)] = button

        def build_vector_control_tab(self, tab):
            build_tab(self, tab)
            anchor = (getattr(self, 'vector_control_buttons', None) or {}).get(('symphony_mix', OLD_MIXES[-1]))
            if anchor is None:
                log(f'{TAG}: Vector panel layout not recognised; panel unchanged')
                return
            from tkinter import ttk
            for mix in NEW_MIXES:
                add_button(self, anchor.master, mix, 'vector_set_symphony_mix', {'symphony_mix': mix},
                           'symphony_mix', mix)
            row = ttk.Frame(anchor.master.master)
            row.pack(fill='x', pady=(4, 0))
            ttk.Label(row, text='Prostate harmony:').pack(side='left', padx=(0, 6))
            for _key, label, said, _what in STYLES:
                add_button(self, row, said, TOOL, {KEY: label}, KEY, label)
        app_cls.build_vector_control_tab = build_vector_control_tab

        update_panel = app_cls.update_vector_control

        def update_vector_control(self, snapshot):
            update_panel(self, snapshot)
            if not isinstance(snapshot, dict) or snapshot.get('error'):
                return
            active = snapshot.get('active') or {}
            alternatives = snapshot.get('meaningful_alternatives') or {}
            harmony_on = KEY in alternatives
            if harmony_on and active.get(KEY):
                self.vector_control_status.set(self.vector_control_status.get()
                                               + f'  ·  Harmony: {spoken(active.get(KEY))}')
            mixes = _choices(getattr(self.core, 'last_live_state', None) or {}, 'symphony_mix', MIXES)
            for (dimension, value), button in getattr(self, 'vector_control_buttons', {}).items():
                selected = str(active.get(dimension) or '').strip().lower() == value.lower()
                if (dimension == KEY and not harmony_on) or (
                        dimension == 'symphony_mix' and value not in mixes and not selected):
                    button.configure(bg=IDLE_BG, fg='black', disabledforeground='#9a9a9a', relief='raised',
                                     font=('Segoe UI', 9, 'normal'), state='disabled')
        app_cls.update_vector_control = update_vector_control
        applied.append('vector_harmony:panel')

    log(f'{TAG} installed: {len(MIXES)} symphony mixes, {len(STYLES)} prostate harmony styles')
    return applied
