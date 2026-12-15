"""vector_reply (2026-12-05): a second try before a canned brush-off, in Vector + Omni.

The user's live test: "It thinks it's nice" and "Suit him, my dear" got "Shh. Just stay with me a moment."
and "Mm. I'm right here, and I have you." The app's REPETITION GUARD found her draft too close to a recent
line, asked once for a different one, and threw that away because it claimed an action it hadn't taken
(a texture/focus proposal); the app then spoke a stock line. Now, when that reroll is thrown away, she gets
one more try told to answer his words directly with no settings, changes or proposals. Only if that fails
too does the app fall back as before. Runtime patch of GwendolynCore._retry_near_duplicate; tags only.
Design: Gwendolyn-Turn-AB/docs/2026-12-05-one-voice-design.md rule 7.

2026-12-05 later (live test 18:26): 5 of her 19 replies became "Mm. How about I move the top focus to Glans
Focus?". Her reply had mentioned a change; the app captured it as a proposal, its grounding rewrite failed and
it spoke a stock proposal instead. While her autonomous session runs (not held) her changes come on their own,
so: no proposal is captured from a reply, a reply that mentions a change keeps her other sentences (only the
change and setting sentences go), and her reply prompt says changes come on their own (reply_note).

2026-12-05 evening (live 20:25): that filter ran only when the app spotted an unexecuted claim, so "back to the
baseline... Top Full" and "I'm activating a Throb event" still went out; replies ran to 150 words (about a
minute of speech, and a longer wait); a session brief came out as a bold numbered list. Now, at the app's last
reply step (_enforce_grounded_language): markdown and list numbers are never read out (Vector mode), and in her
autonomous session every reply loses its change sentences and ends at a sentence by MAX_WORDS (more when he
asked for a brief, plan or summary). A reply reporting a change that really ran is left alone.
"""
import re

TAG = 'PATCH vector_reply'
SIMILAR = 0.78   # the app's own near-duplicate threshold
SECOND_TRY = ("SECOND TRY: answer his last words directly, in character, in one to three sentences. Say something "
              "new: different imagery and a different opening from your recent lines. Mention no Vector setting, "
              "make no change and propose nothing. Do not claim that anything was changed. No tools, no tags.")


# A sentence that proposes or names a change: dropped from her reply while her autonomous session runs.
CHANGE_TALK = re.compile(
    r"\b(?:how about i|shall i|should i|let me (?:set|change|switch|move|make|shift)|i propose|i suggest|"
    r"texture|variation|symphony\s+mix|tempo|stroke range|spatial|(?:glans|shaft|base|root|prostate|perineum|anal|top|bottom|"
    r"depth|moving|full) (?:focus|spread|sweep|full)|(?:top|bottom) (?:focus|sweep|full)|"
    r"balanced classic|contrary motion|call\s*(?:&|and)\s*response|anchored groove|"
    # 2026-12-12: Vector alpha98's new mixes and prostate harmony styles
    r"velvet drift|kinetic pulse|prostate harmony|harmony style|warm interval|(?:deep )?undertow|(?:bright )?counterpoint|"
    r"tidal swell|"
    # 2026-12-14: Vector alpha101's stroke shaping
    r"stroke shaping|l0 shaping|stroke smoothing|virtual inertia|soft(?:en)? reversals|adaptive smoothing|"
    # 2026-12-14: Vector v105's pulse feel (restless, duty cycle)
    r"duty cycle|pulse feel|pulse[^.!?]{0,20}\brestless|restless(?:ness)?[^.!?]{0,20}\bpulse|restless(?:ness)? (?:off|low|medium|high)|"
    # 2026-12-05 evening: first-person change talk about the stimulation, events and the baseline
    r"i(?:'m| am|'ll| will)\s+(?:now\s+)?(?:going to\s+)?(?:introduc|activat|layer|switch|shift|adjust|chang|"
    r"rais|lower|dial|crank|push|turn|bring|mov|set|increas|decreas|tighten|narrow|widen|spread|add)\w*"
    r"[^.!?]{0,80}?\b(?:stimulation|intensity|rhythm|pattern|focus|settings?|output|signal|pulse|layer|pace|"
    r"speed|primary|prostate)|"
    r"(?:custom )?events?|baseline|"
    r"(?:the|this|that) (?:increased|added|new|extra) \w+ (?:should|will)|the contrast (?:should|will)|"
    r"i want (?:the|that) (?:stimulation|sensation|pressure|intensity) to)\b", re.I)
KEEP_AT_LEAST = 40
MAX_WORDS = 100        # the user: "I like the long replies... cap at 100"
ASKED_WORDS = 200      # when he asked for a brief, plan, summary or story
ASKED_FOR_MORE = re.compile(r"\b(?:brief|plan|summar\w*|explain|story|describe|tell me (?:about|more))\b", re.I)
REPLY_NOTE = ("Your changes to Vector come on their own, announced in their own lines. In this reply just talk to "
              "him: don't promise, propose or describe a setting change. Keep it under about 100 words.")


def autonomous(core):
    return bool(getattr(core, 'vector_autonomous_active', False)
                and not getattr(core, 'vector_autonomous_held', False))


def reply_note(core):
    if not autonomous(core):
        return ''
    try:
        import vector_voice
        leaned = vector_voice.leaned_words(core)
    except Exception:
        leaned = []
    return REPLY_NOTE + (" Words you've leaned on lately, find others: " + ', '.join(leaned) if leaned else '')


def keep_her_words(core, draft):
    """Her draft without the sentences that claim, propose or name a change ('' when too little is left)."""
    claim = getattr(core, '_contains_unexecuted_action_claim', None) or (lambda text: False)
    pieces = re.split(r"(?<=[.!?])\s+|\n+", str(draft or '').strip())
    kept = ' '.join(p.strip() for p in pieces if p.strip() and not claim(p) and not CHANGE_TALK.search(p)).strip()
    return kept if len(kept) >= KEEP_AT_LEAST else ''


def _bad(core, text):
    if not text or re.search(r'[㐀-鿿]', text):
        return 'malformed'
    claim = getattr(core, '_contains_unexecuted_action_claim', None)
    if claim is not None and claim(text):
        return 'action claim'
    similar = getattr(core, '_near_duplicate_similarity', None)
    if similar is not None and similar(text) >= SIMILAR:
        return 'still a repeat'
    return None


def second_try(core, reply, base_messages, log):
    messages = list(base_messages) + [{'role': 'system', 'content': SECOND_TRY}]
    try:
        message = core.ollama_chat(messages, None, phase='noop-reroll') or {}
        candidate = str(message.get('content') or '')
        sanitize = getattr(core, '_sanitize_model_text', None)
        if sanitize is not None:
            candidate = sanitize(candidate)
    except Exception as error:
        log(f'{TAG} second try failed: {type(error).__name__}')
        return ''
    why = _bad(core, candidate)
    if why:
        log(f'{TAG} second try rejected ({why})')
        return ''
    energy = getattr(core, '_enforce_authoritative_energy', None)
    if energy is not None:
        candidate = energy(candidate)
    log(f'{TAG} second try used')
    return candidate


def _vector(gw):
    return getattr(gw, 'SESSION_MODE', 'vector') == 'vector'


_LIST_NUMBER = re.compile(r"(?:(?<=\n)|^|(?<=[:.!?] ))[ \t]*\d{1,2}[.)]\s+(?=\*\*|__)|(?:(?<=\n)|^)[ \t]*\d{1,2}[.)]\s+")
_BULLET = re.compile(r"(?:(?<=\n)|^)[ \t]*[-*•]\s+")


def plain_speech(text):
    """No markdown for TTS: bold/italic markers, headings, bullets and list numbers go; lines join."""
    value = str(text or '')
    value = re.sub(r"(?m)^[ \t]*#{1,6}[ \t]*", '', value)
    value = _BULLET.sub('', value)
    value = _LIST_NUMBER.sub('', value)
    value = re.sub(r"(\*\*|__)(.+?)\1", r"\2", value)
    value = value.replace('**', '')
    lines = [line.strip() for line in value.split('\n') if line.strip()]
    joined = ''
    for line in lines:
        if joined and not re.search(r"[.!?:…][\"'’”)]*$", joined):
            joined += '.'
        joined = f'{joined} {line}'.strip()
    return joined


def cap_words(text, limit):
    """Ends at the last sentence end within limit words; the first sentence is always kept whole."""
    sentences = [p for p in re.split(r"(?<=[.!?…])\s+", str(text or '').strip()) if p]
    kept, count = [], 0
    for sentence in sentences:
        n = len(sentence.split())
        if kept and count + n > limit:
            break
        kept.append(sentence)
        count += n
    return ' '.join(kept)


def final_reply(core, text, log=print):
    """The reply as spoken: plain text, and in her autonomous session no change talk and at most MAX_WORDS."""
    out = plain_speech(text)
    if not autonomous(core):
        return out
    ledger = getattr(core, 'last_action_ledger', None) or {}
    if ledger.get('executed') or ledger.get('failed'):
        return out   # it reports a change that really ran (or failed): the app's own words stand
    kept = keep_her_words(core, out)
    if kept and kept != out:
        log(f'{TAG} dropped change talk')
        out = kept
    asked = bool(ASKED_FOR_MORE.search(str(getattr(core, '_vr_his_words', '') or '')))
    limit = int((getattr(core, 'cfg', None) or {}).get('vector_reply_max_words', MAX_WORDS))
    if asked:
        limit = max(limit, ASKED_WORDS)
    capped = cap_words(out, limit)
    if capped != out:
        log(f'{TAG} trimmed to {len(capped.split())} words')
    return capped


def install_own_words(gw, log=print):
    """Wrap proposal capture, the grounding rewrite and handle_text. Returns True when any was wrapped."""
    cls = gw.GwendolynCore
    done = False
    capture = getattr(cls, '_capture_conversational_proposal', None)
    if capture is not None and not getattr(capture, '_vector_reply', False):
        def capture_conversational_proposal(self, reply):
            if _vector(gw) and autonomous(self):
                return False
            return capture(self, reply)
        capture_conversational_proposal._vector_reply = True
        cls._capture_conversational_proposal = capture_conversational_proposal
    done = done or capture is not None
    rewrite = getattr(cls, '_rewrite_unsupported_execution', None)
    if rewrite is not None and not getattr(rewrite, '_vector_reply', False):
        def rewrite_unsupported_execution(self, draft, base_messages, pending_action=None):
            if not (_vector(gw) and autonomous(self)):
                return rewrite(self, draft, base_messages, pending_action)
            self.pending_proposal_action = None
            self.pending_proposal_text = ''
            kept = keep_her_words(self, draft)
            if kept:
                log(f'{TAG} kept her words')
                return kept
            log(f'{TAG} her words rewritten without a proposal')
            return rewrite(self, draft, base_messages, None)
        rewrite_unsupported_execution._vector_reply = True
        cls._rewrite_unsupported_execution = rewrite_unsupported_execution
    done = done or rewrite is not None
    handle = getattr(cls, 'handle_text', None)
    if handle is not None and not getattr(handle, '_vector_reply', False):
        def handle_text(self, text, timings=None):
            self._vr_his_words = text
            try:
                return handle(self, text, timings)
            finally:
                if (_vector(gw) and autonomous(self) and getattr(self, 'pending_proposal_action', None) is None
                        and getattr(self, 'pending_proposal_text', '')):
                    self.pending_proposal_text = ''   # a kept reply is not a proposal he could approve
        handle_text._vector_reply = True
        cls.handle_text = handle_text
    grounded = getattr(cls, '_enforce_grounded_language', None)
    if grounded is not None and not getattr(grounded, '_vector_reply', False):
        def enforce_grounded_language(self, text):
            out = grounded(self, text)
            return final_reply(self, out, log) if _vector(gw) else out
        enforce_grounded_language._vector_reply = True
        cls._enforce_grounded_language = enforce_grounded_language
    return done


def install(gw, log=print):
    """Wrap _retry_near_duplicate and the proposal/grounding steps. Returns the applied names."""
    cls = gw.GwendolynCore
    own = install_own_words(gw, log)
    original = getattr(cls, '_retry_near_duplicate', None)
    if original is None:
        return ['vector_reply'] if own else []
    if getattr(original, '_vector_reply', False):
        return ['vector_reply']

    def retry_near_duplicate(self, reply, base_messages):
        out = original(self, reply, base_messages)
        if out:
            return out
        if getattr(gw, 'SESSION_MODE', 'vector') != 'vector':
            return out
        return second_try(self, reply, base_messages, log)
    retry_near_duplicate._vector_reply = True
    cls._retry_near_duplicate = retry_near_duplicate
    log(f'{TAG} installed: a second try before a stock reply')
    return ['vector_reply']
