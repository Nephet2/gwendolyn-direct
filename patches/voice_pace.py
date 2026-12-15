"""Voice pacing (2026-12-07): no mid-sentence breaks when Breeze falls below real time.

On 7 Dec at 18:07 Breeze dropped from ~2.7x to ~0.7x real time and stayed there, so the player ran dry
mid-sentence (BUFFER_REFILL). Two parts, both installed from gwendolyn_entry, both modes:

A. Pacing. Every Breeze sentence is measured (audio seconds / wall seconds). While Breeze is fast
   (>= FAST) nothing changes: audio streams as it arrives. When it is slow, the sentence's audio is held
   back until enough is buffered that the rest will arrive before it is needed, then streamed. The result
   is a slightly longer pause before a sentence instead of a break inside it.
B. Self-repair. Two counted sentences in a row below SLOW ask the launcher (file handshake, breeze_restart)
   to restart Breeze between replies; at most MAX_RESTARTS per session, RESTART_GAP apart. The next reply
   waits for the restart to finish.

Logs: VOICE PACE <voice>-<n> rate=.. audio=..s hold=..s, VOICE PACE restart ..."""
import contextlib
import threading
import time

BYTES_PER_SECOND = 48000  # Breeze PCM: 24 kHz mono 16-bit
FAST = 1.1        # at or above: stream straight away, as before
SLOW = 1.0        # a sentence below this counts towards a restart
COUNT_AUDIO = 1.5  # seconds; shorter sentences do not count towards a restart
RATE_AUDIO = 0.8   # seconds; shorter sentences are too bursty to update the speed estimate
LIVE_AUDIO = 0.6   # seconds received before the live speed replaces the estimate
MARGIN = 1.15
EXTRA = 0.25       # seconds of audio kept in hand on top of the calculation
STREAK = 2
MAX_RESTARTS = 2
RESTART_GAP = 300.0
RESTART_WAIT = 90.0
TICK = 0.05


class Pace:
    """Shared speed estimate and restart decision for one session."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.rate = None
        self.cps = 15.0  # characters per second of speech; learned from finished sentences
        self.streak = 0
        self.restarts = 0
        self.last_restart = None
        self.wanted = False

    def hold_seconds(self, chars, rate):
        """Seconds of audio to buffer before playing a sentence of `chars` characters."""
        if rate is None or rate >= FAST:
            return 0.0
        length = max(0.3, chars / self.cps)
        need = length * (1.0 - max(rate, 0.05)) * MARGIN + EXTRA
        return min(length, need)

    def record(self, audio, wall, chars):
        """A finished sentence: returns its speed, or None when it cannot be measured."""
        if audio <= 0 or wall <= 0:
            return None
        rate = audio / wall
        with self.lock:
            if audio >= RATE_AUDIO:
                self.rate = rate
            if audio >= 1.0 and chars:
                self.cps = min(25.0, max(10.0, 0.7 * self.cps + 0.3 * chars / audio))
            if audio >= COUNT_AUDIO:
                self.streak = self.streak + 1 if rate < SLOW else 0
                if self.streak >= STREAK and self._restart_allowed():
                    self.wanted = True
        return rate

    def _restart_allowed(self):
        if self.restarts >= MAX_RESTARTS:
            return False
        return self.last_restart is None or self.clock() - self.last_restart >= RESTART_GAP

    def take_restart(self):
        with self.lock:
            if not self.wanted:
                return False
            self.wanted = False
            self.restarts += 1
            self.last_restart = self.clock()
            self.streak = 0
            return True

    def after_restart(self):
        with self.lock:
            self.rate = None  # measure the new engine afresh
            self.streak = 0


class PacedResponse:
    """Wraps one streamed Breeze response; reads it on its own thread and gates what the player sees."""

    def __init__(self, response, text, pace, log=None, tag='', start=None, clock=time.monotonic, tick=TICK):
        self._response = response
        self._text = text or ''
        self._pace = pace
        self._log = log
        self._tag = tag
        self._clock = clock
        self._tick = tick
        self._start = clock() if start is None else start
        self._cond = threading.Condition()
        self._chunks = []
        self._bytes = 0
        self._done = False
        self._closed = False
        self._error = None
        self._held = 0.0
        self._thread = None

    def __getattr__(self, name):
        return getattr(self._response, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        with contextlib.suppress(Exception):
            self._response.close()

    def _read(self, size):
        try:
            for data in self._response.iter_content(chunk_size=size):
                if self._closed:
                    break
                if not data:
                    continue
                with self._cond:
                    self._chunks.append(data)
                    self._bytes += len(data)
                    self._cond.notify_all()
        except Exception as exc:  # reported to the player through iter_content
            if not self._closed:
                self._error = exc
        finally:
            finished = self._clock()
            with self._cond:
                self._done = True
                self._cond.notify_all()
            if not self._closed and self._error is None:
                self._report(finished)

    def _report(self, finished):
        audio = self._bytes / BYTES_PER_SECOND
        rate = self._pace.record(audio, finished - self._start, len(self._text))
        if rate is not None and self._log:
            self._log(f'VOICE PACE {self._tag} rate={rate:.2f} audio={audio:.1f}s hold={self._held:.1f}s')

    def iter_content(self, chunk_size=1, decode_unicode=False):
        if self._thread is None:
            self._thread = threading.Thread(target=self._read, args=(chunk_size,), daemon=True,
                                            name='VoicePaceReader')
            self._thread.start()
        estimate = self._pace.rate
        opened = False
        sent = 0
        while True:
            with self._cond:
                if not opened:
                    received = self._bytes / BYTES_PER_SECOND
                    elapsed = self._clock() - self._start
                    live = received / elapsed if received >= LIVE_AUDIO and elapsed > 0 else None
                    need = self._pace.hold_seconds(len(self._text), live if live is not None else estimate)
                    if self._done or received >= need:
                        opened = True
                        self._held = received if need > 0 else 0.0
                batch = None
                if opened and sent < len(self._chunks):
                    batch = self._chunks[sent:]
                    sent = len(self._chunks)
                elif self._done or self._closed:
                    break
                else:
                    self._cond.wait(self._tick)
            if batch:
                for data in batch:
                    yield data
            else:
                yield b''  # lets the player notice an interruption while audio is held
        if self._error is not None:
            raise self._error


def install(gw, log=None, request_restart=None, clock=time.monotonic):
    """Wrap gw.TTSAdapter.request (Breeze only) and, with request_restart, gw.GwendolynCore._speak_now."""
    original = gw.TTSAdapter.request
    if getattr(original, '_voice_pace', None) is not None:
        return original._voice_pace
    pace = Pace(clock=clock)

    def request(self, text, voice_id, chunk_index, *args, **kwargs):
        start = clock()
        response = original(self, text, voice_id, chunk_index, *args, **kwargs)
        try:
            key = self.backend().key
        except Exception:
            key = None
        if key != 'breeze':
            return response
        return PacedResponse(response, text, pace, log, f'{voice_id}-{chunk_index}', start=start, clock=clock)

    request._voice_pace = pace
    gw.TTSAdapter.request = request

    if request_restart is not None:
        ready = threading.Event()
        ready.set()
        speak_original = gw.GwendolynCore._speak_now

        def restart(core=None):
            try:
                if log:
                    log(f'VOICE PACE restart requested n={pace.restarts}')
                if core is not None and hasattr(core, 'emit'):
                    core.emit('log', 'Breeze voice engine slowed down — restarting Breeze (next reply waits briefly)…')
                started = clock()
                result = request_restart(pace.restarts) or {}
                ok = bool(result.get('ok'))
                if core is not None:
                    try:
                        breeze_cfg = (getattr(core, 'cfg', None) or {}).get('tts_backends', {}).get('breeze')
                        if isinstance(breeze_cfg, dict):
                            breeze_cfg['voice_id'] = ''
                    except Exception:
                        pass
                    if hasattr(core, 'emit'):
                        core.emit('log', f'Breeze voice engine restarted ({clock() - started:.1f}s).' if ok else 'Breeze restart did not succeed; continuing.')
                if log:
                    log(f"VOICE PACE restart ok={int(ok)} seconds={clock() - started:.1f}")
            except Exception:
                if log:
                    log('VOICE PACE restart ok=0 error=1')
            finally:
                pace.after_restart()
                ready.set()

        def speak(self, *args, **kwargs):
            if not ready.is_set() and hasattr(self, 'emit'):
                self.emit('log', 'Waiting for Breeze voice engine restart…')
            ready.wait(RESTART_WAIT)
            try:
                return speak_original(self, *args, **kwargs)
            finally:
                if pace.take_restart():
                    ready.clear()
                    threading.Thread(target=restart, args=(self,), daemon=True, name='VoicePaceRestart').start()

        gw.GwendolynCore._speak_now = speak
        pace.ready = ready
    if log:
        log('PATCH voice_pace installed restart=' + ('1' if request_restart else '0'))
    return pace
