from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, Optional
import requests


@dataclass(frozen=True)
class TTSBackend:
    key: str
    label: str
    url: str
    model: str
    voice: str
    sample_rate: int = 24000
    response_format: str = "pcm"
    enabled: bool = True


class TTSAdapter:
    """Small backend-neutral TTS client.

    Gwendolyn owns queueing, barge-in, playback and PCM edge treatment. This
    adapter owns only the synthesis request. Any local engine can participate
    if its bridge accepts POST /v1/audio/speech and returns PCM or WAV bytes.
    """

    def __init__(self, config: Dict[str, Any], session: Optional[requests.Session] = None):
        self.config = config
        self.session = session or requests.Session()

    def backend_key(self) -> str:
        return str(self.config.get("tts_backend") or "f5")

    def backend(self, key: Optional[str] = None) -> TTSBackend:
        key = key or self.backend_key()
        backends = self.config.get("tts_backends") or {}
        raw = dict(backends.get(key) or {})

        # v0.8 compatibility: if no structured F5 entry exists, use the legacy keys.
        if key == "f5" and not raw:
            raw = {
                "label": "F5 baseline",
                "url": self.config.get("tts_url", "http://127.0.0.1:8765/v1/audio/speech"),
                "model": self.config.get("tts_model", "tts-1"),
                "voice": self.config.get("tts_voice", "p239"),
                "sample_rate": self.config.get("tts_sample_rate", 24000),
                "response_format": "pcm",
                "enabled": True,
            }
        if not raw:
            raise KeyError(f"Unknown TTS backend: {key}")

        return TTSBackend(
            key=key,
            label=str(raw.get("label") or key),
            url=str(raw["url"]),
            model=str(raw.get("model") or "tts-1"),
            voice=str(raw.get("voice") or "default"),
            sample_rate=int(raw.get("sample_rate") or 24000),
            response_format=str(raw.get("response_format") or "pcm"),
            enabled=bool(raw.get("enabled", True)),
        )

    def backend_choices(self):
        result = []
        for key, raw in (self.config.get("tts_backends") or {}).items():
            if bool(raw.get("enabled", True)):
                result.append((key, str(raw.get("label") or key)))
        if not result:
            result.append(("f5", "F5 baseline"))
        return result

    def list_remote_voices(self, key: Optional[str] = None, *, timeout: float = 2.0) -> list[str]:
        """Query an OpenAI-compatible `/v1/audio/voices` endpoint (e.g. VoiceStudio on localhost:3900)."""
        backend = self.backend(key)
        voices_url = backend.url.rsplit("/speech", 1)[0] + "/voices" if "/speech" in backend.url else backend.url
        try:
            resp = self.session.get(voices_url, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            items = data.get("voices") if isinstance(data, dict) else data
            if not isinstance(items, list):
                return []
            out = []
            for item in items:
                if isinstance(item, str):
                    out.append(item)
                elif isinstance(item, dict):
                    name = item.get("id") or item.get("name") or item.get("voice")
                    if name:
                        out.append(str(name))
            return out
        except Exception:
            return []

    def request(self, text: str, voice_id: str, chunk_index: int, *, timeout=(3, 120)):
        backend = self.backend()
        if not backend.enabled:
            raise RuntimeError(f"TTS backend {backend.label} is disabled")
        payload = {
            "model": backend.model,
            "voice": backend.voice,
            "input": text,
            "response_format": backend.response_format,
        }
        headers = {
            "Connection": "close",
            "X-Gwendolyn-Voice": voice_id,
            "X-Gwendolyn-Chunk": str(chunk_index),
            "X-Gwendolyn-Backend": backend.key,
        }
        if backend.key == "breeze":
            settings = self.config["tts_backends"]["breeze"]
            fields = {
                "text": text,
                "voice_id": settings.get("voice_id", ""),
                "seed": str(settings.get("seed", 101)),
                "cfg_scale": str(settings.get("cfg_scale", 1.0)),
            }
            if settings.get("instruction"):
                fields["instruction"] = settings["instruction"]
            if not fields["voice_id"]:
                reference = Path(settings["voice"])
                if not reference.is_file():
                    raise FileNotFoundError(f"Breeze voice reference missing: {reference}")
                fields.pop("voice_id")
                fields["ref_text"] = settings.get("reference_text", "")
                # An explicit multipart reference is required; without it Breeze
                # enters voice-design mode and invents a speaker for each request.
                multipart = {key: (None, str(value)) for key, value in fields.items()}
                with reference.open("rb") as handle:
                    multipart["ref_audio"] = (reference.name, handle, "audio/wav")
                    return self.session.post(backend.url, files=multipart,
                        stream=True, timeout=timeout, headers=headers)
            return self.session.post(backend.url, data=fields, stream=True, timeout=timeout, headers=headers)
        return self.session.post(backend.url, json=payload, stream=True, timeout=timeout, headers=headers)

    def breeze_sections(self, chunks, cancelled):
        """One voice session for every section in a reply; close on interruption."""
        import json
        import time
        import websocket
        settings = self.config["tts_backends"]["breeze"]
        root = self.backend().url.rsplit("/v1/", 1)[0]
        from urllib.parse import urlsplit
        health = self.session.get(root + "/health", timeout=3)
        health.raise_for_status()
        info = health.json()
        port = int(info["ws_port"])
        if not port or int(info["sample_rate"]) != self.backend().sample_rate:
            raise RuntimeError("Breeze WebSocket port or sample rate mismatch")
        host = urlsplit(root).hostname
        ws = websocket.create_connection(f"ws://{host}:{port}", timeout=3)
        ws.settimeout(0.25)
        def receive(deadline):
            while not cancelled():
                if time.monotonic() >= deadline:
                    raise TimeoutError("Breeze WebSocket response timed out")
                try:
                    data = ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if data == "":
                    raise RuntimeError("Breeze WebSocket closed unexpectedly")
                if isinstance(data, bytes):
                    return data
                event = json.loads(data)
                if event.get("type") == "error":
                    raise RuntimeError(event.get("message", "Breeze error"))
                return event
            return None
        try:
            event = receive(time.monotonic() + 10)
            if event is None: return
            if event.get("type") != "ready": raise RuntimeError("Breeze missing ready event")
            start = {"type": "start", "voice_id": settings["voice_id"],
                     "seed": settings.get("seed", 101), "cfg_scale": settings.get("cfg_scale", 1.0)}
            if settings.get("instruction"): start["instruction"] = settings["instruction"]
            ws.send(json.dumps(start))
            event = receive(time.monotonic() + 10)
            if event is None: return
            if event.get("type") != "started": raise RuntimeError("Breeze missing started event")
            for idx, text in enumerate(chunks, 1):
                if cancelled(): return
                started = time.perf_counter()
                ws.send(json.dumps({"type": "end", "text": text}))
                pcm = bytearray()
                deadline = time.monotonic() + 120
                while True:
                    event = receive(deadline)
                    if event is None: return
                    if isinstance(event, bytes): pcm.extend(event)
                    elif event.get("type") == "done": break
                if not pcm or len(pcm) % 2:
                    raise RuntimeError("Breeze returned empty or incomplete PCM")
                yield idx, text, bytes(pcm), time.perf_counter() - started, None
        finally:
            # Closing the socket also cancels the server's active generation.
            ws.close(timeout=0.2)

    def healthy(self, timeout: float = 1.2) -> bool:
        backend = self.backend()
        try:
            root = backend.url.rsplit("/v1/", 1)[0]
            r = self.session.get(root, timeout=timeout)
            # A local bridge may answer 404/405 at root but still prove the process is alive.
            return r.status_code < 500
        except Exception:
            return False
