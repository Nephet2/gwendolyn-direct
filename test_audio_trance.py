"""Tests for analyse_audio_trance.py and audio_trance_conductor.py."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

_ROOT = Path(__file__).resolve().parent
for _p in (str(_ROOT / "patches"), str(_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import analyse_audio_trance as aat
import audio_trance_conductor as atc


class AudioTranceTests(unittest.TestCase):
    def test_extract_keywords_and_build_timeline_with_pauses(self):
        raw = [
            (2.0, 5.5, "Just listen to my voice and relax deeply."),
            (10.0, 14.0, "Sink deeper now, drop into the spiral."),
            (20.0, 24.0, "Hold right at the edge — you are denied."),
        ]
        doc = aat.build_trance_timeline("nikki_test.mp3", raw, 30.0)
        self.assertEqual(doc["segment_count"], 3)
        self.assertEqual(doc["cue_count"], 3)
        self.assertEqual(doc["cues"][0]["flash"], "SINK & MELT")
        self.assertEqual(doc["cues"][1]["flash"], "DROP DEEPER")
        self.assertEqual(doc["cues"][2]["act"], "act3")
        # Pause between 5.5 and 10.0 (4.5s), 14.0 and 20.0 (6.0s), 24.0 and 30.0 (6.0s)
        self.assertGreaterEqual(len(doc["pauses"]), 3)

    def test_speaking_detection_and_due_cue(self):
        doc = aat.build_trance_timeline(
            "demo.mp3",
            [(5.0, 9.0, "Drop deeper into trance."), (15.0, 18.0, "Good boy, obey.")],
            25.0,
        )
        self.assertTrue(atc.is_speaking_at(doc, 6.5))
        self.assertFalse(atc.is_speaking_at(doc, 12.0))  # quiet pause window
        cue = atc.due_cue_at(doc, 5.4)
        self.assertIsNotNone(cue)
        self.assertEqual(cue["flash"], "DROP DEEPER")

    def test_silent_conductor_suppresses_unprompted_only_during_speech(self):
        self.assertTrue(atc.should_suppress_voice("VECTOR-AUTO-0005", audio_speaking=True, silent_mode=True))
        self.assertTrue(atc.should_suppress_voice("CIVET-0010", audio_speaking=True, silent_mode=True))
        self.assertTrue(atc.should_suppress_voice("DUAL-GWENDOLYN-0002", audio_speaking=True, silent_mode=True))
        # Direct user-initiated replies still speak!
        self.assertFalse(atc.should_suppress_voice("TURN-0003", audio_speaking=True, silent_mode=True))
        # During pauses, unprompted narration is allowed again!
        self.assertFalse(atc.should_suppress_voice("VECTOR-AUTO-0005", audio_speaking=False, silent_mode=True))
        # When Silent Conductor is off, nothing is suppressed.
        self.assertFalse(atc.should_suppress_voice("VECTOR-AUTO-0005", audio_speaking=True, silent_mode=False))

    def test_load_trance_doc_from_cache_dir(self):
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            doc = aat.build_trance_timeline("sample.mp3", [(1.0, 3.0, "Sink deeper.")], 10.0)
            (cdir / "sample.trance.json").write_text(json.dumps(doc), encoding="utf-8")
            loaded = atc.load_trance_doc(r"D:\Audio\sample.mp3", cdir)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["segment_count"], 1)

    def test_synthesize_trance_funscript_tracks_acts_and_bounds(self):
        doc = aat.build_trance_timeline(
            "nikki.mp3",
            [(1.0, 5.0, "Relax and soften."), (15.0, 20.0, "Hold right on the edge, denied.")],
            30.0,
        )
        fs = aat.synthesize_trance_funscript(doc, [0.4] * 60 + [0.95] * 65, step_s=0.25)
        acts = fs["actions"]
        self.assertGreater(len(acts), 40)
        self.assertTrue(all(1 <= a["pos"] <= 99 for a in acts))
        early_span = max(a["pos"] for a in acts if a["at"] < 12000) - min(a["pos"] for a in acts if a["at"] < 12000)
        late_span = max(a["pos"] for a in acts if a["at"] >= 18000) - min(a["pos"] for a in acts if a["at"] >= 18000)
        self.assertGreaterEqual(early_span, 70)
        self.assertGreaterEqual(late_span, early_span)


if __name__ == "__main__":
    unittest.main()
