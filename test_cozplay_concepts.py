"""Tests for Cozplay-inspired dynamic steering in authors_note.py and TTS hygiene in speech_text.py."""
import sys
from pathlib import Path
import types
import unittest

_PATCHES = str(Path(__file__).resolve().parent / "patches")
if _PATCHES not in sys.path:
    sys.path.insert(0, _PATCHES)

import authors_note
import speech_text


def _fake_gw():
    calls = []

    class Core:
        def __init__(self, cfg=None):
            self.cfg = cfg or {}

        def ollama_chat(self, messages, tools=None, phase="first-pass"):
            calls.append((list(messages), tools, phase))
            return {"content": "ok"}

    return types.SimpleNamespace(GwendolynCore=Core), calls


class HeatExamplesTests(unittest.TestCase):
    def test_calm_turns_inject_no_heat_examples(self):
        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "Evening, Gwendolyn. Ready to settle in?"},
            {"role": "assistant", "content": "Lovely to have you here tonight."},
            {"role": "user", "content": "The tea is warm and the room is quiet."},
        ]
        self.assertEqual(authors_note.detect_scene_heat(msgs), "calm")

    def test_heated_user_turn_triggers_heat(self):
        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "I'm getting so close to the edge right now."},
        ]
        self.assertEqual(authors_note.detect_scene_heat(msgs), "heated")

    def test_heat_examples_respect_voice_style_rules(self):
        forbidden = ("breathe", "stay still", "sit still", "remain still", "hold still", "don't move")
        for key, pair in authors_note.HEAT_VOICE_EXAMPLES.items():
            joined = " ".join(pair).lower()
            for phrase in forbidden:
                self.assertNotIn(phrase, joined, f"{key} example contained forbidden phrase {phrase!r}")

    def test_temperament_specific_examples_selected(self):
        note = authors_note.heat_examples_note("playful_witty")
        self.assertIn("Spoken Cadence Reference", note)
        self.assertIn(authors_note.HEAT_VOICE_EXAMPLES["playful_witty"][0], note)


class AntiFoldingTests(unittest.TestCase):
    def test_in_character_pleading_triggers_hold_frame(self):
        msgs = [{"role": "user", "content": "Please let me finish, come on!"}]
        self.assertTrue(authors_note.detect_pushback(msgs))

    def test_dont_stop_is_in_character_not_real_stop(self):
        msgs = [{"role": "user", "content": "Oh god, don't stop!"}]
        self.assertTrue(authors_note.detect_pushback(msgs))

    def test_real_stop_and_pause_never_trigger_hold_frame(self):
        for text in (
            "Please stop now.",
            "Pause for a second please.",
            "Red, stop the session.",
            "Back to normal please.",
            "Exit roleplay.",
        ):
            self.assertFalse(authors_note.detect_pushback([{"role": "user", "content": text}]), text)


class AntiRutTests(unittest.TestCase):
    def test_varied_assistant_turns_do_not_trigger(self):
        msgs = [
            {"role": "assistant", "content": "Welcome back to the salon, darling."},
            {"role": "user", "content": "Good to be here."},
            {"role": "assistant", "content": "Let's warm things up slowly and see how you answer."},
        ]
        self.assertEqual(authors_note.detect_cadence_rut(msgs), "")

    def test_repeated_opening_triggers_cadence_pivot(self):
        msgs = [
            {"role": "assistant", "content": "Oh darling, I can see you settling into that rhythm."},
            {"role": "user", "content": "Mmm."},
            {"role": "assistant", "content": "Oh darling, your shoulders dropped right on cue."},
        ]
        pivot = authors_note.detect_cadence_rut(msgs)
        self.assertIn("[Cadence Pivot]", pivot)
        self.assertIn("oh darling", pivot)

    def test_retry_phase_triggers_cadence_pivot(self):
        pivot = authors_note.detect_cadence_rut([], phase="empty-response-retry")
        self.assertIn("[Cadence Pivot]", pivot)


class AuthorsNoteInstallTests(unittest.TestCase):
    def test_spoken_phase_gets_dynamic_cues_at_depth_2_and_skips_json_or_tools(self):
        gw, calls = _fake_gw()
        authors_note.install(gw, log=lambda *_: None)
        core = gw.GwendolynCore({
            "authors_note_enabled": False,
            "twist_intensity": "Off",
            "director_temperament": "composed_commanding",
        })
        msgs = [
            {"role": "system", "content": "STATIC_TOP_PROMPT"},
            {"role": "assistant", "content": "Right there, I saw that twitch."},
            {"role": "user", "content": "Please let me edge closer!"},
            {"role": "assistant", "content": "Right there, you felt the circuit catch you."},
            {"role": "user", "content": "Please let me cum, come on!"},
        ]

        core.ollama_chat(msgs, tools=None, phase="first-pass")
        sent = calls[-1][0]
        # Top system prompt remains untouched for KV-cache prefix reuse.
        self.assertEqual(sent[0]["content"], "STATIC_TOP_PROMPT")
        injected = "\n".join(m["content"] for m in sent[1:] if m["role"] == "system")
        self.assertIn("[Spoken Cadence Reference", injected)
        self.assertIn("[Hold Frame]", injected)
        self.assertIn("[Cadence Pivot]", injected)

        # Tool calls and JSON/care phases must NOT receive spoken cadence cues.
        core.ollama_chat(msgs, tools=[{"type": "function"}], phase="first-pass")
        sent_tools = "\n".join(m["content"] for m in calls[-1][0][1:] if m["role"] == "system")
        self.assertNotIn("[Spoken Cadence Reference", sent_tools)
        self.assertNotIn("[Hold Frame]", sent_tools)
        self.assertNotIn("[Cadence Pivot]", sent_tools)

        core.ollama_chat(msgs, tools=None, phase="signal-level-cue")
        sent_cue = "\n".join(m["content"] for m in calls[-1][0][1:] if m["role"] == "system")
        self.assertNotIn("[Spoken Cadence Reference", sent_cue)
        self.assertNotIn("[Hold Frame]", sent_cue)
        self.assertNotIn("[Cadence Pivot]", sent_cue)


class SpeechTextHygieneTests(unittest.TestCase):
    def test_strips_tags_stage_directions_and_preserves_emphasis_and_ranges(self):
        raw = (
            "<thought>internal check</thought>"
            "[voice: warm, playful] *smiles softly* Oh, **darling** — "
            "hold it for 10\u201320 seconds, I *really* mean it...... [civet: denial]"
        )
        cleaned = speech_text.for_speech(raw)
        self.assertEqual(cleaned, "Oh, darling, hold it for 10 to 20 seconds, I really mean it...")

    def test_preserves_ordinary_dialogue(self):
        raw = "Right there, my pet — tell me how that feels."
        self.assertEqual(speech_text.for_speech(raw), "Right there, my pet, tell me how that feels.")


class VoiceExemplarsAndBounceTests(unittest.TestCase):
    def test_json_exemplars_respect_voice_style_and_anti_slop_rules(self):
        data = authors_note.load_voice_exemplars()
        tiers = data.get("tiers") or {}
        self.assertTrue({"warm_up", "escalation", "denial_edge", "afterglow"}.issubset(tiers.keys()))
        forbidden = (
            "breathe", "stay still", "sit still", "remain still", "hold still",
            "don't move", "delicious", "exquisite", "symphony",
        )
        for t_name, t_obj in tiers.items():
            for temp_key, lines in (t_obj.get("exemplars") or {}).items():
                self.assertGreaterEqual(len(lines), 2, f"{t_name}.{temp_key} needs at least 2 exemplars")
                for line in lines:
                    low = line.lower()
                    self.assertFalse(low.startswith("such "), f"{t_name}.{temp_key} starts with 'Such ': {line}")
                    for phrase in forbidden:
                        self.assertNotIn(phrase, low, f"{t_name}.{temp_key} contained {phrase!r}: {line}")

    def test_heat_tier_classification(self):
        self.assertEqual(
            authors_note.detect_heat_tier([{"role": "user", "content": "Evening, ready to start?"}]),
            "warm_up",
        )
        self.assertEqual(
            authors_note.detect_heat_tier([{"role": "user", "content": "Yes, Mistress, push it deeper."}]),
            "escalation",
        )
        self.assertEqual(
            authors_note.detect_heat_tier([{"role": "user", "content": "I'm right on the edge!"}]),
            "denial_edge",
        )
        self.assertEqual(
            authors_note.detect_heat_tier([{"role": "user", "content": "That was a fantastic test, we'll finish there."}]),
            "afterglow",
        )

    def test_exemplar_modes_dynamic_always_and_off(self):
        calm = [{"role": "user", "content": "Good evening, ready to begin?"}]
        self.assertEqual(authors_note.voice_exemplar_block(calm, {"voice_exemplars_mode": "dynamic"}), "")
        always_blk = authors_note.voice_exemplar_block(calm, {"voice_exemplars_mode": "always"})
        self.assertIn("[Dramatic Beat — Warm-Up", always_blk)
        self.assertIn("[Spoken Cadence Reference", always_blk)
        heated = [{"role": "user", "content": "I'm so close to the edge!"}]
        self.assertEqual(authors_note.voice_exemplar_block(heated, {"voice_exemplars_mode": "off"}), "")

    def test_beat_rotation_avoids_immediate_repeat(self):
        _, beat1, _ = authors_note.pick_exemplars_and_beat("denial_edge", "composed_commanding", count=2)
        _, beat2, _ = authors_note.pick_exemplars_and_beat("denial_edge", "composed_commanding", count=2)
        self.assertTrue(beat1 and beat2)
        self.assertNotEqual(beat1, beat2)

    def test_bounce_steering_guards_recent_openers_and_adds_heat_cadence(self):
        recent = [
            "Such eager compliance makes for lovely lessons.",
            "You heard her, Stephen. Both of us can tell.",
            "Look how quickly he answers.",
        ]
        note = authors_note.bounce_steering_note(
            {"director_temperament": "composed_commanding"},
            recent,
            lead_text="You're skating right along the edge now, darling.",
        )
        self.assertIn("[Bounce Anti-Rut]", note)
        self.assertIn("'such'", note)
        self.assertIn("'you heard'", note)
        self.assertIn("'look how'", note)
        self.assertIn("[Spoken Cadence Reference", note)

    def test_custom_exemplars_json_hot_reloads(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "voice_exemplars.json"
            p.write_text(json.dumps({
                "version": 1,
                "tiers": {
                    "denial_edge": {
                        "label": "Custom Edge",
                        "beats": ["Custom beat one."],
                        "exemplars": {"default": ["Custom line alpha.", "Custom line beta."]},
                    }
                },
            }), encoding="utf-8")
            label, beat, lines = authors_note.pick_exemplars_and_beat("denial_edge", root=Path(td), count=1)
            self.assertEqual(label, "Custom Edge")
            self.assertEqual(beat, "Custom beat one.")
            self.assertIn(lines[0], ("Custom line alpha.", "Custom line beta."))


if __name__ == "__main__":
    unittest.main()
