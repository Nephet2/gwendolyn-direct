"""Unit tests for LLM backend presets, official text-only mode, and post-closure guard."""
from __future__ import annotations

import threading
import unittest

import gwendolyn_direct as gw
from llm_presets import (
    active_base_url,
    active_model_name,
    apply_llm_settings,
    detect_loaded_models,
    detect_preset_label,
    parse_models_payload,
)


class LLMPresetsTests(unittest.TestCase):
    def test_detect_and_apply_presets(self) -> None:
        cfg = {"llm_backend": "openai", "openai_base": "http://127.0.0.1:1234/v1", "openai_model": "qwen3.5-9b"}
        self.assertEqual(detect_preset_label(cfg), "LM Studio (local :1234)")

        apply_llm_settings(cfg, preset_label="Ollama (local :11434)", model="gemma4:12b")
        self.assertEqual(cfg["llm_backend"], "ollama")
        self.assertEqual(active_base_url(cfg), "http://127.0.0.1:11434")
        self.assertEqual(active_model_name(cfg), "gemma4:12b")
        self.assertEqual(detect_preset_label(cfg), "Ollama (local :11434)")

        apply_llm_settings(cfg, preset_label="LM Studio (local :1234)", model="qwen3.5-9b")
        self.assertEqual(cfg["llm_backend"], "openai")
        self.assertEqual(active_base_url(cfg), "http://127.0.0.1:1234/v1")
        self.assertEqual(active_model_name(cfg), "qwen3.5-9b")

    def test_parse_and_detect_loaded_models(self) -> None:
        self.assertEqual(
            parse_models_payload("openai", {"data": [{"id": "qwen3.5-9b"}, {"id": "gemma-4-12b"}]}),
            ["qwen3.5-9b", "gemma-4-12b"],
        )
        self.assertEqual(
            parse_models_payload("ollama", {"models": [{"name": "qwen3:14b"}]}),
            ["qwen3:14b"],
        )

        class _Resp:
            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "qwen3.5-9b"}]}

        class _Sess:
            def __init__(self):
                self.urls = []

            def get(self, url, timeout=2.5):
                self.urls.append(url)
                return _Resp()

        sess = _Sess()
        models = detect_loaded_models(
            {"llm_backend": "openai", "openai_base": "http://127.0.0.1:1234/v1"},
            sess,
        )
        self.assertEqual(models, ["qwen3.5-9b"])
        self.assertEqual(sess.urls, ["http://127.0.0.1:1234/v1/models"])


class TextOnlyModeTests(unittest.TestCase):
    def test_text_only_skips_tts_and_runs_post_actions(self) -> None:
        class _FailTTS:
            def backend(self):
                raise AssertionError("TTS backend must not be called in text-only mode")

            def healthy(self, timeout=0.5):
                raise AssertionError("TTS health must not be called in text-only mode")

        class _Conductor:
            def __init__(self):
                self.acked = []

            def acknowledge(self, text, receipt):
                self.acked.append((text, receipt))

        core = object.__new__(gw.GwendolynCore)
        core.cfg = {"tts_enabled": False}
        core.tts = _FailTTS()
        core.conductor = _Conductor()
        core.stop_audio = threading.Event()
        core.stt_ready = threading.Event()
        core.stt_ready.set()
        core.last_conversation_activity_at = 0.0
        executed = []
        states = []
        core.current_voice_generation = lambda: 7
        core._execute_announced_signal_action = lambda vid, gen, act: executed.append((vid, gen, act))
        core.set_state = states.append

        self.assertFalse(core.tts_enabled())
        self.assertFalse(core.wait_for_active_tts())

        core._speak_now(
            "Hello Stephen.",
            gw.Timings(),
            "TURN-1",
            7,
            announcement_receipt=3,
            post_signal_action={"tool": "vector_set_texture"},
        )
        self.assertEqual(executed, [("TURN-1", 7, {"tool": "vector_set_texture"})])
        self.assertEqual(core.conductor.acked, [("Hello Stephen.", 3)])
        self.assertEqual(states, ["READY"])


if __name__ == "__main__":
    unittest.main()
