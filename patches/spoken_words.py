"""Voice-only respellings (2026-12-04): words the small voice model garbles are respelled just before speech.

The on-screen text, her tools and the Vector texture names are unchanged; only gw.prepare_spoken_text's output
is touched, which both her normal replies and the voice runtime use. Add a word to RESPELL to fix another one."""
import re

RESPELL = {
    'roughest': 'ruffist',
    'smoothest': 'smoothist',
}
_PATTERN = re.compile(r'\b(' + '|'.join(map(re.escape, RESPELL)) + r')\b', re.I)


def respell(text):
    if not text:
        return text
    return _PATTERN.sub(lambda m: RESPELL[m.group(1).lower()], text)


def install(gw, log=None):
    original = gw.prepare_spoken_text
    if getattr(original, '_spoken_words', False):
        return

    def prepare_spoken_text(text, profile):
        return respell(original(text, profile))

    prepare_spoken_text._spoken_words = True
    gw.prepare_spoken_text = prepare_spoken_text
    if log:
        log('PATCH spoken_words installed')
