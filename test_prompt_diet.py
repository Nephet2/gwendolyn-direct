"""Tests for prompt_diet.py (spoken max_tokens cap, history windowing, compact foresight, KV-cache prefix)."""
import json
from pathlib import Path
import sys
import types
import unittest

_PATCHES = str(Path(__file__).resolve().parent / "patches")
if _PATCHES not in sys.path:
    sys.path.insert(0, _PATCHES)

import prompt_diet


def _fake_requests():
    posted = []

    class Session:
        def post(self, url, *args, **kwargs):
            posted.append((url, kwargs.get("json")))
            return types.SimpleNamespace(status_code=200)

    return types.SimpleNamespace(Session=Session), posted


def _fake_gw(requests_mod):
    calls = []

    class Core:
        def __init__(self, cfg=None):
            self.cfg = cfg or {}

        def ollama_chat(self, messages, tools=None, phase="turn"):
            calls.append((list(messages), tools, phase))
            sess = requests_mod.Session()
            sess.post("http://127.0.0.1:61468/v1/chat/completions", json={
                "model": "gwendolyn-gemma4-12b",
                "messages": messages,
                "max_tokens": 800,
            })
            return {"content": "ok"}

    return types.SimpleNamespace(GwendolynCore=Core), calls


class PromptDietTests(unittest.TestCase):
    def test_token_cap_spoken_vs_asked_vs_short_vs_tools_and_json(self):
        base = [{"role": "user", "content": "That feels intense."}]
        self.assertEqual(prompt_diet.token_cap_for("first-pass", base, None), 220)
        self.assertEqual(prompt_diet.token_cap_for("dual-voice-bounce", base, None), 160)
        asked = [{"role": "user", "content": "Give me a summary of tonight's plan."}]
        self.assertEqual(prompt_diet.token_cap_for("first-pass", asked, None), 360)
        # Never cap tools, care, or JSON/cue phases
        self.assertIsNone(prompt_diet.token_cap_for("first-pass", base, [{"type": "function"}]))
        self.assertIsNone(prompt_diet.token_cap_for("signal-level-cue", base, None))
        self.assertIsNone(prompt_diet.token_cap_for("care", base, None))

    def test_trim_messages_preserves_static_top_and_trailing_notes(self):
        msgs = [{"role": "system", "content": "STATIC_TOP_SYSTEM"}]
        for i in range(15):
            msgs.append({"role": "user", "content": f"user {i}"})
            msgs.append({"role": "assistant", "content": f"assistant {i}"})
        msgs.append({"role": "system", "content": "TRAILING_VOICE_STYLE"})

        trimmed = prompt_diet.trim_messages(msgs, max_history=14)
        self.assertEqual(trimmed[0]["content"], "STATIC_TOP_SYSTEM")
        self.assertEqual(trimmed[-1]["content"], "TRAILING_VOICE_STYLE")
        dialogue = [m for m in trimmed if m["role"] in ("user", "assistant")]
        self.assertEqual(len(dialogue), 14)
        self.assertEqual(dialogue[0]["content"], "user 8")
        self.assertEqual(dialogue[-1]["content"], "assistant 14")

    def test_compact_foresight_shrinks_json_and_preserves_quotes(self):
        raw_json = json.dumps({
            "windows": [
                {"in_seconds": 3.7, "start_seconds": 2328, "end_seconds": 2332, "text": 'Soft whisper: "Good boy" and "watch, listen, obey."'},
                {"in_seconds": 7.7, "start_seconds": 2332, "end_seconds": 2336, "text": 'Voice says "Can\'t build."'},
                {"in_seconds": 11.7, "start_seconds": 2336, "end_seconds": 2340, "text": 'Voice says "Drift for me."'},
                {"in_seconds": 15.7, "start_seconds": 2340, "end_seconds": 2344, "text": 'Fourth window.'},
            ],
            "scenes": [
                {"in_seconds": 0, "start_seconds": 2280, "end_seconds": 2340, "text": "Current scene.", "in_progress": True},
                {"in_seconds": 15.7, "start_seconds": 2340, "end_seconds": 2400, "text": "Upcoming soothing scene.", "in_progress": False},
            ],
        })
        content = "Hello\n\nCOMING UP NEXT IN THE VIDEO (not on screen yet):\n" + raw_json
        compacted = prompt_diet.compact_foresight_text(content)
        self.assertLess(len(compacted), len(content))
        self.assertIn('"Good boy"', compacted)
        self.assertIn('"Drift for me."', compacted)
        self.assertIn("Upcoming soothing scene.", compacted)
        self.assertNotIn("start_seconds", compacted)

    def test_install_caps_payload_and_respects_opt_out(self):
        req, posted = _fake_requests()
        gw, _ = _fake_gw(req)
        prompt_diet.install(gw, log=lambda *_: None, requests_module=req)

        core = gw.GwendolynCore({})
        core.ollama_chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "Hi"}], None, phase="first-pass")
        self.assertEqual(posted[-1][1]["max_tokens"], 220)

        # Tool calls remain uncapped (800)
        core.ollama_chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "Hi"}], [{"type": "function"}], phase="first-pass")
        self.assertEqual(posted[-1][1]["max_tokens"], 800)

        # Opt-out disables capping
        core_off = gw.GwendolynCore({"prompt_diet_enabled": False})
        core_off.ollama_chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "Hi"}], None, phase="first-pass")
        self.assertEqual(posted[-1][1]["max_tokens"], 800)

    def test_apply_token_cap_never_raises_existing_tighter_cap(self):
        out = prompt_diet.apply_token_cap({"max_tokens": 120, "messages": []}, 220)
        self.assertEqual(out["max_tokens"], 120)


if __name__ == "__main__":
    unittest.main()
