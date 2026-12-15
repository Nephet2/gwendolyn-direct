"""Isolated headphone voice lab. No Director, hardware, or reference-state writes."""
import argparse, collections, concurrent.futures, io, json, queue, threading, time, wave
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import numpy as np
import requests
import sounddevice as sd
from faster_whisper import WhisperModel
from faster_whisper.vad import get_vad_model
from tts_adapter import TTSAdapter

REFERENCE = Path(__file__).resolve().parent / 'config.json'

class SpeechClassifier:
    """Incremental CPU inference using faster-whisper's bundled Silero ONNX."""
    def __init__(self):
        self.session = get_vad_model().session
        self.h = np.zeros((1,1,128),dtype=np.float32)
        self.c = self.h.copy()
        self.context = np.zeros((1,64),dtype=np.float32)
        self.pending = np.empty(0,dtype=np.float32)
        self.probability = 0.0

    def __call__(self, block):
        self.pending = np.concatenate((self.pending,block))
        while len(self.pending)>=512:
            frame,self.pending = self.pending[:512],self.pending[512:]
            x = np.concatenate((self.context,frame.reshape(1,-1)),axis=1)
            prediction,self.h,self.c = self.session.run(None,{'input':x,'h':self.h,'c':self.c})
            self.context = frame[-64:].reshape(1,-1).copy()
            self.probability = float(prediction.reshape(-1)[0])
        return self.probability

class Detector:
    def __init__(self, threshold=.018, classifier=None):
        self.threshold = threshold
        self.classifier = classifier
        self.pre = collections.deque(maxlen=60) # 1.2 s: includes onset confirmation and softer first words
        self.frames = []
        self.voiced = self.silent = 0
        self.active = False

    def feed(self, block, threshold=None, onset_blocks=10):
        energy = np.sqrt(np.mean(block.astype(np.float64)**2))
        probability = self.classifier(block) if self.classifier else 1.0
        voice = energy >= (self.threshold if threshold is None else threshold) and probability >= (0.40 if self.active else 0.65)
        if not self.active:
            self.pre.append(block)
            self.voiced = self.voiced + 1 if voice else 0
            if self.voiced >= onset_blocks:
                self.active = True
                self.frames = list(self.pre)
                self.silent = 0
                return 'start', None
        else:
            self.frames.append(block)
            self.silent = 0 if voice else self.silent + 1
            if self.silent >= 40 or len(self.frames) >= 1000:
                audio = np.concatenate(self.frames)
                self.active = False
                self.frames = []
                self.pre.clear()
                self.voiced = 0
                return 'end', audio
        return None, None

class Engine:
    def __init__(self, report):
        self.report = report
        self.cfg = json.loads(Path(__file__).with_name('config.json').read_text(encoding='utf-8-sig'))
        self.epoch = 0
        self.lock = threading.RLock()
        self.output = collections.deque()
        self.primed = False
        self.synthesizing = 0
        self.playback_until = 0.0
        self.barge_multiplier = 2.5
        self.auto_barge = True
        self.responses = set()
        self.enabled = threading.Event()
        self.closed = threading.Event()
        self.capture = queue.Queue(maxsize=100)
        self.work = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.history = []
        self.model = None
        self.mic = self.speaker = None
        self.detector = Detector()
        threading.Thread(target=self.listen, daemon=True).start()

    def cancel(self):
        with self.lock:
            self.epoch += 1
            self.output.clear()
            self.primed = False
            responses = list(self.responses)
        # Network close can block; never do it on the capture or UI thread.
        for response in responses:
            threading.Thread(target=response.close, daemon=True).start()
        self.report('Cancelled; queued audio cleared (device buffer may remain).')

    def valid(self, token):
        return token == self.epoch and not self.closed.is_set()

    def input_callback(self, data, frames, timing, status):
        if status:
            self.report('Input status: ' + str(status))
        if self.enabled.is_set():
            try:
                self.capture.put_nowait(data[:, 0].copy())
            except queue.Full:
                self.report('Capture overflow; disarming to avoid delayed interruptions.')
                self.enabled.clear()

    def output_callback(self, out, frames, timing, status):
        out.fill(0)
        with self.lock:
            queued = sum(len(x) for x in self.output)
            if not self.primed:
                if queued >= 11520 or (queued and self.synthesizing == 0):
                    self.primed = True
                else:
                    return
            pos = 0
            while self.output and pos < frames:
                audio = self.output.popleft()
                n = min(len(audio), frames-pos)
                out[pos:pos+n, 0] = audio[:n]
                pos += n
                if n < len(audio):
                    self.output.appendleft(audio[n:])
            if pos:
                self.playback_until = time.monotonic() + .15
            if pos < frames:
                if self.synthesizing:
                    self.report('Playback buffer starved; refilling 480 ms before resuming.')
                self.primed = False

    def arm(self, mic, speaker, threshold):
        if self.mic is not None:
            return
        self.detector = Detector(threshold, SpeechClassifier())
        self.speaker = sd.OutputStream(device=speaker, samplerate=24000, channels=1,
            dtype='float32', blocksize=480, latency='low', callback=self.output_callback)
        try:
            self.mic = sd.InputStream(device=mic, samplerate=16000, channels=1,
                dtype='float32', blocksize=320, latency='low', callback=self.input_callback)
            self.speaker.start()
            self.mic.start()
            self.enabled.set()
            self.report('Listening continuously with Silero speech confirmation; 800 ms endpoint pause; 480 ms audio buffer. Headphones required.')
        except Exception:
            self.disarm()
            raise

    def disarm(self):
        self.enabled.clear()
        self.cancel()
        self.detector = Detector(self.detector.threshold)
        for name in ('mic', 'speaker'):
            stream = getattr(self, name)
            if stream is not None:
                stream.abort()
                stream.close()
                setattr(self, name, None)
        while not self.capture.empty():
            try: self.capture.get_nowait()
            except queue.Empty: break
        self.report('Stopped; microphone closed.')

    def listen(self):
        while not self.closed.is_set():
            try: block = self.capture.get(timeout=.1)
            except queue.Empty: continue
            if not self.enabled.is_set(): continue
            with self.lock:
                speaking = bool(self.output) or self.synthesizing > 0 or time.monotonic() < self.playback_until
            if speaking and not self.auto_barge:
                self.detector.voiced = 0
                self.detector.pre.clear()
                self.detector.active = False
                self.detector.frames = []
                continue
            floor = self.detector.threshold * (self.barge_multiplier if speaking else 1.0)
            event, audio = self.detector.feed(block, threshold=floor, onset_blocks=20 if speaking else 10)
            if event == 'start':
                self.cancel()
                self.report(f'Speech confirmed: during_reply={speaking} threshold={floor:.4f} probability={self.detector.classifier.probability:.3f}')
            elif event == 'end':
                self.work.submit(self.transcribe, audio, self.epoch, time.perf_counter())

    def transcribe(self, audio, token, ended):
        try:
            if not self.valid(token): return
            if self.model is None:
                t = time.perf_counter()
                self.model = WhisperModel('base.en', device='cpu', compute_type='int8',
                    cpu_threads=6, local_files_only=True)
                self.report(f'Cached CPU Whisper loaded in {time.perf_counter()-t:.3f}s')
            if not self.valid(token): return
            t = time.perf_counter()
            segments, _ = self.model.transcribe(audio, language='en', beam_size=1, vad_filter=True)
            text = ' '.join(s.text.strip() for s in segments).strip()
            self.report(f'STT {time.perf_counter()-t:.3f}s: {text or "[no speech]"}')
            if text and self.valid(token):
                threading.Thread(target=self.reply, args=(text,token,ended), daemon=True).start()
        except Exception as exc: self.report('STT error: '+str(exc))

    def speak(self, text, token, ended):
        if not self.valid(token): return
        t = time.perf_counter()
        # Per-request session avoids concurrent use after cancellation.
        with requests.Session() as session:
            adapter = TTSAdapter(self.cfg, session)
            with adapter.request(text, f'lab-{token}', 1, timeout=(3,90)) as response:
                with self.lock:
                    self.responses.add(response)
                    self.synthesizing += 1
                try:
                    response.raise_for_status()
                    if 'audio/pcm' in response.headers.get('Content-Type',''):
                        remainder = b''
                        first = True
                        for chunk in response.iter_content(chunk_size=960):
                            if not self.valid(token): return
                            data = remainder + chunk
                            usable = len(data) - len(data)%2
                            remainder = data[usable:]
                            if not usable: continue
                            audio = np.frombuffer(data[:usable],dtype='<i2').astype(np.float32)/32768
                            with self.lock:
                                if self.valid(token): self.output.append(audio)
                            if first and self.valid(token):
                                self.report(f'TTS first PCM {time.perf_counter()-t:.3f}s; captured-end to audio enqueue {time.perf_counter()-ended:.3f}s')
                                first = False
                        return
                    raw = response.content
                    if raw[:4] == b'RIFF':
                        with wave.open(io.BytesIO(raw)) as wav:
                            if wav.getframerate()!=24000 or wav.getnchannels()!=1 or wav.getsampwidth()!=2:
                                raise ValueError('Expected mono 24 kHz int16 WAV')
                            raw = wav.readframes(wav.getnframes())
                    audio = np.frombuffer(raw, dtype='<i2').astype(np.float32)/32768
                    with self.lock:
                        if self.valid(token): self.output.append(audio)
                    if self.valid(token):
                        self.report(f'TTS buffered {time.perf_counter()-t:.3f}s; speech-end to enqueue {time.perf_counter()-ended+.4:.3f}s')
                finally:
                    with self.lock:
                        self.responses.discard(response)
                        self.synthesizing -= 1

    def reply(self, text, token, ended):
        try:
            with self.lock:
                history = list(self.history[-12:])
            messages = [{'role':'system','content':'You are Gwendolyn in a local voice experiment. Reply conversationally in one or two short sentences. You have no tools.'}]+history+[{'role':'user','content':text}]
            payload = {'model':self.cfg['openai_model'],'messages':messages,'stream':True,'max_tokens':120,
                       'chat_template_kwargs':{'enable_thinking':False}}
            pending = full = ''
            first = True
            with requests.post(self.cfg['openai_base'].rstrip('/')+'/chat/completions',
                json=payload, stream=True, timeout=(3,60)) as response:
                with self.lock: self.responses.add(response)
                try:
                    response.raise_for_status()
                    for line in response.iter_lines(chunk_size=1):
                        if not self.valid(token): return
                        if not line.startswith(b'data: '): continue
                        if line == b'data: [DONE]': break
                        obj = json.loads(line[6:])
                        delta = obj.get('choices',[{}])[0].get('delta',{}).get('content') or ''
                        if delta and first:
                            self.report(f'LLM first token {time.perf_counter()-ended:.3f}s after captured utterance')
                            first = False
                        full += delta
                        pending += delta
                        if pending.rstrip().endswith(('.', '?', '!')):
                            self.speak(pending.strip(), token, ended)
                            pending = ''
                    if pending.strip(): self.speak(pending.strip(), token, ended)
                    with self.lock:
                        if self.valid(token):
                            self.history += [{'role':'user','content':text},{'role':'assistant','content':full}]
                            self.report('Gwendolyn: '+full)
                finally:
                    with self.lock: self.responses.discard(response)
        except Exception as exc:
            if self.valid(token): self.report('Voice service error: '+str(exc))

def main():
    root = tk.Tk()
    root.title('Gwendolyn Continuous Voice Lab - Gemma 4 12B')
    events = queue.Queue()
    engine = Engine(events.put)
    devices = sd.query_devices()
    inputs = {f'{i}: {d["name"]} / {sd.query_hostapis(d["hostapi"])["name"]}':i for i,d in enumerate(devices) if d['max_input_channels']}
    outputs = {f'{i}: {d["name"]} / {sd.query_hostapis(d["hostapi"])["name"]}':i for i,d in enumerate(devices) if d['max_output_channels']}
    tk.Label(root,text='Select microphone and HEADPHONES. Silero speech detection; no echo cancellation.').pack()
    mic = ttk.Combobox(root, values=list(inputs), width=90, state='readonly'); mic.pack()
    speaker = ttk.Combobox(root, values=list(outputs), width=90, state='readonly'); speaker.pack()
    prefs_path = Path(__file__).with_name('preferences.json')
    try: prefs = json.loads(prefs_path.read_text(encoding='utf-8'))
    except (OSError, ValueError): prefs = {}
    threshold = tk.StringVar(value=str(prefs.get('threshold', .018)))
    tk.Label(root,text='Speech energy threshold (lower = more sensitive)').pack()
    tk.Entry(root,textvariable=threshold).pack()
    multiplier = tk.StringVar(value=str(prefs.get('barge_multiplier',2.5)))
    tk.Label(root,text='During-reply threshold multiplier (higher = fewer false interruptions)').pack()
    tk.Entry(root,textvariable=multiplier).pack()
    auto_barge = tk.BooleanVar(value=True)
    def update_barge(): engine.auto_barge = auto_barge.get()
    tk.Checkbutton(root,text='Automatic voice interruption (disable to check uninterrupted playback)',
                   variable=auto_barge,command=update_barge).pack()
    def arm():
        try:
            energy = float(threshold.get()); factor = float(multiplier.get())
            if not (0 < energy < 1 and 1 <= factor <= 10):
                raise ValueError('Threshold must be between 0 and 1; multiplier between 1 and 10.')
            engine.barge_multiplier = factor
            prefs_path.write_text(json.dumps({'threshold':energy,'barge_multiplier':factor},indent=2),encoding='utf-8')
            engine.arm(inputs[mic.get()],outputs[speaker.get()],energy)
        except Exception as exc: events.put('Cannot start: '+str(exc))
    tk.Button(root,text='Start continuous listening',command=arm).pack()
    tk.Button(root,text='Interrupt reply',command=engine.cancel).pack()
    tk.Button(root,text='Stop listening and speech',command=engine.disarm).pack()
    log = tk.Text(root,width=100,height=20); log.pack()
    def poll():
        while not events.empty():
            item = events.get_nowait()
            log.insert('end',item+'\n'); log.see('end')
            with Path('latency.log').open('a',encoding='utf-8') as f: f.write(item+'\n')
        root.after(100,poll)
    def close():
        engine.closed.set(); engine.disarm(); engine.work.shutdown(wait=False,cancel_futures=True); root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    poll(); root.mainloop()

if __name__ == '__main__': main()


