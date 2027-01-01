"""More frequent, varied texture and spatial-focus changes in Vector + Omni (Gwendolyn-Turn-AB, 2026-11-30).

The user (2026-11-30): "increase frequency of texture and spatial focus changes, just to avoid repetition".
In the 2026-11-30 Omni session there were about 6 texture/focus changes in 77 minutes: her check-in comes
about every 5 minutes, the intensity band takes many check-ins for itself, and a check-in that repeats a
recent proposal is dropped.

- A variety timer: when no texture, focus or spatial change has been applied for 3 minutes
  (cfg vector_variety_interval_seconds), and it is a quiet moment, the app's own check-in runs directly
  (the method as it was before vector_band wrapped it, so an intensity move can't take this turn). At
  most one such attempt per interval, so a declined beat isn't retried at once.
- A variety note on every check-in prompt: the current texture and focus values and what was used
  recently, so she picks something different rather than repeating herself.
Normal sessions still ask his consent ("Shall I...?"), Delegated applies it, as before. Install this
BEFORE vector_band, so it holds the app's own check-in. Runtime patch only.

2026-12-01: a variety check-in, and the change it proposes when applied, leave the app's own check-in
clocks (last proposal, snooze, last Vector change) as they were. Live, a variety beat every ~3 min kept
resetting them, so the app's 5-minute check-in, the one vector_band uses for intensity, never came due.
"""
import json
import random
import re
import threading
import time

import vector_tease   # 2026-12-05: reverse-suggestion teases after a change
import vector_reply   # 2026-12-05 one voice: a second try before a stock reply

# 2026-12-05 one voice: the user wants her enjoyment to show. Her persona says she stays composed; this
# lets her admit she enjoys it, in her own way, on her replies to him (phase 'first-pass').
ENJOY_NOTE = ("HOW YOU FEEL ABOUT THIS: you enjoy this: his helplessness, your control, the way he answers to "
              "everything you do. You may let it show or admit it when it fits, in your own controlled, dry way: "
              "amused, pleased with yourself, savouring it. If he notices you're enjoying it, you can own it "
              "rather than brush it off. Keep it in character; you are still the one in charge.")

SETTING_TOOLS = {'vector_set_texture': 'texture', 'vector_set_top_focus': 'top focus',
                 'vector_set_bottom_focus': 'bottom focus', 'vector_set_primary_spatial': 'spatial pattern',
                 'vector_set_symphony_mix': 'symphony mix',
                 'vector_set_prostate_harmony': 'prostate harmony'}   # 2026-12-12 Vector alpha98
STATE_KEYS = (('texture', 'texture'), ('top_focus', 'top focus'), ('bottom_focus', 'bottom focus'),
              ('primary_spatial', 'spatial pattern'), ('symphony_mix', 'symphony mix'),
              ('prostate_harmony', 'prostate harmony'))
QUIET_SECONDS = 20.0
CHECKIN_CLOCKS = ('last_proactive_proposal_at', 'proactive_snooze_until')
CHANGE_CLOCKS = ('last_meaningful_vector_change_at', 'proactive_snooze_until')
_local = threading.local()
RECENT = 6
NOTE = ("VARIETY: keep the texture and spatial focus moving so the session never feels repetitive. "
        "Current settings: {current}. Recently used: {recent}. If you propose or make a change now, prefer a "
        "texture or spatial focus change to a value that is neither current nor recently used.")
NOTE_NO_TEXTURE = ("VARIETY: no texture profiles are captured yet, so keep Symphony Mix, Prostate Harmony, and "
                   "spatial focus moving instead. Current settings: {current}. Recently used: {recent}. "
                   "Do not propose a texture change; choose a Symphony Mix, Prostate Harmony, or spatial focus "
                   "value that is neither current nor recently used.")


def _cfg(core, key, default):
    try:
        return (getattr(core, 'cfg', None) or {}).get(key, default)
    except Exception:
        return default


def interval(core):
    return float(_cfg(core, 'vector_variety_interval_seconds', 180.0))


def _start(core, target):
    threading.Thread(target=target, daemon=True, name='VectorVariety').start()


def current_settings(core):
    labels = dict(STATE_KEYS)
    return {labels[key]: value for key, value in _current_values(core).items()}


def note(core):
    current = '; '.join(f'{k} {v}' for k, v in current_settings(core).items()) or 'unknown'
    recent = ', '.join(getattr(core, '_variety_recent', [])[-RECENT:]) or 'none yet'
    listed_tex = _advertised(core, 'texture')
    template = NOTE_NO_TEXTURE if listed_tex == [] else NOTE
    return template.format(current=current, recent=recent)


OPTIONS = {  # the app's tool enums (gwendolyn_direct TOOLS), used when its schema can't be read
    'vector_set_texture': ('texture', ['Smoothest', 'Smooth', 'Normal', 'Rough', 'Roughest'], '{} texture'),
    'vector_set_top_focus': ('top_focus', ['Glans Focus', 'Shaft Focus', 'Lower Shaft Focus', 'Root Focus',
                                           'Top Sweep', 'Top Full'], 'top focus {}'),
    'vector_set_bottom_focus': ('bottom_focus', ['Prostate Focus', 'Anal Focus', 'Perineum Focus', 'Bottom Sweep',
                                                 'Bottom Full'], 'bottom focus {}'),
    'vector_set_primary_spatial': ('primary_spatial', ['top_moving_focus', 'top_depth_spread',
                                                       'top_split_stroke_cascade'], 'spatial pattern {}'),
    'vector_set_symphony_mix': ('symphony_mix', ['Balanced Classic', 'Contrary Motion', 'Call & Response',
                                                 'Anchored Groove', 'Velvet Drift', 'Kinetic Pulse'],
                                'symphony mix {}'),
    # 2026-12-12: Vector alpha98's Prostate Harmony Style (the tool comes from vector_harmony)
    'vector_set_prostate_harmony': ('prostate_harmony', ['Unison (same as Primary)', 'Warm Interval',
                                                         'Deep Undertow', 'Bright Counterpoint', 'Contrary Motion',
                                                         'Tidal Swell (lagging)'], 'prostate harmony {}'),
}
ADVERTISED = ('texture', 'variation', 'symphony_mix', 'prostate_harmony')   # offered only as far as Vector itself lists them
REROLL = ("VARIETY RETRY: {rejected} is already in place or was just used, so it would change nothing. Reply again "
          "in character, in the same form, with ONE different change chosen from: {options}.")


def _parse(gw, text):
    parse = getattr(gw, 'direct_vector_action', None)
    try:
        return parse(str(text or ''), vector_stopped=False) if parse and text else None
    except Exception:
        return None


def _stale(core, action):
    """The app drops these: a no-op, or one of its last 4 check-in proposals."""
    label = f"{action[0]}:{json.dumps(action[1], sort_keys=True)}"
    if label in list(getattr(core, 'recent_proactive_actions', []) or [])[-4:]:
        return True
    try:
        return bool(core._action_is_noop(*action))
    except Exception:
        return False


def _allowed(core, tool):
    profile = getattr(core, 'profile', None) or {}
    try:
        from vector_capabilities import allowed   # 2026-12-12: the control profile too
        if not allowed(profile, tool):
            return False
    except Exception:
        pass
    try:
        from gwendolyn_vacuglide import tool_available
        return bool(tool_available(profile, tool))
    except Exception:
        return True


def _advertised(core, key):
    """2026-12-12: Vector's own list for a setting, None when its state doesn't list its commands."""
    state = getattr(core, 'last_live_state', None) or {}
    semantic = ((state.get('capabilities') or {}).get('commands') or {}).get('semantic')
    if key not in ADVERTISED or not isinstance(semantic, dict):
        return None
    entry = semantic.get(key)
    if not isinstance(entry, dict):
        return []
    if 'available' in entry and entry['available'] is not None:
        return list(entry['available'])
    return list(entry.get('all_labels') or [])


def fresh_values(core, gw, tool):
    """Values of one texture/focus tool that are neither current nor recently used, shuffled."""
    if tool not in OPTIONS or not _allowed(core, tool):
        return []
    key, default, _form = OPTIONS[tool]
    current = str(_current_values(core).get(key) or '').lower()
    recent = {str(v).lower() for v in getattr(core, '_variety_recent', [])}
    for label in list(getattr(core, 'recent_proactive_actions', []) or [])[-4:]:
        try:
            recent.update(str(v).lower() for v in json.loads(label.split(':', 1)[1]).values())
        except Exception:
            pass
    tools = getattr(gw, 'TOOLS_BY_NAME', None)
    if isinstance(tools, dict) and tool not in tools:   # 2026-12-12: e.g. the harmony tool without vector_harmony
        return []
    schema = (tools or {}).get(tool) or {}
    enum = (((schema.get('function') or {}).get('parameters') or {}).get('properties') or {}).get(key, {}).get('enum')
    values = [v for v in (enum or default) if v.lower() not in recent and v.lower() != current]
    listed = _advertised(core, key)
    if listed is not None:
        values = [v for v in values if v in listed]
    random.shuffle(values)
    return values


def substitute(gw, text, action, value):
    """Her own line with the stale value swapped for `value`, if it then parses as exactly that change."""
    old = str(next(iter(action[1].values()), ''))
    if not old or not re.search(re.escape(old), str(text or ''), re.I):
        return None
    new_text = re.sub(re.escape(old), value, str(text), flags=re.I)
    key = OPTIONS[action[0]][0]
    return new_text if _parse(gw, new_text) == (action[0], {key: value}) else None


def fresh_options(core, gw, k=3, prefer=None):
    """Up to k concrete texture or focus choices that are neither current nor recently used; `prefer`'s kind
    first, then one per kind."""
    pools = []
    for tool, (_key, _default, form) in OPTIONS.items():
        values = fresh_values(core, gw, tool)
        if values:
            pools.append((tool, [form.format(v) for v in values]))
    random.shuffle(pools)
    pools.sort(key=lambda item: item[0] != prefer)
    pools = [values for _tool, values in pools]
    picked = []
    while pools and len(picked) < k:
        for pool in list(pools):
            if pool and len(picked) < k:
                picked.append(pool.pop(0))
            if not pool:
                pools.remove(pool)
    return picked


def _current_values(core):
    snap = {}
    try:
        snap = dict(getattr(core, 'current_vector_semantic', None) or {})
        if hasattr(core, '_semantic_snapshot_from_state'):
            for key, value in (core._semantic_snapshot_from_state(core.last_live_state) or {}).items():
                snap.setdefault(key, value)
    except Exception:
        pass
    for key, _label in STATE_KEYS:
        snap.setdefault(key, (getattr(core, 'last_live_state', None) or {}).get(key))
    return {key: snap[key] for key, _label in STATE_KEYS if snap.get(key)}


def _running(core):
    state = getattr(core, 'last_live_state', None) or {}
    return str(state.get('engine_state', '')).strip().lower() == 'running'


def _save(core, names):
    return {name: getattr(core, name) for name in names if hasattr(core, name)}


def _restore(core, saved):
    for name, value in (saved or {}).items():
        setattr(core, name, value)


def due(core, now):
    """True when a variety check-in may start now."""
    if not bool(_cfg(core, 'vector_variety_enabled', True)) or not _running(core):
        return False
    if getattr(core, 'vector_autonomous_active', False) and getattr(core, 'vector_autonomous_held', False):
        return False
    last = getattr(core, '_variety_last_change_at', None)
    if last is None:
        core._variety_last_change_at = now  # the first one comes an interval after Vector is running
        return False
    span = interval(core)
    if now - last < span or now - float(getattr(core, '_variety_last_attempt_at', 0.0) or 0.0) < span:
        return False
    queue = getattr(core, 'voice_queue', None)
    overlay = getattr(core, '_overlay', None) or {}
    if (getattr(core, 'current_state', 'READY') != 'READY' or getattr(core, 'recording', False)
            or (queue is not None and getattr(queue, 'unfinished_tasks', 0)) or overlay.get('cue_out')
            or getattr(core, '_game_speaking', 0) or getattr(core, '_game_turns', 0)):
        return False
    return now - float(getattr(core, 'last_conversation_activity_at', 0.0) or 0.0) >= QUIET_SECONDS


def install(gw, log=print):
    """Install before vector_band. Returns the applied names."""
    cls = gw.GwendolynCore
    raw_checkin = cls._run_proactive_proposal  # the app's own: an intensity move can't take this turn

    execute = cls.execute_tool

    def execute_tool(self, name, args, *a, **k):
        pending = getattr(self, '_variety_pending', None)
        ours = pending is not None and pending == (name, dict(args or {}))
        saved = _save(self, CHANGE_CLOCKS) if ours else None
        try:
            result = execute(self, name, args, *a, **k)
        finally:
            if ours:
                _restore(self, saved)  # her variety change doesn't push back the intensity check-in
                self._variety_pending = None
        if name in SETTING_TOOLS and isinstance(result, dict) and result.get('ok') and not result.get('noop'):
            self._variety_last_change_at = time.monotonic()
            value = next((str(v) for v in (args or {}).values()), '')
            self._variety_recent = (list(getattr(self, '_variety_recent', [])) + [value])[-RECENT:]
        return result
    cls.execute_tool = execute_tool

    chat = cls.ollama_chat

    def ollama_chat(self, messages, tools=None, phase='turn'):
        if phase == 'first-pass' and getattr(gw, 'SESSION_MODE', 'vector') == 'vector':
            glee = vector_tease.glee_note(self)
            own = vector_reply.reply_note(self)   # 2026-12-05 later: changes come on their own
            enjoy = ENJOY_NOTE + ('\n' + glee if glee else '') + ('\n' + own if own else '')
            return chat(self, list(messages) + [{'role': 'system', 'content': enjoy}], tools, phase=phase)
        if phase != 'proactive':
            return chat(self, messages, tools, phase=phase)
        result = with_tease(self, variety_chat(self, messages, tools, phase))
        if getattr(_local, 'variety', False):
            final = _parse(gw, (result or {}).get('content'))
            self._variety_pending = (final[0], dict(final[1])) if final else None
        return result

    def with_tease(self, result):
        """2026-12-05: on a change proposal, a planned tease she wrote counts; one she left out is added,
        unless the added words would change what the app reads as her proposal."""
        content = str((result or {}).get('content') or '')
        final = _parse(gw, content)
        if not final or _stale(self, final):
            return result
        teased = vector_tease.finish(self, content, log, written_by='her')   # 2026-12-05: never added to
        if teased != content:
            again = _parse(gw, teased)
            if again and (again[0], dict(again[1])) == (final[0], dict(final[1])):
                return dict(result, content=teased)
        return result

    def variety_chat(self, messages, tools, phase):
        tease = vector_tease.prompt_note(self)   # 2026-12-05: sometimes a "don't think about..." tease
        messages = list(messages) + [{'role': 'system', 'content': note(self) + ('\n' + tease if tease else '')}]
        result = chat(self, messages, tools, phase=phase)
        action = _parse(gw, (result or {}).get('content'))
        stale = bool(action) and _stale(self, action)
        log(f'PATCH vector_variety check-in proposal {action[0] + " " + str(action[1]) if action else None} '
            f'stale={stale}')
        if not stale:
            return result
        options = fresh_options(self, gw, prefer=action[0])
        if not options:
            log('PATCH vector_variety no fresh texture or focus left to offer')
            return result
        rejected = str(next(iter(action[1].values()), action[0]))
        retry = list(messages) + [{'role': 'assistant', 'content': str(result.get('content') or '')},
                                  {'role': 'system', 'content': REROLL.format(rejected=rejected,
                                                                              options=', '.join(options))}]
        second = chat(self, retry, tools, phase=phase)
        fresh = _parse(gw, (second or {}).get('content'))
        if fresh and not _stale(self, fresh):
            log(f'PATCH vector_variety asked again: {rejected} was current or recent, now {fresh[0]} {fresh[1]}')
            return second
        # She repeated herself again: keep her own line, with a fresh value of the same kind in place.
        for value in fresh_values(self, gw, action[0])[:3]:
            text = substitute(gw, (result or {}).get('content'), action, value)
            if text:
                log(f'PATCH vector_variety swapped {rejected} for {value} in her line')
                return dict(result, content=text)
        log(f'PATCH vector_variety kept {rejected}: no fresh choice fitted her line')
        return result  # the app drops a stale proposal as before; narration may fill the silence
    cls.ollama_chat = ollama_chat
    vector_reply.install(gw, log)

    tick = cls.proactive_tick

    def proactive_tick(self):
        tick(self)
        now = time.monotonic()
        if getattr(gw, 'SESSION_MODE', 'vector') != 'vector' or not due(self, now):
            return
        with self.proactive_lock:
            if self.proactive_inflight:
                return
            self.proactive_inflight = True
        self._variety_last_attempt_at = now
        log('PATCH vector_variety check-in: no texture or focus change for '
            f'{now - self._variety_last_change_at:.0f}s')

        def run():
            saved = _save(self, CHECKIN_CLOCKS)
            _local.variety = True
            try:
                raw_checkin(self)
            finally:
                _local.variety = False
                _restore(self, saved)  # the app's own check-in (intensity) keeps its own rhythm
                with self.proactive_lock:
                    self.proactive_inflight = False
        _start(self, run)
    cls.proactive_tick = proactive_tick
    log('PATCH vector_variety installed: texture and focus changes every '
        f"{_cfg(None, 'vector_variety_interval_seconds', 180.0):.0f}s at most, varied")
    return ['vector_variety']
