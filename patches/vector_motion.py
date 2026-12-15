"""vector_motion (2026-12-04): Gwendolyn reacts to his movement, from the DG-Lab Pawprints in Vector + Omni.

Vector's /v1/state carries 'pawprints' (vector1a/pawprints_motion.py): a movement level (still, shifting,
moving, vigorous) and how long it has held. A watcher turns those snapshots into restless / vigorous /
settled / stillness events and she speaks one short line about each, in her own words. Narration only:
nothing is posted to Vector, and the Pawprints drives no output.

Built like vector_pressure and installed after it (gwendolyn_entry.py: install_vector_motion(gw, gw.log)).
It shares her mood with the Civet narration and never speaks within AFTER_PRESSURE of a Civet line.
Config: vector_motion_narration (default true). Logs carry tags only, never her words."""
import collections
import threading
import time

import vector_band
import vector_narration
import vector_pressure as VP
import vector_together as VT   # 2026-12-04 step 6: read the Civet and the Pawprints together
import vector_tease
import vector_voice          # 2026-12-05: one floor for her unsolicited lines

SN = vector_narration.SN

POLL_SECONDS = 0.5
CALM_BEFORE = 10.0       # seconds of still/shifting before movement counts as 'restless'
SETTLE = 4.0             # seconds still that end a movement episode
QUIET_CLOSE = 10.0       # seconds of calm (still or shifting) that end an episode without 'settled'
AGAIN_AFTER = 20.0       # an escalation to vigorous waits this long after her last line
LONG_STILL = 90.0        # a stretch of stillness this long earns one 'stillness' line
LINE_GAP = 25.0
AFTER_PRESSURE = 10.0
STALE_SECONDS = 12.0
HIS_QUIET = 4.0
EXIT_SECONDS = 5.0
FAIL_GRACE = 2.0
ACTIVE = ('moving', 'vigorous')
CALM = ('still', 'shifting')


def motion_of(snapshot):
    """(state, state_seconds, still_seconds) from Vector's 'pawprints' snapshot, or None."""
    if not isinstance(snapshot, dict) or not snapshot.get('fresh'):
        return None
    motion = snapshot.get('motion')
    if not isinstance(motion, dict) or motion.get('state') not in CALM + ACTIVE:
        return None
    try:
        return motion['state'], float(motion.get('state_seconds') or 0), float(motion.get('still_seconds') or 0)
    except (TypeError, ValueError):
        return None


class Detector:
    def __init__(self):
        self.calm_start = None
        self.episode_start = None
        self.episode_kind = None
        self.escalated = False
        self.spoken_in_episode = False
        self.calm_in_episode_since = None
        self.stillness_said = False
        self.last_spoken = None
        self._failing_since = None
        self.episodes = []          # [start, end or None] for every restless episode tonight

    def _close(self, now):
        if self.episode_start is not None and self.episodes and self.episodes[-1][1] is None:
            self.episodes[-1][1] = now
        self.episode_start, self.episode_kind, self.escalated = None, None, False
        self.spoken_in_episode, self.calm_in_episode_since = False, None

    def mark_spoken(self, now):
        self.last_spoken = now
        if self.episode_start is not None:
            self.spoken_in_episode = True

    def feed(self, snapshot, now, failed=False):
        if failed:
            self._failing_since = now if self._failing_since is None else self._failing_since
            if now - self._failing_since >= FAIL_GRACE:
                self._close(now)
                self.calm_start = None
            return None
        self._failing_since = None
        motion = motion_of(snapshot)
        if motion is None:
            self._close(now)
            self.calm_start = None
            return None
        state, seconds, still = motion
        if state in ACTIVE:
            self.stillness_said = False
            if self.episode_start is None:
                calm_enough = self.calm_start is not None and now - self.calm_start >= CALM_BEFORE
                kind = 'vigorous' if state == 'vigorous' else 'restless'
                self.episode_start, self.episode_kind = now, kind
                self.calm_start = None
                if calm_enough:
                    self.episodes.append([now, None])
                    return kind
                self.episode_kind = 'silent'
                return None
            self.calm_in_episode_since = None
            if (state == 'vigorous' and self.episode_kind == 'restless' and not self.escalated
                    and self.last_spoken is not None and now - self.last_spoken >= AGAIN_AFTER):
                self.escalated = True
                return 'vigorous'
            return None
        # calm: still or shifting
        if self.calm_start is None:
            self.calm_start = now - (seconds if self.episode_start is None else 0.0)
        event = None
        if self.episode_start is not None:
            self.calm_in_episode_since = self.calm_in_episode_since or now
            if state == 'still' and still >= SETTLE:
                spoken = self.spoken_in_episode and self.episode_kind != 'silent'
                self._close(now)
                self.calm_start = now - still
                event = 'settled' if spoken else None
            elif now - self.calm_in_episode_since >= QUIET_CLOSE:
                self._close(now)
            else:
                return None
        if event:
            return event
        if state == 'still' and still >= LONG_STILL and not self.stillness_said:
            self.stillness_said = True
            return 'stillness'
        return None


# ---- words ----------------------------------------------------------------------------------------
# Same character as the Civet lines: dry, amused, certain of her control. His movement is not defiance.
THEMES = {
    'restless': ["he has started to squirm; tell him, amused, that wriggling changes nothing",
                 "he can't seem to keep still for you; remark on it dryly",
                 "tell him to settle and leave the work to you",
                 "notice his restlessness and let him know you are enjoying it"],
    'vigorous': ["he is moving hard now; be dryly amused at all the commotion",
                 "all that movement is wasted effort; you are still the one in charge",
                 "let him know you can see exactly how worked up he is"],
    'settled': ["he has gone still again; that's better, and you tell him so",
                "stillness suits him; say so warmly",
                "let him know you noticed him settle for you"],
    'stillness': ["he has kept beautifully still for a long while; praise it",
                  "wonder aloud how long he can stay this still for you",
                  "his stillness pleases you; tell him, quietly"],
}
MOTION_RULES = ("Speak only to him, in your own voice. No numbers, sensors, devices, scores or setting names. "
                "Never say the intensity, volume or anything else is going up or down. Don't call this a game "
                "and don't set him a task. Don't say 'hold your nerve', 'green light' or 'red light'. No stage "
                "directions, no questions about how he is.")
_FOCUS = (" This is a reaction to his body in this moment, not a reply to anything he said; leave the conversation "
          "for your next turn. Use fresh words, not stock phrases.")
_OPEN = ("SESSION MOMENT, unprompted. {what} One or two short sentences, in character and in your current mood "
         "({mood}): {theme}." + _FOCUS + " {memory}{recent}{avoid} " + MOTION_RULES)
MOTION_PROMPT = {
    'restless': _OPEN.replace('{what}', "He has started moving and can't keep still. It is his body reacting, "
                                        "not defiance; meet it with dry amusement and complete certainty."),
    'vigorous': _OPEN.replace('{what}', "He is moving hard, all restless energy. It is his body reacting, not "
                                        "defiance; you are amused and entirely in control."),
    'settled': _OPEN.replace('{what}', "He was moving and has gone still again."),
    'stillness': _OPEN.replace('{what}', "He has kept very still for a long while."),
}
_ORDINALS = ('first', 'second', 'third')


def body_note(episodes, event):
    if event not in ('restless', 'vigorous') or not episodes:
        return ''
    n = len(episodes)
    return (f"This is the {_ORDINALS[n - 1]} time he has got restless tonight." if n <= len(_ORDINALS)
            else "He has got restless many times tonight.")


def motion_words(snapshot):
    """PAWPRINTS NOW line for her context (no numbers), or ''."""
    motion = motion_of(snapshot)
    if motion is None:
        return ''
    state, seconds, still = motion
    if state == 'still':
        return ("PAWPRINTS NOW: he is keeping still" + (", and has been for a long while." if still >= 60 else "."))
    return {'shifting': "PAWPRINTS NOW: he is shifting a little.",
            'moving': "PAWPRINTS NOW: he is moving and restless.",
            'vigorous': "PAWPRINTS NOW: he is moving hard."}[state]


# ---- speaking ---------------------------------------------------------------------------------------
PHASE = 'vector-motion'
TAG = 'PATCH vector_motion'


def _ms(core):
    ms = getattr(core, '_motion', None)
    if ms is None:
        ms = {'lock': threading.RLock(), 'detector': Detector(), 'pending': None, 'last_line_at': None,
              'recent': collections.deque(maxlen=3), 'theme_index': {}, 'thread': None, 'running': None,
              'said': collections.deque(maxlen=6), 'last_motion': None, 'last_spoken': None}
        core._motion = ms
    return ms


def _enabled(core):
    return bool(vector_band._cfg(core, 'vector_motion_narration', True))


def closing(core):
    """True while the session is closing or winding down (level_overlay.closing_reason, 2026-12-05):
    sensor readings are unreliable then, so she neither reacts to them nor mentions them."""
    try:
        return vector_band.LO.closing_reason(core) is not None
    except Exception:
        return False


# 2026-12-05 one voice: when the floor is closed the moment becomes a note for her next line.
NOTE_SOURCE = 'pawprints'
NOTE_FACTS = {'restless': 'He was restless, shifting about (Pawprints).', 'vigorous': 'He moved hard, squirming (Pawprints).', 'settled': 'He settled down after moving (Pawprints).', 'stillness': 'He has been keeping very still (Pawprints).'}


def may_speak(core, ms, now, running=None):
    if not _enabled(core):
        return False, 'off'
    if not (vector_narration.session_running(core) if running is None else running):
        return False, 'no_session'
    if vector_band._session_held(core):
        return False, 'held'
    if closing(core):
        return False, 'closing'
    nar = SN._state(core)
    his = nar.get('last_his_at')
    if (his is not None and now - his < HIS_QUIET) or \
            time.monotonic() < float(getattr(core, 'conducted_user_priority_until', 0.0) or 0.0):
        return False, 'his_turn'
    if SN._busy(core):
        return False, 'busy'
    pressure_at = (getattr(core, '_pressure', None) or {}).get('last_line_at')
    if pressure_at is not None and 0 <= now - pressure_at < AFTER_PRESSURE:
        return False, 'pressure_line'
    if ms['last_line_at'] is not None and now - ms['last_line_at'] < LINE_GAP:
        return False, 'spacing'
    return True, 'ok'


def _mood(core):
    glee = vector_tease.glee_mood(core)   # 2026-12-05: on a roll of teases
    if glee:
        return glee
    ps = getattr(core, '_pressure', None)
    if ps and ps.get('session_start') is not None:
        return VP.MOODS[ps['mood']]
    return VP.MOODS['playful']


def choose_words(core, event, theme, recent, mood, memory='', avoid=(), retry=None):
    _beat, narrative = core.narrative_context(proactive=True)
    system = (str(getattr(core, 'system_prompt', '') or '') + "\n\n" + SN.LIVE_HEADING + "\n"
              + SN.live_state(core) + "\n\n" + narrative)
    note = VP.RECENT_NOTE.format(items='; '.join(f'«{SN._short(r, 12)}»' for r in recent)) if recent else ''
    prompt = MOTION_PROMPT[event].format(theme=theme, recent=note, mood=mood, memory=memory,
                                         avoid=VP.AVOID_NOTE.format(words=', '.join(avoid)) if avoid else '')
    messages = ([{'role': 'system', 'content': system}] + list(getattr(core, 'history', [])[-8:])
                + [{'role': 'user', 'content': prompt + (VP.REWRITE_NOTE.format(word=retry) if retry else '')}])
    msg = core.ollama_chat(messages, None, phase=PHASE)
    return str((msg or {}).get('content') or '')


def _next_theme(ms, event):
    themes = THEMES[event]
    index = ms['theme_index'].get(event, 0)
    ms['theme_index'][event] = index + 1
    return themes[index % len(themes)]


def speak_pending(core, log, now=None, running=None):
    ms = _ms(core)
    now = time.monotonic() if now is None else now
    with ms['lock']:
        pending = ms['pending']
        if pending is None:
            return None
        event, at = pending
        if now - at > STALE_SECONDS:
            ms['pending'] = None
            log(f'{TAG} {event} dropped stale')
            return None
        pressure = getattr(core, '_pressure', None) or {}
        if VT.covered(event, at, pressure.get('last_spoken')):   # her Civet line already read this moment
            ms['pending'] = None
            ms['detector'].mark_spoken(now)
            log(f'{TAG} {event} combined')
            return None
        ok, reason = may_speak(core, ms, now, running)
        if not ok:
            if reason in ('off', 'no_session', 'held', 'closing'):
                ms['pending'] = None
                log(f'{TAG} {event} dropped {reason}')
            return None
        ok, reason = vector_voice.floor_open(core, 'remark', now)
        if not ok:
            ms['pending'] = None
            if reason != 'closing':
                vector_voice.note(core, NOTE_SOURCE, NOTE_FACTS.get(event, ''), now)
            log(f'{TAG} {event} noted ({reason})')
            return None
        if not SN._claim_flag(core):
            return None
        ms['pending'] = None
        theme = _next_theme(ms, event)
        recent = list(ms['recent'])
        memory = VT.join(body_note(ms['detector'].episodes, event),
                         VT.clench_note(event, VT.latest(pressure.get('last_loop'), now)))
        avoid = VP.avoid_words(list(ms['said']))
        mood = _mood(core)
    try:
        why_empty = 'empty'
        try:
            line = SN.clean_line(core, choose_words(core, event, theme, recent, mood, memory, avoid))
            word = VP.banned_in(line, avoid) if line else None
            if word:
                log(f'{TAG} {event} rewrite')
                line = SN.clean_line(core, choose_words(core, event, theme, recent, mood, memory, avoid, retry=word))
                if line and VP.banned_in(line, avoid):
                    line, why_empty = '', 'dropped banned'
        except Exception as error:
            log(f'{TAG} {event} failed: {type(error).__name__}')
            line = ''
        with ms['lock']:
            ms['last_line_at'] = now
            if not line:
                log(f'{TAG} {event} {why_empty}')
                return None
            nar = SN._state(core)
            his = nar.get('last_his_at')
            if ((his is not None and his > now) or SN._busy(core, own_flag=True)
                    or not _enabled(core) or not vector_narration.session_running(core)
                    or vector_band._session_held(core)
                    or time.monotonic() < float(getattr(core, 'conducted_user_priority_until', 0.0) or 0.0)):
                log(f'{TAG} {event} dropped late')
                return None
            core.history.append({'role': 'assistant', 'content': line})
            text = vector_narration.publish(core, line)
            if line not in (text or ''):
                text = f'{text} {line}'.strip() if text else line
                core.history[-1]['content'] = text
            ms['detector'].mark_spoken(now)
            ms['last_spoken'] = (event, now)
            ms['recent'].append(line)
            ms['said'].append(line)
            log(f'{TAG} {event} spoke')
            vector_voice.spoke(core, 'remark', now)
            vector_voice.remember_opening(core, line)
            core.enqueue_voice(text, core._game_timings(), voice_id=core.next_voice_tx('MOTION'))
            return line
    finally:
        SN._release_flag(core)


def _pawprints(core):
    """(pawprints snapshot, running); running is None when the read itself failed."""
    try:
        state = core.vector_get('/v1/state', timeout=0.4)
    except Exception:
        return None, None
    if not isinstance(state, dict) or not state:
        return None, None
    return state.get('pawprints'), vector_band._running(state)


def poll_once(core, log, now=None):
    ms = _ms(core)
    now = time.monotonic() if now is None else now
    snapshot, running = _pawprints(core)
    with ms['lock']:
        ms['running'] = bool(running)
        if running is None:
            ms['detector'].feed(None, now, failed=True)
            return
        # 2026-12-05: closing or winding down: the reading is not trusted, so it starts no episode.
        event = ms['detector'].feed(snapshot if running and _enabled(core) and not closing(core) else None, now)
        ms['last_motion'] = ((motion_of(snapshot) or (None,))[0] if running else None, now)
        if event:
            ms['pending'] = (event, now)
    speak_pending(core, log, now, running)


def end_session(core):
    ms = _ms(core)
    with ms['lock']:
        ms['detector'] = Detector()
        ms['pending'] = None
        ms['said'].clear()
        ms['recent'].clear()


def pawprints_now(core):
    snapshot, _running = _pawprints(core)
    return motion_words(snapshot)


# ---- watcher and install ----------------------------------------------------------------------------
def _watch(core, log):
    inactive_since = None
    while not getattr(core, '_narration_stopped', False):
        now = time.monotonic()
        try:
            poll_once(core, log, now)
            running = _ms(core)['running']
        except Exception as error:
            log(f'{TAG} poll failed: {type(error).__name__}')
            running = False
        if running:
            inactive_since = None
        else:
            inactive_since = inactive_since or now
            if now - inactive_since >= EXIT_SECONDS:
                end_session(core)
                return
        time.sleep(POLL_SECONDS)


def ensure_thread(core, log):
    if not _enabled(core) or getattr(core, '_narration_stopped', False):
        return
    ms = _ms(core)
    with ms['lock']:
        thread = ms['thread']
        if thread is None or not thread.is_alive():
            ms['thread'] = threading.Thread(target=_watch, args=(core, log), daemon=True, name='MotionWatch')
            ms['thread'].start()


START_CHECK_SECONDS = 5.0


def _maybe_start(core, log):
    thread = (getattr(core, '_motion', None) or {}).get('thread')
    if (thread is not None and thread.is_alive()) or getattr(core, '_narration_stopped', False):
        return
    now = time.monotonic()
    if now - float(getattr(core, '_vm_start_check_at', 0.0) or 0.0) < START_CHECK_SECONDS:
        return
    core._vm_start_check_at = now
    try:
        if _enabled(core) and vector_narration.session_running(core):
            ensure_thread(core, log)
    except Exception as error:
        log(f'{TAG} start failed: {type(error).__name__}')


def _wrap_conduct_tick(log):
    try:
        import gwendolyn_dual_restim as DR
    except ImportError:
        return False
    original = DR.conduct_tick
    if getattr(original, '_vector_motion', False):
        return True

    def conduct_tick(core, timings):
        try:
            return original(core, timings)
        finally:
            _maybe_start(core, log)
    conduct_tick._vector_motion = True
    for name in ('_vector_band', '_vector_pressure'):
        if getattr(original, name, False):
            setattr(conduct_tick, name, True)
    DR.conduct_tick = conduct_tick
    return True


def install(gw, log=print):
    """Install Pawprints movement narration on the Vector-mode core, after vector_pressure."""
    cls = gw.GwendolynCore
    for name in ('INITIATED_PREFIXES', 'SPACING_ONLY_PREFIXES'):
        prefixes = getattr(SN, name)
        if 'MOTION' not in prefixes:
            setattr(SN, name, tuple(prefixes) + ('MOTION',))
    if not getattr(SN.live_state, '_vector_motion', False):
        live = SN.live_state

        def live_state(core):
            text = live(core)
            extra = pawprints_now(core) if _enabled(core) and not closing(core) else ''
            return f'{text}\n{extra}' if extra else text
        live_state._vector_motion = True
        for name in ('_vector_pressure',):
            if getattr(live, name, False):
                setattr(live_state, name, True)
        SN.live_state = live_state
    if not getattr(cls.proactive_tick, '_vector_motion', False):
        tick = cls.proactive_tick

        def proactive_tick(self):
            try:
                return tick(self)
            finally:
                _maybe_start(self, log)
        proactive_tick._vector_motion = True
        if getattr(tick, '_vector_pressure', False):
            proactive_tick._vector_pressure = True
        cls.proactive_tick = proactive_tick
    autonomous = _wrap_conduct_tick(log)
    log(f'{TAG} installed: Pawprints movement lines' + ('' if autonomous else ' (no autonomous conduct_tick)'))
    return ['vector_motion']
