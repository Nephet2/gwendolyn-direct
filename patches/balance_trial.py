"""Balance Trial adapter for Signal Lab + Omni (Gwendolyn-Turn-AB study, 2026-11-25). Signal mode only.

The Signal-Lab-Balance-Trial player, in its "Gwendolyn" texture mode, differs from the
13 Oct player in three ways that matter to the conversation layer:

  * every lane plays at the preset's fixed starting level; Gwendolyn sets texture only
    (live readback carries texture_only_level, and volume/rampTarget/rampRate are replaced)
  * armed and playing, it waits silently for the first Director texture
    (ready_for_first_texture is True, the monitor is reported not audible)
  * strength cannot change, so receipts must describe what the readback actually changed

trial_verify    A Signal Lab change counts as verified when the readback matches the command
                with the trial's fixed level applied, and the player reports this command's
                request id. Everything else is still required.
trial_start     "Start the Conducted Session" is allowed while the trial is armed and playing
                but silently waiting for its first texture (the old check required audible
                output), and her offer says the monitor is armed, not audible.
trial_receipts  Receipts and conductor announcements for a change in texture-only mode are
                built from the live readback before and after, so a strength-only request is
                reported as leaving the signal as it was.

The same rules as the Reference Director's launcher patches (live-zonos/launch_live.py and
reference_director.py), installed at runtime instead of by editing the app.
trial_rotation  Reference rotation (opt-in in the trial window: "Rotate references"): every
                other conductor decision announces "I'm going to change the texture on the
                <lane> to introduce a little variety." and, only after that played in full,
                swaps a reference file's texture into that lane, verified by the trial's receipt.
trial_band      With "Gwendolyn level ±15%" ticked in the (staged) trial window, the readback carries
                level_band and each lane plays between 85% and 115% of the baseline: a command's semantic
                intensity, relative to the intensity playing when the band started, places it there. Verification expects that level, and receipts
                say where both lanes now sit ("Both lanes are now 15% above your baseline").
trial_overlay   Red light, green light as a narrative overlay inside the conducted session, in that
                band (level_overlay.py): she calls the cues in character; stop and mercy always win.
trial_narration Proactive narration in the conducted session (session_narration.py): she starts about
                30% of turns with callbacks to his comments or parts of the brief; never changes the signal.
trial_fm_room   FM swings the carrier both ways inside the preset's range, so at texture 100 (or 0) the
                player cuts FM to nothing. When a lane asks for FM without that room, its carrier is moved
                in just far enough for the full swing (the swing's edge stays where the carrier was asked
                to be), in the args themselves, so the command, verification and receipt agree (2026-11-28).
With the 13 Oct player (no texture_only_level) nothing changes; with the band unticked, or the
live trial player (no level_band), the band and games stay off.
"""
import threading
import time

_CONTROLS = (
    ('volume', 'volume'),
    ('freq', 'carrier frequency'),
    ('amFreq', 'vibration rate'),
    ('amDepth', 'vibration depth'),
    ('secondaryAmFreq', 'secondary vibration rate'),
    ('secondaryAmDepth', 'secondary vibration depth'),
    ('fmDepth', 'FM depth'),
)
FIRST_TEXTURE = 'Done. Signal Lab is playing the first texture now, at its fixed level.'
NO_AUDIBLE_CHANGE = ('Signal Lab holds a fixed level in this mode, so that request left the signal as it was. '
                     'Only texture can change here.')
FIRST_TEXTURE_BAND = 'Done. Signal Lab is playing the first texture now.'
BAND_NO_CHANGE = ('That left the signal as it was. I can move the level only within 15% of your baseline, '
                  'and only texture otherwise.')
GAME_HOLDS_LEVEL = ("That left the signal as it was. I'm holding the intensity where it is for now; "
                    'say mercy to bring it back to your baseline.')  # no game words (2026-11-30)
AUDIBLE_OFFER = 'The monitor is audible and the preset is ready.'
ARMED_OFFER = 'The monitor is armed and the preset is ready.'
OLD_ARM_PROMPT = ("Arm the headphone monitor and start playback first; I won’t begin an autonomous session "
                  "without an audible operator-controlled output.")
NEW_ARM_PROMPT = ("Confirm your output device and click Arm monitor in Signal Lab first. Once it’s armed in "
                  "Gwendolyn mode, I’ll confirm you’re ready and start with Signal Lab’s 10-second safety ramp.")
OLD_VERIFY_FAIL = "I couldn’t verify Signal Lab’s live preset and monitor, so Conducted Session has not started."
GWENDOLYN_READY_PROMPT = ("Signal Lab is in Gwendolyn mode and your monitor is armed. Are you ready for me to "
                          "start the output? It will follow Signal Lab’s {ramp:g}-second safety ramp.")
GWENDOLYN_START_OFFER_TAILS = (
    ("If you confirm, I may make bounded autonomous changes to both Signal Lab lanes inside the active preset, "
     "changing several settings at a time when I choose. Would you like me to begin?",
     "If you confirm you’re ready, I’ll start the output following Signal Lab’s {ramp:g}-second safety ramp "
     "and make bounded autonomous changes to both Signal Lab lanes inside the active preset, changing several "
     "settings at a time when I choose. Are you ready for me to begin?"),
    ("If you confirm, I may make bounded autonomous changes to both Signal Lab lanes inside the active preset, "
     "one considered change at a time. Would you like me to begin?",
     "If you confirm you’re ready, I’ll start the output following Signal Lab’s {ramp:g}-second safety ramp "
     "and make bounded autonomous changes to both Signal Lab lanes inside the active preset, one considered "
     "change at a time. Are you ready for me to begin?"),
)
RAMP_STARTED_PREFIX = "Output has started and is ramping up over Signal Lab’s {ramp:g}-second safety ramp. "


def _non_gwendolyn_reason(state):
    live = (state or {}).get('live') or {}
    ext = live.get('external_audio') if isinstance(live.get('external_audio'), dict) else {}
    if live.get('source') == 'mp3_file' or ext.get('active'):
        return ("Signal Lab is in MP3 File mode right now, so I can’t start a Conducted Session. "
                "Switch Source mode to Gwendolyn and arm the monitor first.")
    mode = str(live.get('texture_mode') or '').strip()
    if mode and mode not in ('Gwendolyn', 'Funscript Orchestra'):
        return (f"Signal Lab is in {mode} mode right now. Switch Source mode to Gwendolyn or Funscript Orchestra "
                "and arm the monitor first.")
    return None


def _is_ready_for_start(live):
    return bool((live or {}).get('ready_for_first_texture') is True
                or (live or {}).get('ready_for_gwendolyn_start') is True)


def _diagnose_apply_failure(result):
    if not isinstance(result, dict):
        return 'Signal Lab returned an unexpected response.'
    err = str(result.get('error') or result.get('message') or '').strip()
    if not result.get('ok'):
        return err or 'Signal Lab rejected the opening command.'
    state = result.get('verification_state') or {}
    mode_err = _non_gwendolyn_reason(state)
    if mode_err:
        return mode_err
    cmd_id = ((result.get('command') or {}).get('request_id') or '').strip()
    live = state.get('live') or {}
    live_id = str(live.get('director_texture_request_id') or '').strip()
    if cmd_id and _level(state) is not None and live_id != cmd_id:
        return 'Signal Lab accepted the command, but did not confirm the live texture in time.'
    if not live.get('left_signal') or not live.get('right_signal'):
        return 'Signal Lab did not publish active left and right lane telemetry after the opening command.'
    return 'Signal Lab’s live readback did not match the requested preset baseline.'


def _level(state):
    level = ((state or {}).get('live') or {}).get('texture_only_level')
    return level if isinstance(level, (int, float)) and not isinstance(level, bool) else None


def _band(state):
    """The staged player's level band readback when the operator has ticked it, else None."""
    band = ((state or {}).get('live') or {}).get('level_band')
    return band if isinstance(band, dict) and band.get('enabled') else None


def _expected_level(state, expected, level, lane):
    """Lane level the trial plays for this command: the baseline, or (band on) the command's
    semantic intensity placed in the band relative to the band's anchor intensity, which the
    readback reports (staged player texture_modes.py: anchor = baseline, 100 = top, 0 = bottom)."""
    band = _band(state)
    if band is None:
        return level
    preset = (state or {}).get('active_preset') or {}
    vmin, vmax = float(preset.get('volume_min', 0.0)), float(preset.get('volume_max', 100.0))
    if band.get('hold'):
        # The level overlay holds the level: commands keep the lane at its held offset.
        offset = float(band.get(f'{lane}_offset_percent') or 0.0)
        return round(min(vmax, max(vmin, float(band.get('baseline', level)) * (1.0 + offset / 100.0))), 3)
    volume = (expected or {}).get('volume')
    if not isinstance(volume, (int, float)) or vmax <= vmin:
        return level
    intensity = min(100.0, max(0.0, (float(volume) - vmin) / (vmax - vmin) * 100.0))
    percent = float(band.get('percent') or 0.0)
    anchor = band.get(f'{lane}_anchor_intensity')
    anchor = intensity if not isinstance(anchor, (int, float)) else min(100.0, max(0.0, float(anchor)))
    span = (100.0 - anchor) if intensity >= anchor else anchor
    offset = 0.0 if span <= 0 else max(-percent, min(percent, (intensity - anchor) / span * percent))
    return round(min(vmax, max(vmin, float(band.get('baseline', level)) * (1.0 + offset / 100.0))), 3)


def _band_words(band):
    """Where both lanes now sit relative to the baseline, for a receipt."""
    offsets = [round(float(band.get(f'{lane}_offset_percent') or 0.0)) for lane in ('left', 'right')]
    percent = round(float(band.get('percent') or 0.0))

    def where(value):
        if value == 0:
            return 'at your baseline'
        edge = ', the top of your range' if value >= percent else ', the bottom of your range' if value <= -percent else ''
        return f"{abs(value)}% {'above' if value > 0 else 'below'} your baseline{edge}"
    if offsets[0] == offsets[1]:
        return f'Both lanes are now {where(offsets[0])}.'
    return f'The left lane is now {where(offsets[0])}, and the right lane {where(offsets[1])}.'


def band_receipt(before, after, band, words):
    """The receipt with the level band on. When red light, green light holds the level, a command
    can't move it, and the receipt says that rather than blaming the 15% range (2026-11-29)."""
    moved = any(abs(float((after.get(l) or {}).get('volume') or 0) -
                    float((before.get(l) or {}).get('volume') or 0)) >= 0.01 for l in ('left', 'right'))
    if words:
        return f'Done. {words}' + (' ' + _band_words(band) if moved else '')
    if band.get('hold'):
        return GAME_HOLDS_LEVEL + ' ' + _band_words(band)
    return BAND_NO_CHANGE + ' ' + _band_words(band)


def describe_lane_changes(before, after):
    """Past-tense directions of every readback control that moved (same rule as reference_director.py)."""
    changes = {'raised': [], 'lowered': []}
    for key, label in _CONTROLS:
        moved = {'raised': [], 'lowered': []}
        for lane in ('left', 'right'):
            old, new = (before.get(lane) or {}).get(key), (after.get(lane) or {}).get(key)
            if isinstance(old, (int, float)) and isinstance(new, (int, float)) and abs(new - old) >= 0.01:
                moved['raised' if new > old else 'lowered'].append(lane)
        for direction, lanes in moved.items():
            if lanes:
                changes[direction].append(f"the {label} on {'both lanes' if len(lanes) == 2 else 'the ' + lanes[0] + ' lane'}")
    phrases = []
    for direction, labels in changes.items():
        if labels:
            joined = ' and '.join(labels) if len(labels) <= 2 else ', '.join(labels[:-1]) + ', and ' + labels[-1]
            phrases.append(f'{direction} {joined}')
    return 'I ' + ' and '.join(phrases) + '.' if phrases else ''


def _lanes(live):
    return {lane: (live or {}).get(f'{lane}_signal') for lane in ('left', 'right')}


def install(gw, log=print):
    cls = gw.GwendolynCore
    applied = []

    # ---- trial_verify ----------------------------------------------------------
    original_lane = cls._signal_lane_verified

    def lane_verified(expected, actual, state, lane):
        level = _level(state)
        if level is not None and isinstance(expected, dict) and expected:
            live = (state or {}).get('live') or {}
            request = ((state or {}).get('last_command') or {}).get('request_id')
            if not request or live.get('director_texture_request_id') != request:
                return False
            lane_level = _expected_level(state, expected, level, lane)
            expected = dict(expected, volume=lane_level, rampTarget=lane_level, rampRate=0)
        return original_lane(expected, actual, state, lane)
    cls._signal_lane_verified = staticmethod(lane_verified)
    applied.append('trial_verify')

    # ---- trial_start -----------------------------------------------------------
    original_command = cls._handle_conducted_session_command
    original_get = cls.signal_lab_get

    def handle_conducted_session_command(self, text, timings):
        self._trial_start_view = True
        self._trial_need_arm = False
        self._trial_was_waiting = False
        self._trial_started_with_ramp = False
        self._trial_last_verify_error = None
        try:
            raw = str(text or '')
            looks_like_start = bool(
                getattr(gw, 'is_conducted_session_start_command', lambda _t: False)(raw)
                or (getattr(self, 'conducted_consent_pending', False)
                    and self._looks_like_conducted_consent(raw))
            )
            if looks_like_start and getattr(gw, 'SESSION_MODE', '') == 'signal_lab':
                try:
                    snap = original_get(self, '/v1/state', timeout=1.5)
                except Exception:
                    snap = None
                if isinstance(snap, dict):
                    mode_reason = _non_gwendolyn_reason(snap)
                    if mode_reason:
                        self.conducted_consent_pending = False
                        self.conducted_consent_requested_at = 0.0
                        self.conducted_start_pending = False
                        log(f'PATCH trial_start blocked non-Gwendolyn mode: {mode_reason}')
                        self._emit_local_turn(raw, mode_reason, timings, 'CONDUCT')
                        return True
                    live = snap.get('live') or {}
                    mon = live.get('headphone_monitor') or {}
                    if live.get('texture_mode') == 'Funscript Orchestra':
                        if not mon.get('armed'):
                            msg = ("Signal Lab is in Funscript Orchestra mode — arm the monitor first, then I'll "
                                   "conduct presets, Symphony Mix, Ch B Harmony, and volume.")
                            self._emit_local_turn(raw, msg, timings, 'CONDUCT')
                            return True
                        now_m = time.monotonic()
                        self.conducted_session_active = True
                        self.conducted_session_held = False
                        self.conducted_session_started_at = now_m
                        self.conducted_session_ends_at = 0.0
                        self.conducted_session_duration_minutes = 0.0
                        self.conducted_session_completed_at = 0.0
                        self.conducted_session_neutral_confirmed = False
                        self.last_conducted_decision_at = now_m
                        self.conducted_decision_count = 1
                        self.conducted_start_pending = False
                        self.conducted_consent_pending = False
                        self.conducted_consent_requested_at = 0.0
                        self.proactive_snooze_until = 0.0
                        from signal_orchestra_bridge import conduct_funscript_orchestra
                        conduct_funscript_orchestra(self, snap, log)
                        msg = ("Conducted Session is active in Funscript Orchestra mode. I'll adjust Smoothest–Roughest "
                               "presets, Symphony Mix, Ch B Harmony, and volume around your script.")
                        self._emit_local_turn(raw, msg, timings, 'CONDUCT')
                        return True
                    if live.get('texture_mode') == 'Gwendolyn' and not mon.get('armed'):
                        self._trial_need_arm = True
                    if _is_ready_for_start(live):
                        self._trial_was_waiting = True
                        self._gwendolyn_ready_prompted = True
                        ramp = live.get('safety_ramp_seconds')
                        if isinstance(ramp, (int, float)) and ramp > 0:
                            self._trial_ramp_seconds = float(ramp)
            return original_command(self, text, timings)
        finally:
            self._trial_start_view = False
            self._trial_need_arm = False
            self._trial_was_waiting = False
    cls._handle_conducted_session_command = handle_conducted_session_command

    def signal_lab_get(self, path, timeout=1.5):
        data = original_get(self, path, timeout=timeout)
        if (getattr(self, '_trial_start_view', False) and str(path).split('?', 1)[0] == '/v1/state'
                and isinstance(data, dict) and _is_ready_for_start(data.get('live'))):
            live = dict(data['live'])
            live['headphone_monitor'] = dict(live.get('headphone_monitor') or {}, audible=True)
            data = dict(data, live=live)
            self._trial_silent_start = True
            ramp = live.get('safety_ramp_seconds')
            if isinstance(ramp, (int, float)) and ramp > 0:
                self._trial_ramp_seconds = float(ramp)
        return data
    cls.signal_lab_get = signal_lab_get

    original_publish = cls._publish_reply

    def publish_reply(self, text):
        out_text = str(text or '')
        if getattr(self, '_trial_need_arm', False) and OLD_ARM_PROMPT in out_text:
            out_text = out_text.replace(OLD_ARM_PROMPT, NEW_ARM_PROMPT)
            self._trial_need_arm = False
        if getattr(self, '_trial_silent_start', False) and AUDIBLE_OFFER in out_text:
            ramp = getattr(self, '_trial_ramp_seconds', None)
            out_text = out_text.replace(AUDIBLE_OFFER, ARMED_OFFER)
            if ramp:
                for old_tail, new_tail in GWENDOLYN_START_OFFER_TAILS:
                    if old_tail in out_text:
                        out_text = out_text.replace(old_tail, new_tail.format(ramp=ramp))
                        break
            self._trial_silent_start = False
        if getattr(self, '_trial_started_with_ramp', False) and out_text.startswith('Conducted Session is '):
            ramp = float(getattr(self, '_trial_ramp_seconds', 10.0) or 10.0)
            out_text = RAMP_STARTED_PREFIX.format(ramp=ramp) + out_text
            self._trial_started_with_ramp = False
        if OLD_VERIFY_FAIL in out_text and getattr(self, '_trial_last_verify_error', None):
            detail = str(self._trial_last_verify_error).strip()
            self._trial_last_verify_error = None
            out_text = f"I couldn’t start Conducted Session: {detail}"
        return original_publish(self, out_text)
    cls._publish_reply = publish_reply

    if hasattr(cls, 'proactive_tick'):
        original_proactive_tick = cls.proactive_tick

        def _listening_active(self):
            # Wait until Start listening is clicked (and the opening greeting has run)
            # so the mic is actually live before asking "Are you ready for me to begin?".
            if hasattr(self, 'interactive_listening_started') and not self.interactive_listening_started:
                return False
            if getattr(self, 'interactive_listening_started', False) and not getattr(self, 'opening_spoken', True):
                return False
            return True

        def _check_gwendolyn_ready(self):
            try:
                if not _listening_active(self):
                    return
                snap = original_get(self, '/v1/state', timeout=1.0)
                live = (snap or {}).get('live') or {}
                mon = live.get('headphone_monitor') or {}
                if live.get('ready_for_gwendolyn_start') is True:
                    if (not getattr(self, '_gwendolyn_ready_prompted', False)
                            and _listening_active(self)
                            and not getattr(self, 'conducted_session_active', False)
                            and not getattr(self, 'conducted_consent_pending', False)
                            and getattr(self, 'current_state', '') == 'READY'
                            and not getattr(self, 'recording', False)):
                        ramp = float(live.get('safety_ramp_seconds') or 10.0)
                        self._gwendolyn_ready_prompted = True
                        self.conducted_consent_pending = True
                        self.conducted_consent_requested_at = time.monotonic()
                        self.conducted_start_pending = False
                        self._trial_silent_start = True
                        self._trial_ramp_seconds = ramp
                        prompt = GWENDOLYN_READY_PROMPT.format(ramp=ramp)
                        log('PATCH trial_start Signal Lab armed in Gwendolyn mode; prompting user readiness')
                        spoken = self._publish_reply(prompt)
                        enqueue = getattr(self, 'enqueue_voice', None)
                        if spoken and enqueue is not None:
                            enqueue(spoken, gw.Timings(), voice_id=self.next_voice_tx('CONDUCT'))
                elif not mon.get('armed') or live.get('texture_mode') != 'Gwendolyn':
                    self._gwendolyn_ready_prompted = False
            except Exception:
                pass
            finally:
                lock = getattr(self, 'proactive_lock', None)
                if lock is not None:
                    with lock:
                        self.proactive_inflight = False
                else:
                    self.proactive_inflight = False

        def proactive_tick(self):
            if not _listening_active(self):
                return None
            now = time.monotonic()
            queue = getattr(self, 'voice_queue', None)
            voice_idle = queue is None or getattr(queue, 'unfinished_tasks', 0) == 0
            poll_gap = 5.0 if getattr(self, '_gwendolyn_ready_prompted', False) else 2.0
            can_check = (
                getattr(gw, 'SESSION_MODE', '') == 'signal_lab'
                and not getattr(self, 'conducted_session_active', False)
                and not getattr(self, 'conducted_consent_pending', False)
                and not getattr(self, 'conducted_default_start_inflight', False)
                and not getattr(self, 'modulation_active', False)
                and not getattr(self, 'session_finish_pending', False)
                and getattr(self, 'current_state', '') == 'READY'
                and not getattr(self, 'recording', False)
                and voice_idle
                and now - float(getattr(self, '_gwendolyn_ready_last_check_at', 0.0) or 0.0) >= poll_gap
            )
            if can_check:
                self._gwendolyn_ready_last_check_at = now
                lock = getattr(self, 'proactive_lock', None)
                started = False
                if lock is not None:
                    with lock:
                        if not getattr(self, 'proactive_inflight', False):
                            self.proactive_inflight = True
                            started = True
                elif not getattr(self, 'proactive_inflight', False):
                    self.proactive_inflight = True
                    started = True
                if started:
                    if getattr(self, '_trial_sync_ready_check', False):
                        _check_gwendolyn_ready(self)
                    else:
                        threading.Thread(
                            target=_check_gwendolyn_ready,
                            args=(self,),
                            daemon=True,
                            name='SignalLabReadyPrompt',
                        ).start()
                    return None
            return original_proactive_tick(self)
        cls.proactive_tick = proactive_tick

    applied.append('trial_start')

    # ---- trial_receipts --------------------------------------------------------
    original_execute = cls.execute_tool

    def execute_tool(self, name, args):
        if name != 'signal_lab_apply':
            return original_execute(self, name, args)
        try:
            before_state = original_get(self, '/v1/state', timeout=1.0) or {}
            before = _lanes(before_state.get('live'))
        except Exception:
            before_state = {}
            before = None
        self._trial_before_pending = before
        try:
            result = original_execute(self, name, args)
        finally:
            self._trial_before_pending = None
        if isinstance(result, dict) and result.get('ok') and not self._verified_control(name, args, result):
            # Give the Signal Lab Tk event loop an extra second if the command was accepted
            # but live telemetry was still catching up.
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                try:
                    fresh = original_get(self, '/v1/state', timeout=0.3)
                except Exception:
                    break
                result = dict(result, verification_state=fresh)
                if self._verified_control(name, args, result):
                    log('PATCH trial_verify confirmed signal_lab_apply on extended readback poll')
                    break
                time.sleep(0.05)
        verified = bool(isinstance(result, dict) and self._verified_control(name, args, result))
        if verified and getattr(self, '_trial_start_view', False) and getattr(self, '_trial_was_waiting', False):
            self._trial_started_with_ramp = True
        elif not verified and getattr(self, '_trial_start_view', False):
            diag = _diagnose_apply_failure(result)
            self._trial_last_verify_error = diag
            log(f'PATCH trial_verify diagnostic: {diag}')
        request = (result.get('command') or {}).get('request_id') if isinstance(result, dict) else None
        if request and before is not None:
            befores = getattr(self, '_trial_befores', None)
            if befores is None:
                befores = self._trial_befores = {}
            befores[request] = before
            while len(befores) > 16:
                befores.pop(next(iter(befores)))
        return result
    cls.execute_tool = execute_tool

    original_confirmation = cls._grounded_confirmation

    def grounded_confirmation(self, ledger=None):
        current = self.last_action_ledger if ledger is None else ledger
        executed = (current or {}).get('executed') or []
        if executed and not (current or {}).get('failed') and all(i.get('name') == 'signal_lab_apply' for i in executed):
            result = executed[-1].get('result') or {}
            state = result.get('verification_state') or {}
            if _level(state) is not None:
                request = (result.get('command') or {}).get('request_id')
                before = (getattr(self, '_trial_befores', None) or {}).get(request,
                                                                             getattr(self, '_trial_before_pending', None))
                after = _lanes(state.get('live'))
                if before is not None:
                    band = _band(state)
                    if not any(before.values()) and all(after.values()):
                        return FIRST_TEXTURE if band is None else FIRST_TEXTURE_BAND
                    words = describe_lane_changes(before, after)
                    log(f'PATCH trial_receipts described readback change: {words or "none"}')
                    if band is not None:
                        return band_receipt(before, after, band, words)
                    return f'Done. {words}' if words else NO_AUDIBLE_CHANGE
        return original_confirmation(self, ledger)
    cls._grounded_confirmation = grounded_confirmation
    applied.append('trial_receipts')

    # ---- trial_rotation --------------------------------------------------------
    original_decision = cls._run_conducted_signal_decision

    def run_conducted_signal_decision(self):
        if _rotation_due(self) and announce_reference(self, gw.Timings, log):
            return None
        return original_decision(self)
    cls._run_conducted_signal_decision = run_conducted_signal_decision

    original_announced = cls._execute_announced_signal_action

    def execute_announced_signal_action(self, voice_id, generation, args):
        if args and 'reference_token' in args:
            return apply_reference(self, voice_id, generation, args, log)
        return original_announced(self, voice_id, generation, args)
    cls._execute_announced_signal_action = execute_announced_signal_action

    original_cancel = cls._cancel_voice_announcement

    def cancel_voice_announcement(self, generation, action):
        if action and 'reference_token' in action:
            _record_rotation(self, action.get('lane'), '', 'cancelled')
        return original_cancel(self, generation, action)
    cls._cancel_voice_announcement = cancel_voice_announcement
    applied.append('trial_rotation')

    applied.append(install_fm_room(cls, gw, log))

    # ---- trial_overlay (installed last, so it wraps outermost) -----------------
    # Loaded from this file's own folder and bound to this module's helpers, so a deployed copy
    # elsewhere on sys.path is never mixed with this one.
    import importlib.util
    import sys
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('level_overlay', Path(__file__).with_name('level_overlay.py'))
    level_overlay = importlib.util.module_from_spec(spec)
    sys.modules['level_overlay'] = level_overlay
    spec.loader.exec_module(level_overlay)
    level_overlay.bind(globals())
    level_overlay.install(gw, cls, log)
    applied.append('trial_overlay')
    # Proactive narration (session_narration.py), loaded the same way, after the overlay it reads.
    spec = importlib.util.spec_from_file_location('session_narration', Path(__file__).with_name('session_narration.py'))
    session_narration = importlib.util.module_from_spec(spec)
    sys.modules['session_narration'] = session_narration
    spec.loader.exec_module(session_narration)
    session_narration.bind(globals())
    session_narration.install(gw, cls, log)
    applied.append('trial_narration')
    return applied


# --- trial_fm_room: make room for FM at the edge of the carrier range -------------------------------
def fm_room_texture(lane, preset):
    """The texture that leaves room for this lane's full FM swing, or None when nothing needs to move.

    Mirrors the player (perceptual.semantic_state): carrier = fmin + (fmax - fmin) * texture / 100,
    FM depth = carrier * pct / 100 with pct scaled from the preset's FM range, then capped by the room
    to each end of the carrier range."""
    try:
        modulation, texture = float(lane.get('modulation') or 0), float(lane['texture'])
        fmin, fmax = float(preset['frequency_min_hz']), float(preset['frequency_max_hz'])
        pmin, pmax = float(preset['fm_depth_min_percent']), float(preset['fm_depth_max_percent'])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if modulation <= 0 or fmax <= fmin:
        return None
    modulation, texture = min(100.0, modulation), min(100.0, max(0.0, texture))
    p = (pmin + (pmax - pmin) * modulation / 100.0) / 100.0
    carrier = fmin + (fmax - fmin) * texture / 100.0
    high, low = fmax / (1 + p), (fmin / (1 - p) if p < 1 else fmax)
    if high < low:  # the range is too narrow for the whole swing: centre it for the most room
        target = (fmin + fmax) / 2.0
    elif carrier > high:
        target = high
    elif carrier < low:
        target = low
    else:
        return None
    new = 100.0 * (target - fmin) / (fmax - fmin)
    # the player rounds the carrier to 0.001 Hz; stay on the side that keeps the room
    new = (int(new * 1000) / 1000.0) if target >= carrier else (-int(-new * 1000) / 1000.0)
    new = min(100.0, max(0.0, new))
    return None if abs(new - texture) < 0.001 else new


def install_fm_room(cls, gw, log=print):
    original_execute = cls.execute_tool

    def execute_tool(self, name, args):
        if name == 'signal_lab_apply' and isinstance(args, dict):
            try:
                preset = (self.signal_lab_get('/v1/state', timeout=1.0) or {}).get('active_preset') or {}
            except Exception:
                preset = {}
            moved = False
            for lane in ('left', 'right'):
                semantic = args.get(lane)
                texture = fm_room_texture(semantic, preset) if isinstance(semantic, dict) else None
                if texture is None:
                    continue
                log(f'PATCH trial_fm_room {lane} texture {semantic.get("texture")} -> {texture} '
                    f'for modulation {semantic.get("modulation")}')
                for key in (lane, f'{lane}_signal', f'{lane}_semantic'):
                    if isinstance(args.get(key), dict):
                        args[key]['texture'] = texture
                moved = True
            # conductor_noop (signal_patches, outermost) compared the design before this move, so a
            # repeated "texture 100 + FM" design is checked again here, against what it now asks for.
            if (moved and getattr(self, 'conducted_session_active', False)
                    and getattr(getattr(self, 'director_thread', None), 'generation', None) is not None):
                import signal_patches
                if signal_patches._same_as_live(gw, self, args):
                    log('PATCH trial_fm_room the design with room made is already playing; nothing sent')
                    return {'ok': False, 'noop': True, 'status': 'unchanged',
                            'error': 'conductor design matches the current signal; nothing sent'}
        return original_execute(self, name, args)
    cls.execute_tool = execute_tool
    return 'trial_fm_room'


# --- trial_rotation: the Reference Director's reference rotation (reference_director.py) ---------
# Rotation is opt-in in the trial window ("Rotate references"). After the conductor's first direct
# texture, every other decision asks the trial to reserve a reference file for one lane, announces
# it, and commits it only after that announcement played in full. If rotation is off, or no
# different reference is available, the normal conductor decision runs instead.
ROTATION_ANNOUNCEMENT = 'I’m going to change the texture on the {lane} to introduce a little variety.'


def _rotation_due(core):
    now = time.monotonic()
    if (not core.conducted_session_active or core.conducted_session_held
            or now < core.conducted_user_priority_until
            or (core.conducted_session_ends_at and now >= core.conducted_session_ends_at)
            or core.conducted_decision_count % 2 != 1):
        return False
    try:
        live = (core.signal_lab_get('/v1/state', timeout=1.5) or {}).get('live') or {}
    except Exception:
        return False
    # Holding for an inaudible signal and the final-wave logic stay with the app's own decision.
    return bool(_level({'live': live}) is not None and live.get('playing')
                and (live.get('headphone_monitor') or {}).get('audible'))


def _record_rotation(core, lane, name, outcome):
    """Lets signal_status answer "did that change happen?" about a rotation too."""
    core._signal_last_control = {'name': 'reference_rotation', 'args': {'target': lane or 'chosen', 'reference': name},
                                 'result': {}, 'outcome': outcome, 'at': time.monotonic()}


def announce_reference(core, timings, log=print):
    try:
        choice = core.signal_lab_post('/v1/director/reference/reserve', {})
    except Exception:
        return False
    if not choice.get('ok') or choice.get('lane') not in ('left', 'right') or not choice.get('token'):
        return False  # rotation off in the trial window, or nothing new to rotate in
    lane = choice['lane']
    core.last_conducted_decision_at = time.monotonic()
    # Not made until the trial confirms it. A barge-in drops the post-speech action without any
    # cancel callback, so this provisional record is what a later "did it happen?" finds.
    _record_rotation(core, lane, '', 'cancelled')
    log(f'PATCH trial_rotation announced a reference texture on the {lane} lane')
    core.enqueue_voice(core._publish_reply(ROTATION_ANNOUNCEMENT.format(lane=lane)), timings(),
                       voice_id=core.next_voice_tx('CONDUCT-REFERENCE'),
                       post_signal_action={'reference_token': choice['token'], 'lane': lane,
                                           'user_revision': core.signal_user_revision})
    return True


def apply_reference(core, voice_id, generation, args, log=print):
    lane = args.get('lane')
    now = time.monotonic()
    if (generation != core.current_voice_generation() or not core.conducted_session_active
            or core.conducted_session_held or core.signal_user_revision != args.get('user_revision')
            or (core.conducted_session_ends_at and now >= core.conducted_session_ends_at)):
        _record_rotation(core, lane, '', 'cancelled')
        log(f'PATCH trial_rotation cancelled before commit voice={voice_id}')
        return None
    try:
        result = core.signal_lab_post('/v1/director/reference/commit', {'token': args['reference_token']})
    except Exception as error:
        result = {'ok': False, 'error': str(error)}
    core._journal_event('conducted_reference_dispatched', {'voice_id': voice_id, 'result': result})
    if result.get('ok'):
        core.conducted_decision_count += 1
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            try:
                live = core.signal_lab_get('/v1/state', timeout=0.3).get('live') or {}
            except Exception:
                break
            readback = live.get('reference_receipt') or {}
            if readback.get('token') == args['reference_token']:
                _record_rotation(core, readback.get('lane') or lane, str(readback.get('name') or ''), 'verified')
                log(f"PATCH trial_rotation verified {readback.get('lane')} lane reference {readback.get('name')!r}")
                return None
            time.sleep(0.05)
    _record_rotation(core, lane, '', 'unverified')
    log(f'PATCH trial_rotation could not verify the reference commit: {result}')
    return None

# --- level helpers for trial_overlay (level_overlay.py): staged player, "Gwendolyn level +/-15%" ----
# Red light, green light runs as a narrative overlay inside the conducted session (level_overlay.py,
# installed below). These helpers post a level inside the band and confirm it on the readback.
import uuid

GAME_BAND_OFF = ("To play that, tick “Gwendolyn level ±15%” in the trial window first. Until then I can only "
                 "change texture, not level.")
GAME_NO_BAND = "This Signal Lab player can't change level, so I can't run that game here."
GAME_NOT_PLAYING = "Nothing is playing yet. Start the conducted session or ask me for a texture first, then we can play."
GAME_STOPPED = "Game over. I've brought the level back to your baseline."
GAME_STOP_UNVERIFIED = ("I've ended the game, but Signal Lab didn't confirm the level went back to your baseline. "
                        "Please check the trial window.")


def _cfg(core, key, default):
    try:
        return core.cfg.get(key, default)
    except Exception:
        return default


def _game_record(core, cue, offset, outcome, right=None):
    """What "did that happen?" answers from (signal_patches' game_level branch). With `right`, the
    lanes differ: `offset` is the left lane (per-lane intensity, 2026-11-30)."""
    args = {'cue': cue, 'offset': offset}
    if right is not None:
        args.update(left=offset, right=right)
    core._signal_last_control = {'name': 'game_level', 'args': args,
                                 'result': {}, 'outcome': outcome, 'at': time.monotonic()}


def _game_idle(core):
    queue = getattr(core, 'voice_queue', None)
    return (getattr(core, '_game_speaking', 0) == 0 and getattr(core, '_game_turns', 0) == 0
            and (queue is None or queue.unfinished_tasks == 0)
            and time.monotonic() - float(getattr(core, 'last_conversation_activity_at', 0.0) or 0.0)
            >= float(_cfg(core, 'signal_game_quiet_seconds', 2.0)))


def _post_level(core, offset, tag, log, hold=None, right=None):
    """Ask the trial for a level (hold=True: commands keep it) and wait for its readback to confirm it.
    With `right`, `offset` is the left lane and each lane is posted and verified on its own."""
    request = f'game-{tag}-{uuid.uuid4().hex[:8]}'
    left = offset
    right = offset if right is None else right
    lanes = {'both': offset} if left == right else {'left': left, 'right': right}
    payload = {**lanes, 'request_id': request,
               'transition_seconds': float(_cfg(core, 'signal_game_transition_seconds', 0.8))}
    if hold is not None:
        payload['hold'] = bool(hold)
    try:
        result = core.signal_lab_post('/v1/director/level', payload)
    except Exception as error:
        result = {'ok': False, 'error': str(error)}
    core._journal_event('game_level_dispatched', {'request_id': request, 'offset': offset, 'right': right,
                                                  'result': result})
    if not result.get('ok'):
        log(f'PATCH trial_overlay level request refused: {result}')
        return 'refused'
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        try:
            band = ((core.signal_lab_get('/v1/state', timeout=0.3) or {}).get('live') or {}).get('level_band') or {}
        except Exception:
            break
        if (band.get('request_id') == request and abs(float(band.get('left_offset_percent', 99)) - left) < 0.01
                and abs(float(band.get('right_offset_percent', 99)) - right) < 0.01):
            return 'verified'
        time.sleep(0.05)
    return 'unverified'


def _game_live(core):
    try:
        return (core.signal_lab_get('/v1/state', timeout=1.5) or {}).get('live') or {}
    except Exception:
        return {}
