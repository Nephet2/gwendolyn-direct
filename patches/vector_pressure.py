"""vector_pressure (2026-12-03): Gwendolyn narrates the Civet control loop in Vector + Omni.

Vector's /v1/state carries pressure_control (the Civet response-curve loops). A watcher turns those
snapshots into squeeze / squeeze_again / recovered events and she speaks one short line about each,
in her own words, as if she were the one conducting. Narration only: nothing is posted to Vector.
Design: Gwendolyn-Turn-AB/docs/2026-12-03-civet-pressure-narration-design.md

Install after vector_narration (gwendolyn_entry.py: install_vector_pressure(gw, gw.log)).
Config: vector_pressure_narration (default true). Logs carry tags only, never her words.

2026-12-03 moods: she remembers his body tonight (episodes, in words) and has a mood that holds for
minutes and colours her lines and narration. Design: docs/2026-12-03-gwendolyn-moods-design.md"""
import collections
import re
import threading
import time

import vector_band
import vector_narration
import vector_together as VT   # 2026-12-04 step 6: read the Civet and the Pawprints together
import vector_tease          # 2026-12-05: gleeful while she is on a roll of teases
import vector_voice          # 2026-12-05: one floor for her unsolicited lines

SN = vector_narration.SN

POLL_SECONDS = 0.5
SQUEEZE_DRIVE = 0.35     # averaged pressure at least this far from CivLOW towards CivHIGH
SQUEEZE_CUT = 0.10       # and the loop has cut at least this much
RECOVERED_VALUE = 0.98
MIN_EPISODE = 3.0
LINE_GAP = 20.0
AGAIN_AFTER = 20.0
STALE_SECONDS = 8.0
HIS_QUIET = 4.0
AFTER_MOTION = 10.0      # 2026-12-04: no Civet line within this of a Pawprints movement line
EXIT_SECONDS = 5.0
FAIL_GRACE = 2.0         # failed /v1/state reads tolerated before an episode is dropped


# ---- events ---------------------------------------------------------------------------------------
def pick_loop(pc):
    """The watched loop snapshot: volume if its curve runs, else stroke; None when none, faulted or stale."""
    if not isinstance(pc, dict) or pc.get('fault'):
        return None
    if not (pc.get('sensor') or {}).get('fresh', False):
        return None
    settings = pc.get('settings') or {}
    if pc.get('enabled') and settings.get('volume_mode') == 'curve':
        chosen = pc.get('volume_loop')
    elif pc.get('stroke_enabled') and settings.get('stroke_mode') == 'curve':
        chosen = pc.get('stroke_loop')
    else:
        return None
    if not isinstance(chosen, dict):
        return None
    try:
        float(chosen['value']), float(chosen['drive'])
    except (KeyError, TypeError, ValueError):
        return None
    return chosen


def _cut(loop):
    return float(loop['drive']) >= SQUEEZE_DRIVE and float(loop['value']) <= 1 - SQUEEZE_CUT


class Detector:
    """Squeeze / recovery episodes over successive snapshots. Drive is relative to the tracked CivLOW,
    so baseline drift alone never makes an event."""

    def __init__(self):
        self.episode_start = None
        self.spoken_in_episode = False
        self.last_spoken = None
        self._previous = None
        self._failing_since = None
        self.episodes = []   # [start, end or None, recovered] for every squeeze tonight

    def _close(self, now=None, recovered=False):
        if self.episode_start is not None and self.episodes and self.episodes[-1][1] is None:
            self.episodes[-1][1], self.episodes[-1][2] = now, recovered
        self.episode_start, self.spoken_in_episode, self._previous = None, False, None

    def mark_spoken(self, now):
        self.last_spoken = now
        if self.episode_start is not None:
            self.spoken_in_episode = True

    def feed(self, pc, now, failed=False):
        """failed: the read itself failed (timeout, Vector busy). The episode survives FAIL_GRACE of those;
        only a real snapshot saying the loop is off, faulted or stale ends it at once."""
        if failed:
            self._failing_since = now if self._failing_since is None else self._failing_since
            if now - self._failing_since >= FAIL_GRACE:
                self._close(now)
            return None
        self._failing_since = None
        loop = pick_loop(pc)
        if loop is None:
            self._close(now)
            return None
        value, previous = float(loop['value']), self._previous
        self._previous = value
        if self.episode_start is None:
            if _cut(loop):
                self.episode_start, self.spoken_in_episode = now, False
                self.episodes.append([now, None, False])
                return 'squeeze'
            return None
        # Not 'decaying': Vector keeps that True until the value snaps onto the curve, long after 98%.
        if value >= RECOVERED_VALUE and now - self.episode_start >= MIN_EPISODE:
            spoken = self.spoken_in_episode
            self._close(now, recovered=True)
            return 'recovered' if spoken else None
        fresh_cut = _cut(loop) or (previous is not None and previous - value >= SQUEEZE_CUT)
        if (fresh_cut and now - self.episode_start >= AGAIN_AFTER
                and (self.last_spoken is None or now - self.last_spoken >= AGAIN_AFTER)):
            return 'squeeze_again'
        return None


# ---- words ----------------------------------------------------------------------------------------
# "Hold your nerve" is the name of one of her games (level_overlay) and narration strips it, so the
# squeeze themes say it another way.
# 2026-12-04: his tensing is an involuntary reflex, not him fighting her; she is wryly amused by his
# predicament and certain of her control (user's examples: "nice try", "three times the charm", "a record").
THEMES = {
    'squeeze': ["nice try, dear; his body thought it could slow things down, and it can't",
                "perhaps try relaxing next time and see if that works any better",
                "his reflexes are so predictable, and your control already has them in hand",
                "keep a dry count of his attempts; maybe the next one will be the charm",
                "wonder aloud what record the two of you might set tonight"],
    'squeeze_again': ["still at it, and it is still not working",
                      "he could try relaxing, though you doubt he will manage it just yet",
                      "your control is patient; it outlasts every reflex he has"],
    'recovered': ["there, you see, relaxing works so much better", "back with you, as you knew he would be",
                  "we haven't finished yet", "let him hear how much you are enjoying his predicament"],
}

PRESSURE_RULES = ("Speak only to him, in your own voice. No numbers, percentages, kPa, sensors, curves, baselines "
                  "or setting names. Never say the intensity, volume or anything else is going up or down. You may "
                  "say your control or conducting is working, and that you can feel him tense or let go. Don't say "
                  "'hold your nerve', 'green light' or 'red light'. No stage directions, no questions about how he "
                  "is.")
_FOCUS = (" This is a reaction to his body in this moment, not a reply to anything he said; leave the conversation "
          "for your next turn. Use fresh words, not stock phrases.")
_TENSED = ("SESSION MOMENT, unprompted. He just tensed and the pressure rose. It is an involuntary reflex, not fighting "
           "or defying you, and your control answers it every time; meet his predicament with dry, wry amusement and "
           "complete certainty. React in one or two short sentences, in character and in your current mood ({mood}): {theme}. You are the one controlling this, and it is "
           "working." + _FOCUS)
_TAIL = " {memory}{recent}{avoid} " + PRESSURE_RULES
PRESSURE_PROMPT = {
    'squeeze': _TENSED + _TAIL,
    'squeeze_again': _TENSED.replace('He just tensed', 'He is still tensing') + _TAIL,
    'recovered': ("SESSION MOMENT, unprompted. He has relaxed and come back to you, just as your control "
                  "made sure he would. One or two short sentences, dry and warmly amused, in character and in your current mood ({mood}): {theme}." + _FOCUS + _TAIL),
}

# 2026-12-18: optional Stairway balloon expansion mode (civet_sensor_mode='swell')
SWELL_THEMES = {
    'squeeze': [
        "his body is swelling and hardening against the restraint, giving him away completely",
        "feel how eagerly he is rising to meet the rhythm — impossible to hide",
        "every swell and pulse tells you exactly how deeply he is feeling this",
        "he is getting harder and fuller right under your hand, and you notice immediately",
        "let him hear how clearly you can feel his arousal rising against you",
    ],
    'squeeze_again': [
        "swelling again already — his body can't help answering every wave",
        "still hardening and pulsing right against the restraint",
        "another eager surge; his body is telling you everything before he says a word",
    ],
    'recovered': [
        "feeling him soften and settle back down nicely for a breather",
        "easing back down just as you paced it — calm, warm, and ready for the next build",
        "there, letting that surge subside cleanly while you hold the rhythm",
        "settled back down — and you know exactly how easily you can bring him right back up",
    ],
}
_SWELL_RULES = ("Speak only to him, in your own voice. No numbers, percentages, kPa, sensors, balloons, curves, "
                "baselines or setting names. Never say the intensity, volume or anything else is going up or down. "
                "You may say you can feel him swelling, hardening, pulsing, or settling back down. Don't say "
                "'hold your nerve', 'green light' or 'red light'. No stage directions, no questions about how he is.")
_SWELLED = ("SESSION MOMENT, unprompted. His arousal just surged — he swelled and hardened noticeably against the "
            "restraint, and your pacing answers it smoothly. React in one or two short sentences, in character and "
            "in your current mood ({mood}): {theme}." + _FOCUS)
_SWELL_TAIL = " {memory}{recent}{avoid} " + _SWELL_RULES
SWELL_PROMPT = {
    'squeeze': _SWELLED + _SWELL_TAIL,
    'squeeze_again': _SWELLED.replace('just surged — he swelled', 'is surging again — still swelling') + _SWELL_TAIL,
    'recovered': ("SESSION MOMENT, unprompted. The surge has eased and he has softened and settled back down "
                  "cleanly. One or two short sentences, in character and in your current mood ({mood}): {theme}." + _FOCUS + _SWELL_TAIL),
}
SWELL_NOTE_FACTS = {
    'squeeze': 'He swelled and hardened noticeably just now (Civet balloon).',
    'squeeze_again': 'He surged and swelled again (Civet balloon).',
    'recovered': 'His swell eased and settled back down (Civet balloon).',
}


def _sensor_mode(core):
    raw = str(vector_band._cfg(core, 'civet_sensor_mode', 'clench') or 'clench').strip().lower()
    return 'swell' if raw in ('swell', 'balloon', 'expansion') else 'clench'
RECENT_NOTE = " Your last lines about this were: {items}. Don't reuse the words you used there."
AVOID_NOTE = " Leave out these words now: {words}."
REWRITE_NOTE = " Your first try used '{word}'. Say it again in new words, without it."

# ---- his body tonight, and her mood ---------------------------------------------------------------
MOODS = {
    'curious': "warm and curious; you are finding out how his body answers you tonight",
    'playful': "playful and dryly teasing; his body keeps reacting on its own and his predicament delights you",
    'commanding': "calm, dry and utterly in command; his reflexes keep firing and your control answers every one, so you can afford to be amused",
    'tender': "tender and proud; he has given you a lot, and you let him feel how close you are",
    'possessive': "intimate and possessive; deep into the night he is yours, and you both know it",
}
MOOD_HOLD = 180.0
_ORDINALS = ('first', 'second', 'third', 'fourth')
QUICK, SLOW, MARGIN = 25.0, 60.0, 5.0


def _count_words(n):
    if n <= len(_ORDINALS):
        return f"This is the {_ORDINALS[n - 1]} time he has tensed tonight."
    return "He has tensed many times tonight."


def body_note(episodes, event):
    """His body tonight, in words only (no numbers) for her prompt."""
    if not episodes:
        return ''
    done = [e for e in episodes if e[2] and e[1] is not None]
    if event == 'recovered':
        current = episodes[-1]
        parts = ["He has come back to you " + ("for the first time tonight." if len(done) <= 1 else "again.")]
        earlier = [e for e in done if e is not current]
        if earlier and current[1] is not None:
            now_took, before = current[1] - current[0], earlier[-1][1] - earlier[-1][0]
            if now_took < before - MARGIN:
                parts.append("He came back faster than last time.")
            elif now_took > before + MARGIN:
                parts.append("He took longer than last time to come back.")
        return ' '.join(parts)
    parts = [_count_words(len(episodes))]
    earlier = [e for e in done if e is not episodes[-1]]
    if earlier:
        took = earlier[-1][1] - earlier[-1][0]
        how = 'quickly' if took < QUICK else 'only after a long while' if took > SLOW else 'steadily'
        parts.append(f"Last time he came back to you {how}.")
    return ' '.join(parts)


def choose_mood(episodes, now, start, current, changed_at):
    """(mood, changed_at). A mood holds MOOD_HOLD seconds; the first squeeze leaves 'curious' at once."""
    if not episodes:
        wanted = 'curious'
    else:
        last = episodes[-1]
        open_for = now - last[0] if last[1] is None else 0.0
        recent = [e for e in episodes if now - e[0] <= 300]
        recovered = [e for e in episodes if e[2]]
        if len(recent) >= 3 or open_for > 30:
            wanted = 'commanding'
        elif start is not None and now - start >= 1200 and len(episodes) >= 4:
            wanted = 'possessive'
        elif len(recovered) >= 2 and last[1] is not None and now - last[0] >= 240:
            wanted = 'tender'
        else:
            wanted = 'playful'
    if wanted != current and (current == 'curious' or changed_at is None or now - changed_at >= MOOD_HOLD):
        return wanted, now
    return current, changed_at


STOCK_WORDS = ('delicious', 'betray', 'tells me everything',
               'fight', 'resist', 'rebel', 'defy', 'defian', 'struggl')   # 2026-12-04: a reflex, not a fight
_COMMON = {'there', 'their', 'about', 'would', 'could', 'which', 'where', 'these', 'those', 'still', 'again',
           'every', 'being', 'until', 'while', 'right', 'yours', "you're", "that's", "there's"}


def avoid_words(lines):
    """Stock words, plus content words she used in two or more of these lines."""
    seen = collections.Counter()
    for line in lines:
        seen.update({w for w in re.findall(r"[a-z']+", str(line).lower()) if len(w) >= 5 and w not in _COMMON})
    repeated = sorted(w for w, n in seen.items() if n >= 2 and not any(w.startswith(s) for s in STOCK_WORDS))
    return list(STOCK_WORDS) + repeated


def banned_in(text, words):
    """The first leave-out word her line starts a word with ("betray" catches "betrays"), or None."""
    for word in words:
        if re.search(r"(?<![A-Za-z'])" + re.escape(word), str(text), re.I):
            return word
    return None
PHASE = 'vector-pressure'
TAG = 'PATCH vector_pressure'


def _ps(core):
    ps = getattr(core, '_pressure', None)
    if ps is None:
        ps = {'lock': threading.RLock(), 'detector': Detector(), 'pending': None, 'last_line_at': None,
              'recent': collections.deque(maxlen=3), 'theme_index': {}, 'thread': None, 'running': None,
              'said': collections.deque(maxlen=6), 'mood': 'curious', 'mood_at': None, 'session_start': None,
              'last_loop': None, 'last_spoken': None}
        core._pressure = ps
    return ps


def _enabled(core):
    return bool(vector_band._cfg(core, 'vector_pressure_narration', True))


def closing(core):
    """True while the session is closing or winding down (level_overlay.closing_reason, 2026-12-05):
    sensor readings are unreliable then, so she neither reacts to them nor mentions them."""
    try:
        return vector_band.LO.closing_reason(core) is not None
    except Exception:
        return False


# 2026-12-05 one voice: when the floor is closed the moment becomes a note for her next line.
NOTE_SOURCE = 'civet'
NOTE_FACTS = {'squeeze': 'He clenched hard just now (Civet).', 'squeeze_again': 'He clenched again; more than once now (Civet).', 'recovered': 'He let his clench go and settled back (Civet).'}


def may_speak(core, ps, now, running=None):
    """(True, 'ok') when a pressure line may start now, else (False, reason)."""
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
    motion_at = (getattr(core, '_motion', None) or {}).get('last_line_at')
    if motion_at is not None and 0 <= now - motion_at < AFTER_MOTION:
        return False, 'motion_line'
    if ps['last_line_at'] is not None and now - ps['last_line_at'] < LINE_GAP:
        return False, 'spacing'
    return True, 'ok'


def choose_words(core, event, theme, recent, mood='', memory='', avoid=(), retry=None):
    _beat, narrative = core.narrative_context(proactive=True)
    system = (str(getattr(core, 'system_prompt', '') or '') + "\n\n" + SN.LIVE_HEADING + "\n"
              + SN.live_state(core) + "\n\n" + narrative)
    note = RECENT_NOTE.format(items='; '.join(f'«{SN._short(r, 12)}»' for r in recent)) if recent else ''
    prompts = SWELL_PROMPT if _sensor_mode(core) == 'swell' else PRESSURE_PROMPT
    messages = ([{'role': 'system', 'content': system}] + list(getattr(core, 'history', [])[-8:])
                + [{'role': 'user', 'content': prompts[event].format(
                    theme=theme, recent=note, mood=mood or MOODS['playful'], memory=memory,
                    avoid=AVOID_NOTE.format(words=', '.join(avoid)) if avoid else '')
                    + (REWRITE_NOTE.format(word=retry) if retry else '')}])
    msg = core.ollama_chat(messages, None, phase=PHASE)
    return str((msg or {}).get('content') or '')


def _next_theme(ps, event, core=None):
    themes = (SWELL_THEMES if _sensor_mode(core) == 'swell' else THEMES)[event]
    key = 'squeeze' if event == 'squeeze_again' else event   # a second squeeze carries on the rotation
    index = ps['theme_index'].get(key, 0)
    ps['theme_index'][key] = index + 1
    return themes[index % len(themes)]


def speak_pending(core, log, now=None, running=None):
    """Speak the pending event if the gates allow. Returns her line, or None."""
    ps = _ps(core)
    now = time.monotonic() if now is None else now
    with ps['lock']:
        pending = ps['pending']
        if pending is None:
            return None
        event, at = pending
        if now - at > STALE_SECONDS:
            ps['pending'] = None
            log(f'{TAG} {event} dropped stale')
            return None
        motion = getattr(core, '_motion', None) or {}
        if VT.covered(event, at, motion.get('last_spoken')):   # her movement line already read this moment
            ps['pending'] = None
            ps['detector'].mark_spoken(now)
            log(f'{TAG} {event} combined')
            return None
        ok, reason = may_speak(core, ps, now, running)
        if not ok:
            if reason in ('off', 'no_session', 'held', 'closing'):
                ps['pending'] = None
                log(f'{TAG} {event} dropped {reason}')
            return None
        ok, reason = vector_voice.floor_open(core, 'remark', now)
        if not ok:
            ps['pending'] = None
            if reason != 'closing':
                facts = SWELL_NOTE_FACTS if _sensor_mode(core) == 'swell' else NOTE_FACTS
                vector_voice.note(core, NOTE_SOURCE, facts.get(event, ''), now)
            log(f'{TAG} {event} noted ({reason})')
            return None
        if not SN._claim_flag(core):
            return None
        ps['pending'] = None
        theme = _next_theme(ps, event, core=core)
        recent = list(ps['recent'])
        mood = vector_tease.glee_mood(core) or MOODS[ps['mood']]
        memory = VT.join(body_note(ps['detector'].episodes, event),
                         VT.motion_note(event, VT.latest(motion.get('last_motion'), now)))
        avoid = avoid_words(list(ps['said']))
    try:
        why_empty = 'empty'
        try:
            line = SN.clean_line(core, choose_words(core, event, theme, recent, mood, memory, avoid))
            word = banned_in(line, avoid) if line else None
            if word:   # one rewrite; a second slip drops the line
                log(f'{TAG} {event} rewrite')
                line = SN.clean_line(core, choose_words(core, event, theme, recent, mood, memory, avoid, retry=word))
                if line and banned_in(line, avoid):
                    line, why_empty = '', 'dropped banned'
        except Exception as error:
            log(f'{TAG} {event} failed: {type(error).__name__}')
            line = ''
        with ps['lock']:
            ps['last_line_at'] = now   # an attempt still counts for spacing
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
            ps['detector'].mark_spoken(now)
            ps['last_spoken'] = (event, now)
            ps['recent'].append(line)
            ps['said'].append(line)
            log(f'{TAG} {event} spoke')
            # PRESSURE is in SN's prefixes, so the enqueue counts it for spacing (not share).
            vector_voice.spoke(core, 'remark', now)
            vector_voice.remember_opening(core, line)
            core.enqueue_voice(text, core._game_timings(), voice_id=core.next_voice_tx('PRESSURE'))
            return line
    finally:
        SN._release_flag(core)


def _pressure_control(core):
    """(pressure_control, running); running is None when the read itself failed."""
    try:
        state = core.vector_get('/v1/state', timeout=0.4)
    except Exception:
        return None, None
    if not isinstance(state, dict) or not state:
        return None, None
    return state.get('pressure_control'), vector_band._running(state)


def poll_once(core, log, now=None):
    ps = _ps(core)
    now = time.monotonic() if now is None else now
    pc, running = _pressure_control(core)
    with ps['lock']:
        ps['running'] = bool(running)
        if running is None:   # a failed read: keep the episode and her pending line for now
            ps['detector'].feed(None, now, failed=True)
            return
        # 2026-12-05: closing or winding down: the reading is not trusted, so it starts no episode.
        event = ps['detector'].feed(pc if running and _enabled(core) and not closing(core) else None, now)
        ps['last_loop'] = (pick_loop(pc) if running else None, now)
        if running and ps['session_start'] is None:
            ps['session_start'] = now
        if ps['session_start'] is not None:
            mood, at = choose_mood(ps['detector'].episodes, now, ps['session_start'], ps['mood'], ps['mood_at'])
            if mood != ps['mood']:
                log(f'{TAG} mood {mood}')
            ps['mood'], ps['mood_at'] = mood, at
        if event:
            ps['pending'] = (event, now)   # newest wins
    speak_pending(core, log, now, running)


def end_session(core):
    """A session is over: the next one starts with a fresh memory of his body and her opening mood."""
    ps = _ps(core)
    with ps['lock']:
        ps['detector'] = Detector()
        ps['pending'], ps['session_start'], ps['mood'], ps['mood_at'] = None, None, 'curious', None
        ps['said'].clear()
        ps['recent'].clear()


def mood_now(core):
    """HER MOOD NOW line for the live state once a Civet session is watched, or ''."""
    glee = vector_tease.glee_note(core)
    if glee:
        return glee
    ps = getattr(core, '_pressure', None)
    if not ps or ps.get('session_start') is None:
        return ''
    return f"HER MOOD NOW: {MOODS[ps['mood']]}."


def civet_now(core):
    """One wordy CIVET NOW line for her context, or ''. No numbers."""
    pc, _running = _pressure_control(core)
    loop = pick_loop(pc)
    if loop is None:
        return ''
    value = float(loop['value'])
    if value >= RECOVERED_VALUE:
        return "CIVET NOW: he is relaxed; your control is easy and full."
    if loop.get('decaying'):
        return "CIVET NOW: he is letting go; your control is easing him back."
    return "CIVET NOW: he is tensing; your control is holding him."


# ---- watcher and install ----------------------------------------------------------------------------
def _watch(core, log):
    inactive_since = None
    while not getattr(core, '_narration_stopped', False):
        now = time.monotonic()
        try:
            poll_once(core, log, now)
            running = _ps(core)['running']
        except Exception as error:   # the watcher must never take the session down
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
    ps = _ps(core)
    with ps['lock']:
        thread = ps['thread']
        if thread is None or not thread.is_alive():
            ps['thread'] = threading.Thread(target=_watch, args=(core, log), daemon=True, name='PressureWatch')
            ps['thread'].start()


START_CHECK_SECONDS = 5.0


def _maybe_start(core, log):
    thread = (getattr(core, '_pressure', None) or {}).get('thread')
    if (thread is not None and thread.is_alive()) or getattr(core, '_narration_stopped', False):
        return
    now = time.monotonic()
    if now - float(getattr(core, '_vp_start_check_at', 0.0) or 0.0) < START_CHECK_SECONDS:
        return
    core._vp_start_check_at = now
    try:
        if _enabled(core) and vector_narration.session_running(core):
            ensure_thread(core, log)
    except Exception as error:
        log(f'{TAG} start failed: {type(error).__name__}')


def _wrap_conduct_tick(log):
    """Autonomous sessions: gwendolyn_dual_restim.conduct_tick owns every tick (lesson of 2026-12-01)."""
    try:
        import gwendolyn_dual_restim as DR
    except ImportError:
        return False
    original = DR.conduct_tick
    if getattr(original, '_vector_pressure', False):
        return True

    def conduct_tick(core, timings):
        try:
            return original(core, timings)
        finally:
            _maybe_start(core, log)
    conduct_tick._vector_pressure = True
    for name in ('_vector_band',):
        if getattr(original, name, False):
            setattr(conduct_tick, name, True)
    DR.conduct_tick = conduct_tick
    return True


def install(gw, log=print):
    """Install Civet pressure narration on the Vector-mode core, after vector_narration."""
    cls = gw.GwendolynCore
    for name in ('INITIATED_PREFIXES', 'SPACING_ONLY_PREFIXES'):
        prefixes = getattr(SN, name)
        if 'PRESSURE' not in prefixes:
            setattr(SN, name, tuple(prefixes) + ('PRESSURE',))
    if not getattr(SN.live_state, '_vector_pressure', False):
        live = SN.live_state

        def live_state(core):
            text = live(core)
            extra = [civet_now(core), mood_now(core)] if _enabled(core) and not closing(core) else []
            extra = [x for x in extra if x]
            return '\n'.join([text] + extra) if extra else text
        live_state._vector_pressure = True
        SN.live_state = live_state
    if not getattr(cls.proactive_tick, '_vector_pressure', False):
        tick = cls.proactive_tick

        def proactive_tick(self):
            try:
                return tick(self)
            finally:
                _maybe_start(self, log)
        proactive_tick._vector_pressure = True
        cls.proactive_tick = proactive_tick
    autonomous = _wrap_conduct_tick(log)
    log(f'{TAG} installed: Civet pressure lines' + ('' if autonomous else ' (no autonomous conduct_tick)'))
    return ['vector_pressure']
