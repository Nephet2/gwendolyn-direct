"""care_notes (2026-12-08): what he tells her about his life, kept for the next session.

The continuity store drops "today / tonight / feeling" sentences on purpose; these are exactly what a person who
cares asks about later ("You said work was brutal. Better now?"). One shared file for both modes (he is one
person). Notes expire after 21 days, are used at most twice and never in two sessions running, and "forget that"
removes them. Rule-based capture; no model call. Design: Gwendolyn-Turn-AB/docs/2026-12-08-care-advisor-design.md.
Never logs note text.
"""
import json
import re
import threading
import time
import uuid
from pathlib import Path

STORE_PATH = Path(__file__).resolve().parent / 'session_features' / 'care' / 'life_notes.json'
EXPIRE_SECONDS = 21 * 86400.0
MAX_USES = 2
MAX_CHARS = 200
MIN_AGE = 6 * 3600.0   # final review I5: a restart an hour later is not the next session

_FIRST_PERSON = re.compile(r"^(?:(?:well|so|actually|oh|mm+|yeah|honestly)[,.!]?\s+)*(?:i|i'm|i’m|i've|i’ve|i'd|i’d|my|we|we're|we’re|we've|we’ve)\b", re.I)
_LIFE = (r"work|job|boss|office|shift|interview|meeting|deadline|mum|mom|dad|mother|father|family|wife|husband|"
         r"partner|girlfriend|boyfriend|kids?|son|daughter|brother|sister|friends?|doctor|hospital|dentist|"
         r"holiday|weekend|birthday|money|bills|car|house|flat|move|moving|exam|course|gym|run|knee|back|head")
_STATE = (r"tired|shattered|exhausted|knackered|wiped|stressed|stressful|rough|brutal|awful|happy|sad|"
          r"down|low|ill|sick|poorly|worried|nervous|anxious|excited|lonely|busy|hectic|fed up|hurt|aching|sore|"
          r"in hospital")
_LIFE_WORD = re.compile(rf"\b(?:{_LIFE})\b", re.I)
_LIFE_START = re.compile(rf"^(?:{_LIFE})\b", re.I)
_QUALIFIES = re.compile(rf"\b(?:{_LIFE})\b|\b(?:{_STATE})\b", re.I)
_SESSION_CORE = re.compile(r"\b(?:signal|intensity|level|texture|carrier|volume|vector|output|prostate|primary|stroke|"
                           r"session|lane|tempo|frequency|pulse|vibration|civet|pawprints|handy|gwendolyn|natasha)\b", re.I)
_SECOND_PERSON = re.compile(r"\b(?:you|your|you're|you’re)\b", re.I)
_SESSION = re.compile(r"\b(?:signal|intensity|level|texture|carrier|volume|vector|output|prostate|primary|stroke|"
                      r"session|lane|tempo|frequency|pulse|vibration|civet|pawprints|handy|you|your|you're|you’re|"
                      r"gwendolyn|natasha)\b", re.I)
_PREFERENCE = re.compile(r"\b(?:i (?:prefer|like|love|enjoy|dislike|hate)|i don['’]?t like)\b", re.I)
_FORGET = re.compile(r"^(?:(?:please|can you|could you|gwendolyn|actually|oh|ok|okay|no|um|hmm|and)[,\s]+)*forget\s+(?:that|it|this|what i (?:said|told you)"
                     r"(?:\s+about\s+(?P<topic>.+?))?)[.!\s]*$", re.I)


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", str(text or '')) if s.strip()]


def capture(text):
    """His first sentence about his life, day or feelings (<= MAX_CHARS), or None."""
    for sentence in _sentences(text):
        if '?' in sentence or _SESSION_CORE.search(sentence) or _PREFERENCE.search(sentence):
            continue
        has_life = bool(_LIFE_WORD.search(sentence))
        if _SECOND_PERSON.search(sentence) and not has_life:
            continue
        if not (_FIRST_PERSON.match(sentence) or _LIFE_START.match(sentence)):
            continue
        if _QUALIFIES.search(sentence):
            return sentence[:MAX_CHARS]
    return None


def forget_request(text):
    """'' for a bare "forget that", the topic words for "forget what I said about X", else None."""
    for sentence in _sentences(text):
        match = _FORGET.match(sentence)
        if match:
            return (match.group('topic') or '').strip(' .!').lower()
    return None


class NoteStore:
    def __init__(self, path=STORE_PATH):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.session = 0
        self.notes = []
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('notes'), list):
                self.session = int(data.get('session') or 0)
                self.notes = [n for n in data['notes'] if isinstance(n, dict) and isinstance(n.get('text'), str)]
        except (OSError, ValueError, TypeError):
            pass

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + '.' + uuid.uuid4().hex + '.tmp')
        temp.write_text(json.dumps({'version': 1, 'session': self.session, 'notes': self.notes},
                                   indent=2, ensure_ascii=False), encoding='utf-8')
        temp.replace(self.path)

    def _expire(self, now):
        kept = [n for n in self.notes if now - float(n.get('at') or 0.0) <= EXPIRE_SECONDS]
        changed = len(kept) != len(self.notes)
        self.notes = kept
        return changed

    def begin_session(self):
        with self.lock:
            self.session += 1
            try:
                self._save()
            except OSError:
                pass
            return self.session

    def add(self, text, kind, mode, now=None):
        now = time.time() if now is None else float(now)
        with self.lock:
            self._expire(now)
            self.notes.append({'id': uuid.uuid4().hex[:12], 'text': str(text)[:MAX_CHARS], 'kind': kind,
                               'mode': mode, 'at': now, 'used': 0, 'last_session': None,
                               'added_session': self.session})
            self._save()

    def pick(self, now=None):
        """The newest note still usable this session, or None. Saves when notes expired."""
        now = time.time() if now is None else float(now)
        with self.lock:
            if self._expire(now):
                try:
                    self._save()
                except OSError:
                    pass
            usable = [n for n in self.notes if int(n.get('used') or 0) < MAX_USES
                      and n.get('last_session') not in (self.session, self.session - 1)
                      and n.get('added_session') != self.session
                      and now - float(n.get('at') or 0.0) >= MIN_AGE]
            return dict(max(usable, key=lambda n: float(n.get('at') or 0.0))) if usable else None

    def mark_used(self, note_id):
        with self.lock:
            for n in self.notes:
                if n.get('id') == note_id:
                    n['used'] = int(n.get('used') or 0) + 1
                    n['last_session'] = self.session
            self._save()

    def forget(self, topic, now=None):
        """Remove notes containing every topic word; a bare '' removes the newest note added or used this session."""
        now = time.time() if now is None else float(now)
        with self.lock:
            self._expire(now)
            if topic:
                words = [w for w in re.findall(r"[a-z']+", topic.lower()) if w not in ('my', 'the', 'a', 'an', 'about')]
                if not words:
                    return 0
                gone = [n for n in self.notes if all(w in n['text'].lower() for w in words)]
            else:
                mine = [n for n in self.notes if self.session in (n.get('added_session'), n.get('last_session'))]
                gone = [max(mine, key=lambda n: float(n.get('at') or 0.0))] if mine else []
            self.notes = [n for n in self.notes if n not in gone]
            self._save()
            return len(gone)
