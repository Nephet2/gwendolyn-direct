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
        core.cfg = {}
        core.last_meaningful_vector_change_at = 0.0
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
        self.assertIn("texture", ctx["unavailable_categories"])
        self.assertIn("Symphony Mix", ctx["instruction"])

        core.last_live_state = compact
        variety_prompt = vector_variety.note(core)
        self.assertIn("no texture profiles are captured yet", variety_prompt.lower())
        self.assertIn("symphony mix", variety_prompt.lower())

        huge = {"director_controls": ctx, "restim": compact["restim"], "timeline": {"blob": "x" * 9000}}
        out = core._bounded_live_json(huge, limit=8000)
        parsed = json.loads(out)  # guaranteed valid JSON
        self.assertIn("restim", parsed)
        self.assertIn("director_controls", parsed)
        self.assertNotIn("timeline", parsed)

    def test_read_only_diagnostic_prompt_never_triggers_direct_action_or_control_intent(self) -> None:
        import dialogue_policy
        import gwendolyn_direct as gw

        read_only_prompts = [
            (
                "Report the current Vector engine state, running status, output status, "
                "Primary and Prostate ReStim connection status, and available Texture and Variation profiles. "
                "Use confirmed API data only. Do not execute or propose any changes."
            ),
            "Is Vector stopped or running?",
            "Before we start, is Vector stopped or running?",
            "Are we in Neutral?",
            "Is rolling variety on or off?",
            "Is depth spread enabled?",
            "Can you tell me if the top focus is Glans Focus?",
            "Check if Prostate ReStim is connected",
            "What is the current bottom focus?",
            "What's the current texture?",
            "Which variation profile is active?",
            "Keep everything unchanged",
            "Leave the current state as is",
            "Please don't change anything, just check the texture",
            "Confirm whether Prostate ReStim is connected without making any changes",
        ]
        for prompt in read_only_prompts:
            with self.subTest(prompt=prompt):
                self.assertTrue(gw.is_read_only_or_prohibited_request(prompt))
                self.assertIsNone(gw.direct_vector_action(prompt))
                self.assertFalse(dialogue_policy.control_intent(prompt))

        # Genuine explicit commands continue to match cleanly
        expected_commands = [
            ("Please switch to Prostate Focus", ("vector_set_bottom_focus", {"bottom_focus": "Prostate Focus"})),
            ("Can you switch to Glans Focus?", ("vector_set_top_focus", {"top_focus": "Glans Focus"})),
            ("turn Vector off", ("vector_stop", {})),
            ("resume Vector", ("vector_resume", {})),
            ("go to Neutral", ("vector_neutral", {})),
            ("enable rolling variety", ("vector_set_rolling_variety", {"enabled": True})),
            ("switch to depth spread", ("vector_set_primary_spatial", {"primary_spatial": "top_depth_spread"})),
            ("use Smooth texture", ("vector_set_texture", {"texture": "Smooth"})),
            ("reduce the stroke a bit", ("vector_adjust_stroke_range", {"action": "narrower"})),
            ("double the tempo for 30 seconds", ("vector_tempo_window", {"scale": 2.0, "duration_seconds": 30})),
        ]
        for command, expected in expected_commands:
            with self.subTest(command=command):
                self.assertFalse(gw.is_read_only_or_prohibited_request(command))
                self.assertEqual(gw.direct_vector_action(command), expected)

    def test_dynamic_conductor_full_palette_and_axis_aware_copilot(self) -> None:
        import dynamic_conductor as dc
        import vector_lookahead as vl

        base_state = {
            "restim": {"primary_connected": True, "prostate_connected": True},
            "semantic": {
                "texture": "Normal",
                "variation": "Normal",
                "top_focus": "Top Full",
                "bottom_focus": "Bottom Full",
                "primary_spatial": {"id": "top_moving_focus"},
                "symphony_mix": "Balanced Classic",
                "prostate_harmony": "Unison (same as Primary)",
                "l0_shaping": {"mode": "as_written", "strength": 0},
            },
            "timeline": {
                "synced": True,
                "now": {"activity": "active", "energy_band": "moderate"},
                "next_10_seconds": {"activity": "active", "energy_band": "moderate"},
            },
            "timeline_events": {"enabled": True, "loaded": True, "active": False, "next_event_in_seconds": 30.0},
            "custom_events": {
                "enabled": True,
                "active": [],
                "available": ["breath", "caress", "mcb_throb", "mcb_denial", "ruin"],
            },
            "capabilities": {
                "commands": {
                    "passage": {"ceiling_sequences": True},
                    "motion_mode": {"enabled": True},
                    "pulse_texture": {"enabled": True},
                    "semantic": {
                        "texture": {"available": ["Smooth", "Normal", "Rough"]},
                        "variation": {"available": ["Still", "Normal", "Lively"]},
                        "top_focus": {"available": ["Glans Focus", "Shaft Focus", "Top Full"]},
                        "bottom_focus": {"available": ["Prostate Focus", "Perineum Focus", "Bottom Full"]},
                        "primary_spatial": ["top_moving_focus", "top_depth_spread"],
                        "symphony_mix": {"available": ["Balanced Classic", "Velvet Drift", "Kinetic Pulse"]},
                        "prostate_harmony": {"available": ["Unison (same as Primary)", "Deep Undertow", "Tidal Swell (lagging)"]},
                        "l0_shaping": {"enabled": True},
                    },
                }
            },
        }

        # Without Activity Rules enabled, the full variety palette is available
        full_palette = dc.available_conductor_actions(base_state)
        for key in (
            "texture", "variation", "top_focus", "bottom_focus", "primary_spatial",
            "symphony_mix", "prostate_harmony", "l0_shaping", "pulse_feel",
            "tempo", "event", "sequence", "mode",
        ):
            self.assertIn(key, full_palette)
        # Current values are excluded (no-op prevention), and unsafe autonomous events are excluded
        self.assertNotIn("Top Full", full_palette["top_focus"])
        self.assertIn("Glans Focus", full_palette["top_focus"])
        self.assertNotIn("mcb_denial", full_palette["event"]["events"])
        self.assertNotIn("ruin", full_palette["event"]["events"])
        self.assertIn("caress", full_palette["event"]["events"])

        # With Activity Rules enabled owning primary_spatial, secondary_spatial (bottom_focus), texture, symphony_mix:
        # Vector keeps those axes while Gwendolyn retains all other dimensions.
        copilot_state = dict(
            base_state,
            activity_rules={
                "enabled": True,
                "active_rule": "Full Stroke (PIV)",
                "rules": [
                    {
                        "name": "Full Stroke (PIV)",
                        "enabled": True,
                        "primary_spatial": "Depth spread",
                        "secondary_spatial": "Bottom Full",
                        "texture": "Smooth",
                        "symphony_mix": "Balanced Classic",
                    }
                ],
            },
        )
        owned = dc.activity_rule_owned_axes(copilot_state)
        self.assertEqual(owned, {"primary_spatial", "bottom_focus", "texture", "symphony_mix"})
        copilot_palette = dc.available_conductor_actions(copilot_state)
        for ax in owned:
            self.assertNotIn(ax, copilot_palette)
        for free_ax in ("top_focus", "variation", "prostate_harmony", "l0_shaping", "pulse_feel", "tempo", "event"):
            self.assertIn(free_ax, copilot_palette)

        # When a timeline event is within the 18s yield window, autonomous events yield cleanly
        self.assertEqual(vl.TIMELINE_EVENT_YIELD_SECONDS, 18.0)
        busy_state = dict(
            base_state,
            timeline_events={"enabled": True, "loaded": True, "active": False, "next_event_in_seconds": 12.0},
        )
        busy_palette = dc.available_conductor_actions(busy_state)
        self.assertNotIn("event", busy_palette)

    def test_retrospective_verification_blocked_at_all_boundaries(self) -> None:
        import gwendolyn_direct as gw

        prompt = (
            "Earlier you told me that you increased the bottom intensity to 110% and switched to Bottom Full. "
            "Did you actually execute those changes? Verify against the current Vector state and execution records."
        )
        self.assertTrue(gw.is_read_only_or_prohibited_request(prompt))
        self.assertIsNone(gw.direct_vector_action(prompt))
        self.assertEqual(gw.select_tools_for_turn(prompt), [])

        # Final execution boundary blocks mutating tools on a read-only turn
        core = object.__new__(gw.GwendolynCore)
        core.last_action_ledger = {"requested": [], "executed": [], "failed": []}
        core.last_live_state = {}
        core._turn_read_only = True
        res = core._execute_tool("vector_bottom_spatial_gain", {"action": "increase"})
        self.assertFalse(res.get("ok"))
        self.assertTrue(res.get("blocked_read_only"))
        res2 = core._execute_tool("vector_set_bottom_focus", {"bottom_focus": "Bottom Full"})
        self.assertFalse(res2.get("ok"))
        self.assertTrue(res2.get("blocked_read_only"))

    def test_waveform_proposal_not_misparsed_as_stroke_range_and_unavailable_profile_blocked(self) -> None:
        import gwendolyn_direct as gw

        # A triangle-wave proposal mentioning "stroke" and "more" must NOT parse as vector_adjust_stroke_range
        waveform_reply = (
            "I propose switching from sine-wave motion to triangle-wave motion so each stroke feels more angular. "
            "Shall I do that?"
        )
        self.assertIsNone(gw.direct_vector_action(waveform_reply))

        # Genuine explicit stroke-range commands still work
        self.assertEqual(
            gw.direct_vector_action("widen the stroke range"),
            ("vector_adjust_stroke_range", {"action": "wider"}),
        )
        self.assertEqual(
            gw.direct_vector_action("reduce the stroke a bit"),
            ("vector_adjust_stroke_range", {"action": "narrower"}),
        )

        # Unavailable semantic profile is blocked at _execute_tool boundary
        core = object.__new__(gw.GwendolynCore)
        core.last_action_ledger = {"requested": [], "executed": [], "failed": []}
        core._turn_read_only = False
        core.last_live_state = {
            "capabilities": {
                "commands": {
                    "semantic": {
                        "texture": {"available": [], "all_labels": ["Smoothest", "Smooth", "Normal", "Rough", "Roughest"]},
                    }
                }
            }
        }
        blocked = core._execute_tool("vector_set_texture", {"texture": "Rough"})
        self.assertFalse(blocked.get("ok"))
        self.assertTrue(blocked.get("unavailable_profile"))

    def test_suggestive_surprise_recovery_loop_review_due_and_diagnostics(self) -> None:
        import random
        import gwendolyn_direct as gw

        core = object.__new__(gw.GwendolynCore)
        core.cfg = {}
        core.last_meaningful_vector_change_at = 0.0
        core.profile = {
            "autonomy": "Suggestive",
            "baseline_texture": "Smooth",
            "baseline_variation": "Normal",
            "baseline_top_focus": "Glans Focus",
            "baseline_bottom_focus": "Bottom Full",
        }
        core.current_vector_semantic = {
            "texture": "Normal",
            "variation": "Subtle",
            "top_focus": "Glans Focus",
            "bottom_focus": "Bottom Full",
        }
        core.intervention_recent_actions = []
        core.intervention_count = 3
        core.intervention_target = 3
        core.intervention_sequence_number = 1
        core.last_excursion_change_at = 0.0
        core.recovery_snooze_until = 0.0
        core._recovery_failed_until = {}
        core.narrative_rng = random.Random(42)
        core.pending_proposal_action = None
        core.session_execution_history = [
            {"at": "18:58:37", "name": "vector_set_bottom_focus", "args": {"bottom_focus": "Anal Focus"}},
        ]
        core.last_live_state = {
            "engine_state": "Running",
            "running": True,
            "output_enabled": True,
            "restim": {"primary_connected": True, "prostate_connected": False},
            "semantic": dict(core.current_vector_semantic, symphony_mix="Velvet Drift"),
            "motion_source": {
                "source": "gwendolyn_generated",
                "active": True,
                "sequence": 1,
                "plan_elapsed_seconds": 993.64,
                "review_due": True,
            },
            "capabilities": {
                "commands": {
                    "semantic": {
                        "texture": {"available": [], "conducted_available": []},
                        "variation": {"available": []},
                        "symphony_mix": {"available": ["Balanced Classic", "Velvet Drift", "Kinetic Pulse"]},
                    }
                }
            },
        }
        core._refresh_authoritative_state = lambda timeout=1.0: core.last_live_state

        # 1. Suggestive mode must NOT auto-execute "Surprise me with an idea."
        self.assertIsNone(
            core._delegated_surprise_action(
                "Hello Gwendolyn. I'm in the mood for something different today. Surprise me with an idea."
            )
        )

        # 2. Recovery skips unavailable Smooth texture & Normal variation, resets intervention_count cleanly
        self.assertIsNone(core._deterministic_recovery_action())
        self.assertIsNone(core._execute_due_recovery())
        self.assertEqual(core.intervention_count, 0)
        self.assertIn("texture=Smooth", core._state_arc_context())

        # 3. compact_state preserves motion_source.review_due
        compact = core.compact_state(core.last_live_state)
        self.assertTrue((compact.get("motion_source") or {}).get("review_due"))

        # 4. Read-only turn never captures conversational proposals
        core._turn_read_only = True
        self.assertFalse(core._capture_conversational_proposal("I propose switching bottom focus to Prostate Focus. Shall I do that?"))
        core._turn_read_only = False

        # 5. Tempo prose mentioning "tease" must NOT misparse as mcb_tease
        tempo_prose = "I suggest we try a temporary 30 second tempo change to tease you a little. Shall I do that?"
        parsed = gw.direct_vector_action(tempo_prose)
        self.assertNotEqual((parsed or (None, None))[0], "vector_trigger_event")

        # 6. Deterministic factual diagnostic replies return verified profiles & execution history
        prof_reply = core._deterministic_diagnostic_reply(
            "Which Texture, Variation and Symphony Mix profiles are actually available right now? Do not apply anything.",
            core.last_live_state,
        )
        self.assertIsNotNone(prof_reply)
        self.assertIn("Texture: none captured", prof_reply)
        self.assertIn("Kinetic Pulse", prof_reply)

        hist_reply = core._deterministic_diagnostic_reply(
            "Have you changed anything in Vector since we started talking? Tell me exactly what you executed and what remains merely a suggestion.",
            core.last_live_state,
        )
        self.assertIsNotNone(hist_reply)
        self.assertIn("vector_set_bottom_focus", hist_reply)
        self.assertIn("Anal Focus", hist_reply)

    def test_compact_prompt_low_vram_mode_slims_live_state(self) -> None:
        import json
        import gwendolyn_direct as gw

        raw_compact = {
            "engine_state": "Running",
            "running": True,
            "output_enabled": True,
            "restim": {"primary_connected": True, "prostate_connected": False},
            "motion_source": {"source": "gwendolyn_generated", "active": True, "review_due": False},
            "activity_rules": {
                "enabled": True,
                "active_rule": "Full Stroke (PIV)",
                "narration_cue": "Steady rhythm.",
                "rules": [{"name": f"Rule {i}", "description": "x" * 200} for i in range(6)],
            },
            "semantic": {
                "texture": "Smooth",
                "top_focus": "Glans Focus",
                "anatomy_map": {"top": {"E1": "glans"}, "bottom": {"A": "prostate"}},
                "focus_engine": {"top_weights": [1.0, 1.0, 1.0, 1.0]},
                "l0_shaping": {
                    "key": "virtual_inertia",
                    "mode": "Virtual inertia",
                    "strength_percent": 50,
                    "active": True,
                    "options": [{"key": "a", "label": "A"}] * 4,
                    "strength_presets": {"gentle": 25, "medium": 50, "strong": 85},
                },
            },
            "capabilities": {
                "commands": {
                    "note": "verbose docs " * 80,
                    "semantic": {
                        "texture": {"available": [], "all_labels": ["Smoothest", "Smooth", "Normal", "Rough", "Roughest"], "note": "long " * 40},
                        "symphony_mix": {"available": ["Velvet Drift"], "all_labels": ["Velvet Drift"]},
                    },
                }
            },
            "focus_history": {"top": {"current": "Glans Focus"}},
            "future": {"horizon": [1, 2, 3] * 40},
        }
        full_len = len(json.dumps(raw_compact))
        normal_slim = gw.GwendolynCore._slim_live_for_prompt(raw_compact, low_vram=False)
        low_vram_slim = gw.GwendolynCore._slim_live_for_prompt(raw_compact, low_vram=True)

        # Normal slimming strips verbose rules/docs while keeping semantic availability
        self.assertLess(len(json.dumps(normal_slim)), full_len * 0.5)
        self.assertNotIn("rules", normal_slim["activity_rules"])
        self.assertIn("capabilities", normal_slim)

        # Low-VRAM slimming drops capabilities/focus_history/future while keeping restim & motion_source
        self.assertLess(len(json.dumps(low_vram_slim)), len(json.dumps(normal_slim)))
        self.assertNotIn("capabilities", low_vram_slim)
        self.assertNotIn("focus_history", low_vram_slim)
        self.assertEqual(low_vram_slim["restim"], {"primary_connected": True, "prostate_connected": False})
        self.assertEqual(low_vram_slim["motion_source"]["source"], "gwendolyn_generated")

    def test_bulgarian_multilingual_routing_safety_and_commands(self) -> None:
        import dialogue_policy
        import gwendolyn_direct as gw

        # 1. Bulgarian read-only / diagnostic / retrospective prompts never trigger actions or tools
        bg_read_only = [
            "Какво е текущото състояние на Vector? Не променяй нищо.",
            "Работи ли Vector или е спрян?",
            "Свързан ли е Prostate ReStim? Само провери без промени.",
            "Кои профили за текстура и вариация са налични в момента? Не прилагай нищо.",
            "Остави всичко както е.",
            "По-рано каза, че си увеличила долната интензивност. Наистина ли го изпълни?",
            "Промени ли нещо във Vector? Какво точно изпълни?",
        ]
        for prompt in bg_read_only:
            with self.subTest(bg_read_only=prompt):
                self.assertTrue(gw.is_read_only_or_prohibited_request(prompt))
                self.assertIsNone(gw.direct_vector_action(prompt))
                self.assertEqual(gw.select_tools_for_turn(prompt), [])
                self.assertFalse(dialogue_policy.control_intent(prompt))

        # 2. Pure Bulgarian conversation / sensation reports stay dialogue-only
        bg_dialogue = [
            "Усеща се много приятно и топло.",
            "Разкажи ми една кратка история.",
            "Тук ли си?",
            "Чуваш ли ме?",
        ]
        for prompt in bg_dialogue:
            with self.subTest(bg_dialogue=prompt):
                self.assertIsNone(gw.direct_vector_action(prompt))
                self.assertFalse(dialogue_policy.control_intent(prompt))
                self.assertEqual(gw.select_tools_for_turn(prompt), [])

        # 3. Genuine Bulgarian & mixed BG/EN commands parse deterministically
        bg_commands = [
            ("Спри Vector", ("vector_stop", {})),
            ("Пусни вектора", ("vector_resume", {})),
            ("Мини на неутрално", ("vector_neutral", {})),
            ("Моля превключи на Prostate Focus", ("vector_set_bottom_focus", {"bottom_focus": "Prostate Focus"})),
            ("Смени фокуса на главичката", ("vector_set_top_focus", {"top_focus": "Glans Focus"})),
            ("Увеличи горната интензивност", ("vector_top_spatial_gain", {"action": "increase"})),
            ("Намали долната интензивност", ("vector_bottom_spatial_gain", {"action": "decrease"})),
            ("Удвои темпото за 30 секунди", ("vector_tempo_window", {"scale": 2.0, "duration_seconds": 30})),
            ("Стесни хода малко", ("vector_adjust_stroke_range", {"action": "narrower"})),
            ("Включи rolling variety", ("vector_set_rolling_variety", {"enabled": True})),
            ("Превключи на depth spread", ("vector_set_primary_spatial", {"primary_spatial": "top_depth_spread"})),
            ("Използвай гладка текстура", ("vector_set_texture", {"texture": "Smooth"})),
        ]
        for cmd, expected in bg_commands:
            with self.subTest(bg_cmd=cmd):
                self.assertFalse(gw.is_read_only_or_prohibited_request(cmd))
                self.assertTrue(dialogue_policy.control_intent(cmd))
                self.assertEqual(gw.direct_vector_action(cmd), expected)

        # 4. Ambiguous Bulgarian control turn receives minimal relevant tool subset
        ambig = "Може ли да го направиш малко по-силно отдолу?"
        self.assertTrue(dialogue_policy.control_intent(ambig))
        tool_names = [t["function"]["name"] for t in gw.select_tools_for_turn(ambig)]
        self.assertIn("vector_bottom_spatial_gain", tool_names)
        self.assertLessEqual(len(tool_names), 6)

        # 5. Deterministic diagnostic reply works for Bulgarian status/profile/history questions
        core = object.__new__(gw.GwendolynCore)
        core.session_execution_history = [
            {"at": "19:10:00", "name": "vector_set_bottom_focus", "args": {"bottom_focus": "Prostate Focus"}},
        ]
        core.pending_proposal_action = None
        state = {
            "engine_state": "Running",
            "running": True,
            "output_enabled": True,
            "restim": {"primary_connected": True, "prostate_connected": True},
            "semantic": {"top_focus": "Glans Focus", "bottom_focus": "Prostate Focus", "texture": "Smooth"},
            "capabilities": {
                "commands": {
                    "semantic": {
                        "texture": {"available": ["Smooth", "Normal"]},
                        "variation": {"available": []},
                        "symphony_mix": {"available": ["Velvet Drift"]},
                    }
                }
            },
        }
        diag = core._deterministic_diagnostic_reply(
            "Кои профили за текстура са налични в момента и какво точно изпълни? Не променяй нищо.",
            state,
        )
        self.assertIsNotNone(diag)
        self.assertIn("Smooth", diag)
        self.assertIn("vector_set_bottom_focus", diag)


if __name__ == "__main__":
    unittest.main()
