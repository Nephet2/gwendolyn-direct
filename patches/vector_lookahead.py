"""Vector effects chosen from the script lookahead (2026-12-15).

Vector v106 holds an effect asked for in a rest period until the script moves (up to 10 s), or declines
it (409, resting) when its locked timeline shows no movement coming: an effect on the rest-level volume
is hardly felt. This patch makes Gwendolyn work with that, using the timeline Vector already puts in
/v1/state (synced, now, next_10_seconds, next_30_seconds.energy_trend, remaining_seconds):

- her autonomous effect beat waits while the script rests (retries a minute later);
- her autonomous pick is weighted by the moment: before a build Countdown / Cum tease / Tantalize,
  near a peak Edge / Spike / Cum / Throb, in calm stretches Breath / Heartbeat / Caress / Calm;
  an effect longer than what is left of the script is not picked;
- a held effect is voiced as "starts as soon as the script moves again", a declined one as
  "the script is resting", never as running or as a failed change.

Without a timeline lock nothing changes: picks stay as vector_events/vector_feel make them.
Install after vector_feel.
"""
import random
import threading
import time

TAG = 'PATCH vector_lookahead'
BANDS = ('relaxing', 'moderate', 'challenging', 'testing')
PREFER = {
    'building': ('mcb_orgasm_countdown', 'CH_cum_tease', 'clutch_tantalize', 'mcb_intensity_build', 'mcb_tease'),
    'peak': ('mcb_edge', 'clutch_spike', 'cum', 'mcb_throb', 'shiver', 'tap_tap'),
    'calm': ('breath', 'heartbeat', 'caress', 'mcb_calm', 'clutch_tranquil', 'mcb_release'),
}
# Hard exclusions so an autonomous pick never clashes with the script's dramatic phase.
EXCLUDE = {
    'peak': frozenset({'mcb_release', 'mcb_calm', 'clutch_tranquil', 'breath', 'caress'}),
    'building': frozenset({'mcb_release', 'mcb_calm', 'clutch_tranquil'}),
    'calm': frozenset({'clutch_spike', 'mcb_edge', 'cum', 'mcb_orgasm_countdown', 'mcb_throb'}),
}
TIMELINE_EVENT_YIELD_SECONDS = 18.0
TIMELINE_EVENT_CLEARANCE_SECONDS = 4.0
PREFER_WEIGHT = 4.0
REST_DECLINE_FRESH = 20.0          # seconds a resting refusal colours her confirmation
EFFECT_PATHS = ('/v1/event/trigger', '/v1/effect')
NOTE = (" Effects only register while the script is moving: in a rest period Vector waits for the script to "
        "move, or declines if it stays resting. Never say an effect is running before it has started.")
_local = threading.local()


def _rank(band):
    return BANDS.index(band) if band in BANDS else None


def moment(state):
    """'rest', 'building', 'peak', 'calm' or 'steady' from Vector's locked timeline; None without a lock."""
    t = (state or {}).get('timeline') if isinstance(state, dict) else None
    if not isinstance(t, dict) or not t.get('synced'):
        return None
    now = t.get('now') or {}
    near = t.get('next_10_seconds') or {}
    far = t.get('next_30_seconds') or {}
    if now.get('activity') != 'active' and near.get('activity') != 'active':
        return 'rest'
    now_rank, near_rank = _rank(now.get('energy_band')), _rank(near.get('energy_band'))
    if far.get('energy_trend') == 'building' or (
            now_rank is not None and near_rank is not None and near_rank > now_rank):
        return 'building'
    top = max([r for r in (now_rank, near_rank) if r is not None], default=None)
    if top is not None and top >= 2:
        return 'peak'
    if far.get('energy_trend') == 'easing' or top == 0:
        return 'calm'
    return 'steady'


def remaining(state):
    t = (state or {}).get('timeline') if isinstance(state, dict) else None
    try:
        return float(t.get('remaining_seconds')) if isinstance(t, dict) and t.get('synced') else None
    except (TypeError, ValueError):
        return None


def weighted_choice(choices, kind, rng):
    preferred = set(PREFER.get(kind, ()))
    weights = [PREFER_WEIGHT if c in preferred else 1.0 for c in choices]
    pick = rng.uniform(0.0, sum(weights))
    for choice, weight in zip(choices, weights):
        pick -= weight
        if pick <= 0.0:
            return choice
    return choices[-1]


def install(gw, log=print):
    try:
        import vector_events as VE
    except ImportError:
        log(f'{TAG}: no vector_events; skipped')
        return []
    cls = gw.GwendolynCore
    if getattr(cls, '_vector_lookahead_installed', False):
        return []
    cls._vector_lookahead_installed = True
    try:
        import vector_feel as VF
        spans = {k: v[2] for k, v in VF.EFFECTS.items()}
        not_autonomous = set(getattr(VF, 'NOT_AUTONOMOUS', ()))
    except ImportError:
        spans, not_autonomous = {}, set()

    # 1. Remember the state each read; while the autonomous beat runs, a resting script counts as busy.
    read_state = VE._events_state

    def _events_state(core):
        state, events = read_state(core)
        if isinstance(state, dict):
            core._vector_lookahead_state = state
            if getattr(_local, 'autonomous', False) and not events.get('active'):
                if moment(state) == 'rest':
                    events = {**events, 'active': ['(script resting)']}
                    log(f'{TAG} autonomous effect waits: the script is resting')
                else:
                    tl_ev = state.get('timeline_events') or {}
                    if isinstance(tl_ev, dict) and tl_ev.get('enabled') and tl_ev.get('loaded'):
                        nxt = tl_ev.get('next_event_in_seconds')
                        yield_s = float((getattr(core, 'cfg', None) or {}).get(
                            'timeline_event_yield_seconds', TIMELINE_EVENT_YIELD_SECONDS))
                        if tl_ev.get('active') or (isinstance(nxt, (int, float)) and nxt <= yield_s):
                            events = {**events, 'active': ['(timeline event scheduled)']}
                            log(f'{TAG} autonomous effect yields to scheduled timeline event (next in {nxt}s)')
        return state, events
    VE._events_state = _events_state

    tick = VE.event_tick

    def event_tick(*args, **kwargs):
        _local.autonomous = True
        try:
            return tick(*args, **kwargs)
        finally:
            _local.autonomous = False
    VE.event_tick = event_tick

    # 2. Pick by the moment: restrict the shared list to the chosen event, then let the inner pick
    #    (vector_feel: availability, lengths) size it.
    pick = VE.pick

    def pick_by_moment(core, rng=random):
        state = getattr(core, '_vector_lookahead_state', None)
        kind = moment(state)
        if kind is None or kind == 'rest':
            return pick(core, rng)
        available = getattr(core, '_vector_effects_available', None)
        recent = set(VE._st(core, 0.0)['recent'])
        left = remaining(state)
        tl_ev = (state.get('timeline_events') or {}) if isinstance(state, dict) else {}
        next_tl_ev = (
            float(tl_ev['next_event_in_seconds'])
            if (isinstance(tl_ev, dict) and tl_ev.get('enabled') and tl_ev.get('loaded')
                and isinstance(tl_ev.get('next_event_in_seconds'), (int, float)))
            else None
        )
        excluded = EXCLUDE.get(kind, frozenset())
        choices = []
        for event in VE.EVENTS:
            if event in not_autonomous or event in recent or event in excluded:
                continue
            if event in spans and available is not None and event not in available:
                continue
            shortest = spans.get(event, (VE.MIN_SECONDS,))[0]
            if left is not None and shortest + 5.0 > left:
                continue
            if next_tl_ev is not None and shortest + TIMELINE_EVENT_CLEARANCE_SECONDS > next_tl_ev:
                continue
            choices.append(event)
        if not choices:
            return pick(core, rng)
        chosen = weighted_choice(choices, kind, rng)
        saved = dict(VE.EVENTS)
        try:
            for event in list(VE.EVENTS):
                if event != chosen:
                    VE.EVENTS.pop(event)
            core._vector_effects_available = (None if available is None else set(available) | {chosen})
            event, seconds = pick(core, rng)
        finally:
            VE.EVENTS.clear()
            VE.EVENTS.update(saved)
            core._vector_effects_available = available
        if left is not None:
            seconds = min(seconds, max(spans.get(event, (VE.MIN_SECONDS,))[0], left - 5.0))
        if next_tl_ev is not None:
            seconds = min(seconds, max(spans.get(event, (VE.MIN_SECONDS,))[0],
                                       next_tl_ev - TIMELINE_EVENT_CLEARANCE_SECONDS))
        log(f'{TAG} picked {event} for a {kind} stretch')
        return event, seconds
    VE.pick = pick_by_moment

    # 3. Keep Vector's resting refusal (raise_for_status drops its body).
    post = cls.vector_post

    def vector_post(self, path, payload, timeout=3.0):
        try:
            return post(self, path, payload, timeout=timeout)
        except Exception as error:
            response = getattr(error, 'response', None)
            if path in EFFECT_PATHS and getattr(response, 'status_code', None) == 409:
                try:
                    body = response.json()
                except Exception:
                    body = {}
                if isinstance(body, dict) and body.get('resting'):
                    self._vector_rest_decline = (time.monotonic(), (payload or {}).get('event')
                                                 or (payload or {}).get('effect'))
            raise
    cls.vector_post = vector_post

    def _label(event):
        entry = VE.EVENTS.get(event)
        return entry[0] if entry else 'That effect'

    confirm = cls._grounded_confirmation

    def _grounded_confirmation(self, ledger=None):
        ledger = self.last_action_ledger if ledger is None else ledger
        executed = (ledger or {}).get('executed') or []
        failed = (ledger or {}).get('failed') or []
        if executed and executed[-1].get('name') == 'vector_trigger_event':
            item = executed[-1]
            accepted = (item.get('result') or {}).get('accepted') or {}
            if isinstance(accepted, dict) and accepted.get('held'):
                event = (item.get('args') or {}).get('event')
                seconds = accepted.get('duration_seconds')
                span = f', then runs for about {int(round(float(seconds)))} seconds' if seconds else ''
                return f'Done. {_label(event)} starts as soon as the script moves again{span}.'
        if not executed and failed and failed[-1].get('name') == 'vector_trigger_event':
            decline = getattr(self, '_vector_rest_decline', None)
            if decline and time.monotonic() - decline[0] < REST_DECLINE_FRESH:
                event = decline[1] or (failed[-1].get('args') or {}).get('event')
                return (f'The script is resting just now, so {_label(event)} would hardly register. '
                        'Ask me again once it picks back up.')
        return confirm(self, ledger)
    cls._grounded_confirmation = _grounded_confirmation

    VE.NOTE = VE.NOTE + NOTE
    log(f'{TAG} installed: picks follow the script lookahead, rests respected')
    return ['vector_lookahead:rest', 'vector_lookahead:pick', 'vector_lookahead:words']
