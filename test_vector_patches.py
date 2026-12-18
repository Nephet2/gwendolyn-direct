"""Regression tests for Vector patch modules in Gwendolyn Direct."""
from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "patches"))

import vector_fixes
import vector_harmony
import vector_variety


class VectorPatchesRegressionTests(unittest.TestCase):
    def test_stop_claim_and_self_pair_defined(self) -> None:
        self.assertTrue(vector_fixes.STOP_CLAIM.search("Vector is stopped."))
        self.assertIsNone(vector_fixes.STOP_CLAIM.search("Vector is running."))
        self.assertTrue(vector_fixes.SELF_PAIR.search("between your shaft and your shaft"))
        self.assertEqual(
            vector_fixes.drop_self_pairs("Keep steady. Feel your arm and your arm. Breathe."),
            "Keep steady. Breathe.",
        )

    def test_empty_available_does_not_fall_back_to_all_labels(self) -> None:
        class _Core:
            last_live_state = {
                "capabilities": {
                    "commands": {
                        "semantic": {
                            "texture": {
                                "available": [],
                                "all_labels": ["Smoothest", "Smooth", "Normal", "Rough", "Roughest"],
                            },
                            "variation": {
                                "available": ["Subtle"],
                                "all_labels": ["Still", "Subtle", "Normal", "Lively", "Wild"],
                            },
                            "symphony_mix": {
                                "available": [],
                                "all_labels": ["Anchored Groove", "Contrary Motion"],
                            },
                        }
                    }
                }
            }

        self.assertEqual(vector_variety._advertised(_Core(), "texture"), [])
        self.assertEqual(vector_variety._advertised(_Core(), "variation"), ["Subtle"])
        self.assertEqual(vector_harmony.advertised(_Core.last_live_state, "symphony_mix"), [])

        # Legacy Vector without 'available' key still falls back to all_labels
        legacy_state = {
            "capabilities": {
                "commands": {
                    "semantic": {
                        "symphony_mix": {"all_labels": ["Anchored Groove"]},
                    }
                }
            }
        }
        self.assertEqual(vector_harmony.advertised(legacy_state, "symphony_mix"), ["Anchored Groove"])

    def test_director_control_context_compact_state_and_bounded_json(self) -> None:
        import json
        import gwendolyn_direct as gw

        core = object.__new__(gw.GwendolynCore)
        core.profile = {}
        core.current_vector_semantic = {}
        core.last_live_state = {}
        state = {
            "engine_state": "Stopped",
            "output_enabled": False,
            "running": False,
            "restim": {"primary_connected": False, "prostate_connected": False},
            "capabilities": {
                "commands": {
                    "semantic": {
                        "texture": {"available": [], "all_labels": ["Smoothest", "Normal"]},
                        "variation": {"available": ["Subtle"], "all_labels": ["Still", "Subtle", "Wild"]},
                    }
                }
            },
        }
        compact = core.compact_state(state)
        self.assertEqual(compact["restim"], {"primary_connected": False, "prostate_connected": False})
        ctx = core.director_control_context(compact)
        self.assertEqual(ctx["meaningful_alternatives"]["texture"], [])
        self.assertEqual(ctx["meaningful_alternatives"]["variation"], ["Subtle"])

        huge = {"director_controls": ctx, "restim": compact["restim"], "timeline": {"blob": "x" * 9000}}
        out = core._bounded_live_json(huge, limit=8000)
        parsed = json.loads(out)  # guaranteed valid JSON
        self.assertIn("restim", parsed)
        self.assertIn("director_controls", parsed)
        self.assertNotIn("timeline", parsed)

    def test_read_only_diagnostic_prompt_never_triggers_direct_action_or_control_intent(self) -> None:
        import dialogue_policy
        import gwendolyn_direct as gw

        prompt = (
            "Report the current Vector engine state, running status, output status, "
            "Primary and Prostate ReStim connection status, and available Texture and Variation profiles. "
            "Use confirmed API data only. Do not execute or propose any changes."
        )
        self.assertTrue(gw.is_read_only_or_prohibited_request(prompt))
        self.assertIsNone(gw.direct_vector_action(prompt))
        self.assertFalse(dialogue_policy.control_intent(prompt))

        # Genuine explicit commands continue to match cleanly
        self.assertEqual(
            gw.direct_vector_action("Please switch to Prostate Focus"),
            ("vector_set_bottom_focus", {"bottom_focus": "Prostate Focus"}),
        )
        self.assertEqual(gw.direct_vector_action("turn Vector off"), ("vector_stop", {}))


if __name__ == "__main__":
    unittest.main()
