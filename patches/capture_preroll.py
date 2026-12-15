"""Preserve the beginning of speech while the live detector confirms onset."""
import collections


def preserve_onset(detector, config):
    # Input is delivered in 20 ms blocks. Barge-in confirmation alone takes
    # 400 ms, so the old 15-block buffer discarded even confirmed speech.
    milliseconds = max(600, min(1500, int(config.get('interactive_preroll_ms', 1000))))
    detector.pre = collections.deque(detector.pre, maxlen=(milliseconds + 19) // 20)
    return detector
