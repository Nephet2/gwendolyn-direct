"""Continuous capture adapter for the existing Signal Lab Gwendolyn core."""
import concurrent.futures
import contextlib
import functools
import queue
import threading
import time
import traceback
import collections
import re
from pathlib import Path
import numpy as np
import sounddevice as sd
from voice_components import Detector, SpeechClassifier
from capture_preroll import preserve_onset
from audio_recovery import CaptureBuffer, fade_pcm
REQUEST_CONTEXT=threading.local()

class EchoRejector:
    """Reject mic segments strongly correlated with recent outgoing speech."""
    def __init__(self):
        self.lock=threading.Lock()
        self.reference=collections.deque(maxlen=12000) # 3 seconds at 4 kHz
        self.microphone=collections.deque(maxlen=640) # 160 ms at 4 kHz
    def playback(self,pcm):
        audio=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
        with self.lock:self.reference.extend(audio[::6]) # 24k -> 4k
    def reject(self,block):
        self.microphone.extend(block[::4]) # 16k -> 4k
        if len(self.microphone)<640:return False
        with self.lock:reference=np.asarray(self.reference,dtype=np.float32)
        mic=np.asarray(self.microphone,dtype=np.float32)
        if len(reference)<len(mic):return False
        mic=mic-mic.mean()
        energy=float(np.dot(mic,mic))
        if energy<1e-8:return False
        n=len(mic)
        sums=np.concatenate(([0.],np.cumsum(reference,dtype=np.float64)))
        squares=np.concatenate(([0.],np.cumsum(reference.astype(np.float64)**2)))
        window_energy=(squares[n:]-squares[:-n])-(sums[n:]-sums[:-n])**2/n
        correlations=np.correlate(reference,mic,'valid')
        scores=np.abs(correlations)/np.sqrt(np.maximum(window_energy,1e-12)*energy)
        return float(scores.max(initial=0))>=.70

class SupersededTurn(RuntimeError):
    pass

class VoiceActivationMonitor(threading.Thread):
    def __init__(self, core):
        super().__init__(daemon=True, name='InteractiveSignalVoice')
        self.core = core
        self.stop_event = threading.Event()
        self.suspend_event = threading.Event()
        self.armed = threading.Event()
        self.reset_event = threading.Event()
        self._stream_lock = threading.Lock()
        self._stream = None
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.auto_barge = True
        self.echo_log_at = 0.0

    def mode(self): return self.core.cfg.get('input_mode','Both')
    def enabled(self): return self.armed.is_set() and self.mode() in ('Voice activation','Both')
    def reset_after_empty_captures(self): self.reset_event.set()
    def suspend_for_ptt(self):
        self.suspend_event.set(); self._close_stream(); time.sleep(.06)
    def resume_after_ptt(self):
        self.reset_event.set(); self.suspend_event.clear()
    def _close_stream(self):
        with self._stream_lock:
            stream,self._stream = self._stream,None
        if stream:
            try: stream.abort(); stream.close()
            except Exception: pass
    def disarm(self):
        self.armed.clear(); self._close_stream()
        self.core.invalidate_voice('interactive listening paused')
        self.core.emit('log','Interactive microphone closed; speech cancelled.')

    def run(self):
        captures = CaptureBuffer()
        detector = None
        def callback(data,frames,timing,status):
            if self.enabled() and not self.suspend_event.is_set():
                captures.write(data[:,0], overflow=status.input_overflow)
        try:
            backoff = 1.0
            while not self.stop_event.is_set():
                if not self.enabled() or self.suspend_event.is_set() or not self.core.stt_ready.is_set():
                    self._close_stream(); detector=None
                    captures.clear(); backoff = 1.0
                    self.stop_event.wait(.1); continue
                try:
                    if detector is None or self.reset_event.is_set():
                        detector=preserve_onset(Detector(float(self.core.cfg.get('interactive_energy',.018)),SpeechClassifier()),self.core.cfg)
                        self.reset_event.clear()
                    with self._stream_lock:
                        if self._stream is None:
                            device = resolve_audio_device(self.core.cfg, 'microphone_device', 'max_input_channels')
                            self._stream=sd.InputStream(device=device,
                                samplerate=16000,channels=1,dtype='float32',blocksize=320,
                                latency='high',callback=callback)
                            self._stream.start()
                            backoff = 1.0
                            self.core.emit('log',f'Interactive listening active: Silero, headphones, 800 ms pause; {detector.pre.maxlen*20} ms onset buffer.')
                    block, gaps = captures.read(timeout=.1)
                    if gaps:
                        detector = None
                        self.core.interactive_echo.microphone.clear()
                        if self.core.current_state == 'LISTENING':
                            self.core.set_state('READY')
                        self.core.emit('log', f'Microphone recovered from {gaps} capture gap(s). Repeat any interrupted sentence.')
                        self.core.interactive_log(f'INTERACTIVE CAPTURE_RECOVERED gaps={gaps}')
                        continue
                    if block is None: continue
                    speaking = self.core.current_state in ('SPEAKING','OPENING') or time.monotonic()<getattr(self.core,'interactive_playback_until',0)
                    if speaking and self.core.interactive_echo.reject(block):
                        # Preserve Silero timing but exclude matched output from onset/pre-roll.
                        block=np.zeros_like(block)
                        if time.monotonic()-self.echo_log_at>=2:
                            self.core.interactive_log('INTERACTIVE ECHO matched outgoing speech; onset suppressed')
                            self.echo_log_at=time.monotonic()
                    if speaking and not self.auto_barge:
                        detector.active=False; detector.frames=[]; detector.pre.clear(); detector.voiced=0
                        continue
                    barge_mult = float(self.core.cfg.get('interactive_barge_multiplier', 1.8))
                    barge_blocks = int(self.core.cfg.get('interactive_barge_onset_blocks', 12))
                    threshold=detector.threshold*(barge_mult if speaking else 1)
                    event,audio=detector.feed(block,threshold=threshold,onset_blocks=barge_blocks if speaking else 6)
                    if event=='start':
                        self.core.invalidate_voice('confirmed interactive speech')
                        self.core.signal_user_revision += 1
                        self.core.conducted_user_priority_until=time.monotonic()+10
                        self.core.set_state('LISTENING')
                        self.core.emit('vad','listening')
                        from reliability_hooks import record
                        record('speech_onset',during_reply=speaking)
                        self.core.emit('log',f'Interactive speech: during_reply={speaking} threshold={threshold:.4f}')
                        self.core.interactive_log(f'INTERACTIVE SPEECH during_reply={speaking} threshold={threshold:.4f} probability={detector.classifier.probability:.3f}')
                    elif event=='end':
                        from reliability_hooks import record
                        record('speech_endpoint',audio_seconds=len(audio)/16000)
                        token=self.core.current_voice_generation()
                        self.executor.submit(self.process,audio,token)
                except Exception as exc:
                    self._close_stream(); detector = None; captures.clear()
                    self.core.emit('log', f'Microphone interrupted ({exc}); retrying in {backoff:.1f}s…')
                    self.core.interactive_log(f'INTERACTIVE CAPTURE_ERROR retrying backoff={backoff:.1f}s error={exc}')
                    self.stop_event.wait(backoff)
                    backoff = min(8.0, backoff * 1.5)
        finally:
            self._close_stream()
            self.executor.shutdown(wait=False,cancel_futures=True)

    def process(self,audio,token):
        # Serialize recognition/turn handling; queued outdated captures are discarded.
        if token!=self.core.current_voice_generation() or not self.enabled(): return
        try:
            with self.core.interactive_turn_lock:
                if token!=self.core.current_voice_generation(): return
                self.core.interactive_thread.token=token
                timings=self.core.interactive_timings(ptt_release=time.perf_counter())
                self.core.set_state('TRANSCRIBING')
                text=self.core.transcribe(audio)
                timings.stt_done=time.perf_counter()
                if token!=self.core.current_voice_generation(): return
                if not text:
                    self.core.emit('log','Interactive capture contained no recognized speech.')
                    self.core.set_state('READY'); return
                self.core.emit('user',text)
                self.core.handle_text(text,timings)
        except SupersededTurn:
            self.core.emit('log','Interrupted turn discarded.')
        except Exception as exc:
            self.core.emit('error','Interactive turn failed: '+str(exc))
        finally:
            self.core.interactive_thread.token=None

def install(gw):
    cls=gw.GwendolynCore
    original_init=cls.__init__
    @functools.wraps(original_init)
    def init(self,*args,**kwargs):
        self.interactive_thread=threading.local()
        self.interactive_turn_lock=threading.RLock()
        self.interactive_playback_until=0
        self.interactive_echo=EchoRejector()
        self.interactive_log=gw.log
        self.interactive_listening_started=False
        self.interactive_timings=gw.Timings
        original_init(self,*args,**kwargs)
    cls.__init__=init
    original_opening=cls.maybe_speak_opening
    def opening(self):
        if self.interactive_listening_started: return original_opening(self)
    cls.maybe_speak_opening=opening
    def stale(self):
        token=getattr(self.interactive_thread,'token',None)
        return token is not None and token!=self.current_voice_generation()
    def check(self):
        if stale(self): raise SupersededTurn('A newer user turn superseded this work.')
    for name in ('ollama_chat','execute_tool','signal_lab_post','vector_post','enqueue_voice'):
        original=getattr(cls,name)
        def guarded(self,*args,_original=original,_name=name,**kwargs):
            check(self)
            if _name=='ollama_chat':
                from physiology_context import physiology_context
                observed=physiology_context()
                if observed:
                    if args:args=(list(args[0])+[{'role':'system','content':observed}],)+args[1:]
                    else:kwargs['messages']=list(kwargs['messages'])+[{'role':'system','content':observed}]
            result=_original(self,*args,**kwargs)
            check(self)
            if _name=='execute_tool' and isinstance(result,dict):
                for item in reversed(self.last_action_ledger.get('executed',[])):
                    if item.get('name')==args[0] and item.get('args')==args[1]:
                        item['result']=result
                        break
            return result
        setattr(cls,name,guarded)
    original_state=cls.set_state
    def set_state(self,state):
        if not stale(self): original_state(self,state)
    cls.set_state=set_state
    original_handle=cls.handle_text
    def handle(self,text,timings=None):
        token=getattr(self.interactive_thread,'token',None)
        if token is None:
            token=self.current_voice_generation()
        with self.interactive_turn_lock:
            if token!=self.current_voice_generation(): return
            prior=getattr(self.interactive_thread,'token',None)
            prior_request=getattr(REQUEST_CONTEXT,'text',None)
            REQUEST_CONTEXT.text=text
            self.interactive_thread.token=token
            try:
                if gw.SESSION_MODE=='signal_lab' and handle_simple_volume(gw,self,text,timings):return
                return original_handle(self,text,timings)
            finally:
                self.interactive_thread.token=prior
                REQUEST_CONTEXT.text=prior_request
    cls.handle_text=handle
    original_interrupted=cls._autonomous_interrupted
    cls._autonomous_interrupted=lambda self: stale(self) or original_interrupted(self)
    # Silence Stop must invalidate pending plans as well as the active audio stream.
    gw.VoiceActivationMonitor=VoiceActivationMonitor
    gw._SINGLETON_PORT=18795
    gw.HERMES_HANDOFF_INBOX=gw.ROOT/'handoff'/'inbox'
    install_lane_scope(gw)
    install_confirmations(gw)
    install_streaming(gw)

def volume_targets(request):
    text=str(request or '').lower()
    if not re.search(r'\b(?:volumes?|intensity|levels?|louder|quieter|softer|stronger|weaker)\b',text):return None
    if re.search(r'\b(?:texture|carrier|frequency|vibration|pulse|secondary|modulation|design|create)\b',text):return None
    return lane_targets(text)

def lane_targets(text):
    if re.search(r'\b(?:both|all channels|all lanes)\b',text):return {'left','right'}
    targets={lane for lane in ('left','right') if re.search(r'\b'+lane+r'\b',text)}
    if len(targets)==2:
        for lane in tuple(targets):
            if re.search(r'\bkeep\b[^.!?]{0,25}\b'+lane+r'\b[^.!?]{0,25}\b(?:same|unchanged|steady)\b',text):targets.remove(lane)
    return targets or None

def narrow_edit(request):
    text=str(request or '').lower()
    targets=lane_targets(text)
    if not targets or re.search(r'\b(?:create|design|everything|whole signal|new state)\b',text):return None
    dimensions=set()
    if re.search(r'\b(?:volumes?|intensity|levels?|louder|quieter|softer|stronger|weaker)\b',text):dimensions.add('intensity')
    if re.search(r'\b(?:texture|smooth|rough|carrier|frequency)\w*\b',text):dimensions.add('texture')
    if re.search(r'\b(?:tap|pulse|vibration)\w*\b',text):dimensions.update(('vibration_rate','vibration_depth'))
    if re.search(r'\b(?:secondary|beat|buzz)\w*\b',text):dimensions.update(('secondary_rate','secondary_depth'))
    if re.search(r'\b(?:modulation|drift|fm)\b',text):dimensions.add('modulation')
    return (targets,dimensions) if dimensions else None

def handle_simple_volume(gw,core,text,timings):
    targets=volume_targets(text)
    if not targets or re.search(r'\d|\b(?:percent|by|to|don.t|do not|not yet)\b',text,re.I):return False
    up=bool(re.search(r'\b(?:increase|raise|higher|louder|stronger)\b',text,re.I))
    down=bool(re.search(r'\b(?:decrease|reduce|lower|quieter|softer|weaker)\b',text,re.I))
    if up==down:return False
    timings=timings or gw.Timings()
    core.set_state('THINKING')
    snapshot=core.signal_lab_get('/v1/state')
    if (snapshot.get('modulation') or {}).get('active'):return False
    core.signal_user_revision+=1
    core.conducted_user_priority_until=time.monotonic()+10
    preset=snapshot['active_preset']
    low,high=float(preset['volume_min']),float(preset['volume_max'])
    args={lane:gw._signal_semantic_baseline(snapshot,lane) for lane in ('left','right')}
    for lane in targets:
        old=min(high,max(low,float((snapshot.get('live') or {}).get(lane+'_signal',{}).get('volume',low))))
        target=min(high,max(low,old*(1.1 if up else .9)))
        args[lane]['intensity']=0 if high<=low else (target-low)*100/(high-low)
    args.update(transition_seconds=float(preset.get('transition_min_seconds',5)),
                reason='Explicit '+('/'.join(sorted(targets)))+' volume '+('increase' if up else 'decrease')+'; other lane and dimensions preserved')
    core.reset_action_ledger()
    started=time.perf_counter()
    core.execute_tool('signal_lab_apply',args)
    timings.action_seconds=time.perf_counter()-started
    core._emit_local_turn(text,core._grounded_confirmation(),timings,'VOLUME')
    return True

def install_lane_scope(gw):
    original=gw.preserve_unrequested_signal_dimensions
    def preserve(design,snapshot,request):
        edit=narrow_edit(request)
        if not edit:return original(design,snapshot,request)
        targets,dimensions=edit
        result={**design}
        for lane in ('left','right'):
            baseline=gw._signal_semantic_baseline(snapshot,lane)
            proposed=dict(baseline)
            if lane in targets:
                for key in dimensions:proposed[key]=(design.get(lane) or {}).get(key,baseline[key])
            result[lane]=proposed
        return result
    gw.preserve_unrequested_signal_dimensions=preserve
    original_bound=gw.bound_signal_lab_step
    def bound(design,snapshot):
        result=original_bound(design,snapshot)
        edit=narrow_edit(getattr(REQUEST_CONTEXT,'text',None))
        if edit:
            targets,dimensions=edit
            for lane in ('left','right'):
                baseline=gw._signal_semantic_baseline(snapshot,lane)
                permitted={key:result[lane][key] for key in dimensions}
                result[lane]=dict(baseline)
                if lane in targets:result[lane].update(permitted)
        return result
    gw.bound_signal_lab_step=bound

def install_confirmations(gw):
    cls=gw.GwendolynCore
    original_confirmation=cls._grounded_confirmation
    def verified_item(self,ledger):
        items=(ledger or {}).get('executed') or []
        if not items:return None
        item=items[-1]
        name=str(item.get('name') or '')
        if not name.startswith('signal_lab_'):return None
        if not self._verified_control(name,item.get('args') or {},item.get('result') or {}):return None
        return item
    def confirmation(self,ledger=None):
        current=self.last_action_ledger if ledger is None else ledger
        item=verified_item(self,current)
        if item and item['name']=='signal_lab_apply':
            event=next((e for e in reversed(self._journal_copy())
                if e.get('event')=='control_action_executed'
                and e.get('data',{}).get('name')==item['name']
                and e.get('data',{}).get('args')==item.get('args')),None)
            if event:
                data=event['data']; before=data.get('before_state') or {}; after=data.get('after_state') or {}
                phrases=[]; unchanged=[]; volume_only=True
                for lane in ('left','right'):
                    old=(before.get('last_command') or {}).get(lane+'_signal') or (before.get('live') or {}).get(lane+'_signal') or {}
                    new=(after.get('last_command') or {}).get(lane+'_signal') or {}
                    keys=set(old)|set(new)
                    if not keys or any(k not in old or k not in new for k in keys):
                        volume_only=False;break
                    def differs(k):
                        if isinstance(old[k],(int,float)) and isinstance(new[k],(int,float)):
                            return abs(float(new[k])-float(old[k]))>.01
                        return old[k]!=new[k]
                    changed=[k for k in keys if differs(k)]
                    if ('rampTarget' in changed and abs(float(old['rampTarget'])-float(old.get('volume',0)))<=.01
                            and abs(float(new['rampTarget'])-float(new.get('volume',0)))<=.01):
                        changed.remove('rampTarget')
                    if any(k!='volume' for k in changed):volume_only=False;break
                    if 'volume' in changed:
                        action='raised' if new['volume']>old['volume'] else 'lowered'
                        phrases.append(f'{action} the {lane} volume')
                    else:unchanged.append(lane)
                if volume_only and phrases:
                    result='I’ve '+' and '.join(phrases)
                    if unchanged:result+=' and kept the '+unchanged[0]+' level unchanged'
                    return result+'.'
        return original_confirmation(self,ledger)
    cls._grounded_confirmation=confirmation
    original_finalize=cls._finalize_reply
    def finalize(self,text,fallback=None,max_chars=None):
        if re.search(r'<\/?tool_call>|\bcall:vector:|\bvector_[a-z_]+\s*\(', str(text or ''), re.I):
            gw.log('GROUNDING blocked raw tool syntax from display and speech')
            ledger=getattr(self,'last_action_ledger',{}) or {}
            verified=any(self._verified_control(i.get('name',''),i.get('args') or {},i.get('result') or {})
                         for i in ledger.get('executed',[]))
            if verified:return self._grounded_confirmation()
            return 'That Vector change wasn’t executed. I can adjust the controls available in your current Vector profile.'
        if gw.SESSION_MODE=='vector' and gw.has_proposal_cue(str(text or '')):
            proposed=gw.direct_vector_action(str(text or ''),vector_stopped=False)
            if proposed and not gw.capability_allowed(self.profile,proposed[0]):
                gw.log('GROUNDING blocked unavailable Vector proposal '+proposed[0])
                from capability_reply import unavailable_reply
                return unavailable_reply(self,gw,str(text or ''),proposed)
        # A verified receipt is factual, even when a repeated request repeats it.
        # Keep normal creative-prose repetition checks intact.
        item=verified_item(self,self.last_action_ledger)
        factual=self._grounded_confirmation() if item else None
        if factual and self._normalized_reply(text)==self._normalized_reply(factual):
            fallback=factual
        return original_finalize(self,text,fallback=fallback,max_chars=max_chars)
    cls._finalize_reply=finalize

BREEZE_CLAUSE_MAX_CHARS = 72
BREEZE_CLAUSE_MIN_CHARS = 34
BREEZE_WHOLE_MAX_CHARS = 360
BREEZE_VOCODER_CTX = 56
BREEZE_TEMPERATURE = 0.55
BREEZE_TOP_P = 0.85
BREEZE_TOP_K = 30


def breeze_clause_split(text, max_chars=BREEZE_CLAUSE_MAX_CHARS, min_chars=BREEZE_CLAUSE_MIN_CHARS):
    """Keep each Breeze TTS chunk short enough (~5-6s) to stay below Breeze's 88-frame vocoder
    VRAM jump (~2.1 GB saved on Vulkan) while cutting only at natural clause/word boundaries."""
    cleaned = str(text or '').strip()
    if not cleaned or not max_chars or len(cleaned) <= max_chars:
        return [cleaned] if cleaned else []
    out = []
    remaining = cleaned
    while len(remaining) > max_chars:
        limit = max_chars
        if len(remaining) <= max_chars * 2:
            # Prefer two balanced clauses instead of a 94-char chunk + 12-char orphan tail.
            limit = min(max_chars, max(min_chars + 15, (len(remaining) + 1) // 2 + 15))
        window = remaining[:limit + 1]
        cut = resume = None
        for pattern in (r'(?<=[.!?])\s+', r'(?<=[;:—–])\s+', r'(?<=,)\s+'):
            matches = [m for m in re.finditer(pattern, window) if m.start() >= min_chars]
            if matches:
                best = matches[-1]
                cut, resume = best.start(), best.end()
                break
        if cut is None and limit < max_chars:
            # Check full max_chars window for punctuation before falling back to a space cut.
            full_window = remaining[:max_chars + 1]
            for pattern in (r'(?<=[.!?])\s+', r'(?<=[;:—–])\s+', r'(?<=,)\s+'):
                matches = [m for m in re.finditer(pattern, full_window)
                           if min_chars <= m.start() <= len(remaining) - 18]
                if matches:
                    best = matches[-1]
                    cut, resume = best.start(), best.end()
                    break
        if cut is None:
            spaces = [m for m in re.finditer(r'\s+', window) if m.start() >= min_chars]
            if spaces:
                best = spaces[-1]
                cut, resume = best.start(), best.end()
            else:
                nxt = re.search(r'\s+', remaining[max_chars:])
                if not nxt:
                    break
                cut = max_chars + nxt.start()
                resume = max_chars + nxt.end()
        piece = remaining[:cut].strip()
        if piece:
            out.append(piece)
        remaining = remaining[resume:].strip()
    if remaining:
        out.append(remaining)
    return out


def breeze_whole_chunks(text, max_chars=BREEZE_WHOLE_MAX_CHARS):
    """Keep an entire Breeze reply in ONE single continuous synthesis pass (up to max_chars).

    Combined with breeze-server `--vocoder-ctx 56 --chunk-max 12 --split-chars 400`,
    peak vocoder VRAM stays <= 68 frames while Breeze keeps one unbroken backbone KV
    cache across all sentences — eliminating mid-response pitch/character shifts.
    """
    cleaned = ' '.join(str(text or '').split()).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [(cleaned, False)]
    sentences = [part.strip() for part in re.split(r'(?<=[.!?])\s+', cleaned) if part.strip()]
    groups = []
    for s in sentences:
        if groups and len(groups[-1]) + 1 + len(s) <= max_chars:
            groups[-1] = groups[-1] + ' ' + s
        elif len(s) > max_chars:
            groups.extend(breeze_clause_split(s, max_chars=max_chars, min_chars=max(60, max_chars // 3)))
        else:
            groups.append(s)
    return [(g, idx < len(groups) - 1) for idx, g in enumerate(groups)]


def sentence_chunks(gw, text, max_chars=None):
    """Keep sentence boundaries so playback can insert a deliberate breath.

    When `max_chars` is set (Breeze GPU), coalesce adjacent very-short sentences
    (<42 chars) up to `max_chars` so Breeze speaks short replies in one cohesive
    pass instead of firing isolated 10-30 char fragments that vary in character.
    """
    sentences = [part.strip() for part in re.split(r'(?<=[.!?])\s+', text) if part.strip()]
    if max_chars and len(sentences) > 1:
        packed = []
        for s in sentences:
            if packed and len(packed[-1]) < 42 and len(packed[-1]) + 1 + len(s) <= max_chars:
                packed[-1] = packed[-1] + ' ' + s
            else:
                packed.append(s)
        sentences = packed
    result = []
    for index, sentence in enumerate(sentences):
        raw_pieces = gw.breeze_tts_chunks(sentence)
        if max_chars:
            pieces = []
            for p in raw_pieces:
                pieces.extend(breeze_clause_split(p, max_chars=max_chars))
        else:
            pieces = raw_pieces
        result.extend((piece, index < len(sentences)-1 and n == len(pieces)-1)
                      for n, piece in enumerate(pieces))
    return result

def _device_label(device_info):
    try:
        host = sd.query_hostapis(device_info['hostapi'])['name']
    except Exception:
        host = ''
    return f'{device_info["name"]} / {host}' if host else str(device_info['name'])


def resolve_audio_device(cfg, key, channel_field):
    """Resolve an audio device by saved name/hostapi first, falling back to saved index."""
    saved_label = str(cfg.get(key + '_label') or '').strip()
    saved_index = cfg.get(key)
    try:
        devices = sd.query_devices()
    except Exception:
        return saved_index
    if saved_label:
        for i, d in enumerate(devices):
            if d.get(channel_field, 0) > 0 and _device_label(d) == saved_label:
                cfg[key] = i
                return i
    if isinstance(saved_index, int) and 0 <= saved_index < len(devices) and devices[saved_index].get(channel_field, 0) > 0:
        return saved_index
    return saved_index


def _breeze_sampling_fields(cfg):
    """Steadier Breeze sampling defaults (overrides Breeze's 0.9 temp / 1.0 top_p)."""
    c = cfg or {}
    try:
        temp = max(0.1, min(1.2, float(c.get('breeze_temperature', BREEZE_TEMPERATURE))))
    except (TypeError, ValueError):
        temp = BREEZE_TEMPERATURE
    try:
        top_p = max(0.1, min(1.0, float(c.get('breeze_top_p', BREEZE_TOP_P))))
    except (TypeError, ValueError):
        top_p = BREEZE_TOP_P
    try:
        top_k = max(1, min(100, int(c.get('breeze_top_k', BREEZE_TOP_K))))
    except (TypeError, ValueError):
        top_k = BREEZE_TOP_K
    try:
        vctx = max(32, min(88, int(c.get('breeze_vocoder_ctx', BREEZE_VOCODER_CTX))))
    except (TypeError, ValueError):
        vctx = BREEZE_VOCODER_CTX
    return {
        'temperature': f'{temp:.2f}',
        'top_p': f'{top_p:.2f}',
        'top_k': str(top_k),
        'vocoder_ctx': str(vctx),
        'split_chars': '400',
    }


def _wrap_breeze_session_post(session, cfg):
    """Inject steady sampling fields on Breeze /v1/audio/speech POSTs without editing base tts_adapter."""
    orig_post = getattr(session, 'post', None)
    if not callable(orig_post):
        return
    def wrapped_post(url, *args, **kwargs):
        if isinstance(url, str) and url.rstrip('/').endswith('/v1/audio/speech'):
            extra = _breeze_sampling_fields(cfg)
            data = kwargs.get('data')
            files = kwargs.get('files')
            if isinstance(data, dict):
                merged = dict(data)
                for k, v in extra.items():
                    merged.setdefault(k, v)
                kwargs['data'] = merged
            elif isinstance(files, dict):
                merged = dict(files)
                for k, v in extra.items():
                    merged.setdefault(k, (None, v))
                kwargs['files'] = merged
        return orig_post(url, *args, **kwargs)
    session.post = wrapped_post


def _register_breeze_voice(session, adapter, settings):
    reference = Path(settings['voice'])
    with reference.open('rb') as handle:
        response = session.post(adapter.backend().url.rsplit('/v1/', 1)[0] + '/v1/voices',
                                data={'ref_text': settings.get('reference_text', '')},
                                files={'ref_audio': (reference.name, handle, 'audio/wav')}, timeout=(3, 30))
    response.raise_for_status()
    return response.json()['id']


def install_streaming(gw):
    original=gw.GwendolynCore._speak_now
    def speak(self,text,timings,voice_id,generation,announcement_receipt=0,post_signal_action=None):
        if not bool(self.cfg.get('tts_enabled', True)):
            return original(self,text,timings,voice_id,generation,announcement_receipt,post_signal_action)
        backend=self.tts.backend().key
        if backend not in ('breeze','pocket','phonon','zonos'):
            return original(self,text,timings,voice_id,generation,announcement_receipt,post_signal_action)
        valid=lambda: generation==self.current_voice_generation() and not self.stop_audio.is_set()
        if generation!=self.current_voice_generation(): return
        self.stop_audio.clear()
        self.set_state('SPEAKING')
        q=queue.Queue(maxsize=100)
        done=threading.Event(); abort=threading.Event()
        rate=24000; block_bytes=960
        priming_bytes=int(rate*2*max(480,min(4000,int(self.cfg.get('interactive_priming_ms',960))))/1000)
        spoken=gw.prepare_spoken_text(text,self.effective_director_profile())
        try:
            import breeze_emotion as _be_strip
            spoken = _be_strip.strip_voice_tags(spoken)
        except Exception:
            pass
        if backend=='zonos' and voice_id.startswith('OPEN-') and 0<len(spoken)<=320:
            chunks=[(spoken.replace(';',','),False)]
        elif backend=='breeze' and bool(self.cfg.get('breeze_whole_response', True)):
            whole_cap = int(self.cfg.get('breeze_whole_max_chars', BREEZE_WHOLE_MAX_CHARS))
            chunks = breeze_whole_chunks(spoken, max_chars=whole_cap)
        else:
            breeze_cap = int(self.cfg.get('breeze_clause_max_chars', BREEZE_CLAUSE_MAX_CHARS)) if backend == 'breeze' else None
            chunks=sentence_chunks(gw,spoken,max_chars=breeze_cap)
        started=time.perf_counter()
        errors=[]
        streaming=bool(self.cfg.get('interactive_buffered_streaming',True))
        def put(item):
            while valid() and not abort.is_set():
                try: q.put(item,timeout=.05); return
                except queue.Full: pass
        def produce():
            import sys as _sys
            heard = _sys.modules.get('heard_tracking')
            produced_bytes = 0
            try:
                # Isolated request session: reference core's control session remains independent.
                with gw.requests.Session() as session:
                    # Pocket uses one short-lived connection per synthesis section.
                    # Avoid stale pooled sockets and environment proxy settings.
                    if self.tts.backend().key in ('pocket','phonon','zonos'):
                        session.trust_env=False
                        session.mount('http://',gw.requests.adapters.HTTPAdapter(pool_connections=1,pool_maxsize=1,max_retries=0))
                    adapter=gw.TTSAdapter(self.cfg,session)
                    settings=(self.cfg.get('tts_backends') or {}).get(self.tts.backend().key) or {}
                    breeze_key = self.tts.backend().key == 'breeze'
                    if breeze_key:
                        _wrap_breeze_session_post(session, self.cfg)
                    def ensure_breeze_voice(force=False):
                        if not breeze_key:
                            return
                        breeze_cfg = self.cfg.setdefault('tts_backends', {}).setdefault('breeze', dict(settings))
                        if force:
                            breeze_cfg['voice_id'] = ''
                        if not breeze_cfg.get('voice_id'):
                            cached = _register_breeze_voice(session, adapter, breeze_cfg)
                            breeze_cfg['voice_id'] = cached
                            gw.log('INTERACTIVE VOICE cached reference ' + cached)
                        adapter.config = self.cfg
                    ensure_breeze_voice(force=False)
                    breeze_delivery = None
                    breeze_base_seed = 101
                    if breeze_key:
                        breeze_cfg = (self.cfg.get('tts_backends') or {}).get('breeze') or {}
                        try:
                            breeze_base_seed = int(breeze_cfg.get('seed', 101))
                        except (TypeError, ValueError):
                            breeze_base_seed = 101
                        try:
                            import breeze_emotion as _be
                            mood, instruction, cfg_scale = _be.delivery_for_core(self, spoken, voice_id=voice_id)
                            breeze_delivery = (mood, instruction, cfg_scale)
                            _be.notify_delivery_used(self, mood, instruction, cfg_scale)
                            gw.log(f'BREEZE DELIVERY {voice_id} mood={mood} cfg={cfg_scale:g}')
                        except Exception:
                            breeze_delivery = None
                    for index,(chunk,pause_after) in enumerate(chunks,1):
                        if not valid() or abort.is_set(): return
                        seg = heard.record_segment_start(voice_id, produced_bytes) if (heard and hasattr(heard, 'record_segment_start')) else None
                        retried = False
                        busy_retries = 0
                        while True:
                            if breeze_key and breeze_delivery is not None:
                                _mood, _inst, _scale = breeze_delivery
                                _cur_breeze = dict((self.cfg.get('tts_backends') or {}).get('breeze') or {})
                                _cur_breeze['instruction'] = _inst
                                _cur_breeze['cfg_scale'] = _scale
                                # Keep the exact same seed across clauses of a reply so pitch and timbre stay cohesive.
                                _cur_breeze['seed'] = breeze_base_seed
                                adapter.config = dict(self.cfg, tts_backends=dict(self.cfg.get('tts_backends') or {}, breeze=_cur_breeze))
                            with adapter.request(chunk,voice_id,index,timeout=(3,90)) as response:
                                status_code = getattr(response, 'status_code', 200)
                                if breeze_key and not retried and status_code in (400, 404):
                                    retried = True
                                    ensure_breeze_voice(force=True)
                                    continue
                                if breeze_key and status_code == 409 and busy_retries < 8:
                                    busy_retries += 1
                                    if not valid() or abort.is_set():
                                        return
                                    time.sleep(0.25)
                                    continue
                                response.raise_for_status()
                                if 'audio/pcm' not in response.headers.get('Content-Type',''):
                                    raise RuntimeError('Speech backend must return streamed mono PCM')
                                sentence_pcm=bytearray()
                                remainder=b''
                                for data in response.iter_content(chunk_size=block_bytes):
                                    if not valid() or abort.is_set(): return
                                    data=remainder+data
                                    n=len(data)-len(data)%2
                                    remainder=data[n:]
                                    if n:
                                        produced_bytes += n
                                        if seg is not None:
                                            heard.record_segment_bytes(seg, n)
                                        if streaming: put(bytes(data[:n]))
                                        else: sentence_pcm.extend(data[:n])
                                if remainder:
                                    raise RuntimeError('Speech backend returned an incomplete PCM sample')
                            break
                        if seg is not None:
                            heard.record_segment_complete(seg)
                        # Compatibility mode retains complete-section buffering.
                        # Streaming mode feeds the same bounded queue and prebuffer.
                        for offset in range(0,len(sentence_pcm),block_bytes):
                            if not valid() or abort.is_set():return
                            put(bytes(sentence_pcm[offset:offset+block_bytes]))
                        if pause_after:
                            # 180 ms of PCM silence; still cancellable during barge-in.
                            for _ in range(9):
                                put(bytes(block_bytes))
                                produced_bytes += block_bytes
            except Exception as exc: errors.append(exc)
            finally: done.set()
        producer=threading.Thread(target=produce,daemon=True,name='InteractiveBreeze')
        producer.start()
        pending=bytearray(); first=True
        last_sample=0; resume_fade=False; out=None
        try:
            while valid():
                # Refill after an underrun; avoid many tiny bursts of audio.
                while len(pending)<priming_bytes and not done.is_set() and valid():
                    try: pending.extend(q.get(timeout=.05))
                    except queue.Empty: pass
                while valid():
                    while not q.empty():
                        try: pending.extend(q.get_nowait())
                        except queue.Empty: break
                    if not pending: break
                    block=bytes(pending[:block_bytes]); del pending[:block_bytes]
                    if not valid(): break
                    if first:
                        resolve_audio_device(self.cfg, 'speaker_device', 'max_output_channels')
                        out=self._ensure_output_stream()
                        timings.tts_first_audio=time.perf_counter()
                        base=timings.ptt_release or started
                        latency={'stt':timings.stt_done-timings.ptt_release if timings.stt_done and timings.ptt_release else None,
                            'llm':timings.llm_done-timings.llm_start if timings.llm_done and timings.llm_start else None,
                            'action':timings.action_seconds,'tts_first':timings.tts_first_audio-started,
                            'release_to_audio':timings.tts_first_audio-base}
                        self.emit('latency',latency)
                        gw.log('INTERACTIVE VOICE LATENCY '+str(latency))
                        gw.log(f'INTERACTIVE VOICE {voice_id} PLAYBACK_START generation={generation}')
                        first=False
                    if resume_fade:
                        block=fade_pcm(block, 288, fade_in=True)
                    underflow=out.write(block)
                    last_sample=int.from_bytes(block[-2:], 'little', signed=True)
                    resume_fade=bool(underflow)
                    if underflow:
                        gw.log(f'INTERACTIVE VOICE {voice_id} OUTPUT_UNDERFLOW')
                    echo=getattr(self,'interactive_echo',None)
                    if echo:echo.playback(block)
                    self.interactive_playback_until=time.monotonic()+.15
                if done.is_set() and q.empty() and not pending: break
                if valid():
                    from reliability_hooks import record
                    record('playback_refill',voice=voice_id)
                    resume_fade=True
                    gw.log(f'INTERACTIVE VOICE {voice_id} BUFFER_REFILL')
            if errors and valid(): raise errors[0]
            if valid():
                if out is not None:
                    out.write(np.zeros(528,dtype=np.int16).tobytes())
                if valid() and post_signal_action:
                    self._execute_announced_signal_action(voice_id,generation,post_signal_action)
                if valid():
                    self.conductor.acknowledge(text,announcement_receipt)
                    # Keep the reference build's evidence-gated milestone semantics.
                    for milestone in self.conductor.due(time.monotonic()):
                        matched=self._brief_milestone_complete(milestone['label'],text)
                        citation=self._latest_journal_evidence('assistant',text) if matched else None
                        if not milestone.get('control') and matched and citation:
                            if self.conductor.transition(milestone['id'],'attempted'):
                                self.conductor.transition(milestone['id'],'confirmed',{
                                    'spoken':text,'basis':'matched verbatim journal evidence',
                                    'journal_evidence':citation,
                                    'elapsed_seconds':round(max(0,time.monotonic()-self.conductor.started_at),3)})
        except Exception as exc:
            if valid(): self.emit('error','Interactive TTS failed: '+str(exc))
            gw.log(traceback.format_exc())
        finally:
            abort.set()
            if out is not None and last_sample and not valid():
                # Stop queued speech immediately, tapering only the last sample.
                with contextlib.suppress(OSError, RuntimeError, sd.PortAudioError):
                    out.write(np.linspace(last_sample, 0, 192).astype('<i2').tobytes())
            producer.join(timeout=.2)
            gw.log(f'INTERACTIVE VOICE {voice_id} PLAYBACK_END stale={generation!=self.current_voice_generation()}')
            if generation==self.current_voice_generation():
                self.last_conversation_activity_at=time.monotonic()
                self.stop_audio.clear()
                if self.stt_ready.is_set(): self.set_state('READY')
    gw.GwendolynCore._speak_now=speak

def add_panel(app,save_config,parent=None):
    from tkinter import ttk
    tk=app.tk
    def replace_stop(widget):
        if isinstance(widget,ttk.Button) and widget.cget('text')=='Stop voice':
            widget.configure(command=lambda:app.core.invalidate_voice('Stop voice'))
        for child in widget.winfo_children(): replace_stop(child)
    replace_stop(app.root)
    container = parent or app.root
    box=ttk.LabelFrame(container,text='Interactive voice — microphone, headphones & barge-in',padding=6)
    if parent is None:
        siblings = app.root.winfo_children()
        box.pack(fill='x', **({'before': siblings[1]} if len(siblings) > 1 else {}))
    else:
        box.pack(fill='x', pady=(0, 6))
    devices=sd.query_devices()
    choices=[]
    for direction,key,ch in (('Microphone','microphone_device','max_input_channels'),('Headphones','speaker_device','max_output_channels')):
        values={f'{i}: {_device_label(d)}':(i,_device_label(d))
            for i,d in enumerate(devices) if d[ch]}
        row=ttk.Frame(box); row.pack(fill='x', pady=1)
        ttk.Label(row,text=direction,width=12).pack(side='left')
        entry=ttk.Combobox(row,values=list(values),state='readonly',width=68); entry.pack(side='left', fill='x', expand=True)
        resolved = resolve_audio_device(app.cfg, key, ch)
        chosen = next((k for k,(idx,_) in values.items() if idx == resolved), next(iter(values), ''))
        if chosen: entry.set(chosen)
        choices.append((key,entry,values))
    energy=tk.StringVar(value=str(app.cfg.get('interactive_energy',.018)))
    factor=tk.StringVar(value=str(app.cfg.get('interactive_barge_multiplier',1.8)))
    row=ttk.Frame(box);row.pack(fill='x', pady=2)
    ttk.Label(row,text='Energy threshold').pack(side='left');ttk.Entry(row,textvariable=energy,width=8).pack(side='left',padx=(4,10))
    ttk.Label(row,text='During-reply multiplier').pack(side='left');ttk.Entry(row,textvariable=factor,width=8).pack(side='left',padx=(4,10))
    auto=tk.BooleanVar(value=True)
    ttk.Checkbutton(row,text='Automatic interruption',variable=auto,
        command=lambda:setattr(app.voice_activation,'auto_barge',auto.get())).pack(side='left')
    playback_row=ttk.Frame(box);playback_row.pack(fill='x', pady=1)
    buffered=tk.BooleanVar(value=app.cfg.get('interactive_buffered_streaming',True))
    def set_buffered():
        app.cfg['interactive_buffered_streaming']=buffered.get()
        save_config(app.cfg)
    ttk.Checkbutton(playback_row,text='Buffered streaming playback',variable=buffered,command=set_buffered).pack(side='left')
    ttk.Label(playback_row,text='Starts after the audio prebuffer; untick to wait for complete sentences.').pack(side='left',padx=8)
    def start():
        try:
            e,f=float(energy.get()),float(factor.get())
            if not(0<e<1 and 1<=f<=10): raise ValueError('Check threshold and multiplier')
            app.voice_activation.disarm()
            for key,entry,values in choices:
                idx, label = values[entry.get()]
                app.cfg[key] = idx
                app.cfg[key + '_label'] = label
            app.core.close_output_stream()
            app.cfg.update(interactive_energy=e,interactive_barge_multiplier=f,input_mode='Both',signal_lab_input_mode='Both')
            save_config(app.cfg)
            app.voice_activation.reset_event.set(); app.voice_activation.armed.set()
            app.core.interactive_listening_started=True
            threading.Thread(target=app.core.maybe_speak_opening,daemon=True).start()
        except Exception as exc: app.core.emit('error','Cannot start interactive listening: '+str(exc))
    app._voice_start_listening = start
    ttk.Button(row,text='Start listening',command=start).pack(side='left',padx=5)
    ttk.Button(row,text='Pause listening',command=app.voice_activation.disarm).pack(side='left')
    ttk.Button(row,text='Interrupt speech',command=lambda:app.core.invalidate_voice('voice panel Stop')).pack(side='left',padx=(4,0))
    import os as _os
    mode_label = 'Signal Lab' if (_os.environ.get('GWENDOLYN_SESSION_MODE') == 'signal_lab'
                                  or getattr(getattr(app, 'core', None), 'session_mode', '') == 'signal_lab'
                                  or app.cfg.get('session_mode') == 'signal_lab') else 'Vector'
    model_label = 'Gemma 4 12B' if '12b' in str(app.cfg.get('openai_model', '')).lower() or app.cfg.get('performance_profile') == 'gemma12' else str(app.cfg.get('openai_model') or 'Gemma')
    app.root.title(f'Gwendolyn {mode_label} — {model_label}')

