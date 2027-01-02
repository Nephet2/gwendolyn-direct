"""Unit tests for coyote_conductor.py (auto-detection, KV-cache-safe context, silent tag execution)."""
from __future__ import annotations

import types
import unittest

try:
    import coyote_conductor
except ImportError:
    from patches import coyote_conductor  # type: ignore


class CoyoteConductorTests(unittest.TestCase):
    def test_extract_and_apply_tags_strips_speech_and_posts_commands(self):
        posted = []

        class FakeCore:
            def vector_post(self, path, payload):
                posted.append((path, payload))
                return {"ok": True}

        core = FakeCore()
        reply = (
            "Let's warm you up slowly. [coyote_preset: Warm Induction] "
            "Feel that flutter build on B. [coyote_am: b, flutter] [coyote_event: denial_drop]"
        )
        cleaned, applied = coyote_conductor.extract_and_apply_tags(core, reply, log=lambda *_: None)
        self.assertNotIn("[coyote_", cleaned)
        self.assertEqual(len(applied), 3)
        self.assertEqual(posted[0], ("/v1/preset", {"preset": "Warm Induction"}))
        self.assertEqual(posted[1], ("/v1/channel/b", {"am_type": "flutter"}))
        self.assertEqual(posted[2], ("/v1/events/trigger", {"event": "denial_drop"}))

    def test_install_injects_trailing_context_only_when_coyote_backend_active(self):
        seen_msgs = []
        coyote_conductor._LAST_CACHE.update({"ts": 0.0, "state": None})

        class FakeCore:
            def __init__(self, backend):
                self.last_live_state = {
                    "backend": backend,
                    "coyote": {"running": True, "preset": "Rough Thump", "scene": "Tease & Thump", "harmony": "opposite", "texture": "thump"},
                }

            def ollama_chat(self, messages, tools=None, phase=""):
                seen_msgs.append(list(messages))
                return {"content": "ok"}

            def _publish_reply(self, text):
                return text

            def vector_post(self, path, payload):
                return {"ok": True}

        gw = types.SimpleNamespace(GwendolynCore=FakeCore)
        coyote_conductor.install(gw, log=lambda *_: None)

        # Coyote backend active -> trailing system note appended, messages[0] untouched
        c_coy = FakeCore("coyote_v3")
        c_coy.ollama_chat([{"role": "system", "content": "STATIC_TOP"}, {"role": "user", "content": "Hi"}], phase="first-pass")
        self.assertEqual(seen_msgs[-1][0]["content"], "STATIC_TOP")
        self.assertIn("COYOTE 3.0 LIVE STATE", seen_msgs[-1][-1]["content"])

        # Restim backend -> zero injection
        coyote_conductor._LAST_CACHE.update({"ts": 0.0, "state": None})
        c_res = FakeCore("restim")
        c_res.ollama_chat([{"role": "system", "content": "STATIC_TOP"}, {"role": "user", "content": "Hi"}], phase="first-pass")
        self.assertEqual(len(seen_msgs[-1]), 2)


if __name__ == "__main__":
    unittest.main()
