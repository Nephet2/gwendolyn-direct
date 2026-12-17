"""Session narration in Vector + Omni (Gwendolyn-Turn-AB, 2026-11-30). Vector mode only.

Signal Lab's narration (session_narration.py) loaded as this module's own copy and bound to Vector:
she starts about 30% of turns herself, at most 2 in a row, at least 60 s apart, never within 25 s of
anyone speaking, with callbacks to what the user said and the current part of the session brief. Her
check-ins (proposals, intensity moves, autonomous changes) count toward her share and the spacing.

Vector differences:
- the session is open while Vector is running and her autonomous session isn't held;
- she sees Vector's live state, and her line may not propose or name a Vector setting;
- her line is published as words only (vector_band.line_only): in Delegated autonomy the app would
  otherwise act on a setting it names, or speak a queued receipt in its place;
- a check-in that ends in silence (the app drops a repeated or no-op proposal without a word) falls
  through to a narration beat, if the narration rules allow one now.
The app's own 35-second narrator ("frequent_narration") stays off. Runtime patch only.
"""
import time
import importlib.util
import re
import sys
from pathlib import Path

import vector_band
import vector_voice   # 2026-12-05: one floor; his turn gives him room

HERE = Path(__file__).resolve().parent

# session_narration, as this module's own copy (Signal Lab keeps its copy and its names).
_spec = importlib.util.spec_from_file_location('vector_session_narration', HERE / 'session_narration.py')
SN = importlib.util.module_from_spec(_spec)
sys.modules['vector_session_narration'] = SN
_spec.loader.exec_module(SN)
SN.LO = vector_band.LO
SN.bind({'_cfg': vector_band._cfg})

_GW = None
PROPOSAL_TALK = re.compile(r"\b(?:i propose|i suggest|shall i|should i|would you like me to|let me (?:set|change|switch))\b", re.I)
SETTING_TALK = re.compile(r"\b(?:texture|variation|symphony\s+mix|balanced classic|contrary motion|call\s*(?:&|and)\s*response|anchored groove|velvet drift|kinetic pulse|prostate harmony|harmony style|warm interval|undertow|counterpoint|tidal swell|stroke shaping|stroke smoothing|virtual inertia|soft reversals|duty cycle|pulse feel|pulse[^.!?]{0,20}\brestless|restless(?:ness)?[^.!?]{0,20}\bpulse|restless(?:ness)? (?:off|low|medium|high)|tempo|stroke range|vector|(?:glans|shaft|base|root|prostate|"
                          r"perineum|anal|top|bottom) focus)\b", re.I)  # "focus on my voice" stays


def session_running(core):
    return vector_band._session_active(core)


def session_state(core):
    if not bool(vector_band._cfg(core, 'vector_narration_enabled', True)):
        return 'off'
    if not session_running(core):
        return 'no_session'
    if vector_band._session_held(core):
        return 'held'
    return None


def _vector_state_cached(core):
    state = getattr(core, 'last_live_state', None)
    if not isinstance(state, dict) or ('activity_rules' not in state and 'orchestra' not in state):
        getter = getattr(core, 'vector_get', None)
        if callable(getter):
            try:
                state = getter('/v1/state', timeout=0.5)
            except Exception:
                state = None
    return state if isinstance(state, dict) else {}


def _narration_cue(core):
    """Read Vector's setting-free, number-free script feel & orchestra cues if present."""
    state = _vector_state_cached(core)
    parts = []
    rules = state.get('activity_rules')
    if isinstance(rules, dict) and rules.get('narration_cue'):
        parts.append(str(rules['narration_cue']).strip())
    orch = state.get('orchestra')
    if isinstance(orch, dict) and orch.get('available'):
        overture = str(orch.get('overture_hint') or '').strip()
        if overture:
            parts.append(overture)
        lead = orch.get('lead_in')
        if isinstance(lead, dict) and lead.get('prompt_hint'):
            parts.append(str(lead['prompt_hint']).strip())
    return ' '.join(p for p in parts if p)


def _lead_in_event_key(core):
    orch = _vector_state_cached(core).get('orchestra')
    if not isinstance(orch, dict) or not orch.get('available'):
        return None
    lead = orch.get('lead_in')
    if isinstance(lead, dict) and lead.get('event_key'):
        return str(lead['event_key'])
    return None


def live_state(core):
    try:
        base = str(core.live_context())
    except Exception:
        base = '{}'
    cue = _narration_cue(core)
    if cue:
        base = (base + '\nSCRIPT FEEL & ORCHESTRA CUE (colour your tone, pacing, and foreshadowing naturally; '
                'never mention Vector, rules, settings, or numbers): ' + cue)
    return base


def line_ok(core, sentence):
    """Narration never proposes, names or (through Delegated autonomy) triggers a Vector setting."""
    if PROPOSAL_TALK.search(sentence) or SETTING_TALK.search(sentence):
        return False
    parse = getattr(_GW, 'direct_vector_action', None)
    try:
        return not (parse and parse(sentence, vector_stopped=False))
    except Exception:
        return False


def publish(core, line):
    with vector_band.line_only(core):
        return core._publish_reply(line)


RULES = ("Follow the selected response verbosity. Do not propose anything, and do not name or suggest any Vector "
         "setting (texture, focus, variation, tempo, stroke). Never claim that you changed, started, adjusted or "
         "stopped anything in Vector, and never say the intensity is going up, coming down, rising or falling. "
         "Never mention timers, numbers, percentages, levels or internal state. No generic wellbeing questions.")
# 2026-12-05 later (live test 18:26): callbacks re-answered what she had already answered, 1-3 minutes late.
# Now the beat is hers: she says what she likes; his recent words are in the history if she wants a thread.
FREE = ("SESSION NARRATION, unprompted. Say what you'd like to him right now, in character: something you notice "
        "in him, what you're enjoying, where you're taking him, or a thread from earlier if one still interests "
        "you. Don't answer again what you've already answered, and don't repeat what you've just said. ")
NARRATION_PROMPT = {
    'callback': FREE + RULES,
    'brief': (FREE + "If it suits you, you could bring in this part of tonight's plan: «{item}».{used} Don't "
              "announce it as a plan, and don't greet him or set the scene from the start again. " + RULES),
}

for _name, _value in {
        'PHASE': 'vector-narration', 'LOG_TAG': 'vector_narration', 'LIVE_HEADING': 'LIVE VECTOR STATE NOW:',
        'session_running': session_running, 'session_state': session_state, 'live_state': live_state,
        'line_ok': line_ok, 'publish': publish, 'RULES': RULES, 'NARRATION_PROMPT': NARRATION_PROMPT,
        # Lines she starts herself in Vector mode. Intensity cues (OVERLAY-CUE) and controller housekeeping
        # (RECOVERY) report a change: spacing yes, share no, as the user ruled for conductor reports (model run
        # 20261130-224313: counted as share, 7 cues in 20 minutes kept narration blocked).
        'INITIATED_PREFIXES': ('OVERLAY-CUE', 'PROACTIVE', 'VECTOR-AUTO', 'VECTOR-MOTION', 'OPEN', 'BRIEF',
                               'PRESENCE', 'RECOVERY', 'NARRATION'),
        'SPACING_ONLY_PREFIXES': ('OVERLAY-CUE', 'RECOVERY')}.items():
    setattr(SN, _name, _value)


_record_his = SN.record_his


def record_his(core, text, now):
    """2026-12-05 one voice: his turn also gives him room on the shared floor (vector_voice.HIS_ROOM)."""
    _record_his(core, text, now)
    vector_voice.heard(core, now)


SN.record_his = record_his

_gates_pass = SN.gates_pass
_choose_words = SN.choose_words


def gates_pass(core, nar, now):
    """2026-12-05 later: narration waits for the shared one-voice floor.
    Orchestra lead-in: if a major planned peak/build event is 7-14 s away and we haven't
    spoken a lead-in for it yet, allow a timely beat once the voice floor is open."""
    ok, reason = _gates_pass(core, nar, now)
    if not ok:
        lead_key = _lead_in_event_key(core)
        seen = getattr(core, '_vn_lead_in_seen', None)
        if seen is None:
            seen = set()
            core._vn_lead_in_seen = seen
        if lead_key and lead_key not in seen and reason in ('spacing', 'share'):
            floor_ok, why = vector_voice.floor_open(core, 'remark', now)
            if floor_ok:
                seen.add(lead_key)
                return True, 'orchestra_lead_in'
            return False, f'floor_{why}'
        return ok, reason
    ok, why = vector_voice.floor_open(core, 'remark', now)
    if ok:
        lead_key = _lead_in_event_key(core)
        if lead_key:
            seen = getattr(core, '_vn_lead_in_seen', None)
            if seen is None:
                seen = set()
                core._vn_lead_in_seen = seen
            seen.add(lead_key)
    return (True, 'ok') if ok else (False, f'floor_{why}')


def choose_words(core, source, item, used=()):
    """Her free line; the advisors' notes and her recent openings go in with the prompt."""
    extra = [x for x in (vector_voice.notes_block(core), vector_voice.openings_block(core)) if x]
    if not extra:
        return _choose_words(core, source, item, used)
    saved = SN.NARRATION_PROMPT
    tail = ''.join('\n' + x.replace('{', '{{').replace('}', '}}') for x in extra)   # .format() follows
    SN.NARRATION_PROMPT = {k: v + tail for k, v in saved.items()}   # one narration thread: no race
    try:
        return _choose_words(core, source, item, used)
    finally:
        SN.NARRATION_PROMPT = saved


SN.gates_pass = gates_pass
SN.choose_words = choose_words

START_CHECK_SECONDS = 5.0


def install(gw, log=print):
    """Install narration on the Vector-mode core, after vector_band. Returns the applied names."""
    global _GW
    _GW = gw
    cls = gw.GwendolynCore
    if not hasattr(cls, '_game_timings'):  # level_overlay adds it; narration must not depend on the band
        cls._game_timings = staticmethod(lambda: gw.Timings())
    SN.install(gw, cls, log, decision='_run_proactive_proposal')

    enqueue = cls.enqueue_voice

    def enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        self._vn_spoken = getattr(self, '_vn_spoken', 0) + 1
        if str(voice_id or '').startswith('NARRATION'):   # 2026-12-05 later: narration takes the shared floor
            vector_voice.spoke(self, 'remark')
            vector_voice.remember_opening(self, text)
        return enqueue(self, text, timings, voice_id, *args, **kwargs)
    cls.enqueue_voice = enqueue_voice

    checkin = cls._run_proactive_proposal

    def run_proactive_proposal(self):
        before = getattr(self, '_vn_spoken', 0)
        try:
            return checkin(self)
        finally:
            if getattr(self, '_vn_spoken', 0) == before:
                try:
                    if SN.narrate_once(self, log):
                        log('PATCH vector_narration spoke after a silent check-in')
                except Exception as error:  # narration must never take the check-in down
                    log(f'PATCH vector_narration after check-in failed: {error}')
    cls._run_proactive_proposal = run_proactive_proposal

    tick = cls.proactive_tick

    def proactive_tick(self):  # 2026-12-01: start the loop once Vector runs, not on the first app check-in
        tick(self)
        thread = (getattr(self, '_narration', None) or {}).get('thread')
        now = time.monotonic()
        if (thread is not None and thread.is_alive()) or getattr(self, '_narration_stopped', False):
            return
        if now - float(getattr(self, '_vn_start_check_at', 0.0) or 0.0) < START_CHECK_SECONDS:
            return
        self._vn_start_check_at = now
        try:
            if session_running(self):
                SN._ensure_thread(self, log)
        except Exception as error:  # narration must never take the tick down
            log(f'PATCH vector_narration start failed: {error}')
    cls.proactive_tick = proactive_tick
    log('PATCH vector_narration installed: session narration for Vector')
    return ['vector_narration']
