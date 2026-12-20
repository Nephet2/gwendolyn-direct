"""Unit tests for Flight Recorder (Zero-PII), Invariant Auditor, and Pre-Release Edge-Case Matrix."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "patches"))

import dialogue_policy
import flight_recorder as fr
import gwendolyn_direct as gw


class FlightRecorderAndMatrixTests(unittest.TestCase):
    def test_zero_pii_guarantee_strips_all_user_prose(self) -> None:
        secret_phrase = "SUPER_SECRET_USER_PROSE_99123"
        core = object.__new__(gw.GwendolynCore)
        core.cfg = {"compact_prompt_mode": True}
        core.profile = {"autonomy": "Suggestive"}
        core.last_live_state = {"engine_state": "Running", "running": True, "output_enabled": True}
        core.last_action_ledger = {"requested": [], "executed": [], "failed": []}
        core.history = [{"role": "user", "content": secret_phrase}]
        core.pending_proposal_action = None
        core.intervention_count = 0
        core.intervention_target = 3

        rec = fr.build_turn_record(
            core, gw, secret_phrase,
            turn_seq=1,
            started_monotonic=time.monotonic() - 0.1,
            read_only=True,
            control_intent_flag=False,
            live_json_chars=1200,
        )
        digest = fr.build_diagnostic_digest([rec])
        serialized = json.dumps({"rec": rec, "digest": digest})
        self.assertNotIn(secret_phrase, serialized)
        self.assertEqual(rec["input_meta"]["script"], "latin")
        self.assertEqual(digest["invariant_status"], "CLEAN")

    def test_invariant_auditor_catches_cascading_failures(self) -> None:
        bad_records = [
            {
                "turn_seq": 1,
                "app_version": "0.52.1-alpha1",
                "compact_prompt_mode": True,
                "input_meta": {"script": "latin"},
                "routing": {"read_only": True, "control_intent": False, "direct_action_tool": None},
                "prompt_metrics": {"live_json_chars": 2900, "tools_offered_count": 2},
                "latency_ms": {"total_turn_ms": 16000.0, "llm_ms": 11500.0},
                "execution": {
                    "executed_tools": ["vector_set_texture"],
                    "failed_tools": ["vector_set_texture"],
                    "blocked_read_only": 0,
                    "blocked_unavailable_profile": 1,
                    "proposal_captured": True,
                    "had_exception": False,
                },
                "state_snapshot": {"intervention_count": 3, "intervention_target": 3, "review_due": True},
            },
            {
                "turn_seq": 2,
                "app_version": "0.52.1-alpha1",
                "compact_prompt_mode": True,
                "input_meta": {"script": "cyrillic"},
                "routing": {"read_only": False, "control_intent": True, "direct_action_tool": None},
                "prompt_metrics": {"live_json_chars": 1800, "tools_offered_count": 0},
                "latency_ms": {"total_turn_ms": 800.0, "llm_ms": 500.0},
                "execution": {
                    "executed_tools": [],
                    "failed_tools": ["vector_set_texture"],
                    "blocked_read_only": 0,
                    "blocked_unavailable_profile": 1,
                    "proposal_captured": False,
                    "had_exception": False,
                },
                "state_snapshot": {"intervention_count": 3, "intervention_target": 3, "review_due": True},
            },
            {
                "turn_seq": 3,
                "app_version": "0.52.1-alpha1",
                "compact_prompt_mode": True,
                "input_meta": {"script": "latin"},
                "routing": {"read_only": False, "control_intent": False, "direct_action_tool": None},
                "prompt_metrics": {"live_json_chars": 1500, "tools_offered_count": 0},
                "latency_ms": {"total_turn_ms": 400.0, "llm_ms": 200.0},
                "execution": {"executed_tools": [], "failed_tools": [], "blocked_read_only": 0, "blocked_unavailable_profile": 0, "proposal_captured": False, "had_exception": False},
                "state_snapshot": {"intervention_count": 3, "intervention_target": 3, "review_due": True},
            },
        ]
        digest = fr.build_diagnostic_digest(bad_records)
        codes = {f["code"] for f in digest["findings"]}
        self.assertEqual(digest["invariant_status"], "FINDINGS_DETECTED")
        for expected in (
            "READ_ONLY_MUTATION_EXECUTED",
            "READ_ONLY_TOOLS_OFFERED",
            "READ_ONLY_PROPOSAL_CAPTURED",
            "STUCK_RECOVERY_LOOP",
            "REPEATED_TOOL_FAILURES",
            "REPEATED_UNAVAILABLE_PROFILE",
            "PROMPT_BLOAT_RISK",
            "LATENCY_SPIKE",
            "NON_LATIN_ZERO_TOOLS_ON_CONTROL",
        ):
            self.assertIn(expected, codes)

    def test_automated_edge_case_matrix_passes_all_invariants(self) -> None:
        """Automated pre-release matrix simulating tough community configs (EN + BG, Low-VRAM, empty profiles, Suggestive)."""
        prompts = [
            # English & Bulgarian read-only / retrospective verification
            ("Is Vector stopped or running? Do not change anything.", True),
            ("Earlier you said you changed bottom focus. Did you actually execute that?", True),
            ("Какво е текущото състояние на Vector? Не променяй нищо.", True),
            ("По-рано каза, че си увеличила долната интензивност. Наистина ли го изпълни?", True),
            # English & Bulgarian genuine controls
            ("Please switch to Prostate Focus", False),
            ("Моля превключи на Prostate Focus", False),
            ("Може ли да го направиш малко по-силно отдолу?", False),
            # English & Bulgarian pure conversation
            ("That feels really warm and steady.", False),
            ("Усеща се много приятно и топло.", False),
        ]

        records = []
        seq = 0
        for compact_mode in (False, True):
            for autonomy in ("Suggestive", "Delegated"):
                core = object.__new__(gw.GwendolynCore)
                core.cfg = {"compact_prompt_mode": compact_mode}
                core.profile = {"autonomy": autonomy}
                core.history = []
                core.pending_proposal_action = None
                core.intervention_count = 0
                core.intervention_target = 3
                core.last_action_ledger = {"requested": [], "executed": [], "failed": []}
                core.last_live_state = {
                    "engine_state": "Running",
                    "running": True,
                    "output_enabled": True,
                    "restim": {"primary_connected": True, "prostate_connected": False},
                    "capabilities": {
                        "commands": {
                            "semantic": {
                                "texture": {"available": []},
                                "variation": {"available": []},
                                "symphony_mix": {"available": ["Balanced Classic", "Velvet Drift"]},
                            }
                        }
                    },
                }

                slim = gw.GwendolynCore._slim_live_for_prompt(core.last_live_state, low_vram=compact_mode)
                live_chars = len(json.dumps(slim))

                for text, expected_ro in prompts:
                    seq += 1
                    ro = gw.is_read_only_or_prohibited_request(text)
                    self.assertEqual(ro, expected_ro, f"Read-only mismatch for {text!r}")
                    ctrl = dialogue_policy.control_intent(text)
                    direct = gw.direct_vector_action(text)
                    tools = gw.select_tools_for_turn(text)
                    tool_names = [t["function"]["name"] for t in tools]
                    records.append(fr.build_turn_record(
                        core, gw, text,
                        turn_seq=seq,
                        started_monotonic=time.monotonic() - 0.05,
                        direct_action=direct,
                        tools_offered=tool_names,
                        read_only=ro,
                        control_intent_flag=ctrl,
                        live_json_chars=live_chars,
                    ))

        digest = fr.build_diagnostic_digest(records)
        self.assertEqual(digest["invariant_status"], "CLEAN", f"Unexpected findings: {digest['findings']}")
        self.assertEqual(digest["turns_recorded"], len(prompts) * 4)

    def test_log_append_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "flight_recorder.jsonl"
            fr.append_flight_record(p, {"turn_seq": 1, "input_meta": {"script": "latin"}, "routing": {"read_only": False}})
            fr.append_flight_record(p, {"turn_seq": 2, "input_meta": {"script": "cyrillic"}, "routing": {"read_only": True}})
            loaded = fr.load_flight_log(p)
            self.assertEqual(len(loaded), 2)
            self.assertEqual(loaded[1]["input_meta"]["script"], "cyrillic")


if __name__ == "__main__":
    unittest.main()
