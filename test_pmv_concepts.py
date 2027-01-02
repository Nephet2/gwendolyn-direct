"""Tests for Full On exemplars, rotating Narration Seeds, Transparent Caption Overlay, and Binaural Bed."""
from pathlib import Path
import sys
import unittest

_PATCHES = str(Path(__file__).resolve().parent / "patches")
if _PATCHES not in sys.path:
    sys.path.insert(0, _PATCHES)

import authors_note
import binaural_bed
import caption_overlay


class FullOnAndNarrationSeedsTests(unittest.TestCase):
    def test_full_on_pack_loads_and_respects_voice_style_rules(self):
        data = authors_note.load_voice_exemplars(pack="full_on")
        self.assertEqual(data.get("pack"), "full_on")
        tiers = data.get("tiers") or {}
        self.assertTrue({"warm_up", "escalation", "denial_edge", "afterglow"}.issubset(tiers.keys()))
        forbidden = ("breathe", "stay still", "sit still", "remain still", "hold still", "don't move", "delicious", "exquisite")
        for t_name, t_obj in tiers.items():
            for temp_key, lines in (t_obj.get("exemplars") or {}).items():
                self.assertGreaterEqual(len(lines), 2, f"full_on.{t_name}.{temp_key}")
                for line in lines:
                    low = line.lower()
                    for phrase in forbidden:
                        self.assertNotIn(phrase, low, f"full_on.{t_name}.{temp_key} contained {phrase!r}: {line}")

    def test_narration_seed_cycles_command_question_reaction(self):
        seen = [authors_note.next_narration_seed_intent()[0] for _ in range(3)]
        self.assertEqual(set(seen), {"Command", "Teasing Question", "Sensory Reaction"})

    def test_voice_exemplar_block_includes_full_on_pack_and_seed_intent(self):
        msgs = [{"role": "user", "content": "I'm right on the edge!"}]
        blk = authors_note.voice_exemplar_block(
            msgs,
            {"voice_exemplars_mode": "dynamic", "voice_exemplars_pack": "full_on", "director_temperament": "composed_commanding"},
        )
        self.assertIn("Full On", blk)
        self.assertIn("[Narration Seed —", blk)
        self.assertIn("[Spoken Cadence Reference", blk)


class CaptionOverlayTests(unittest.TestCase):
    def test_load_and_pick_non_repeating_captions_for_both_packs(self):
        for pack in ("velvet", "full_on"):
            c1 = caption_overlay.pick_caption("civet_denial", pack=pack)
            c2 = caption_overlay.pick_caption("civet_denial", pack=pack)
            self.assertTrue(c1 and c2)
            self.assertNotEqual(c1, c2)

    def test_classify_voice_trigger(self):
        self.assertEqual(caption_overlay.classify_voice_trigger("CIVET-0010", "My denial circuit caught you!"), "civet_denial")
        self.assertEqual(caption_overlay.classify_voice_trigger("CIVET-0011", "Let's climb higher."), "civet_escalate")
        self.assertEqual(caption_overlay.classify_voice_trigger("EVENT-0003", "Watch closely."), "vector_event")
        self.assertEqual(caption_overlay.classify_voice_trigger("TURN-0004", "Ease back into afterglow."), "civet_deescalate")

    def test_flash_for_event_respects_opt_in_and_records_latest(self):
        self.assertIsNone(caption_overlay.flash_for_event("civet_denial", {"caption_overlay_enabled": False}, show_ui=False))
        res = caption_overlay.flash_for_event(
            "civet_denial",
            {"caption_overlay_enabled": True, "voice_exemplars_pack": "full_on"},
            show_ui=False,
        )
        self.assertIsNotNone(res)
        self.assertEqual(res["category"], "civet_denial")
        self.assertEqual(caption_overlay.latest_caption()["text"], res["text"])

    def test_flash_civet_transition_direct_hook_and_cooldown(self):
        caption_overlay._LAST_CIVET_FLASH_AT = 0.0
        cfg = {"caption_overlay_enabled": True, "voice_exemplars_pack": "full_on", "caption_overlay_civet_cooldown_s": 8.0}
        # Routine neutral is ignored
        self.assertIsNone(caption_overlay.flash_civet_transition("neutral", "", cfg, show_ui=False))
        # Direct denial fires immediately
        res = caption_overlay.flash_civet_transition("denial", "civhigh_trip", cfg, show_ui=False)
        self.assertIsNotNone(res)
        self.assertEqual(res["category"], "civet_denial")
        # Immediate repeat within 8 s cooldown is deduped
        self.assertIsNone(caption_overlay.flash_civet_transition("escalate", "", cfg, show_ui=False))
        # After cooldown reset, escalate fires
        caption_overlay._LAST_CIVET_FLASH_AT = 0.0
        res2 = caption_overlay.flash_civet_transition("escalate", "", cfg, show_ui=False)
        self.assertIsNotNone(res2)
        self.assertEqual(res2["category"], "civet_escalate")


class BinauralBedTests(unittest.TestCase):
    def test_tier_beat_frequencies(self):
        self.assertEqual(binaural_bed.beat_hz_for_tier("warm_up"), 10.0)
        self.assertEqual(binaural_bed.beat_hz_for_tier("escalation"), 7.5)
        self.assertEqual(binaural_bed.beat_hz_for_tier("denial_edge"), 5.5)
        self.assertEqual(binaural_bed.beat_hz_for_tier("afterglow"), 11.0)

    def test_render_block_produces_valid_stereo_waveform_and_glides_frequency(self):
        bed = binaural_bed.BinauralBed(carrier_hz=160.0, level_db=-24.0, sample_rate=24000)
        bed._running = True
        bed.set_tier("denial_edge")
        try:
            block = bed.render_block(1024)
        except ImportError:
            self.skipTest("numpy not installed in this test environment")
        self.assertEqual(block.shape, (1024, 2))
        self.assertLess(bed._cur_beat_hz, 10.0)
        self.assertGreater(bed._cur_gain, 0.0)
        self.assertLessEqual(float(abs(block).max()), 0.25)

    def test_sync_from_cfg_disabled_returns_false(self):
        self.assertFalse(binaural_bed.sync_from_cfg({"binaural_bed_enabled": False}, tier="denial_edge"))


if __name__ == "__main__":
    unittest.main()
