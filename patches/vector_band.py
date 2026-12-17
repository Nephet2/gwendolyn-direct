"""Gwendolyn's intensity moves in Vector mode (Gwendolyn-Turn-AB, 2026-11-30). Vector + Omni only.

Vector alpha95 has an opt-in "Gwendolyn level ±15%" band: a separate multiplier for its two
ReStim outputs, Primary and Prostate. This module lets Gwendolyn move them, each on its own, at
her normal check-ins (`_run_proactive_proposal`), in a normal funscript session and in her
autonomous Vector session alike, only while the box is ticked and Vector is running. The
decisions, timing rules, honesty checks and mercy/stop handling are level_overlay.py's, the same
code as Signal Lab's per-lane intensity, loaded as a separate copy bound to the helpers below.

Vector's side (docs/2026-11-30-vector-intensity-band-design.md, review section): commands carry the
band's epoch, so a cue line that finishes after Stop or Neutral is refused and nothing moves;
Vector enforces the 5-minute ceiling itself; readback separates accepted from delivered.
With the "Primary three-phase only" control profile, only Primary moves.
The app is unchanged: everything is patched at runtime.

2026-12-01: in the app's autonomous Vector session the dual-ReStim rotation (gwendolyn_dual_restim)
owns every service tick, so the app's check-in, the only place she decided intensity, never ran.
While the rotation owns the tick, intensity has its own clock (AUTONOMOUS_LEVEL_SECONDS, brought
forward by heart rate and dialogue as before) and only her intensity decision runs, never the app's
full check-in, so it can't clash with the rotation's own texture and focus changes.
"""
import contextlib
import threading
import importlib.util
import re
import sys
import time
import uuid
from pathlib import Path

import vector_tease   # 2026-12-05: reverse-suggestion teases after a change
import vector_voice   # 2026-12-05: one floor for her unsolicited lines

HERE = Path(__file__).resolve().parent
LEVEL_PATH = '/v1/director/level'
NAMES = {'left': 'Primary', 'right': 'Prostate'}           # level_overlay's lanes -> Vector's outputs
OUTPUT_OF = {'left': 'primary', 'right': 'prostate'}
STOPPED_STATES = ('stopped', 'neutral')
PRIMARY_ONLY = 'Primary three-phase only'                 # vector_capabilities.PRIMARY
STATUS_WINDOW_SECONDS = 600.0
CEILING_MARGIN_SECONDS = 30.0   # no new move this close to Vector's own ceiling (review I1)
GREEN_MAX_SECONDS, BACKSTOP_SECONDS = 280.0, 20.0  # her forced end always lands before Vector's 300 s
AUTONOMOUS_LEVEL_SECONDS = 300.0   # her intensity clock while the autonomous rotation owns the tick
ROTATION_PAUSE_SECONDS = 20.0      # the rotation's next change waits this long after an intensity line
RAISE_MARGIN_SECONDS = 60.0        # 2026-12-05 evening: no raise this close to her forced end of a raised period
DID_IT = re.compile(r"\bdid (?:that|it) (?:happen|work|change|take)\b|\bwhat(?:'s| has| have)? changed\b", re.I)

# Vector wording for the overlay's fixed replies.
GAME_BAND_OFF = ("To do that, tick “Gwendolyn level ±15%” in Vector first. Until then I can only change "
                 "texture, not level.")
GAME_NO_BAND = "This Vector can't change level for me yet. It needs alpha95 or later."
GAME_NOT_PLAYING = "Vector isn't running yet. Resume it first, then I'll decide when it rises and falls."
GAME_STOPPED = "Game over. I've brought both outputs back to your baseline."
GAME_STOP_UNVERIFIED = ("I've ended it, but Vector didn't confirm both outputs went back to your baseline. "
                        "Please check Vector.")
VECTOR_LINES = {
    'NEEDS_SESSION': "Resume Vector first, then I'll decide when it rises and falls.",
    'MERCY_UNVERIFIED': ("Mercy, then. I've asked Vector for your baseline, but it didn't confirm it. "
                         "Please check Vector."),
    'MERCY_EASING_UNVERIFIED': "Mercy, then. I've asked Vector to ease off, but it didn't confirm it. Please check Vector.",
    'TURNED_DOWN_UNVERIFIED': ("All right. I've asked Vector for your baseline, but it didn't confirm it. "
                               "Please check Vector."),
    'TURNED_DOWN_EASING_UNVERIFIED': ("All right. I've asked Vector to ease off, but it didn't confirm it. "
                                      "Please check Vector."),
}

# level_overlay, as this module's own copy (Signal Lab keeps its copy and its names).
_spec = importlib.util.spec_from_file_location('vector_level_overlay', HERE / 'level_overlay.py')
LO = importlib.util.module_from_spec(_spec)
sys.modules['vector_level_overlay'] = LO
_spec.loader.exec_module(LO)


# ---- helpers bound into level_overlay ----------------------------------------------------------
def _cfg(core, key, default):
    try:
        return core.cfg.get(key, default)
    except Exception:
        return default


def _vector_state(core, timeout=1.0):
    try:
        return core.vector_get('/v1/state', timeout=timeout) or {}
    except Exception:
        return {}


def _running(state):
    engine = str(state.get('engine_state') or ('Running' if state.get('running', True) else 'Stopped'))
    return bool(state) and engine.strip().lower() not in STOPPED_STATES


def _restricted(core):
    return (getattr(core, 'profile', None) or {}).get('vector_control_profile') == PRIMARY_ONLY


def _game_live(core):
    """Vector's state in the shape level_overlay reads (Signal Lab's level_band field names)."""
    state = _vector_state(core)
    band = state.get('level_band')
    mapped = None
    if isinstance(band, dict):
        mapped = dict(band, left_offset_percent=band.get('primary_offset_percent'),
                      right_offset_percent=band.get('prostate_offset_percent'))
    return {'playing': _running(state), 'headphone_monitor': {'audible': True}, 'level_band': mapped,
            'engine_state': state.get('engine_state')}


def _game_idle(core):
    queue = getattr(core, 'voice_queue', None)
    return (getattr(core, '_game_speaking', 0) == 0 and getattr(core, '_game_turns', 0) == 0
            and (queue is None or queue.unfinished_tasks == 0)
            and not vector_voice.just_spoke(core)   # 2026-12-05 evening: a timer line waits after another line
            and time.monotonic() - float(getattr(core, 'last_conversation_activity_at', 0.0) or 0.0)
            >= float(_cfg(core, 'signal_game_quiet_seconds', 2.0)))


def _game_record(core, cue, offset, outcome, right=None):
    """What "did that happen?" answers from: the last level change and its outcome."""
    args = {'cue': cue, 'offset': offset}
    if right is not None:
        args.update(left=offset, right=right)
    core._signal_last_control = {'name': 'game_level', 'args': args, 'result': {}, 'outcome': outcome,
                                 'at': time.monotonic()}


def _post_level(core, offset, tag, log, hold=None, right=None):
    """Ask Vector for both outputs' levels and confirm from its readback. A cue line's own epoch
    (captured when it was announced) goes with it, so Stop in between makes it stale: 'refused'."""
    left = float(offset)
    right = left if right is None else float(right)
    if _restricted(core):
        right = 0.0  # Primary three-phase only: Prostate is not used
    ov = getattr(core, '_overlay', None) or {}
    if tag == 'overlay':
        epoch = ov.pop('vector_epoch', None)
        if epoch is None:  # the epoch could not be read when her line was announced (review I2)
            log('PATCH vector_band refused a cue: its epoch was not known when it was announced')
            return 'refused'
    else:
        epoch = (_vector_state(core).get('level_band') or {}).get('epoch', 0)
    request = f'gw-{tag}-{uuid.uuid4().hex[:8]}'
    ceiling = min(300.0, (LO.GREEN_MAX_SECONDS + LO.BACKSTOP_SECONDS) * LO._scale(core))
    payload = {'primary': left, 'prostate': right, 'request_id': request, 'epoch': epoch,
               'ceiling_seconds': ceiling}
    if hold is not None:
        payload['hold'] = bool(hold)
    try:
        response = core.session.post(str(core.cfg['vector_base']).rstrip('/') + LEVEL_PATH, json=payload, timeout=2.0)
        status = response.status_code
        try:
            result = response.json()
        except ValueError:
            result = {}
    except Exception as error:
        status, result = 0, {'ok': False, 'error': str(error)}
    core._journal_event('game_level_dispatched', {'request_id': request, 'primary': left, 'prostate': right,
                                                  'epoch': epoch, 'status': status, 'result': result})
    if status != 200 or not result.get('ok'):
        log(f'PATCH vector_band level request refused ({status}): {result.get("error")}')
        return 'refused'
    band = result.get('level_band') or {}
    deadline = time.monotonic() + 1.0
    while True:
        if (band.get('request_id') == request and abs(float(band.get('primary_offset_percent', 99)) - left) < 0.01
                and abs(float(band.get('prostate_offset_percent', 99)) - right) < 0.01):
            return 'verified'
        if time.monotonic() >= deadline:
            return 'unverified'
        time.sleep(0.05)
        band = _vector_state(core, timeout=0.3).get('level_band') or {}


@contextlib.contextmanager
def line_only(core):
    """Publish her line as words only (2026-11-30 live session). With Delegated autonomy the app's
    _publish_reply acts on any Vector setting a line names and swaps in its receipt; queued conductor
    receipts also replace an autonomous line. An intensity or narration line must do neither: the
    receipts stay queued for her next ordinary reply."""
    holder = getattr(core, 'director_thread', None)
    if holder is None:
        yield
        return
    previous = getattr(holder, 'omit_pending_reply', False)
    holder.omit_pending_reply = True
    try:
        yield
    finally:
        holder.omit_pending_reply = previous


def _session_active(core):
    """A Vector session she may move the level in: Vector running (normal funscript or autonomous)."""
    return _running(_vector_state(core))


def _session_held(core):
    return bool(getattr(core, 'vector_autonomous_active', False) and getattr(core, 'vector_autonomous_held', False))


def _rotation_owned(core):
    return bool(getattr(core, '_vb_rotation_owned', False) and getattr(core, 'vector_autonomous_active', False))


def _auto_interval(core):
    return AUTONOMOUS_LEVEL_SECONDS * LO._scale(core)


def _checkin_interval(core):
    if getattr(core, 'vector_autonomous_active', False):
        return float(core.vector_autonomous_interval_seconds() or 0.0)
    try:
        return float(core.proactive_interval_seconds() or 0.0)
    except Exception:
        return 0.0


def _schedule_after_minimum(core, ov, now):
    """After a fresh raise, Vector's next check-in comes just after her minimum (The user, 2026-11-30)."""
    green_min_auto = float(_cfg(core, 'signal_overlay_green_min_seconds', 180.0))
    if _rotation_owned(core):
        target = float(ov['phase']['since']) + (green_min_auto + LO.AFTER_MINIMUM_SECONDS) * LO._scale(core)
        core._vb_level_last = target - _auto_interval(core)
        return
    interval = _checkin_interval(core)
    if not interval:
        return
    green_min = float(_cfg(core, 'signal_overlay_green_min_seconds', 180.0))
    target = float(ov['phase']['since']) + (green_min + LO.AFTER_MINIMUM_SECONDS) * LO._scale(core)
    core.last_proactive_proposal_at = core.last_meaningful_vector_change_at = target - interval


def _bring_forward(core, now):
    """Move Vector's next check-in earlier (about 15 s from now), never later."""
    if _rotation_owned(core):
        interval = _auto_interval(core)
        target = now + LO.BRING_FORWARD_SECONDS * LO._scale(core)
        last = getattr(core, '_vb_level_last', None)
        if last is None or target < float(last) + interval:
            core._vb_level_last = target - interval
            return True
        return False
    interval = _checkin_interval(core)
    if not interval:
        return False
    target = now + LO.BRING_FORWARD_SECONDS * LO._scale(core)
    last = max(float(getattr(core, 'last_proactive_proposal_at', 0.0) or 0.0),
               float(getattr(core, 'last_meaningful_vector_change_at', 0.0) or 0.0))
    if target < last + interval:
        core.last_proactive_proposal_at = core.last_meaningful_vector_change_at = target - interval
        return True
    return False


PRIMARY_ONLY_PROMPT = (
    "INTENSITY CHANGES. You may change the intensity now as part of the conversation, or not. You control "
    "The user's Primary output within 15% above or below his baseline. Choose a direction (up, down or same) "
    "and how strongly: 'touch' (slight), 'noticeably', or 'fully' (to the limit). Raise it when he is settled: "
    "a low heart rate, slow breathing, or him saying it is relaxing or comfortable. Lower it when it is working "
    "too well, for example when he says it feels really good, or simply because you choose to draw out the ache "
    "and remind him who is in charge. The heart and breathing trends may justify only these changes, nothing "
    "else. They are an element of the session, not its focus: do not change it at every opportunity.\n"
    "Current state: {state}\n"
    "Allowed now: {allowed}.\n"
    "Return ONLY one JSON object: {{\"move\": \"change\" | \"none\", \"primary\": {{\"direction\": \"up\" | "
    "\"down\" | \"same\", \"strength\": \"touch\" | \"noticeably\" | \"fully\"}}, \"reason\": \"attention\" | "
    "\"control\" | \"settled\" | \"too good\", \"line\": \"one to three sentences in character that carry on "
    "the conversation and, as part of it, say plainly whether Primary goes up or comes down. Never say 'green "
    "light' or 'red light' or call it a game\"}}.")


# 2026-12-05 one voice: physiology brings a cue forward at most this often (Vector only), and her
# heart/breathing trends are background she may ignore, not the reason she gives.
PHYSIO_GAP = 240.0
CONTEXT_NOTE = ("His heart rate and breathing are background: use them or ignore them. Don't explain a change by "
                "them and don't open by describing how settled or relaxed he is. The reason is yours: whim, control, "
                "curiosity, mischief, or something he said.")


def _orchestra_gate_allowed(state, allowed):
    """Align autonomous level raises/drops with the funscript timeline, scheduled events & orchestra score."""
    gated = dict(allowed or {'raise': True, 'lower': True})
    if not isinstance(state, dict):
        return gated, ''
    orch = state.get('orchestra') or {}
    stage = str(orch.get('stage') or '').strip().lower() if isinstance(orch, dict) else ''
    tl = state.get('timeline') or {}
    if isinstance(tl, dict) and tl.get('synced'):
        now_w = tl.get('now') or {}
        near_w = tl.get('next_10_seconds') or {}
        far_w = tl.get('next_30_seconds') or {}
        now_act = str(now_w.get('activity') or '').lower()
        near_act = str(near_w.get('activity') or '').lower()
        if (now_act and now_act != 'active') or (near_act and near_act != 'active'):
            gated['raise'] = False
        if stage != 'pre_peak_dip':
            if (str(now_w.get('energy_band') or '').lower() == 'testing'
                    or str(far_w.get('energy_trend') or '').lower() == 'building'):
                gated['lower'] = False
    tl_ev = state.get('timeline_events') or {}
    if isinstance(tl_ev, dict) and tl_ev.get('enabled') and tl_ev.get('loaded'):
        nxt = tl_ev.get('next_event_in_seconds')
        if tl_ev.get('active') or (isinstance(nxt, (int, float)) and nxt <= 15.0):
            gated['lower'] = False
    rules = state.get('activity_rules') or {}
    parts = []
    cue = str(rules.get('narration_cue') or '').strip() if isinstance(rules, dict) else ''
    if cue:
        parts.append(cue)
    if isinstance(orch, dict) and orch.get('available'):
        for key in ('contrast_hint', 'counterpoint_hint'):
            val = str(orch.get(key) or '').strip()
            if val:
                parts.append(val)
    return gated, ' '.join(parts)


def choose_level_cue(core, context, allowed=None):
    """level_overlay's supervisor seam for Vector: Primary only under the restricted profile. No move in
    the last 30 s before Vector's own ceiling, and none from stale levels (review I1)."""
    allowed = dict(allowed or {'raise': True, 'lower': True})
    vstate = _vector_state(core)
    allowed, scene_cue = _orchestra_gate_allowed(vstate, allowed)
    if not allowed.get('raise') and not allowed.get('lower'):
        return None
    band = vstate.get('level_band') or {}
    left_in = band.get('positive_deadline_in_seconds')
    if left_in is not None and float(left_in) < CEILING_MARGIN_SECONDS * LO._scale(core):
        return None
    ov = getattr(core, '_overlay', None)
    if ov is not None and band.get('primary_offset_percent') is not None:
        reported = (float(band.get('primary_offset_percent') or 0.0), float(band.get('prostate_offset_percent') or 0.0))
        if reported != tuple(ov.get('levels') or (0.0, 0.0)):
            with ov['lock']:
                LO._set_phase(core, ov, LO.phase_for_levels(*reported), time.monotonic(), levels=reported)
            return None  # Vector moved under her (its ceiling, Stop, the box): decide again next check-in
    restricted = _restricted(core)
    template = PRIMARY_ONLY_PROMPT if restricted else LO.CUE_PROMPT
    _, narrative = core.narrative_context(proactive=True)
    prompt = template.format(state=LO.json.dumps(context, ensure_ascii=False), allowed=LO._allowed_words(allowed))
    tease = vector_tease.prompt_note(core)   # 2026-12-05: sometimes a "don't think about..." tease
    if tease:
        prompt = prompt + '\n' + tease
    cue_note = (f'SCENE FEEL (coordinate Primary & Prostate balance and your tone with this; '
                f'never mention Vector, rules, settings, or numbers): {scene_cue}') if scene_cue else ''
    extra = [CONTEXT_NOTE, cue_note, vector_voice.notes_block(core), vector_voice.openings_block(core)]   # 2026-12-05
    prompt = prompt + ''.join('\n' + x for x in extra if x)
    messages = ([{'role': 'system', 'content': core.system_prompt + '\n\n' + narrative}]
                + list(core.history[-8:]) + [{'role': 'user', 'content': prompt}])
    result = core.ollama_chat(messages, None, phase='signal-level-cue')
    shape = LO.parse_shape((result or {}).get('content'))
    if shape and restricted:
        shape['right'] = ('same', 'noticeably')
        if shape['left'][0] == 'same':
            return None
    return shape


# ---- "did that happen?" from what Vector delivered ---------------------------------------------
def _where(value):
    value = round(float(value or 0.0))
    return 'at your baseline' if value == 0 else f"{abs(value)}% {'above' if value > 0 else 'below'} your baseline"


def level_status(core, wait_seconds=1.0):
    """What the outputs are doing now, from a sample after the last request: muted and full-volume
    outputs are named as such, so she never claims a change that was not delivered."""
    deadline = time.monotonic() + wait_seconds
    band = (_vector_state(core).get('level_band') or {})
    while band and band.get('delivered_seq', 0) < band.get('request_seq', 0) and time.monotonic() < deadline:
        time.sleep(0.05)
        band = (_vector_state(core).get('level_band') or {})
    if not band:
        return "I can't read Vector's level right now. Please check Vector."
    if not band.get('enabled'):
        return "Gwendolyn level control is off in Vector, so both outputs are at your baseline."
    outputs = ('primary',) if _restricted(core) else ('primary', 'prostate')
    parts, plain = [], []
    for name in outputs:
        label = name.capitalize()
        offset = float(band.get(f'{name}_offset_percent') or 0.0)
        if band.get(f'{name}_muted'):
            parts.append(f"{label} is muted, so nothing changed there.")
        elif band.get(f'{name}_clipped') and offset > 0:
            parts.append(f"{label} was already at full volume, so it couldn't rise.")
        else:
            plain.append(f"{label} is {_where(offset)}")
    if parts:
        return ' '.join(([' and '.join(plain) + '.'] if plain else []) + parts)
    return 'Yes. ' + ' and '.join(plain) + '.'


# ---- the autonomous session's intensity clock (2026-12-01) ---------------------------------------
def _start(target):
    threading.Thread(target=target, daemon=True, name='VectorAutonomousLevel').start()


def autonomous_level_tick(core, log):
    """Called after the rotation handled a service tick. Starts her intensity decision when it is due
    and the moment is quiet. Returns True when it started one."""
    if not (getattr(core, 'vector_autonomous_active', False) and not getattr(core, 'vector_autonomous_held', False)):
        return False
    rotation = getattr(core, '_dual_restim_rotation', None)
    if rotation is None:                      # the rotation isn't running (outputs not both connected)
        return False
    now = time.monotonic()
    if getattr(core, '_vb_level_last', None) is None:
        core._vb_level_last = now             # first owned tick: the first move comes one interval in
        return False
    if now - float(core._vb_level_last) < _auto_interval(core):
        return False
    ok, why = vector_voice.floor_open(core, 'change', now)   # 2026-12-05 one voice
    if not ok:
        if not vector_voice.change_waiting(core):
            log(f'PATCH vector_voice deferred cue ({why})')
        vector_voice.set_change_waiting(core, True, now)
        return False
    awaiting = getattr(core, '_awaiting_vector_proposal_reply', None)
    if (getattr(rotation, 'pending', None) is not None or core.current_state != 'READY'
            or getattr(core, 'recording', False) or (awaiting and awaiting())):
        return False
    with core.proactive_lock:
        if core.proactive_inflight:
            return False
        core.proactive_inflight = True
    core._vb_level_last = now

    def run():
        director = getattr(core, 'director_thread', None)
        moved_before = getattr(core, 'last_conducted_decision_at', None)
        try:
            if director is not None:
                director.generation = core.current_voice_generation()
            LO._ensure_thread(core, log)
            LO.decide(core, lambda _core: None, log)   # her intensity decision only, never the app's check-in
            moved = getattr(core, 'last_conducted_decision_at', None) != moved_before
            log(f'PATCH vector_band autonomous level decision: {"move announced" if moved else "no move"}')
            if not moved:
                vector_voice.set_change_waiting(core, False)
            if moved:
                rotation.due = max(float(getattr(rotation, 'due', 0.0) or 0.0),
                                   time.monotonic() + ROTATION_PAUSE_SECONDS * LO._scale(core))
        except Exception as error:   # never let intensity take the autonomous session down
            log(f'PATCH vector_band autonomous level decision failed: {error}')
        finally:
            if director is not None:
                director.generation = None
            with core.proactive_lock:
                core.proactive_inflight = False
    _start(run)
    return True


def _wrap_rotation(log):
    try:
        import gwendolyn_dual_restim as DR
    except ImportError:
        log('PATCH vector_band skipped the autonomous level clock: no gwendolyn_dual_restim')
        return False
    original = DR.conduct_tick
    if getattr(original, '_vector_band', False):
        return True

    def conduct_tick(core, timings):
        # 2026-12-05 one voice: a due rotation change waits for the shared floor (never a pending apply).
        rotation = getattr(core, '_dual_restim_rotation', None)
        gated = False
        if (rotation is not None and getattr(core, 'vector_autonomous_active', False)
                and getattr(rotation, 'pending', None) is None):
            clock = getattr(rotation, 'clock', time.monotonic)
            if clock() >= float(getattr(rotation, 'due', 0.0) or 0.0):
                gated = True
                ok, why = vector_voice.floor_open(core, 'change')
                if not ok:
                    if not vector_voice.change_waiting(core):
                        log(f'PATCH vector_voice deferred rotation ({why})')
                    vector_voice.set_change_waiting(core, True)
                    core._vb_rotation_owned = True
                    return True
        handled = original(core, timings)
        if gated and getattr(getattr(core, '_dual_restim_rotation', None), 'pending', None) is None:
            vector_voice.set_change_waiting(core, False)   # it planned nothing to say
        core._vb_rotation_owned = bool(handled and getattr(core, 'vector_autonomous_active', False))
        if not core._vb_rotation_owned:
            core._vb_level_last = None
        else:
            try:
                autonomous_level_tick(core, log)
            except Exception as error:
                log(f'PATCH vector_band autonomous level tick failed: {error}')
        return handled
    conduct_tick._vector_band = True
    DR.conduct_tick = conduct_tick
    return True


# ---- install -----------------------------------------------------------------------------------
def install(gw, log=print):
    """Bind level_overlay to Vector and wrap the Vector-mode check-in. Returns the applied names."""
    cls = gw.GwendolynCore
    LO.bind({'_cfg': _cfg, '_game_idle': _game_idle, '_game_live': _game_live, '_game_record': _game_record,
             '_post_level': _post_level, 'GAME_BAND_OFF': GAME_BAND_OFF, 'GAME_NO_BAND': GAME_NO_BAND,
             'GAME_NOT_PLAYING': GAME_NOT_PLAYING, 'GAME_STOPPED': GAME_STOPPED,
             'GAME_STOP_UNVERIFIED': GAME_STOP_UNVERIFIED})
    LO.set_lane_names(NAMES, plural='outputs', article=False)
    LO.GREEN_MAX_SECONDS, LO.BACKSTOP_SECONDS = GREEN_MAX_SECONDS, BACKSTOP_SECONDS
    LO.PHYSIO_FORWARD_EVERY = PHYSIO_GAP   # 2026-12-05 one voice (Signal Lab keeps its own copy's 120 s)
    for name, text in VECTOR_LINES.items():
        setattr(LO, name, text)
    LO._session_active = _session_active
    LO._session_held = _session_held
    LO._bring_forward = _bring_forward
    LO._schedule_after_minimum = _schedule_after_minimum
    LO.choose_level_cue = choose_level_cue

    move_allowed_for = getattr(LO._move_allowed_for, '_vb_original', LO._move_allowed_for)

    def late_raise_guard(core, ov, raises, now):
        # 2026-12-05 evening (live 20:46): a raise 282 s into a raised period, ended 22 s later ("That was
        # very short"). No raise in the last RAISE_MARGIN_SECONDS before her forced end.
        phase = ov.get('phase') or {}
        if raises and phase.get('name') == 'green' and phase.get('since') is not None:
            scale = LO._scale(core)
            if LO.GREEN_MAX_SECONDS * scale - (now - float(phase['since'])) < RAISE_MARGIN_SECONDS * scale:
                return False
        return move_allowed_for(core, ov, raises, now)
    late_raise_guard._vb_original = move_allowed_for
    LO._move_allowed_for = late_raise_guard

    original_announce = LO.announce

    def quiet_move(core, cue, log_fn, offset=None, label=None, right=None):
        ov = LO._state(core)
        offset = LO.CUE_OFFSET.get(cue, 0.0) if offset is None else offset
        label = label or LO.CUE_SHORT.get(cue, LO.BASELINE_LABEL)
        generation = core.current_voice_generation()
        with ov['lock']:
            ov['cue_out'] = True
            ov['cue_generation'] = generation
            overlay_id = ov['id']
        action = {'overlay_cue': cue, 'offset': float(offset), 'overlay_id': overlay_id, 'cue': label}
        if right is not None:
            action.update(left=float(offset), right=float(right))
        log_fn(f'PATCH vector_band closing: {cue} without a line')
        return LO.apply_overlay_cue(core, 'CLOSING-QUIET', generation, action, log_fn)

    def announce(core, cue, line, log_fn, offset=None, label=None, right=None):
        # The cue line's epoch: if Stop or Neutral comes before it has played, its change is refused.
        LO._state(core)['vector_epoch'] = (_vector_state(core).get('level_band') or {}).get('epoch')  # None: unknown
        # 2026-12-05: her tease counts; only timer lines (red end, forced red) may get a stock one.
        timer = line in tuple(getattr(LO, 'RED_END_LINES', ())) + tuple(getattr(LO, 'FORCED_RED_LINES', ()))
        if timer and LO.closing_reason(core) == 'finish':
            # 2026-12-05 later (live 19:10): "Back where you were. I haven't finished with you." during his
            # goodbye. While he is closing, a timer move (red, back to baseline) happens without a line.
            return quiet_move(core, cue, log_fn, offset=offset, label=label, right=right)
        line = vector_tease.finish(core, line, log_fn, written_by='code' if timer else 'her')
        vector_voice.spoke(core, 'change')   # 2026-12-05 one voice: the floor, and her opening
        vector_voice.remember_opening(core, line)
        with line_only(core):
            return original_announce(core, cue, line, log_fn, offset=offset, label=label, right=right)
    LO.announce = announce

    LO.install(gw, cls, log, decision='_run_proactive_proposal', command='_handle_vector_autonomous_command')

    checkin = cls._run_proactive_proposal

    def run_proactive_proposal(self):
        # When an intensity move takes this check-in, the app's own finally never runs: clear the
        # in-flight flag and pace the next check-in from now, as a normal check-in would.
        before = getattr(self, 'last_conducted_decision_at', None)
        try:
            return checkin(self)
        finally:
            if getattr(self, 'last_conducted_decision_at', None) != before:
                now = time.monotonic()
                self.last_proactive_proposal_at = now
                self.last_meaningful_vector_change_at = now
            director = getattr(self, 'director_thread', None)
            if director is not None:
                director.generation = None
            lock = getattr(self, 'proactive_lock', None)
            if lock is not None:
                with lock:
                    self.proactive_inflight = False
    cls._run_proactive_proposal = run_proactive_proposal

    handle = cls.handle_text

    def handle_text(self, text, timings=None):
        record = getattr(self, '_signal_last_control', None) or {}
        if (DID_IT.search(str(text or '')) and record.get('name') == 'game_level'
                and time.monotonic() - float(record.get('at') or 0.0) <= STATUS_WINDOW_SECONDS):
            self._emit_local_turn(text, level_status(self), timings, 'TURN')
            return None
        return handle(self, text, timings)
    cls.handle_text = handle_text
    _wrap_rotation(log)
    log('PATCH vector_band installed: Gwendolyn level band for Vector (Primary, Prostate)')
    return ['vector_band']
