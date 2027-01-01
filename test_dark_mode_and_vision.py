"""Tests for dark_mode.py and video_vision.py (MPC-HC parser, timeline loader, evidence formatting)."""
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

_PATCHES = str(Path(__file__).resolve().parent / "patches")
if _PATCHES not in sys.path:
    sys.path.insert(0, _PATCHES)

import dark_mode
import video_vision


class VideoVisionTests(unittest.TestCase):
    def test_parse_mpchc_variables_html(self):
        sample = (
            '<html><body>'
            '<p id="filepath">D:\\Videos\\Demo Clip.mp4</p>'
            '<p id="state">2</p>'
            '<p id="position">124500</p>'
            '<p id="duration">600000</p>'
            '</body></html>'
        )
        parsed = video_vision.parse_mpchc_variables(sample)
        self.assertTrue(parsed["connected"])
        self.assertEqual(parsed["state"], "playing")
        self.assertAlmostEqual(parsed["position_seconds"], 124.5)
        self.assertAlmostEqual(parsed["duration_seconds"], 600.0)
        self.assertEqual(parsed["filepath"], r"D:\Videos\Demo Clip.mp4")

    def test_load_timeline_from_flat_vision_json_and_format_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            (cdir / "Demo Clip.vision.json").write_text(json.dumps({
                "schema_version": 1,
                "windows": [
                    {"start": 0, "end": 4, "text": "Opening title card over dark blue lights."},
                    {"start": 4, "end": 8, "text": "A woman in a red dress walks toward the camera."},
                    {"start": 8, "end": 12, "text": "She smiles and leans closer under warm studio lighting."},
                ],
            }), encoding="utf-8")

            wins = video_vision.load_timeline_for_video(r"D:\Videos\Demo Clip.mp4", cdir)
            self.assertEqual(len(wins), 3)

            ev = video_vision.format_evidence(wins, 5.0)
            self.assertIn("ON SCREEN RIGHT NOW (MPC-HC @ 5s)", ev)
            self.assertIn("red dress", ev)
            self.assertIn("COMING UP NEXT IN THE VIDEO", ev)
            self.assertIn("+3s: She smiles", ev)

    def test_install_skips_when_disabled_or_tools(self):
        calls = []

        class Core:
            def __init__(self, cfg):
                self.cfg = cfg

            def ollama_chat(self, messages, tools=None, phase="turn"):
                calls.append(messages)
                return {"content": "ok"}

        gw = types.SimpleNamespace(GwendolynCore=Core)
        video_vision.install(gw, log=lambda *_: None)
        base = [{"role": "user", "content": "Hello"}]
        Core({"video_vision_enabled": False}).ollama_chat(base, None, phase="first-pass")
        self.assertEqual(calls[-1], base)


class DarkModeTests(unittest.TestCase):
    def test_palette_contains_required_slate_keys(self):
        for key in ("bg", "surface", "input_bg", "fg", "accent", "button_bg"):
            self.assertIn(key, dark_mode.PALETTE)
            self.assertTrue(dark_mode.PALETTE[key].startswith("#"))

    def test_apply_dark_mode_handles_none_gracefully(self):
        self.assertFalse(dark_mode.apply_dark_mode(None))


if __name__ == "__main__":
    unittest.main()
