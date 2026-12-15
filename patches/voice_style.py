"""Her voice style from the 13 Dec 2026 taste test (Documents\\Gwendolyn-Taste-Test, rounds 1 and 2).

Round 2 winner (5/6 yes, no 'no'): warm tease + her own feelings, pet names, playful questions,
no body instructions, about 40-60 words. Added as the last system note on spoken phases only;
care, JSON, composer and the hold-still game are left alone. Switch off with
"voice_style_blend": false in the app config.json.
"""

VOICE_STYLE = (
    "VOICE STYLE (The user's tested preference; how you speak, not what you do):\n"
    "Be warm, amused and teasing, clearly enjoying yourself. Let him hear what you are feeling and enjoying, "
    "your own desire, not only your control. Use an affectionate pet name now and then (darling, my pet) and a "
    "playful question when it fits. Respond to what he actually said or what is actually happening.\n"
    "Do not instruct his body: no 'breathe', 'stay still', 'sit still', 'remain still', 'hold still' or 'don't move'. Avoid clipped one-line "
    "replies and cool, clinical description.\n"
    "Length: when this turn asks for a short line or a set format, keep to it. Otherwise two to four sentences, "
    "about 40 to 60 words; this takes precedence over any general instruction to be verbose.\n"
    "Facts, setting names, the direction of every change, care, and stop or pause requests are not affected by this style."
)

SPOKEN_PHASES = frozenset({
    'first-pass', 'post-tool', 'empty-response-retry', 'grounding-rewrite', 'noop-reroll', 'acknowledgement',
    'proactive', 'vector-rotation-line', 'vector-event-line', 'vector-narration', 'vector-autonomous-narration',
    'vector-pressure', 'signal-level-cue', 'signal-presence', 'signal-narration', 'overlay-wait',
})


def wants_style(core, tools, phase):
    return phase in SPOKEN_PHASES and not tools and (getattr(core, 'cfg', None) or {}).get('voice_style_blend', True) is not False


def install(gw, log=print):
    cls = gw.GwendolynCore
    original = cls.ollama_chat
    if getattr(original, '_voice_style', False):
        return

    def ollama_chat(self, messages, tools=None, phase='turn'):
        if wants_style(self, tools, phase):
            messages = [*messages, {'role': 'system', 'content': VOICE_STYLE}]
        return original(self, messages, tools, phase=phase)

    ollama_chat._voice_style = True
    cls.ollama_chat = ollama_chat
    log('PATCH voice_style installed: taste-test blend on spoken phases')
