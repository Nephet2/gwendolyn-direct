"""Local, allowlisted runtime telemetry used by Session Desk."""
from collections import deque
import json
import math
import os
from pathlib import Path
from threading import Lock
import time


class SessionStatus:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.lock = Lock()
        self.started = self.changed = time.monotonic()
        self.state = "Starting"
        self.counts = dict(interruptions=0, late_replies=0, cancelled_actions=0,
                           model_timeouts=0, controller_readback_errors=0)
        self.latency = {}
        self.samples = {key: deque(maxlen=100) for key in ("llm", "tts_first", "release_to_audio")}
        self.last_action = {}
        self.next_update = 0.0

    def publish_core(self, core, mode):
        """Report the UI heartbeat independently of the timed-event scheduler."""
        now = time.monotonic()
        if not self.path or now < self.next_update:
            return
        self.next_update = now + 1.0
        backend = core.tts.backend()
        self.publish(
            dict(model=core._llm_model(), voice_backend=backend.label,
                 voice=core.cfg.get("director_voice"), director=core.director_name(),
                 mode=mode),
            dict(phase=core._narrative_arc_stage(), arc=core.narrative_arc_template,
                 conducted=("Held" if core.conducted_session_held else
                            "Active" if core.conducted_session_active else "Inactive")
                 if mode == "signal_lab" else None,
                 remaining_seconds=round(max(0, core.conducted_session_ends_at - now), 1)
                 if core.conducted_session_active and core.conducted_session_ends_at else None,
                 **getattr(core, "timed_status_progress", dict)()))

    def count(self, key):
        with self.lock:
            self.counts[key] += 1

    def observe(self, kind, data):
        with self.lock:
            if kind == "state" and self.state != data:
                self.state, self.changed = data, time.monotonic()
            elif kind == "latency":
                self.latency = {key: round(value * 1000) for key in
                                ("llm", "tts_first", "release_to_audio")
                                if isinstance(value := data.get(key), (int, float))
                                and math.isfinite(value) and value >= 0}
                for key, value in self.latency.items():
                    self.samples[key].append(value)

    def receipt(self, source, outcome):
        with self.lock:
            self.last_action = dict(source=source, outcome=outcome,
                                    elapsed_seconds=round(time.monotonic() - self.started, 1))

    def publish(self, config, progress):
        if not self.path:
            return
        with self.lock:
            now = time.monotonic()
            latency_window = {key: {"p95_ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
                                    "count": len(samples)}
                              for key, samples in self.samples.items() if samples}
            counts = dict(self.counts)
            if config.get("mode") == "vector":
                for key in ("late_replies", "cancelled_actions", "controller_readback_errors"):
                    counts.pop(key, None)
            payload = dict(schema=1, updated_at=time.time(), state=self.state,
                           state_age_seconds=round(now - self.changed, 1),
                           elapsed_seconds=round(now - self.started, 1),
                           counts=counts, latency_ms=dict(self.latency),
                           latency_window=latency_window,
                           last_action=dict(self.last_action), configuration=config,
                           progress=progress)
            temporary = self.path.with_suffix(".tmp")
            try:
                temporary.write_text(json.dumps(payload), encoding="utf-8")
                os.replace(temporary, self.path)
            except OSError:
                # Temporary dashboard I/O failures must never change the session.
                pass
