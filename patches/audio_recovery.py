"""Bounded microphone capture and PCM edges for the live trial."""
from collections import deque
from threading import Condition

import numpy as np


class CaptureBuffer:
    def __init__(self, capacity=32):
        self.blocks = deque()
        self.capacity = capacity
        self.gaps = 0
        self.condition = Condition()

    def write(self, block, overflow=False):
        with self.condition:
            if overflow or len(self.blocks) == self.capacity:
                self.blocks.clear()
                self.gaps += 1
            self.blocks.append(block.copy())
            self.condition.notify()

    def read(self, timeout):
        with self.condition:
            if not self.condition.wait_for(lambda: self.blocks, timeout=timeout):
                return None, 0
            gaps, self.gaps = self.gaps, 0
            return self.blocks.popleft(), gaps

    def clear(self):
        with self.condition:
            self.blocks.clear()
            self.gaps = 0


def fade_pcm(data, fade_samples, fade_in=False, fade_out=False):
    samples = np.frombuffer(data, dtype="<i2").copy()
    length = min(len(samples), fade_samples)
    if length:
        ramp = np.linspace(0, 1, length, dtype=np.float32)
        if fade_in:
            samples[:length] = samples[:length] * ramp
        if fade_out:
            samples[-length:] = samples[-length:] * ramp[::-1]
    return samples.tobytes()


def fade_stream(chunks, fade_samples=288):
    """Fade each complete speech section while retaining only its tail."""
    pending = bytearray()
    head = True
    tail_bytes = 2 * fade_samples
    for chunk in chunks:
        pending.extend(chunk)
        if len(pending) <= (2 * tail_bytes if head else tail_bytes):
            continue
        body = bytes(pending[:-tail_bytes])
        del pending[:-tail_bytes]
        yield fade_pcm(body, fade_samples, fade_in=True) if head else body
        head = False
    if pending:
        yield fade_pcm(pending, fade_samples, fade_in=head, fade_out=True)
