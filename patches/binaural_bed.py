"""Real-time stereo binaural audio bed for Gwendolyn (headphones, zero VRAM).

Generates a gentle, continuous stereo sine bed using numpy + sounddevice:
- Left ear:  carrier_hz (default 160 Hz warm low drone)
- Right ear: carrier_hz + beat_hz, where beat_hz glides smoothly with session heat:
    warm_up     -> 10.0 Hz (relaxed Alpha)
    escalation  ->  7.5 Hz (focused Alpha/Theta border)
    denial_edge ->  5.5 Hz (deep immersive Theta)
    afterglow   -> 11.0 Hz (gentle settling Alpha)

Opt-in via config.json: "binaural_bed_enabled": true (default false).
Gracefully no-ops if sounddevice/numpy is unavailable or no audio output is present.
"""
from __future__ import annotations

import atexit
import math
import threading
from typing import Any

TAG = "PATCH binaural_bed"

TIER_BEAT_HZ: dict[str, float] = {
    "warm_up": 10.0,
    "escalation": 7.5,
    "denial_edge": 5.5,
    "afterglow": 11.0,
}

DEFAULT_CARRIER_HZ = 160.0
DEFAULT_LEVEL_DB = -18.0   # gentle, clearly audible bed under Breeze TTS
DEFAULT_SAMPLE_RATE = 24000


def db_to_gain(db: float) -> float:
    return float(10.0 ** (float(db) / 20.0))


def beat_hz_for_tier(tier: str) -> float:
    return float(TIER_BEAT_HZ.get(str(tier or "warm_up").strip().lower(), 10.0))


class BinauralBed:
    """Thread-safe real-time stereo binaural sine generator with smooth frequency & gain glide."""

    def __init__(
        self,
        *,
        carrier_hz: float = DEFAULT_CARRIER_HZ,
        level_db: float = DEFAULT_LEVEL_DB,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        device: Any = None,
    ) -> None:
        self.carrier_hz = max(80.0, min(400.0, float(carrier_hz)))
        self.target_gain = min(0.25, max(0.0, db_to_gain(level_db)))
        self.sample_rate = int(sample_rate)
        self.device = device

        self._lock = threading.RLock()
        self._stream: Any = None
        self._running = False
        self._phase_l = 0.0
        self._phase_r = 0.0
        self._cur_beat_hz = TIER_BEAT_HZ["warm_up"]
        self._target_beat_hz = TIER_BEAT_HZ["warm_up"]
        self._cur_gain = 0.0

    def set_tier(self, tier: str) -> float:
        hz = beat_hz_for_tier(tier)
        with self._lock:
            self._target_beat_hz = hz
        return hz

    def set_level_db(self, level_db: float) -> float:
        gain = min(0.25, max(0.0, db_to_gain(level_db)))
        with self._lock:
            self.target_gain = gain
        return gain

    def render_block(self, frames: int) -> Any:
        """Synthesize a stereo float32 block of shape (frames, 2) with click-free glide."""
        import numpy as np

        with self._lock:
            carrier = self.carrier_hz
            b0 = self._cur_beat_hz
            b1 = b0 + (self._target_beat_hz - b0) * min(1.0, frames / (self.sample_rate * 2.0))
            self._cur_beat_hz = b1

            g0 = self._cur_gain
            goal_g = self.target_gain if self._running else 0.0
            g1 = g0 + (goal_g - g0) * min(1.0, frames / (self.sample_rate * 1.2))
            self._cur_gain = g1

            phase_l = self._phase_l
            phase_r = self._phase_r

        t_idx = np.arange(frames, dtype=np.float64)
        beat_ramp = np.linspace(b0, b1, frames, dtype=np.float64)
        gain_ramp = np.linspace(g0, g1, frames, dtype=np.float64)

        inc_l = (2.0 * math.pi * carrier) / self.sample_rate
        inc_r = (2.0 * math.pi * (carrier + beat_ramp)) / self.sample_rate

        angles_l = phase_l + inc_l * (t_idx + 1.0)
        angles_r = phase_r + np.cumsum(inc_r)

        with self._lock:
            self._phase_l = float(angles_l[-1] % (2.0 * math.pi)) if frames > 0 else phase_l
            self._phase_r = float(angles_r[-1] % (2.0 * math.pi)) if frames > 0 else phase_r

        left = np.sin(angles_l) * gain_ramp
        right = np.sin(angles_r) * gain_ramp
        return np.column_stack((left, right)).astype(np.float32)

    def start(self) -> bool:
        with self._lock:
            if self._running and self._stream is not None:
                return True
            try:
                import numpy  # noqa: F401
                import sounddevice as sd
            except Exception:
                return False

            def _cb(outdata, frames, _time_info, _status):
                outdata[:] = self.render_block(frames)

            try:
                self._running = True
                self._stream = sd.OutputStream(
                    samplerate=self.sample_rate,
                    channels=2,
                    dtype="float32",
                    device=self.device,
                    callback=_cb,
                    blocksize=1024,
                )
                self._stream.start()
                return True
            except Exception:
                self._running = False
                self._stream = None
                return False

    def stop(self) -> None:
        with self._lock:
            self._running = False
            stream = self._stream
            self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass


_BED = BinauralBed()
atexit.register(_BED.stop)


def sync_from_cfg(cfg: dict[str, Any] | None, *, tier: str | None = None, log: Any = None) -> bool:
    """Start/stop and update the singleton binaural bed from live config + heat tier."""
    c = cfg or {}
    enabled = bool(c.get("binaural_bed_enabled", False))
    if not enabled:
        _BED.stop()
        return False
    if "binaural_bed_level_db" in c:
        try:
            _BED.set_level_db(float(c["binaural_bed_level_db"]))
        except Exception:
            pass
    if "binaural_bed_carrier_hz" in c:
        try:
            _BED.carrier_hz = max(80.0, min(400.0, float(c["binaural_bed_carrier_hz"])))
        except Exception:
            pass
    if "speaker_device" in c and c["speaker_device"] is not None:
        _BED.device = c["speaker_device"]
    if tier:
        _BED.set_tier(tier)
    was_running = _BED._running and _BED._stream is not None
    ok = _BED.start()
    if ok and not was_running and callable(log):
        try:
            log(f"BINAURAL BED started (carrier={_BED.carrier_hz:.0f}Hz, beat={_BED._target_beat_hz:.1f}Hz, device={_BED.device})")
        except Exception:
            pass
    return ok


def install(gw: Any, log: Any = print) -> list[str]:
    """Hook GwendolynCore.ollama_chat to glide the binaural bed with live session heat."""
    cls = gw.GwendolynCore
    if getattr(cls, "_binaural_bed_installed", False):
        return ["binaural_bed"]

    orig_chat = cls.ollama_chat

    def _binaural_ollama_chat(self, messages, tools=None, phase="turn", *args, **kwargs):
        cfg = getattr(self, "cfg", None) or {}
        if bool(cfg.get("binaural_bed_enabled", False)):
            try:
                import authors_note as _an
                tier = _an.detect_heat_tier(messages if isinstance(messages, list) else [])
                sync_from_cfg(cfg, tier=tier, log=log)
            except Exception:
                pass
        else:
            _BED.stop()
        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    cls.ollama_chat = _binaural_ollama_chat
    cls._binaural_bed_installed = True
    log(f"{TAG} installed (opt-in headphone binaural bed synced to session heat)")
    return ["binaural_bed"]
