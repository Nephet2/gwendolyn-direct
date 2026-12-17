"""Vector + Omni conversation fix (Gwendolyn-Turn-AB, 2026-11-30): his counter-suggestion is his request.

In the 2026-11-30 Omni session she proposed a texture, the user suggested a different change, and she
answered with yet another proposal (or nothing happened). The app's dialogue policy counts a turn as
control only with a command verb plus a setting, so "how about Smooth?", "I'd prefer the glans focus"
or "maybe Rough instead" were treated as conversation: her pending proposal was cleared, tools were
off, and her "I'll switch to Smooth" was blocked and turned back into a new proposal.

Now, when his own turn suggests one specific Vector setting, that turn is his request and the app's
normal direct path applies it (her pending proposal is simply replaced). Only his turn's own words are
read this way, and only during that turn: her replies and every other caller parse exactly as before.
Stop, Resume and Neutral are left to the app's own handling. The app is unchanged: runtime patch only.

2026-12-01, two more fixes from that day's live session:
- autonomous_reasons: in the app's autonomous session every change line ("I'll change texture to
  Rough. ...") ended with the same sentence, one fixed reason per story arc. The reason now comes from
  a set that fits the change itself (rougher or smoother, livelier or calmer, a new focus) and the arc
  and stage, never repeating one of the last few.
- context_budget: reply prompts reached about 15,000 of the model server's 16,384 tokens (52 history
  messages), leaving little room for her reply. When a prompt is over PROMPT_CHAR_BUDGET characters,
  the oldest history messages are left out of that request (the system prompt and the newest
  MIN_KEEP_MESSAGES never are). The app's own history is unchanged.

2026-12-05, phrase variety (docs/2026-12-05-phrase-variety-and-closing-design.md): the reason sets are
about twice as large, in her dry voice, and none of the last RECENT_REASONS (now 8, was 4) comes back;
the change line's opening ("I'll change texture to Rough.") is varied too (CHANGE_OPENERS), never
repeating the last few.
"""
import random
import re
import threading
from collections import deque

EXCLUDED = ('vector_stop', 'vector_resume', 'vector_neutral')
SUGGEST = re.compile(
    r"\b(?:how about|what about|i'?d prefer|i prefer|i'?d rather|rather|instead|maybe|perhaps|try|"
    r"could we|can we|let'?s|i'?d like|go with|switch to)\b|^\W*no\b", re.I)
REFUSE = re.compile(r"\b(?:don'?t|do not|not|never|leave it|keep it|no change)\b", re.I)
QUESTION = re.compile(r"^\W*(?:why|what would|what does|how does|how would|is it|does it|would it)\b", re.I)
TEXTURE_WORD = re.compile(r"\b(smoothest|roughest|smooth|rough)\b", re.I)


def suggestion_action(text, parse):
    """The one Vector setting his turn suggests, as (tool, args), or None."""
    t = str(text or '').replace('’', "'").strip()
    if not t or not SUGGEST.search(t) or REFUSE.search(t) or QUESTION.search(t):
        return None
    candidates = [t, 'how about ' + t]
    word = TEXTURE_WORD.search(t)
    if word:
        candidates.append(f'how about {word.group(1).lower()} texture')
    for candidate in candidates:
        found = parse(candidate, vector_stopped=False)
        if found and found[0] not in EXCLUDED:
            return found
    return None


# ---- autonomous_reasons ---------------------------------------------------------------------------
TEXTURE_ORDER = ('Smoothest', 'Smooth', 'Normal', 'Rough', 'Roughest')
VARIATION_ORDER = ('Subtle', 'Normal', 'Lively', 'Wild')
RECENT_REASONS = 8
CHANGE_REASONS = {
    'texture_rougher': (
        "I want a sharper edge on it now.",
        "Let's give it a little more bite.",
        "A rougher grain will keep you from drifting off.",
        "I want you to feel the grain of it.",
        "You were getting far too comfortable.",
        "A bit of grit. Character-building, I'm told.",
        "Smooth was spoiling you.",
        "Let's see how you cope with a coarser touch.",
    ),
    'texture_smoother': (
        "I want it to melt a little.",
        "Something softer, so you can sink into it.",
        "Smoother now, so every slow pull registers.",
        "I want to take the edge off and let it flow.",
        "Don't mistake gentle for lenient.",
        "Softer, so you notice every bit of it.",
        "Silk now. You can thank me later.",
        "Smoother, because I can.",
    ),
    'texture': (
        "I want the feel of it to change under you.",
        "A different grain, just to keep you guessing.",
        "Same hands, different touch.",
        "Let's see if you notice.",
        "A change of grain. Pay attention.",
        "You'll tell me if you notice. Or I'll notice for you.",
    ),
    'variation_livelier': (
        "I want it less predictable.",
        "Let it wander, so you can't quite settle.",
        "A little more restlessness in it now.",
        "Predictable was getting boring. For me, anyway.",
        "Let's see you settle into this one.",
        "I'd hate for you to get your bearings.",
    ),
    'variation_calmer': (
        "Steadier now, so there's nowhere to hide from it.",
        "I want it even and patient for a while.",
        "Let's calm the pattern and let it work slowly.",
        "Even and relentless. Much harder to ignore.",
        "Nice and steady. Don't thank me yet.",
        "No surprises for a while. That's the surprise.",
    ),
    'focus': (
        "I want to move where it lands.",
        "Somewhere new for your attention to follow.",
        "Let's see how this spot answers.",
        "I want your attention to shift with it.",
        "Let it settle somewhere you weren't expecting.",
        "You were getting used to that spot.",
        "Let's find out what this spot thinks of it.",
        "Over here now. Keep up.",
    ),
    'pattern': (
        "I want the pattern to change shape.",
        "Let it travel differently for a while.",
        "A different movement, so it never feels routine.",
        "New shape, same intentions.",
        "Let's not get into a rut.",
        "Same destination. Scenic route.",
    ),
}
ARC_REASONS = {
    'Contrast / restraint': (
        "I want one clear contrast before we settle again.",
        "A contrast now makes the quiet afterwards count.",
        "I'm holding back, so this small change has to say a lot.",
    ),
    'Challenge / relief': (
        "I want the next beat to feel more decisive.",
        "A little challenge first, then you can breathe.",
        "This will make the relief, when it comes, feel earned.",
    ),
    'Slow burn': (
        "I want the next turn to arrive gradually.",
        "Slowly. We're in no hurry at all.",
        "One small step further, then we let it simmer.",
    ),
    'Deceptive calm': (
        "I want a hint that the calm has more going on underneath.",
        "It's still calm on the surface. For now.",
        "A small change you might not quite trust.",
    ),
    'Escalating control': (
        "I want the next beat to feel more deliberate.",
        "Each change is mine to make, as many at once as I like.",
        "A little tighter now. I decide the pace.",
    ),
}
STAGE_REASONS = {
    'opening': (
        "I want to introduce a little contrast without giving away where we're headed.",
        "Just a first taste of where this might go.",
    ),
    'denouement': (
        "I want to give this part of the story a clear ending.",
        "We're winding down, so let it soften around the edges.",
    ),
}
STAGE_REASONS['late-session'] = STAGE_REASONS['denouement']
GENERAL_REASONS = (
    "I want to give this part of the story a different character.",
    "A change of scene, just for you.",
    "Something new, so it never feels repetitive.",
    "Because I felt like it. That's reason enough.",
    "Variety, dear. It's good for you.",
    "Just keeping you on your toes.",
    "I do like to keep things interesting.",
    "You'll get used to it. Eventually.",
)
# The opening of the autonomous change line (the app says "I'll change {change}." every time).
CHANGE_OPENERS = (
    "I'll change {change}.",
    "I'm changing {change}.",
    "I'm switching {change}.",
    "Let's change {change}.",
    "Now I'm setting {change}.",
    "Time for a change: {change}.",
    "Next, {change}.",
)
_OPENING = re.compile(r"^I'll change (?P<change>.+?)\. ")
_OPENING_ANY = re.compile("^(?:" + "|".join(re.escape(o.split('{change}')[0]) for o in CHANGE_OPENERS) + ")")


_LOG = [print]


def vary_opening(core, text, rng=random):
    """The app's "I'll change X. <reason>" line with a varied opening, none of the last few."""
    match = _OPENING.match(str(text or ''))
    if not match:
        return text
    recent = getattr(core, '_vf_recent_openers', None)
    if recent is None:
        recent = core._vf_recent_openers = deque(maxlen=len(CHANGE_OPENERS) - 2)
    opener = rng.choice([o for o in CHANGE_OPENERS if o not in recent] or list(CHANGE_OPENERS))
    recent.append(opener)
    return opener.format(change=_spoken_list(match.group('change'))) + ' ' + text[match.end():]


def _spoken_list(change):
    """"A and B and C" (the app's join) read as "A, B and C"; one or two settings unchanged."""
    parts = change.split(' and ')
    return change if len(parts) < 3 else ', '.join(parts[:-1]) + ' and ' + parts[-1]


def _order_kind(order, before, after, up, down, plain):
    try:
        return up if order.index(after) > order.index(before) else down
    except ValueError:
        return plain


def change_kind(change):
    """The reason set for one planned change (key, before, chosen)."""
    key, before, chosen = change
    if key == 'texture':
        return _order_kind(TEXTURE_ORDER, before, chosen, 'texture_rougher', 'texture_smoother', 'texture')
    if key == 'variation':
        return _order_kind(VARIATION_ORDER, before, chosen, 'variation_livelier', 'variation_calmer', 'pattern')
    if key in ('top_focus', 'bottom_focus'):
        return 'focus'
    return 'pattern'


def reason_for(core, changes, rng=random):
    """A reason that fits the change and the arc, never one of the last few."""
    try:
        stage = core._narrative_arc_stage()
    except Exception:
        stage = None
    pool = list(CHANGE_REASONS[change_kind(rng.choice(changes))]) if changes else []
    pool += list(STAGE_REASONS.get(stage) or ARC_REASONS.get(getattr(core, 'narrative_arc_template', None))
                 or GENERAL_REASONS)
    recent = getattr(core, '_vf_recent_reasons', None)
    if recent is None:
        recent = core._vf_recent_reasons = deque(maxlen=RECENT_REASONS)
    fresh = [r for r in pool if r not in recent] or [r for r in GENERAL_REASONS if r not in recent] or pool
    reason = rng.choice(fresh)
    recent.append(reason)
    return reason


# ---- her own rotation change lines (2026-12-05 one voice) ------------------------------------------
# The user's live test: the rotation's lines were a template opening + a stock reason (+ a stock tease),
# 33 of them in 72 minutes. Now she writes the line; the template stays when hers doesn't name every
# setting that changes, names a direction, or the model call fails.
ROTATION_PROMPT = ("CHANGE LINE, unprompted. You are changing Vector right now: {changes}. Say so in one or two "
                   "short sentences in character, naming each new setting as written here: {names}. Give your "
                   "own reason, or none. Name no other setting, and don't say anything goes up or down or gets "
                   "stronger or weaker.")
ONE_WORD_CONTROLS = {'texture': r'\btextures?\b', 'variation': r'\b(?:variation|pattern)s?\b'}
READY_AFTER = 3.0   # the app's announce-then-apply delay, kept after she has finished writing
# 2026-12-05 evening (live 20:25): a change every 60-180 s, 34 change lines and one free narration line in
# 70 minutes; and a change line 3 s after an intensity line that started while she was writing.
ROTATION_EVERY = (180.0, 270.0)   # seconds between the rotation's changes (the app draws 60-180 s)
HELD_FOR = 30.0                   # a change line that would land on another line waits this long instead


def _pairs(template):
    """[(control, value)] from "I'll change texture to Smoothest and bottom spatial to Anal Focus. ..."."""
    match = _OPENING.match(str(template or ''))
    if not match:
        return []
    pairs = []
    for part in match.group('change').split(' and '):
        control, _, value = part.partition(' to ')
        if value:
            pairs.append((control.strip(), value.strip()))
    return pairs


def names_all(line, template):
    """True when her line names every new setting in the template (a one-word value with its control)."""
    pairs = _pairs(template)
    if not pairs:
        return False
    for control, value in pairs:
        words = value.split()
        core_words = words[:-1] if len(words) > 1 and words[-1].lower() == 'focus' else words
        word_pattern = r'\s+'.join('(?:&|and)' if w == '&' else re.escape(w) for w in core_words)
        if not re.search(r'\b' + word_pattern + r'\b', line, re.I):
            return False
        if len(words) == 1 and control in ONE_WORD_CONTROLS and not re.search(ONE_WORD_CONTROLS[control], line, re.I):
            return False
    return True


def _says_direction(line):
    try:
        import vector_band
        return bool(vector_band.LO.says_direction(line))
    except Exception:
        return False


def _clean(core, text):
    text = str(text or '').strip()
    sanitize = getattr(core, '_sanitize_model_text', None)
    if sanitize is not None:
        try:
            text = sanitize(text)
        except Exception:
            pass
    text = text.strip().strip('"“”').strip()
    if re.search(r'[㐀-鿿{}<>]', text):
        return ''
    sentences = re.split(r'(?<=[.!?])\s+', text)
    return ' '.join(sentences[:3]).strip()


def write_change_line(core, template, rng=random):
    """(line, 'hers' | 'template'): her own words for the rotation's change, or the varied template."""
    chat = getattr(core, 'ollama_chat', None)
    pairs = _pairs(template)
    line = ''
    if chat is not None and pairs:
        try:
            extra = []
            try:
                import vector_tease
                import vector_voice
                extra = [vector_tease.prompt_note(core), vector_voice.notes_block(core),
                         vector_voice.openings_block(core)]
            except ImportError:
                pass
            changes = '; '.join(f'{c} to {v}' for c, v in pairs)
            names = ', '.join(v for _, v in pairs)
            prompt = ROTATION_PROMPT.format(changes=changes, names=names) + ''.join('\n' + x for x in extra if x)
            try:
                _beat, narrative = core.narrative_context(proactive=True)
            except Exception:
                narrative = ''
            system = str(getattr(core, 'system_prompt', '') or '') + ('\n\n' + narrative if narrative else '')
            messages = ([{'role': 'system', 'content': system}] + list(getattr(core, 'history', []) or [])[-8:]
                        + [{'role': 'user', 'content': prompt}])
            line = _clean(core, (chat(messages, None, phase='vector-rotation-line') or {}).get('content'))
        except Exception:
            line = ''
    if line and names_all(line, template) and not _says_direction(line):
        return line, 'hers'
    return vary_opening(core, template, rng), 'template'


def _keep_announce_first(core):
    """Her line took a moment to write: the change still applies only after it has been queued."""
    rotation = getattr(core, '_dual_restim_rotation', None)
    pending = getattr(rotation, 'pending', None)
    clock = getattr(rotation, 'clock', None)
    if pending and clock is not None:
        ready_at, generation, changes = pending
        rotation.pending = (max(float(ready_at), clock() + READY_AFTER), generation, changes)


def _last_line(core):
    try:
        import vector_voice
        return vector_voice._state(core)['last_line']
    except ImportError:
        return None


def _another_line_played(core, before):
    """True (and the change put off HELD_FOR s, unspoken and unapplied) when another line started while she
    was writing this one."""
    if _last_line(core) == before:
        return False
    rotation = getattr(core, '_dual_restim_rotation', None)
    if rotation is not None:
        rotation.pending = None
        clock = getattr(rotation, 'clock', None)
        if clock is not None:
            rotation.due = max(float(getattr(rotation, 'due', 0.0) or 0.0), clock() + HELD_FOR)
    _LOG[0]('PATCH vector_voice rotation held (a line just played)')
    return True


# ---- up to three changes per move (2026-12-07, docs/2026-12-07-three-changes-design.md) ------------------
# The app's rotation alternates 1 setting, then 2. Now 1, 2, 3, 1, ... Everything else is the app's own rule:
# each setting at most once, a value Vector offers and different from now, never the one it last chose
# when another exists. The app still rechecks and reads back each setting on its own when it applies them.
PLAN_COUNTS = (1, 2, 3)


def counted_plan(rotation, state, profile, dr):
    """[(key, current, chosen)] for this move: PLAN_COUNTS[beats % 3] settings, fewer if fewer are usable."""
    target = PLAN_COUNTS[rotation.beats % len(PLAN_COUNTS)]
    changes = []
    for _ in dr.CONTROLS:
        key = rotation.ring[0]
        rotation.ring.rotate(-1)
        action, _label = dr.CONTROLS[key]
        if not dr.allowed(profile, action):
            continue
        current = dr.semantic_value(state, key)
        usable = [v for v in dr.choices_for(state, key) if v != current]
        if not usable:
            continue
        fresh = [v for v in usable if v != rotation.history.get(key)]
        changes.append((key, current, rotation.rng.choice(fresh or usable)))
        if len(changes) == target:
            break
    if changes:
        rotation.beats += 1
        _LOG[0](f'PATCH vector_fixes rotation count {len(changes)}')
    return changes


def install_reasons(log):
    _LOG[0] = log
    try:
        import gwendolyn_dual_restim as DR
    except ImportError:
        return False
    if getattr(DR.narrative_reason, '_vector_fixes', False):
        return True
    plan = DR.Rotation.plan
    if all(hasattr(DR, name) for name in ('CONTROLS', 'allowed', 'semantic_value', 'choices_for')):
        def plan(self, state, profile):   # 2026-12-07: up to three settings per move
            return counted_plan(self, state, profile, DR)

    def recorded_plan(self, state, profile):
        changes = plan(self, state, profile)
        self.last_changes = list(changes or [])
        return changes
    DR.Rotation.plan = recorded_plan

    def spaced_reschedule(self):
        self.due = self.clock() + self.rng.uniform(*ROTATION_EVERY)
    DR.Rotation.reschedule = spaced_reschedule

    def narrative_reason(core):
        rotation = getattr(core, '_dual_restim_rotation', None)
        return reason_for(core, list(getattr(rotation, 'last_changes', None) or []))
    narrative_reason._vector_fixes = True
    DR.narrative_reason = narrative_reason
    speak = getattr(DR, 'speak', None)
    if speak is not None and not getattr(speak, '_vector_fixes', False):

        def varied_speak(core, text, timings):
            how = None
            if _OPENING.match(str(text or '')):   # 2026-12-05 one voice: she writes her change line
                before = _last_line(core)
                text, how = write_change_line(core, text)
                if _another_line_played(core, before):
                    return None
                _LOG[0](f'PATCH vector_voice rotation line ({how})')
                _keep_announce_first(core)
            else:
                text = vary_opening(core, text)
            if how or _OPENING_ANY.match(text):   # a change line: 2026-12-05 reverse-suggestion tease
                try:
                    import vector_tease
                    text = vector_tease.finish(core, text, _LOG[0],
                                               written_by='her' if how == 'hers' else 'code')
                except ImportError:
                    pass
            result = speak(core, text, timings)
            if how:
                try:
                    import vector_voice
                    vector_voice.spoke(core, 'change')
                    vector_voice.remember_opening(core, text)
                except ImportError:
                    pass
            return result
        varied_speak._vector_fixes = True
        DR.speak = varied_speak
    return True


# ---- context_budget -------------------------------------------------------------------------------
PROMPT_CHAR_BUDGET = 48000   # ~12,000 tokens at 4 characters a token; the server holds 16,384
MIN_KEEP_MESSAGES = 6


def _chars(messages):
    return sum(len(str(m.get('content') or '')) for m in messages)


def trim_to_budget(messages, budget):
    """Leave out the oldest non-system messages until the prompt fits. Returns (messages, dropped)."""
    total = _chars(messages)
    if total <= budget:
        return messages, 0
    system = [m for m in messages if m.get('role') == 'system']
    rest = [m for m in messages if m.get('role') != 'system']
    dropped = 0
    while total > budget and len(rest) > MIN_KEEP_MESSAGES:
        total -= len(str(rest.pop(0).get('content') or ''))
        dropped += 1
    while len(rest) > MIN_KEEP_MESSAGES and rest[0].get('role') != 'user':   # start on his turn
        rest.pop(0)
        dropped += 1
    return system + rest, dropped


def install_budget(cls, log):
    prepare = getattr(cls, '_prepare_openai_messages', None)
    if prepare is None:
        return False

    def prepare_openai_messages(messages, strict_alternation):
        out = prepare(messages, strict_alternation)
        before = _chars(out)
        out, dropped = trim_to_budget(out, PROMPT_CHAR_BUDGET)
        if dropped:
            log(f'PATCH context_budget left out {dropped} oldest messages (chars {before} -> {_chars(out)})')
        return out
    cls._prepare_openai_messages = staticmethod(prepare_openai_messages)
    return True

# ---- finish phrases (2026-12-05) -------------------------------------------------------------------
# Live test: "we might wrap that up there", "can we finish?", "I'm talking about wrapping up the session"
# and "Thank you, and see you soon" were all routed as conversation; she argued, and after his goodbye an
# intensity cue raised Primary. The app's own reflection step still asks before anything closes, and "no,
# keep going" still cancels, so a phrase read as a finish by mistake costs one question.
FINISH_EXTRA = re.compile(
    r"\bwrap(?:ped|ping)?\s+(?:it\s+|that\s+|this\s+|things\s+|us\s+)?up\b"
    r"|\bcan we (?:finish|stop|end)\b(?!\s+(?:me|you|him|it|the\s+(?!session)))"
    r"|\blet(?:'|’)?s (?:finish|stop|end|leave it) (?:there|here|now|for (?:today|tonight))\b"
    r"|\bsee you (?:soon|later|next time|tomorrow|again)\b"
    r"|\bthat(?:'|’)?s (?:us|it) for (?:today|tonight|now)\b"
    # 2026-12-14 live: "we might have to leave it there. I've got to go get some sleep" and "Until next time"
    # went to the model as chat; it copied the finish line "Vector is stopped" and the band kept moving.
    r"|\b(?:have to|has to|might|may|could|should|can|will|ll|got to|gotta|need to) (?:just )?(?:leave|stop) it "
    r"(?:there|here)\b(?!\s+(?:a bit|a little|for a (?:bit|while|minute)|longer))"
    r"|\b(?:got to|gotta|have to|need to|must|should) (?:go )?(?:and )?(?:get (?:some )?sleep|sleep|go to (?:bed|sleep)|bed)\b"
    r"|\buntil next time\b|\btime for (?:bed|sleep)\b",
    re.I)


def install_finish(cls, log):
    original = getattr(cls, '_looks_like_finish_request', None)
    if original is None:
        return False
    if getattr(original, '_vector_fixes', False):
        return True

    def looks_like_finish_request(text):
        return bool(original(text) or FINISH_EXTRA.search(str(text or '')))
    looks_like_finish_request._vector_fixes = True
    cls._looks_like_finish_request = staticmethod(looks_like_finish_request)

    orig_handle = getattr(cls, '_handle_session_finish', None)
    if orig_handle is not None and not getattr(orig_handle, '_vector_fixes', False):
        def handle_session_finish(self, text, timings):
            if (
                getattr(self, '_vf_session_closed', False)
                and not getattr(self, 'session_finish_pending', False)
                and cls._looks_like_finish_request(text)
            ):
                log('PATCH vector_fixes post-closure farewell (skipped repeat shutdown)')
                try:
                    import temperament as _temp
                    reply = _temp.pick_stock_line(self, 'farewell')
                except Exception:
                    reply = ''
                reply = reply or "You're very welcome. Everything is already stopped and saved — rest well, and I'll see you next time."
                self._emit_local_turn(text, reply, timings, 'CLOSE')
                return True
            return orig_handle(self, text, timings)
        handle_session_finish._vector_fixes = True
        cls._handle_session_finish = handle_session_finish
    return True


# ---- grounding (2026-12-14 live session) -----------------------------------------------------------
# 1. After an unrecognised goodbye she said "Vector is stopped." on a chat turn: nothing had stopped. The
#    app's claim check knew "the signal is stopped" and "Vector is now ...", not this. A stop, close or
#    shutdown claim about Vector now counts as unexecuted on those turns, so the app rewrites it. The app's
#    own finish line (spoken after a real stop) doesn't go through that check.
# 2. A body word paired with itself ("your X and your X") is dropped from her text.
# 3. Her body words had drifted to places with no electrodes; a note says where stimulation is felt,
#    from the electrode maps in the director profile.
STOP_CLAIM = re.compile(
    r"\b(?:the )?vector(?:\s+session)?\s+(?:is|has been|has|was)\s+(?:now\s+|all\s+|fully\s+)?"
    r"(?:stopped|closed|shut\s*down|switched\s+off|turned\s+off|off|ended|finished|paused|silent)\b", re.I)
SELF_PAIR = re.compile(r"\b(?:your|my|his|her)\s+([a-z]+)\s+(?:and|with|to|against|&)\s+(?:your|my|his|her)\s+\1\b",
                       re.I)
BODY_NOTE = ("WHERE IT IS FELT: stimulation is felt only where the electrodes are, as the electrode maps in this prompt describe. Body parts with no electrode are only things you can see or tease about, never where the signal is. When a mix plays the two outputs against each other, name the two electrodes.")


def drop_self_pairs(text):
    """The text without sentences that pair a word with itself ("your tits and your tits")."""
    if not text or not SELF_PAIR.search(text):
        return text
    pieces = re.split(r'(?<=[.!?])\s+', text)
    return ' '.join(p for p in pieces if not SELF_PAIR.search(p)).strip()


def install_grounding(gw, cls, log):
    names = []
    claim = getattr(cls, '_contains_unexecuted_action_claim', None)
    if claim is not None and not getattr(claim, '_vector_fixes', False):
        def contains_unexecuted_action_claim(text):
            return bool(claim(text) or STOP_CLAIM.search(str(text or '')))
        contains_unexecuted_action_claim._vector_fixes = True
        cls._contains_unexecuted_action_claim = staticmethod(contains_unexecuted_action_claim)
        names.append('stop_claim')
    sanitize = getattr(cls, '_sanitize_model_text', None)
    if sanitize is not None and not getattr(sanitize, '_vector_fixes', False):
        def sanitize_model_text(text):
            cleaned = sanitize(text)
            kept = drop_self_pairs(cleaned)
            if kept != cleaned:
                log('PATCH vector_fixes dropped a self-paired body phrase')
            return kept
        sanitize_model_text._vector_fixes = True
        cls._sanitize_model_text = staticmethod(sanitize_model_text)
        names.append('self_pairs')
    prompt = getattr(gw, 'build_system_prompt', None)
    if prompt is not None and not getattr(prompt, '_vector_fixes', False):
        def build_system_prompt(profile, private_lexicon=None):
            text = prompt(profile, private_lexicon)
            if getattr(gw, 'SESSION_MODE', 'vector') == 'vector':
                text += '\n\n' + BODY_NOTE
            return text
        build_system_prompt._vector_fixes = True
        gw.build_system_prompt = build_system_prompt
        names.append('body_words')
    return names


# ---- quiet handoff (2026-12-05 later) ----------------------------------------------------------------
# Live 19:10: her goodbye read out "…Hermes handoff named 20261205-191011-vector-….json"; the voice stumbles on
# the numbers, and Hermes no longer does the analysis. The file is still written; she just doesn't read it out.
HANDOFF_TALK = re.compile(
    r"\s*I(?:'|’)ve prepared a read-only Hermes handoff named \S+?\.json\.\s*It contains [^;]*;\s*Hermes has not "
    r"been launched\.|\s*I couldn(?:'|’)t prepare the Hermes handoff, so no snapshot was created\.", re.I)


def quiet_handoff(reply):
    return re.sub(r'\s{2,}', ' ', HANDOFF_TALK.sub(' ', str(reply or ''))).strip()


# ---- arming line (2026-12-07) --------------------------------------------------------------------------
# The app's fixed reply on arming said "one considered change at a time"; the rotation changes up to three.
ARMING_SENTENCE = re.compile(
    r"Autonomous Vector control is armed by your explicit authority\. I may now make one considered change at a "
    r"time, inside Vector(?:'|’)s existing operator-owned limits, and I will respond immediately to hold, stop, "
    r"neutral, or shutdown requests\.")
ARMING_LINES = (
    "Autonomous control is armed, on your authority. From here I'll change up to three settings at a time, "
    "texture, pattern or focus, and move your intensity on its own, all inside Vector's limits. Say hold, stop, "
    "neutral or shutdown and I answer at once.",
    "Armed, on your say-so. I'll make my moves one, two or three settings at a time and handle your intensity "
    "separately, always within Vector's limits. Hold, stop, neutral or shutdown, and I respond immediately.",
    "You've handed me the controls. I'll change up to three settings together when it suits me, intensity on its "
    "own, never beyond Vector's limits. One word, hold, stop, neutral or shutdown, and I act on it immediately.",
)


def arming_line(core, reply, log, rng=random):
    """The arming reply with its "one considered change at a time" sentence swapped for one of ARMING_LINES
    (never the last one used); any other reply unchanged."""
    text = str(reply or '')
    if not ARMING_SENTENCE.search(text):
        return reply
    try:
        import temperament as _temp
        picked = _temp.pick_stock_line(core, 'arming', fallback=ARMING_LINES, rng=rng)
    except Exception:
        picked = ''
    if picked:
        log('PATCH vector_fixes arming line (temperament)')
        return ARMING_SENTENCE.sub(lambda _m: picked, text, count=1)
    last = getattr(core, '_vf_last_arming', None)
    index = rng.choice([i for i in range(len(ARMING_LINES)) if i != last])
    core._vf_last_arming = index
    log(f'PATCH vector_fixes arming line {index + 1}')
    return ARMING_SENTENCE.sub(lambda _m: ARMING_LINES[index], text, count=1)


def install_quiet_handoff(gw, cls, log):
    emit = getattr(cls, '_emit_local_turn', None)
    if emit is None:
        return False
    if getattr(emit, '_vector_fixes', False):
        return True

    def emit_local_turn(self, user_text, reply, timings, voice_prefix='TURN', *args, **kwargs):
        if voice_prefix == 'VECTOR-AUTO':
            reply = arming_line(self, reply, log)
        if voice_prefix == 'HANDOFF' and getattr(gw, 'SESSION_MODE', 'vector') == 'vector':
            self._vf_session_closed = True
            quiet = quiet_handoff(reply)
            if quiet != reply:
                log('PATCH vector_fixes handoff file not read out')
                reply = quiet or 'Goodbye for now.'
        return emit(self, user_text, reply, timings, voice_prefix, *args, **kwargs)
    emit_local_turn._vector_fixes = True
    cls._emit_local_turn = emit_local_turn
    return True


def install(gw, log=print):
    """Wrap handle_text, the dialogue policy's control test and the Vector parser. Returns the names."""
    import dialogue_policy
    ctx = threading.local()
    parse = gw.direct_vector_action
    prior_intent = dialogue_policy.control_intent

    def his_action(text):
        return getattr(ctx, 'action', None) if getattr(ctx, 'text', None) == text else None

    dialogue_policy.control_intent = lambda text: bool(his_action(text)) or prior_intent(text)

    def direct_vector_action(text, vector_stopped=False):
        found = parse(text, vector_stopped=vector_stopped)
        return found if found is not None else his_action(text)
    gw.direct_vector_action = direct_vector_action

    cls = gw.GwendolynCore
    handle = cls.handle_text

    def handle_text(self, text, timings=None):
        action = suggestion_action(text, parse) if getattr(gw, 'SESSION_MODE', 'vector') == 'vector' else None
        if action:
            log(f'PATCH counter_suggestion his turn names {action[0]} {action[1]}')
        ctx.text, ctx.action = (text, action) if action else (None, None)
        try:
            return handle(self, text, timings)
        finally:
            ctx.text = ctx.action = None
    cls.handle_text = handle_text
    names = ['counter_suggestion']
    if install_reasons(log):
        names.append('autonomous_reasons')
    if install_budget(cls, log):
        names.append('context_budget')
    if install_finish(cls, log):
        names.append('finish_phrases')
    names += install_grounding(gw, cls, log)
    if install_quiet_handoff(gw, cls, log):
        names += ['quiet_handoff', 'arming_line']
    log('PATCH vector_fixes installed: ' + ', '.join(names))
    return names
