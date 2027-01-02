"""Conservative punctuation and markup cleanup for the speech copy of a reply."""
import re

# Leaked control/stage tags like [voice: soft], [civet: denial], [Cadence Pivot], etc.
_BRACKET_TAG_RE = re.compile(
    r"\[(?:voice|civet|coyote_(?:preset|scene|harmony|texture|event|am|fm)|tone|mood|cue|pause|beat|stage|action|sfx|author'?s note|"
    r"narrative pov|temporary personality drift|active lore|hold frame|cadence pivot|"
    r"spoken cadence reference)\b[^\]]*\]",
    re.I,
)
# Stray XML/HTML-like reasoning or formatting tags (e.g. <thought>...</thought>, <i>)
_THOUGHT_BLOCK_RE = re.compile(r"<(?:thought|thinking|reasoning|analysis)\b[^>]*>.*?</(?:thought|thinking|reasoning|analysis)>", re.I | re.S)
_XML_TAG_RE = re.compile(r"</?[a-z][a-z0-9_-]{0,24}(?:\s+[^>]*)?>", re.I)
# Standalone asterisk stage directions (*smiles softly*, *leans in*, *chuckles*, *soft laugh*)
_STAGE_ACTION_RE = re.compile(
    r"\*(?:(?:softly|gently|quietly|slowly|warmly|wryly|playfully|slyly|lightly|faintly)\s+)?"
    r"(?:smiles?|smiling|grins?|grinning|laughs?|laughing|chuckles?|chuckling|giggles?|giggling|"
    r"sighs?|sighing|whispers?|whispering|murmurs?|murmuring|leans?|leaning|tilts?|tilting|"
    r"smirks?|smirking|winks?|winking|nods?|nodding|pauses?|pausing|hums?|humming|purrs?|purring|"
    r"soft\s+laugh|quiet\s+laugh|warm\s+smile|sly\s+smile|beat|pause)\b[^*]{0,60}\*",
    re.I,
)
# Markdown bold/italic emphasis wrappers -> keep the spoken word(s)
_MD_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*")
_MD_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+?)\*(?!\*)")


def for_speech(text):
    text = str(text or "")
    text = _THOUGHT_BLOCK_RE.sub(" ", text)
    text = _XML_TAG_RE.sub(" ", text)
    text = _BRACKET_TAG_RE.sub(" ", text)
    text = _STAGE_ACTION_RE.sub(" ", text)
    text = _MD_BOLD_RE.sub(r"\1", text)
    text = _MD_ITALIC_RE.sub(r"\1", text)
    # An en dash between numbers usually denotes a range, not an interruption.
    text = re.sub(r"(?<=\d)\s*\u2013\s*(?=\d)", " to ", text)
    text = re.sub(r"\s*(?:[\u2014\u2013]|-{2,})\s*", ", ", text)
    text = re.sub(r"\s+-\s+", ", ", text)
    text = re.sub(r"\.{4,}", "...", text)
    text = re.sub(r"([.!?,;:])\s*,\s*", r"\1 ", text)
    text = re.sub(r",\s*([.!?,;:])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = text.strip(" ,")
    # If a reply was hard-clipped mid-sentence by max_tokens, trim back to the last complete sentence.
    if len(text) >= 40 and text[-1] not in ".!?\u2026\"'\u201d\u2019":
        m = list(re.finditer(r"[.!?][\"'\u201d\u2019]?(?:\s+|$)", text))
        if m:
            trimmed = text[: m[-1].end()].strip()
            if len(trimmed) >= 15:
                text = trimmed
    return text
