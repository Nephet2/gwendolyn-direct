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

    def test_new_temperaments_and_sensory_signatures(self) -> None:
        self.assertEqual(temperament.resolve_temperament("sensual_hypnotic").label, "Sensual & Hypnotic")
        self.assertEqual(temperament.resolve_temperament("clinical_curious").label, "Clinical & Curious")
        self.assertEqual(temperament.resolve_temperament("tender_firm").label, "Tender & Firm")
        self.assertEqual(temperament.resolve_temperament("poetic_dramatic").label, "Poetic & Dramatic")
        self.assertGreaterEqual(len(temperament.TEMPERAMENTS), 8)
        for t in temperament.TEMPERAMENTS:
            sig = temperament.sensory_signature_for({"director_temperament": t.key})
            self.assertIn("preferred_symphony_mix", sig)
            self.assertIn("preferred_prostate_harmony", sig)
            self.assertIn("preferred_events", sig)
            self.assertTrue(sig.get("pacing_note"))

    def test_scenario_packs_acts_and_json_roundtrip(self) -> None:
        import tempfile
        import scenarios

        packs = scenarios.list_scenarios()
        keys = {p.key for p in packs}
        self.assertTrue({
            "quiet_study", "velvet_tease", "calibration_lab", "deep_focus", "after_hours",
            "iron_velvet", "guiding_hand", "midnight_overture",
        } <= keys)

        pack = scenarios.resolve_scenario("quiet_study")
        self.assertIsNotNone(pack)
        assert pack is not None
        self.assertEqual(pack.temperament, "composed_commanding")

        # Act-aware prompt block & conductor context
        block = scenarios.scenario_prompt_block({"director_scenario": "quiet_study"}, stage="opening")
        self.assertIn("The Quiet Study", block)
        self.assertIn("Act 1", block)
        ctx = scenarios.scenario_conductor_context({"director_scenario": "deep_focus"}, stage="culmination")
        self.assertEqual(ctx["act"], "culmination")
        self.assertIn("Velvet Drift", ctx["preferred_controls"]["symphony_mix"])

        # Custom JSON export + import round-trip
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exported = scenarios.export_scenario_json(pack, root / "exported.json")
            imported = scenarios.import_scenario_json(exported, root=root)
            self.assertEqual(imported.key, pack.key)
            self.assertEqual(imported.label, pack.label)
            self.assertTrue(imported.custom)

    def test_interactive_voice_games_follow_contrast_breath_and_rlgl(self) -> None:
        import voice_games as vg

        class _StubCore:
            def __init__(self) -> None:
                self.cfg = {"director_temperament": "warm_intimate", "voice_game_focus_mode": "her_choice"}
                self.calls: list[tuple[str, dict]] = []

            def execute_tool(self, name: str, args: dict) -> dict:
                self.calls.append((name, dict(args)))
                return {"ok": True}

        core = _StubCore()

        # 1. Start "Where do you feel it?" and answer "right at the tip" under warm_intimate -> follows to Glans Focus
        start_reply = vg.process_voice_game_turn(core, "Let's play where do you feel it")
        self.assertIsNotNone(start_reply)
        self.assertEqual(vg.active_game(core), vg.GAME_FOCUS)

        ans_reply = vg.process_voice_game_turn(core, "Right at the tip")
        self.assertIsNotNone(ans_reply)
        self.assertIn("Glans Focus", ans_reply)
        self.assertEqual(core.calls[-1], ("vector_set_top_focus", {"top_focus": "Glans Focus"}))

        # 2. Switch to playful_witty -> mischievous contrast pulls away from tip to Prostate Focus
        core.cfg["director_temperament"] = "playful_witty"
        contrast_reply = vg.process_voice_game_turn(core, "Still right on the glans")
        self.assertIsNotNone(contrast_reply)
        self.assertIn("Prostate Focus", contrast_reply)
        self.assertEqual(core.calls[-1], ("vector_set_bottom_focus", {"bottom_focus": "Prostate Focus"}))

        # 3. End game cleanly
        end_reply = vg.process_voice_game_turn(core, "end the game")
        self.assertIsNotNone(end_reply)
        self.assertIsNone(vg.active_game(core))

        # 4. Breathing Cadence triggers breath event
        breath_reply = vg.process_voice_game_turn(core, "Start the breathing game")
        self.assertIsNotNone(breath_reply)
        self.assertEqual(vg.active_game(core), vg.GAME_BREATH)
        self.assertEqual(core.calls[-1][0], "vector_trigger_event")
        self.assertEqual(core.calls[-1][1]["event"], "breath")

        # 5. Verbal Red Light / Green Light queues passage sequence & reacts to mercy
        rlgl_reply = vg.process_voice_game_turn(core, "Play verbal red light green light")
        self.assertIsNotNone(rlgl_reply)
        self.assertEqual(vg.active_game(core), vg.GAME_RLGL)
        self.assertEqual(core.calls[-1][0], "vector_passage_sequence")

        mercy_reply = vg.process_voice_game_turn(core, "Mercy, that's too much")
        self.assertIsNotNone(mercy_reply)
        self.assertIn("Red light", mercy_reply)
        self.assertEqual(core.calls[-1][0], "vector_trigger_event")
        self.assertEqual(core.calls[-1][1]["event"], "mcb_release")

        # 6. Deeper or Brighter? (follow under tender_firm, flip under poetic_dramatic)
        core.cfg["director_temperament"] = "tender_firm"
        c_start = vg.process_voice_game_turn(core, "Let's play deeper or brighter")
        self.assertIsNotNone(c_start)
        self.assertEqual(vg.active_game(core), vg.GAME_CONTRAST)
        c_follow = vg.process_voice_game_turn(core, "Deeper")
        self.assertIsNotNone(c_follow)
        self.assertIn("Prostate Focus", c_follow)
        self.assertEqual(core.calls[-1], ("vector_set_bottom_focus", {"bottom_focus": "Prostate Focus"}))

        core.cfg["director_temperament"] = "poetic_dramatic"
        c_flip = vg.process_voice_game_turn(core, "Deeper")
        self.assertIsNotNone(c_flip)
        self.assertIn("Glans Focus", c_flip)
        self.assertEqual(core.calls[-1], ("vector_set_top_focus", {"top_focus": "Glans Focus"}))

        # 7. Hold Still (Composure) — starts tease, escalates on holding, eases on mercy
        comp_start = vg.process_voice_game_turn(core, "Start hold still")
        self.assertIsNotNone(comp_start)
        self.assertEqual(vg.active_game(core), vg.GAME_COMPOSURE)
        self.assertEqual(core.calls[-1][1]["event"], "mcb_tease")

        comp_hold = vg.process_voice_game_turn(core, "I'm steady, ready for more")
        self.assertIsNotNone(comp_hold)
        self.assertEqual(core.calls[-1][1]["event"], "mcb_throb")

        comp_mercy = vg.process_voice_game_turn(core, "Too much, mercy")
        self.assertIsNotNone(comp_mercy)
        self.assertEqual(core.calls[-1][1]["event"], "mcb_calm")

    def test_persona_presets_starters_snapshot_and_apply(self) -> None:
        import json
        import tempfile
        import persona_presets as pp
        import scenarios

        # Every built-in temperament and scenario has a matching starter PersonaPreset
        for t in temperament.TEMPERAMENTS:
            match = pp.find_matching_preset(temperament_key=t.key)
            self.assertIsNotNone(match, f"Missing persona preset for temperament {t.key}")
        for sc in scenarios.BUILTIN_SCENARIOS:
            match = pp.find_matching_preset(scenario_key=sc.key)
            self.assertIsNotNone(match, f"Missing persona preset for scenario {sc.key}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prof_path = root / "director_profile.json"
            pdir = root / "persona_presets"
            prof_path.write_text(json.dumps({
                "session_hardware": "Electrodes",
                "baseline_top_focus": "Top Sweep",
                "character_description": "Original custom character",
                "roleplay_description": "Original custom roleplay",
                "director_role": "Original director",
                "conversation_style": "Original style",
                "persistent_narrative_preferences": "Original prefs",
                "session_brief": "Original brief",
            }), encoding="utf-8")

            snap = pp.snapshot_profile_as_preset(prof_path, pdir, key="my_custom", label="My Custom")
            self.assertIsNotNone(snap)
            assert snap is not None
            self.assertEqual(snap.character_description, "Original custom character")

            # Applying a starter overwrites the 6 narrative fields while preserving hardware & baseline
            starter = pp.resolve_preset("clinical_curious", pdir)
            self.assertIsNotNone(starter)
            assert starter is not None
            updated = pp.apply_preset_to_profile_file(starter, prof_path)
            self.assertEqual(updated["session_hardware"], "Electrodes")
            self.assertEqual(updated["baseline_top_focus"], "Top Sweep")
            self.assertEqual(updated["active_persona_preset"], "clinical_curious")
            self.assertIn("researcher", updated["character_description"].lower())


if __name__ == "__main__":
    unittest.main()
