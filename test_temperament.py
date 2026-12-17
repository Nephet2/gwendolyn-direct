"""Unit tests for Temperament presets, anti-repeat stock pools, and Unified Conductor hooks."""
from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "patches"))

import temperament
import vector_band
import vector_lookahead


class TemperamentTests(unittest.TestCase):
    def test_resolve_all_four_presets(self) -> None:
        self.assertEqual(temperament.resolve_temperament("warm_intimate").label, "Warm & Intimate")
        self.assertEqual(temperament.resolve_temperament("Playful & Witty").key, "playful_witty")
        self.assertEqual(temperament.resolve_temperament("composed_commanding").key, "composed_commanding")
        self.assertEqual(temperament.resolve_temperament("strict_distant").label, "Strict & Distant")
        self.assertEqual(temperament.resolve_temperament("unknown").key, "composed_commanding")

    def test_anti_repeat_cycles_entire_pool_before_repeating(self) -> None:
        class _Core:
            cfg = {"director_temperament": "warm_intimate"}

        core = _Core()
        pool = temperament.BY_KEY["warm_intimate"].stock["forced_red"]
        seen = [temperament.pick_stock_line(core, "forced_red") for _ in range(len(pool))]
        self.assertEqual(len(set(seen)), len(pool))
        # Every forced_red line across all temperaments should name lowering intensity
        for t in temperament.TEMPERAMENTS:
            for line in t.stock["forced_red"]:
                low = line.lower()
                self.assertTrue(
                    any(w in low for w in ("down", "lower", "easing", "dialling", "off")),
                    f"Missing downward cue in {t.key}: {line!r}",
                )

    def test_install_appends_prompt_note(self) -> None:
        class _GW:
            @staticmethod
            def load_config():
                return {"director_temperament": "warm_intimate"}

            @staticmethod
            def build_system_prompt(profile, private_lexicon=None):
                return "BASE PROMPT"

        self.assertTrue(temperament.install(_GW, log=lambda _m: None))
        out = _GW.build_system_prompt({})
        self.assertIn("BASE PROMPT", out)
        self.assertIn("WARM & INTIMATE", out)

    def test_orchestra_gate_in_public_vector_band(self) -> None:
        state = {
            "timeline": {
                "synced": True,
                "now": {"activity": "rest", "energy_band": "calm"},
                "next_10_seconds": {"activity": "rest"},
                "next_30_seconds": {"energy_trend": "steady"},
            },
            "timeline_events": {"enabled": True, "loaded": True, "next_event_in_seconds": 8.0},
            "orchestra": {
                "available": True,
                "stage": "calm_breather",
                "contrast_hint": "Quiet breather.",
            },
        }
        gated, cue = vector_band._orchestra_gate_allowed(state, {"raise": True, "lower": True})
        self.assertFalse(gated["raise"])   # never raise during a lull
        self.assertFalse(gated["lower"])   # never drop right before a scheduled event
        self.assertIn("Quiet breather", cue)
        self.assertIn("peak", vector_lookahead.EXCLUDE)


if __name__ == "__main__":
    unittest.main()
