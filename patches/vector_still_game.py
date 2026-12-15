"""vector_still_game (2026-12-04): the hold-still game with the DG-Lab Pawprints, in Vector + Omni.

Design: Gwendolyn-Turn-AB/docs/2026-12-04-hold-still-game-design.md (approved by the user 2026-12-04).
She tells him to keep still; Vector's Pawprints movement level (/v1/state -> pawprints) says whether he
managed it. A slip or a successful hold earns what the user chose in the settings: words only, or one
step up or down inside the "Gwendolyn level +/-15%" band. A step is announced through level_overlay's own
cue path (vector_band's LO.announce): her words and the level agree, the level moves only after her line
has played, and Stop / a stale epoch cancel it. Stop, mercy and "stop the game" end a round first.

Install after vector_motion (gwendolyn_entry.py: install_vector_still_game(gw, gw.log)).
Settings: still_game_start / _slip / _success / _step / _hold / _strict (Session Features panel, attach()).
Logs carry tags only, never her words.

2026-12-05: while the session is closing or winding down (level_overlay.closing_reason) a running round
ends quietly with no step and no line, she offers none, and a request gets CLOSING. Rounds come back
by themselves once a new session is running."""
import random
import re
import threading
import time

import vector_band
import vector_narration
import vector_motion as VM
import vector_voice   # 2026-12-05: offered rounds wait for the shared floor

SN = vector_narration.SN

# ---- settings ---------------------------------------------------------------------------------------
CHOICES = {
    'start': ('off', 'ask', 'ask_or_offer', 'offer'),
    'slip': ('words', 'up', 'down'),
    'success': ('words', 'up', 'down'),
    'hold': ('varied_short', 'fixed_30', 'varied_long'),
    'strict': ('moving', 'shifting'),
}
STEPS = (5.0, 10.0, 15.0)
DEFAULTS = {'start': 'ask_or_offer', 'slip': 'words', 'success': 'words', 'step': 5.0,
            'hold': 'varied_short', 'strict': 'moving'}
LABELS = {
    'start': {'off': 'Off', 'ask': 'Only when he asks', 'ask_or_offer': 'He asks or she offers',
              'offer': 'Only her choice'},
    'slip': {'words': 'Words only', 'up': 'Step up', 'down': 'Step down'},
    'success': {'words': 'Words only', 'up': 'Step up', 'down': 'Step down'},
    'step': {5.0: '5 %', 10.0: '10 %', 15.0: '15 %'},
    'hold': {'varied_short': 'Varied 20-60 s', 'fixed_30': '30 s', 'varied_long': 'Varied 60-120 s'},
    'strict': {'moving': 'Moving breaks it', 'shifting': 'Any shifting breaks it'},
}
TITLES = {'start': 'Start', 'slip': 'On a slip', 'success': 'On a held round', 'step': 'Step',
          'hold': 'Hold length', 'strict': 'What breaks it'}


def settings(cfg):
    cfg = cfg or {}
    out = dict(DEFAULTS)
    for key, allowed in CHOICES.items():
        value = cfg.get('still_game_' + key)
        if value in allowed:
            out[key] = value
    try:
        step = float(cfg.get('still_game_step', DEFAULTS['step']))
        if step in STEPS:
            out['step'] = step
    except (TypeError, ValueError):
        pass
    return out


def hold_seconds(choice, rng=random):
    if choice == 'fixed_30':
        return 30.0
    if choice == 'varied_long':
        return rng.uniform(60.0, 120.0)
    return rng.uniform(20.0, 60.0)


BAND_LIMIT = 15.0


def step_targets(current, effect, step, restricted=False):
    """Band offsets after one step (both outputs, clamped to +/-15 %), or None when nothing moves."""
    if effect not in ('up', 'down'):
        return None
    sign = 1.0 if effect == 'up' else -1.0
    targets = tuple(max(-BAND_LIMIT, min(BAND_LIMIT, float(c or 0.0) + sign * float(step))) for c in current)
    if restricted:
        targets = (targets[0], 0.0)
    if all(abs(t - float(c or 0.0)) < 0.01 for t, c in zip(targets, current)):
        return None
    return targets


# ---- requests --------------------------------------------------------------------------------------
REQUEST = re.compile(r"\b(?:hold|keep|stay)\s+(?:very\s+|completely\s+|perfectly\s+)?still\b|\bstill(?:ness)?\s+game\b",
                     re.I)
REQUEST_VERB = re.compile(r"\b(?:play\w*|game|start|begin|let'?s|try|do|again|another|how about|fancy|"
                          r"make me|round)\b", re.I)
NEGATED = re.compile(r"\b(?:don'?t|do not|never|no more|can'?t|cannot|won'?t)\b", re.I)


def is_request(text):
    t = str(text or '')
    if not (REQUEST.search(t) and REQUEST_VERB.search(t)) or NEGATED.search(t):
        return False
    return vector_band.LO.request_kind(t) not in ('mercy', 'stop', 'stop_game')


# ---- a round ---------------------------------------------------------------------------------------
SETTLE_SECONDS = 3.0
IDLE_WAIT = 30.0
FAIL_GRACE = 2.0
RESULT_WAIT = 10.0
LEVEL_INDEX = {'still': 0, 'shifting': 1, 'moving': 2, 'vigorous': 3}


class Round:
    """opening (her line playing, then SETTLE_SECONDS) -> hold -> 'slip' or 'held'; or 'cancel'."""

    def __init__(self, now, length, strict, origin):
        self.started, self.length, self.origin = now, float(length), origin
        self.threshold = LEVEL_INDEX['shifting' if strict == 'shifting' else 'moving']
        self.phase = 'opening'
        self.idle_since = self.hold_start = self.stale_since = None
        self.result = self.result_at = None

    def _stale(self, now, motion):
        if motion is not None:
            self.stale_since = None
            return False
        self.stale_since = now if self.stale_since is None else self.stale_since
        return now - self.stale_since >= FAIL_GRACE

    def feed(self, now, snapshot, idle, running):
        if not running:
            return 'cancel'
        motion = VM.motion_of(snapshot)
        if self._stale(now, motion):
            return 'cancel'
        if self.phase == 'opening':
            if not idle:
                self.idle_since = None
                return 'cancel' if now - self.started >= IDLE_WAIT else None
            self.idle_since = now if self.idle_since is None else self.idle_since
            if now - self.idle_since >= SETTLE_SECONDS:
                self.phase, self.hold_start = 'hold', now
                return 'hold'
            return 'cancel' if now - self.started >= IDLE_WAIT else None
        if self.phase != 'hold' or motion is None:
            return None
        if LEVEL_INDEX[motion[0]] >= self.threshold:
            return 'slip'
        if now - self.hold_start >= self.length:
            return 'held'
        return None


# ---- words -----------------------------------------------------------------------------------------
GAME_RULES = ("Speak only to him, in your own voice. No numbers, durations, sensors or devices. Don't call it a game "
              "and don't explain any rules. Don't say 'hold your nerve', 'green light' or 'red light'. No stage "
              "directions, no questions about how he is.")
_MOOD = " in character and in your current mood ({mood})."
OPEN_PROMPT = {
    'asked': ("He has asked you to make him keep still. Agree, in one or two short sentences," + _MOOD +
              " Tell him to hold completely still for you until you say otherwise. Don't say for how long. "
              "Don't say the intensity will change. " + GAME_RULES),
    'offered': ("SESSION MOMENT, unprompted. You decide he will keep still for you for a while. In one or two "
                "short sentences," + _MOOD + " tell him to hold completely still until you say otherwise. "
                "Don't say for how long. Don't say the intensity will change. Use fresh words. " + GAME_RULES),
}
RESULT_PROMPT = {
    'slip': ("SESSION MOMENT, unprompted. You told him to keep still and he moved; you saw it. React in one or two "
             "short sentences, dry and amused," + _MOOD + " It is his body reacting, not defiance; your control "
             "is certain. {change} " + GAME_RULES),
    'held': ("SESSION MOMENT, unprompted. You told him to keep still and he managed it, right to the end. React in "
             "one or two short sentences, warmly pleased," + _MOOD + " {change} " + GAME_RULES),
}
CHANGE_NOTE = {
    None: "Nothing about the intensity changes: don't mention the intensity, the level or anything going up or down.",
    'up': "Because of this the intensity is going up a step now; say so plainly.",
    'down': "Because of this the intensity is coming down a step now; say so plainly.",
}
OPEN_FALLBACK = "Keep still for me now. Completely still, until I say otherwise."
RESULT_FALLBACK = {'slip': "You moved. I saw that.", 'held': "Good. You kept perfectly still for me."}
NO_SENSOR = "Connect the Pawprints in Vector first, then I'll watch you keep still."
NO_SESSION = "Start Vector first, then I'll make you keep still for me."
ALREADY = "I'm already watching you. Stay still."
CLOSING = "Not now, we're winding down. Keeping still can wait for another night."

PHASE = 'vector-still-game'
TAG = 'PATCH vector_still_game'


def _ask_model(core, prompt):
    _beat, narrative = core.narrative_context(proactive=True)
    system = (str(getattr(core, 'system_prompt', '') or '') + "\n\n" + SN.LIVE_HEADING + "\n"
              + SN.live_state(core) + "\n\n" + narrative)
    messages = ([{'role': 'system', 'content': system}] + list(getattr(core, 'history', [])[-8:])
                + [{'role': 'user', 'content': prompt}])
    msg = core.ollama_chat(messages, None, phase=PHASE)
    return str((msg or {}).get('content') or '')


def opening_line(core, origin, log):
    try:
        line = SN.clean_line(core, _ask_model(core, OPEN_PROMPT[origin].format(mood=VM._mood(core))))
    except Exception as error:
        log(f'{TAG} opening failed: {type(error).__name__}')
        line = ''
    return line or OPEN_FALLBACK


# ---- state -----------------------------------------------------------------------------------------
FIRST_OFFER = 300.0
OFFER_GAP = (480.0, 720.0)
POLL_SECONDS = 0.5
EXIT_SECONDS = 5.0
HIS_QUIET = 4.0


def _gs(core):
    gs = getattr(core, '_still_game', None)
    if gs is None:
        gs = {'lock': threading.RLock(), 'round': None, 'thread': None, 'session_start': None,
              'last_round_end': None, 'next_offer_at': None, 'running': None}
        core._still_game = gs
    return gs


def round_of(core):
    return (getattr(core, '_still_game', None) or {}).get('round')


def end_round(core, reason, log=None, now=None):
    gs = _gs(core)
    now = time.monotonic() if now is None else now
    with gs['lock']:
        if gs['round'] is None:
            return
        gs['round'] = None
        gs['last_round_end'] = now
        gs['next_offer_at'] = now + random.uniform(*OFFER_GAP)
    if log:
        log(f'{TAG} round ended: {reason}')


def _start_round(core, origin, now):
    s = settings(getattr(core, 'cfg', {}))
    gs = _gs(core)
    with gs['lock']:
        gs['round'] = Round(now, hold_seconds(s['hold']), s['strict'], origin)
    return gs['round']


def _state(core):
    try:
        state = core.vector_get('/v1/state', timeout=0.4)
    except Exception:
        return None
    return state if isinstance(state, dict) and state else None


def _running(core, state):
    return bool(state) and vector_band._running(state) and not vector_band._session_held(core)


def _closing(core):
    return vector_band.LO.closing_reason(core) is not None


def _quiet(core, now):
    nar = SN._state(core)
    his = nar.get('last_his_at')
    if (his is not None and now - his < HIS_QUIET) or \
            time.monotonic() < float(getattr(core, 'conducted_user_priority_until', 0.0) or 0.0):
        return False
    return not SN._busy(core)


def _say(core, line):
    core.history.append({'role': 'assistant', 'content': line})
    text = vector_narration.publish(core, line)
    if line not in (text or ''):
        text = f'{text} {line}'.strip() if text else line
        core.history[-1]['content'] = text
    vector_voice.spoke(core, 'remark')
    vector_voice.remember_opening(core, line)
    core.enqueue_voice(text, core._game_timings(), voice_id=core.next_voice_tx('STILL'))


# ---- outcome: words, or a step through her own cue path --------------------------------------------
def plan_step(core, effect, step):
    """(targets, deltas) for a step the band may take now, else None (words only)."""
    if effect not in ('up', 'down'):
        return None
    LO = vector_band.LO
    ov = LO._state(core)
    live = LO._game_live(core)
    band = LO._band_of(live)
    if not LO.overlay_active(core, live) or ov['cue_out']:
        return None
    current = (float(band.get('left_offset_percent') or 0.0), float(band.get('right_offset_percent') or 0.0))
    targets = step_targets(current, effect, step, vector_band._restricted(core))
    if targets is None:
        return None
    raises = any(t > c + 0.01 for t, c in zip(targets, current))
    if raises and time.monotonic() < float(ov['phase'].get('mercy_until') or 0.0):
        return None
    return targets, LO.lane_deltas(current, targets)


def _finish(core, log, now):
    gs = _gs(core)
    rnd = gs['round']
    if rnd is None or rnd.phase != 'result':
        return
    if not (_quiet(core, now) and SN._claim_flag(core)):
        if now - rnd.result_at > RESULT_WAIT:
            end_round(core, f'{rnd.result} unspoken', log, now)
        return
    result, change = rnd.result, None
    try:
        s = settings(getattr(core, 'cfg', {}))
        LO = vector_band.LO
        effect = s['slip'] if result == 'slip' else s['success']
        plan = plan_step(core, effect, s['step'])
        change = None if plan is None else ('up' if any(d > 0 for d in plan[1].values()) else 'down')
        try:   # the model call is made outside the overlay's lock, so mercy and stop are never kept waiting
            raw = _ask_model(core, RESULT_PROMPT[result].format(mood=VM._mood(core), change=CHANGE_NOTE[change]))
        except Exception as error:
            log(f'{TAG} {result} failed: {type(error).__name__}')
            raw = ''
        with LO._state(core)['lock']:
            # Re-check: stop, mercy or a cue of hers may have come while she was choosing her words.
            if plan is not None and plan_step(core, effect, s['step']) != plan:
                log(f'{TAG} {result} step withdrawn: the band changed meanwhile')
                plan, change = None, None
            if _closing(core):   # the session began closing while she chose her words: say nothing
                log(f'{TAG} {result} dropped: closing')
                return
            if plan is not None:
                targets, deltas = plan
                line = LO.ensure_lane_phrase(core._finalize_reply(raw or RESULT_FALLBACK[result]), deltas, targets,
                                             vary=True)
                LO.announce(core, LO.phase_for_levels(*targets), line, log, offset=targets[0],
                            label=LO.shape_label(deltas), right=targets[1])
            else:
                _say(core, SN.clean_line(core, raw) or RESULT_FALLBACK[result])
        log(f'{TAG} {result} spoke ({change or "words"})')
    finally:
        SN._release_flag(core)
        end_round(core, result, log, now)


# ---- the clock -------------------------------------------------------------------------------------
def _offer(core, log, now, gs, state):
    s = settings(getattr(core, 'cfg', {}))
    if s['start'] not in ('ask_or_offer', 'offer'):
        return
    if gs['session_start'] is None or now - gs['session_start'] < FIRST_OFFER:
        return
    if gs['last_round_end'] is not None and now - gs['last_round_end'] < OFFER_GAP[0]:
        return
    if gs['next_offer_at'] is not None and now < gs['next_offer_at']:
        return
    motion = VM.motion_of(state.get('pawprints'))
    if motion is None or motion[0] not in ('still', 'shifting'):
        return
    ov = vector_band.LO._state(core)
    if not vector_voice.floor_open(core, 'game', now)[0]:   # 2026-12-05 one voice
        return
    if ov['cue_out'] or not _quiet(core, now) or not SN._claim_flag(core):
        return
    try:
        before = vector_voice._state(core)['last_line']
        line = opening_line(core, 'offered', log)
        if vector_voice._state(core)['last_line'] != before:
            # 2026-12-05 evening (live 21:26): another line started while she wrote the offer. Not now.
            log(f'{TAG} offer held (a line just played)')
            return
        _start_round(core, 'offered', now)
        _say(core, line)
        log(f'{TAG} offered a round')
    finally:
        SN._release_flag(core)


def tick(core, log, now=None, idle=None):
    """One watcher step: feed a running round, speak its result, or offer one."""
    gs = _gs(core)
    now = time.monotonic() if now is None else now
    state = _state(core)
    if state is None:
        return
    running = _running(core, state)
    gs['running'] = running
    if running and _closing(core):
        # Closing or winding down: the Pawprints reading is not trusted, so no round, offer or step.
        if gs['round'] is not None:
            end_round(core, 'closing', log, now)
        return
    with gs['lock']:
        if running and gs['session_start'] is None:
            gs['session_start'] = now
        rnd = gs['round']
        if rnd is not None and rnd.phase != 'result':
            event = rnd.feed(now, state.get('pawprints'),
                             vector_band._game_idle(core) if idle is None else idle, running)
            if event == 'hold':
                log(f'{TAG} hold started')
            elif event == 'cancel':
                end_round(core, 'cancelled', log, now)
            elif event in ('slip', 'held'):
                rnd.phase, rnd.result, rnd.result_at = 'result', event, now
                log(f'{TAG} {event}')
    rnd = gs['round']
    if rnd is not None and rnd.phase == 'result':
        _finish(core, log, now)
    elif rnd is None and running:
        _offer(core, log, now, gs, state)


def _watch(core, log):
    inactive_since = None
    while not getattr(core, '_narration_stopped', False):
        now = time.monotonic()
        try:
            tick(core, log, now)
            running = _gs(core)['running']
        except Exception as error:   # the watcher must never take the session down
            log(f'{TAG} tick failed: {type(error).__name__}')
            running = False
        if running:
            inactive_since = None
        else:
            inactive_since = inactive_since or now
            if now - inactive_since >= EXIT_SECONDS:
                gs = _gs(core)
                with gs['lock']:
                    gs['round'] = None
                    gs['session_start'] = gs['last_round_end'] = gs['next_offer_at'] = None
                return
        time.sleep(POLL_SECONDS)


def ensure_thread(core, log):
    if settings(getattr(core, 'cfg', {}))['start'] == 'off' or getattr(core, '_narration_stopped', False):
        return
    gs = _gs(core)
    with gs['lock']:
        thread = gs['thread']
        if thread is None or not thread.is_alive():
            gs['thread'] = threading.Thread(target=_watch, args=(core, log), daemon=True, name='StillGame')
            gs['thread'].start()


START_CHECK_SECONDS = 5.0


def _maybe_start(core, log):
    thread = (getattr(core, '_still_game', None) or {}).get('thread')
    if (thread is not None and thread.is_alive()) or getattr(core, '_narration_stopped', False):
        return
    now = time.monotonic()
    if now - float(getattr(core, '_sg_start_check_at', 0.0) or 0.0) < START_CHECK_SECONDS:
        return
    core._sg_start_check_at = now
    try:
        if vector_narration.session_running(core):
            ensure_thread(core, log)
    except Exception as error:
        log(f'{TAG} start failed: {type(error).__name__}')


# ---- his turns -------------------------------------------------------------------------------------
def handle_turn(core, text, timings, log):
    """True when the game answered his turn (a request). Stop / mercy end a round and pass through."""
    kind = vector_band.LO.request_kind(text)
    if kind in ('mercy', 'stop', 'stop_game') and round_of(core) is not None:
        end_round(core, kind, log)
        return False
    if not is_request(text) or settings(getattr(core, 'cfg', {}))['start'] not in ('ask', 'ask_or_offer'):
        return False
    raw = str(text or '').strip()
    state = _state(core)
    if _closing(core):
        reply = CLOSING
    elif round_of(core) is not None:
        reply = ALREADY
    elif not _running(core, state):
        reply = NO_SESSION
    elif VM.motion_of(state.get('pawprints')) is None:
        reply = NO_SENSOR
    else:
        reply = opening_line(core, 'asked', log)
        _start_round(core, 'asked', time.monotonic())
        ensure_thread(core, log)
        log(f'{TAG} round requested')
    core._emit_local_turn(raw, reply, timings, 'TURN')
    return True


# ---- install ---------------------------------------------------------------------------------------
def install(gw, log=print):
    """Install the hold-still game on the Vector-mode core, after vector_motion."""
    cls = gw.GwendolynCore
    for name in ('INITIATED_PREFIXES', 'SPACING_ONLY_PREFIXES'):
        prefixes = getattr(SN, name)
        if 'STILL' not in prefixes:
            setattr(SN, name, tuple(prefixes) + ('STILL',))
    LO = vector_band.LO
    if not getattr(LO.decide, '_still_game', False):
        original_decide = LO.decide

        def decide(core, original, log_fn):
            # Her own level cues wait while a round runs, so the two never move the band at once.
            if (getattr(core, '_still_game', None) or {}).get('round') is not None:
                log_fn('PATCH vector_still_game: level decision paused for the hold-still game')
                return original(core)
            return original_decide(core, original, log_fn)
        decide._still_game = True
        LO.decide = decide
    if not getattr(VM.may_speak, '_still_game', False):
        motion_may_speak = VM.may_speak

        def may_speak(core, ms, now, running=None):
            if (getattr(core, '_still_game', None) or {}).get('round') is not None:
                return False, 'game'
            return motion_may_speak(core, ms, now, running)
        may_speak._still_game = True
        VM.may_speak = may_speak
    if not getattr(cls.handle_text, '_still_game', False):
        handle = cls.handle_text

        def handle_text(self, text, timings=None):
            if handle_turn(self, text, timings, log):
                return None
            return handle(self, text, timings)
        handle_text._still_game = True
        cls.handle_text = handle_text
    if not getattr(cls.proactive_tick, '_still_game', False):
        tick_method = cls.proactive_tick

        def proactive_tick(self):
            try:
                return tick_method(self)
            finally:
                _maybe_start(self, log)
        proactive_tick._still_game = True
        for flag in ('_vector_pressure', '_vector_motion'):
            if getattr(tick_method, flag, False):
                setattr(proactive_tick, flag, True)
        cls.proactive_tick = proactive_tick
    autonomous = False
    try:
        import gwendolyn_dual_restim as DR
        original = DR.conduct_tick
        if not getattr(original, '_still_game', False):
            def conduct_tick(core, timings):
                try:
                    return original(core, timings)
                finally:
                    _maybe_start(core, log)
            conduct_tick._still_game = True
            for flag in ('_vector_band', '_vector_pressure', '_vector_motion'):
                if getattr(original, flag, False):
                    setattr(conduct_tick, flag, True)
            DR.conduct_tick = conduct_tick
        autonomous = True
    except ImportError:
        pass
    log(f'{TAG} installed: hold-still game' + ('' if autonomous else ' (no autonomous conduct_tick)'))
    return ['vector_still_game']


# ---- settings box (Session Features panel) ----------------------------------------------------------
def attach(app, save_config, parent=None):
    """A 'Hold-still game (Pawprints)' box of drop-downs (2x3 grid so it fits within 900px); saved and live."""
    from tkinter import ttk
    container = parent or app.root
    box = ttk.LabelFrame(container, text='Hold-still game (Pawprints in Vector)', padding=6)
    box.pack(fill='x', pady=(0, 6) if parent is not None else 0)
    current = settings(app.cfg)
    for index, key in enumerate(('start', 'slip', 'success', 'step', 'hold', 'strict')):
        row_base, column = (index // 3) * 2, index % 3
        ttk.Label(box, text=TITLES[key]).grid(row=row_base, column=column, sticky='w', padx=(0, 10), pady=(2, 0))
        labels = LABELS[key]
        combo = ttk.Combobox(box, values=list(labels.values()), state='readonly', width=22)
        combo.grid(row=row_base + 1, column=column, sticky='w', padx=(0, 10), pady=(0, 4))
        combo.set(labels[current[key]])

        def changed(event=None, key=key, combo=combo, labels=labels):
            value = next(v for v, label in labels.items() if label == combo.get())
            for cfg in [app.cfg, getattr(getattr(app, 'core', None), 'cfg', app.cfg)]:
                cfg['still_game_' + key] = value
            save_config(app.cfg)
        combo.bind('<<ComboboxSelected>>', changed)
    ttk.Label(box, text='Steps use the Gwendolyn level ±15% band in Vector (tick it there); otherwise words only. '
                        'Stop or mercy ends a round.', wraplength=820).grid(row=4, column=0, columnspan=3, sticky='w', pady=(4, 0))
    return box
