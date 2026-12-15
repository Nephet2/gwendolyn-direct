"""Source-preserving autonomy, separate from the full session conductor."""
import json
import re
import threading
import time
import sys
import copy


VECTOR_ACTIONS = frozenset({'vector_set_texture', 'vector_set_preset', 'vector_top_spatial_gain', 'vector_bottom_spatial_gain'})


def modulation_command(text, active=False):
    text = text or ''
    named = bool(re.search(r'\b(?:autonomous\s+)?(?:modulation|texture control|texture mode)\b', text, re.I))
    if not named and not (active and re.search(r'\b(?:autonomous session|autonomy|your changes)\b', text, re.I)):
        return None
    for action, pattern in (('stop', r'\b(?:stop|end|disarm)\b'), ('hold', r'\b(?:hold|pause|freeze)\b'),
                            ('resume', r'\b(?:resume|continue)\b'), ('start', r'\b(?:start|begin|arm|enable)\b')):
        if re.search(pattern, text, re.I):
            return action
    return None


class AutonomousModulationMixin:
    def _modulation_environment(self):
        module = sys.modules[type(self).__module__]
        return module.SESSION_MODE, module.Timings

    def _handle_modulation_command(self, text, timings):
        if not hasattr(self, 'modulation_lock'):
            self.modulation_lock = threading.RLock()
        with self.modulation_lock:
            return self._handle_modulation_command_locked(text, timings)

    def _handle_modulation_command_locked(self, text, timings):
        action = modulation_command(text, getattr(self, 'modulation_active', False) or getattr(self, 'modulation_pending', False))
        if not action:
            if (getattr(self, 'modulation_active', False) or getattr(self, 'modulation_pending', False)) and re.search(r'\b(?:start|begin|arm)\b.*\b(?:autonomous|conducted)\s+session\b', text or '', re.I):
                self._emit_local_turn(text, 'End autonomous modulation before starting full autonomous control.', timings, 'MODULATE')
                return True
            return False
        SESSION_MODE, _ = self._modulation_environment()
        try:
            if action == 'start':
                if getattr(self, 'modulation_active', False):
                    reply = 'Autonomous modulation is already armed. Your source keeps playing.'
                else:
                    if SESSION_MODE == 'signal_lab':
                        # Selecting this mode suppresses the saved full-conductor default,
                        # including while the operator prepares audible JSON playback.
                        self.conducted_default_start_disabled = True
                        self.conducted_session_active = False
                        self.conducted_consent_pending = False
                        self.conducted_start_pending = False
                        snapshot = self.signal_lab_get('/v1/state')
                        live = snapshot.get('live') or {}
                        if live.get('source') != 'reference_session' or not live.get('playing') or not (live.get('headphone_monitor') or {}).get('audible'):
                            self.modulation_pending = True
                            self.modulation_due = time.monotonic() + 2
                            self._emit_local_turn(text, 'Autonomous modulation is selected. Load your JSON and start audible headphone playback; I’ll begin once it is playing.', timings, 'MODULATE')
                            return True
                        result = self.signal_lab_post('/v1/modulation/start', {})
                        if not result.get('ok'):
                            raise ValueError('Signal Lab did not arm source modulation.')
                        self.conducted_session_active = False
                        self.conducted_consent_pending = False
                        self.conducted_start_pending = False
                        self.conducted_default_start_disabled = True
                    else:
                        if self.vector_autonomous_active and self.vector_autonomous_generates_motion():
                            raise ValueError('End the full autonomous session and return to your Funscript first.')
                        snapshot = self.vector_get('/v1/state')
                        if str(snapshot.get('engine_state', snapshot.get('engine', ''))).lower() in ('stopped', 'neutral', ''):
                            raise ValueError('Start Vector with your incoming Funscript first.')
                        if not all((snapshot.get('spatial_gain') or {}).get(side, {}).get('target') is not None for side in ('top', 'bottom')):
                            raise ValueError('Vector must report its intensity targets before modulation can start.')
                        self.vector_autonomous_active = False
                        self.vector_autonomous_held = False
                    self.modulation_original = copy.deepcopy(snapshot)
                    self.modulation_active = True
                    self.modulation_pending = False
                    self.modulation_held = False
                    self.modulation_revision = getattr(self, 'modulation_revision', 0) + 1
                    self.modulation_due = time.monotonic()
                    self.modulation_changed = set()
                    self._journal_event('autonomous_modulation_started', {'mode': SESSION_MODE, 'source_preserved': True})
                    reply = 'Autonomous modulation is armed. Your source keeps playing while I adjust texture, presets, and intensity within your limits.'
            elif getattr(self, 'modulation_pending', False) and action == 'stop':
                self.modulation_pending = False
                reply = 'Pending autonomous modulation is cancelled. Your source is unchanged.'
            elif not getattr(self, 'modulation_active', False):
                reply = 'There is no autonomous modulation session armed.'
            elif action == 'stop':
                self.modulation_held = True
                self.modulation_revision += 1
                self._restore_modulation()
                self.modulation_active = False
                reply = 'Autonomous modulation is stopped and your previous settings are restored. Your source keeps playing.'
            else:
                self.modulation_held = action == 'hold'
                self.modulation_revision += 1
                self.modulation_due = time.monotonic()
                reply = ('I’ll hold the current modulation settings while your source continues.' if action == 'hold'
                         else 'Autonomous modulation is resumed; your source continues.')
        except Exception as exc:
            reply = str(exc)
            self._journal_event('autonomous_modulation_error', {'action': action, 'error': reply})
        self._emit_local_turn(text, reply, timings, 'MODULATE')
        return True

    def _restore_modulation(self):
        SESSION_MODE, _ = self._modulation_environment()
        if SESSION_MODE == 'signal_lab':
            if not self.signal_lab_post('/v1/modulation/stop', {}).get('ok'):
                raise ValueError('Modulation is held, but restoring the source settings failed. Try ending modulation again.')
            return
        original = self.modulation_original
        # Restore only the controls this mode changed; never touch incoming motion or transport.
        if 'preset' in self.modulation_changed:
            preset = original.get('preset')
            if isinstance(preset, dict):
                preset = preset.get('active') or preset.get('slot')
            if preset not in ('Baseline', 'A', 'B') or not self.vector_post('/v1/preset', {'preset': preset}).get('ok'):
                raise ValueError('Modulation is held; the previous Vector preset could not be restored.')
        if 'texture' in self.modulation_changed:
            texture = self._semantic_snapshot_from_state(original).get('texture')
            if not texture or not self.vector_post('/v1/semantic/texture', {'texture': texture}).get('ok'):
                raise ValueError('Modulation is held; the previous Vector texture could not be restored.')
        for side in ('top', 'bottom'):
            if side not in self.modulation_changed:
                continue
            desired = float(original['spatial_gain'][side]['target'])
            for _ in range(40):
                state = self.vector_get('/v1/state')
                current = float(state['spatial_gain'][side]['target'])
                if abs(current - desired) < .0001:
                    break
                result = self.vector_post('/v1/spatial-gain/' + side, {'action': 'increase' if desired > current else 'decrease'})
                if not result.get('ok'):
                    raise ValueError('Modulation is held; restoring Vector intensity failed.')
                updated = float(self.vector_get('/v1/state')['spatial_gain'][side]['target'])
                if abs(updated - desired) >= abs(current - desired):
                    raise ValueError('Modulation is held; the original intensity is outside the current step/limits. Restore it manually.')
            else:
                raise ValueError('Modulation is held; intensity restoration did not converge.')

    def _modulation_tick(self):
        if getattr(self, 'modulation_pending', False):
            if self.current_state == 'READY' and not self.recording and time.monotonic() >= self.modulation_due:
                with self.proactive_lock:
                    if not self.proactive_inflight:
                        self.proactive_inflight = True
                        self.modulation_due = time.monotonic() + 2
                        threading.Thread(target=self._start_pending_modulation, name='PendingModulation', daemon=True).start()
            return True
        if not getattr(self, 'modulation_active', False):
            return False
        if self.modulation_held or self.current_state != 'READY' or self.recording or time.monotonic() < self.modulation_due:
            return True
        with self.proactive_lock:
            if self.proactive_inflight:
                return True
            self.proactive_inflight = True
        threading.Thread(target=self._run_modulation_decision, name='AutonomousModulation', daemon=True).start()
        return True

    def _start_pending_modulation(self):
        try:
            snapshot = self.signal_lab_get('/v1/state')
            live = snapshot.get('live') or {}
            if live.get('source') == 'reference_session' and live.get('playing') and (live.get('headphone_monitor') or {}).get('audible'):
                with self.modulation_lock:
                    if self.modulation_pending:
                        _, Timings = self._modulation_environment()
                        self._handle_modulation_command('Start autonomous modulation', Timings())
        except Exception as exc:
            self._journal_event('autonomous_modulation_waiting', {'error': str(exc)})
        finally:
            with self.proactive_lock:
                self.proactive_inflight = False

    def _run_modulation_decision(self):
        SESSION_MODE, Timings = self._modulation_environment()
        self.director_thread.generation = self.current_voice_generation()
        revision = self.modulation_revision
        self.modulation_due = time.monotonic() + max(60., float(self.cfg.get('autonomous_modulation_interval_seconds', 180)))
        try:
            snapshot = self.signal_lab_get('/v1/state') if SESSION_MODE == 'signal_lab' else self.vector_get('/v1/state')
            if SESSION_MODE == 'signal_lab':
                live = snapshot.get('live') or {}
                if not (snapshot.get('modulation') or {}).get('active') or not live.get('playing') or not (live.get('headphone_monitor') or {}).get('audible'):
                    self.modulation_held = True
                    return
                schema = ('Return ONLY JSON: kind (texture, intensity, preset), lane (left, right, both), '
                          'value (0-100 for texture/intensity), preset (one available preset name for preset), '
                          'transition_seconds (inside active preset limits), reason (short).')
            else:
                if str(snapshot.get('engine_state', snapshot.get('engine', ''))).lower() in ('stopped', 'neutral'):
                    self.modulation_held = True
                    return
                schema = ('Return ONLY JSON: kind (texture, intensity, preset), texture (Smoothest, Smooth, Normal, Rough, Roughest), '
                          'preset (Baseline, A, B), lane (top or bottom for intensity), action (increase or decrease for intensity), reason (short).')
            self.set_state('THINKING')
            _, narrative = self.narrative_context(proactive=True)
            response = self.ollama_chat([
                {'role': 'system', 'content': self.system_prompt + '\n' + narrative + '\nSOURCE-PRESERVING MODULATION ONLY. '
                 'Keep all source timing, movement, AM rhythm, and transport unchanged. Choose one considered texture, preset, or intensity change. '
                 'Use recent feedback; discomfort requires reducing intensity. Never replace the source or generate motion.'},
                {'role': 'system', 'content': 'AUTHORITATIVE STATE:\n' + json.dumps(snapshot, ensure_ascii=False)},
                *self.history[-8:], {'role': 'user', 'content': schema}], None, phase='autonomous-modulation')
            text = str(response.get('content') or '').strip()
            text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text)
            plan = json.loads(text)
            if not isinstance(plan, dict):
                raise ValueError('Invalid modulation decision')
            with self.modulation_lock:
                # A hold/stop/user interruption invalidates any in-flight model response.
                if self._autonomous_interrupted() or not self.modulation_active or self.modulation_held or revision != self.modulation_revision:
                    return
                kind = plan.get('kind')
                if SESSION_MODE == 'signal_lab':
                    result = self.signal_lab_post('/v1/modulation/command', plan)
                else:
                    if kind == 'texture' and plan.get('texture') in ('Smoothest', 'Smooth', 'Normal', 'Rough', 'Roughest'):
                        name, args, changed = 'vector_set_texture', {'texture': plan['texture']}, 'texture'
                    elif kind == 'preset' and plan.get('preset') in ('Baseline', 'A', 'B'):
                        name, args, changed = 'vector_set_preset', {'preset': plan['preset']}, 'preset'
                        # A preset can also alter texture; restore its pre-session selection afterwards.
                        self.modulation_changed.update(('texture', 'top', 'bottom'))
                    elif kind == 'intensity' and plan.get('lane') in ('top', 'bottom') and plan.get('action') in ('increase', 'decrease'):
                        changed = plan['lane']
                        name, args = 'vector_' + changed + '_spatial_gain', {'action': plan['action']}
                    else:
                        raise ValueError('Unsupported modulation decision')
                    self.modulation_changed.add(changed)
                    self.reset_action_ledger()
                    result = self.execute_tool(name, args)
                if not result.get('ok'):
                    raise ValueError('Controller rejected modulation: ' + str(result.get('error', result.get('message', 'unknown error'))))
            self._journal_event('autonomous_modulation_applied', {'plan': plan, 'result': result, 'source_preserved': True})
            # Use a factual receipt, never claim unreported physical effects.
            detail = (str(plan.get('texture') or plan.get('value')) if kind == 'texture' else
                      str(plan.get('preset')) if kind == 'preset' else str(plan.get('action') or plan.get('value')))
            reply = f'I’ve adjusted {kind} to {detail}. Your source continues.'
            self.history.append({'role': 'assistant', 'content': reply})
            self.trim_history()
            self.enqueue_voice(self._publish_reply(reply), Timings(), voice_id=self.next_voice_tx('MODULATE'))
        except Exception as exc:
            self._journal_event('autonomous_modulation_decision_rejected', {'error': str(exc)})
        finally:
            if self.current_state == 'THINKING' and not self._autonomous_interrupted():
                self.set_state('READY')
            self.director_thread.generation = None
            with self.proactive_lock:
                self.proactive_inflight = False
