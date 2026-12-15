"""Barge-in fixes: remember only what was actually played (deployed 2026-11-24).

2026-12-03 (played-only): a section counts as heard only when every byte of it was accepted by
the output device and is no longer waiting in the device buffer. Before, a section counted as
soon as playback reached its start, and the live Breeze path never recorded section text at all.
Section boundaries now come from the playback loop itself (the per-section edge fade), so pause
lengths, WAV headers and backends no longer matter. There is no word timing, so a section with
several sentences counts only when all of it played.

Ported from the Gwendolyn-Turn-AB harness (core_host.py), where the same logic was
measured against a paced null speaker. Here the byte counts come from the real
speech backend responses and the real output stream.

heard_history  After the user interrupts, the assistant history keeps only the
               audible part of the reply plus an interruption marker.
heard_store    The same trimmed text replaces the reply in the cross-session stores
               (session_history.sqlite and gwendolyn_continuity.json), so the next
               launch's "previous session" excerpts only contain what was heard.
heard_recap    "What was the last thing you said?" / "Where were we?" within two
               turns and 3 minutes of an interruption is answered from the audio
               that played, without an LLM call.
"""
import re
import threading
import time

LOCK = threading.Lock()
# voice_id -> {'text', 'chunks': {section index: spoken text},
#              'segments': [{'start': played offset, 'bytes': section PCM length}], 'played', 'speaking'}
VOICES = {}
MAX_VOICES = 40
BYTES_PER_SECOND = 48000
ACTIVE = threading.local()   # .voice: the voice the current playback thread is speaking
# User interruptions. 'confirmed interactive speech' is the tested voice barge-in;
# the others are the same act (the user cutting the reply short) by button or pad.
CUT_REASONS = {'confirmed interactive speech', 'voice activation', 'LB barge-in', 'Stop voice', 'voice panel Stop'}
MARK_HEARD = '[The user interrupted here; the rest of this reply was never said.]'
MARK_NONE = '[The user interrupted before any of this reply was audible.]'

RECALL_Q = re.compile(
    r"\b(?:what|where)\b[^?]{0,40}\b(?:last thing|left off|got to|get to|were we|was i up to|did (?:you|i) stop)\b"
    r"|\bwhat (?:were|was) you (?:just )?(?:saying|telling me|about to say)\b"
    r"|\bwhat did you (?:just )?(?:say|tell me)\s*(?:\?|$|before|when i)", re.I)
RECAP_WINDOW_S, RECAP_MAX_TURNS = 180, 2


def _voice(voice_id):
    v = VOICES.get(voice_id)
    if v is None:
        v = VOICES[voice_id] = {'text': '', 'chunks': {}, 'segments': [], 'played': 0, 'speaking': False}
        while len(VOICES) > MAX_VOICES:
            VOICES.pop(next(iter(VOICES)))
    return v


def record_segment_start(voice_id, start):
    """Register the start byte offset of a streamed section (voice_runtime.install_streaming)."""
    if voice_id is None:
        return None
    with LOCK:
        seg = {'start': int(start), 'bytes': 0, 'complete': False}
        _voice(voice_id)['segments'].append(seg)
        return seg


def record_segment_bytes(seg, delta):
    if seg is None or not delta:
        return
    with LOCK:
        seg['bytes'] += int(delta)


def record_segment_complete(seg):
    if seg is None:
        return
    with LOCK:
        seg['complete'] = True


def heard_split(v, latency_bytes=0):
    """Split a reply into heard / unheard sentences from the bytes actually played.

    A section is heard only when its whole PCM was written to the device and has left the
    device buffer (latency_bytes). A partly played section is unheard, all of it."""
    with LOCK:
        chunks = dict(v['chunks'])
        segments = [dict(s) for s in v['segments']]
        played = max(0, v['played'] - latency_bytes)
    heard = []
    for index, segment in enumerate(segments, 1):
        if index not in chunks or not segment.get('complete', True) or segment['start'] + segment['bytes'] > played:
            break
        heard.append(chunks[index])
    norm = lambda s: re.sub(r'[^a-z0-9 ]+', '', s.lower()).strip()  # noqa: E731
    heard_norm = ' '.join(norm(h) for h in heard)
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', v['text']) if s.strip()]
    unheard = [s for s in sentences if norm(s) and norm(s) not in heard_norm]
    return {'heard': ' '.join(heard), 'unheard': ' '.join(unheard)}


def recap_reply(heard):
    sentences = [x.strip() for x in re.split(r'(?<=[.!?])\s+', heard) if x.strip()]
    if not sentences:
        return "You stopped me before any of it was said aloud, so you haven't missed a thing yet."
    tail = sentences[-1]
    if len(tail) < 60 and len(sentences) > 1:
        tail = sentences[-2] + ' ' + tail
    return f"You stopped me right after this: “{tail}” Nothing after that was said yet."


class CountingStream:
    """Forwards to the real output stream and counts PCM bytes written per voice."""
    def __init__(self, inner, core):
        self._inner, self._core = inner, core

    def write(self, data):
        voice_id = getattr(self._core, '_heard_voice', None)
        result = self._inner.write(data)   # a write that raises was never played
        if voice_id is not None:
            with LOCK:
                _voice(voice_id)['played'] += len(data)
        return result

    def __getattr__(self, name):
        return getattr(self._inner, name)


def heard_store(core, full_text, kept, log):
    store = getattr(getattr(core, 'creative', None), 'store', None)
    if store is not None:
        try:
            with store.lock, store.connect() as db:
                row = db.execute('SELECT id FROM turns WHERE session_id=? AND role="assistant" AND text=? '
                                 'ORDER BY id DESC LIMIT 1', (core.creative.session, full_text)).fetchone()
                if row:
                    db.execute('UPDATE turns SET text=?, delivery=? WHERE id=?',
                               (kept, 'interrupted_heard_part', row['id']))
                    log('HEARD store rewrote session-history reply to audible part')
        except Exception as exc:
            log('HEARD store session history failed: ' + str(exc))
    cont = getattr(core, 'continuity', None)
    if cont is not None:
        try:
            import continuity_memory as cm
            target, replacement = cm.clean(full_text), cm.clean(kept)
            with cont.lock:
                session = next((x for x in cont.data['sessions'] if x['id'] == core.continuity_session_id), None)
                for turn in reversed((session or {}).get('turns', [])):
                    if turn.get('role') == 'assistant' and turn.get('text') == target:
                        turn['text'] = replacement
                        session['text'] = cont._summary(session)
                        cont._save()
                        log('HEARD store rewrote continuity reply to audible part')
                        break
        except Exception as exc:
            log('HEARD store continuity failed: ' + str(exc))


def install(gw, log=None):
    log = log or gw.log
    cls = gw.GwendolynCore

    # -- what each speech section contained, and how many PCM bytes it produced
    _request = gw.TTSAdapter.request

    def request(self, text, voice_id, chunk_index, *args, **kwargs):
        response = _request(self, text, voice_id, chunk_index, *args, **kwargs)
        with LOCK:
            _voice(voice_id)['chunks'][int(chunk_index)] = str(text or '')
        return response
    gw.TTSAdapter.request = request

    # -- the live Breeze path streams every section over one socket, without request()
    _sections = getattr(gw.TTSAdapter, 'breeze_sections', None)
    if _sections is not None:
        def breeze_sections(self, chunks, cancelled, *args, **kwargs):
            # Called on the TTSPrefetch thread, so the voice comes from the adapter, not ACTIVE.
            voice_id = getattr(self, '_heard_voice', None)
            if voice_id is not None:
                with LOCK:
                    _voice(voice_id)['chunks'].update({n: str(t or '') for n, t in enumerate(chunks, 1)})
            return _sections(self, chunks, cancelled, *args, **kwargs)
        gw.TTSAdapter.breeze_sections = breeze_sections

    # -- where each section starts in the written stream: the playback loop fades each section
    #    once, right before writing its first block
    _fade = gw.fade_pcm_edge

    def fade_pcm_edge(data, *args, **kwargs):
        result = _fade(data, *args, **kwargs)
        voice_id = getattr(ACTIVE, 'voice', None)
        if voice_id is not None:
            with LOCK:
                v = _voice(voice_id)
                v['segments'].append({'start': v['played'], 'bytes': len(result) - (len(result) % 2)})
        return result
    gw.fade_pcm_edge = fade_pcm_edge

    # -- how many bytes reached the output device
    _ensure = cls._ensure_output_stream
    cls._ensure_output_stream = lambda self: CountingStream(_ensure(self), self)

    _speak = cls._speak_now

    def speak_now(self, text, timings, voice_id, generation, *args, **kwargs):
        with LOCK:
            v = _voice(voice_id)
            v['speaking'], v['segments'] = True, []
        self._heard_voice = voice_id
        ACTIVE.voice = voice_id
        try:
            self.tts._heard_voice = voice_id
        except Exception:
            pass
        try:
            return _speak(self, text, timings, voice_id, generation, *args, **kwargs)
        finally:
            ACTIVE.voice = None
            with LOCK:
                _voice(voice_id)['speaking'] = False
    cls._speak_now = speak_now

    _enqueue = cls.enqueue_voice

    def enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        voice_id = voice_id or self.next_voice_tx('VOICE')
        with LOCK:
            _voice(voice_id)['text'] = str(text or '')
        return _enqueue(self, text, timings, voice_id, *args, **kwargs)
    cls.enqueue_voice = enqueue_voice

    # -- heard_history + heard_store on a user interruption
    _invalidate = cls.invalidate_voice

    def invalidate_voice(self, reason='barge-in'):
        voice_id = getattr(self, '_heard_voice', None)
        with LOCK:
            v = VOICES.get(voice_id)
            speaking = bool(v and v['speaking'] and v['text'])
            v = ({'text': v['text'], 'chunks': dict(v['chunks']), 'segments': [dict(s) for s in v['segments']],
                  'played': v['played']} if speaking else None)
        latency = 0
        try:
            stream = getattr(self, 'output_stream', None)
            latency = int(float(getattr(stream, 'latency', 0) or 0) * BYTES_PER_SECOND) & ~1
        except Exception:
            latency = 0
        result = _invalidate(self, reason)
        if speaking and reason in CUT_REASONS:
            try:
                split = heard_split(v, latency)
                heard = split['heard'].strip()
                if split['unheard']:
                    kept = (heard + ' ' if heard else '') + (MARK_HEARD if heard else MARK_NONE)
                    for item in reversed(self.history):
                        if item.get('role') == 'assistant' and item.get('content') == v['text']:
                            item['content'] = kept
                            log('HEARD history trimmed interrupted reply to audible part')
                            break
                    heard_store(self, v['text'], kept, log)
                self._barge_recap = {'heard': heard,
                                     'cut': bool(split['unheard']), 'at': time.monotonic(), 'user_turns': 0}
            except Exception as exc:
                log('HEARD tracking failed: ' + str(exc))
        return result
    cls.invalidate_voice = invalidate_voice

    # -- heard_recap
    _handle = cls.handle_text

    def handle_text(self, text, timings=None):
        record = getattr(self, '_barge_recap', None)
        t = str(text or '').strip()
        if record is not None:
            record['user_turns'] += 1
            if (record['cut'] and RECALL_Q.search(t) and len(t.split()) <= 25
                    and record['user_turns'] <= RECAP_MAX_TURNS
                    and time.monotonic() - record['at'] <= RECAP_WINDOW_S):
                self._barge_recap = None
                log(f'HEARD recap answered {t!r} from played audio')
                try:
                    self.continuity_user(t)
                except Exception:
                    pass
                self._emit_local_turn(t, recap_reply(record['heard']), timings or gw.Timings(), 'TURN')
                return None
        return _handle(self, text, timings)
    cls.handle_text = handle_text
    return ['heard_history', 'heard_store', 'heard_recap']
