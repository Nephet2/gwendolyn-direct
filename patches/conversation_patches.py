"""Conversation pipeline fixes (deployed 2026-11-24 from the Gwendolyn-Turn-AB harness).

Installed by conversation_fixes.install(); code below the header is identical to the
harness version that was measured (harness/pipeline_patches.py).

honest_failure     A failed / unverified receipt from the app itself is spoken as
                   is, instead of being caught by the execution-claim gate and
                   rewritten into vague filler.
natural_approval   "Shall I ...?" counts as a proposal cue, and a short ordinary
                   yes ("mm, yes, go on then", "sure, do that") binds to the one
                   pending offer. Negations and hedges never bind.
announce_reason    A verified approved change is announced once with the
                   narrative reason taken from the proposal Natasha made.
status_answer      "So what changed?" soon after a change attempt is answered from
                   the action ledger (no LLM call); after a failed / unconfirmed
                   change the blocked-claim path keeps the story instead of making
                   a new offer; honest "nothing changed" wording passes the gate.
(heard_history, heard_store and heard_recap live in heard_tracking.py.)
"""
import re
import time

A = "(?:'|’)"
FAILURE_RECEIPT = re.compile(
    rf"^(?:That (?:Signal Lab )?change didn{A}t take|Vector accepted the request, but I couldn{A}t confirm|"
    rf"I haven{A}t changed Vector|That Vector change wasn{A}t executed|I tried the scheduled change|"
    rf"I requested a change, but couldn{A}t verify)", re.I)
AFFIRM = re.compile(
    r"^(?:(?:mm+|hm+|oh|ok|okay|alright|all right|right|well|then)\s+)*"
    r"(?:yes|yeah|yep|yup|sure|please|go on|go ahead|go for it|do it|do that|let us|lets|lovely|perfect|"
    r"sounds (?:good|great|lovely|perfect)|that (?:sounds|would be) (?:good|great|lovely|nice|perfect))\b")
NEGATE = re.compile(r"\b(?:no|not|don t|dont|wait|stop|leave|hold|later|maybe|actually|instead|rather|but)\b")
SHALL_I = r"shall i|should i|would you like me to|want me to|do you want me to"


def _normal(text):
    t = re.sub(r"let['’]s", 'let us', str(text).lower())
    return ' '.join(re.sub(r"[^a-z\s]", ' ', t).split())


def apply(gw, names, log=print):
    cls = gw.GwendolynCore
    applied = []
    if 'honest_failure' in names:
        original_claim = cls._contains_unexecuted_action_claim

        def claim(text):
            if FAILURE_RECEIPT.search(str(text or '').strip()):
                return False
            return original_claim(text)
        cls._contains_unexecuted_action_claim = staticmethod(claim)
        applied.append('honest_failure')

    if 'natural_approval' in names:
        gw.PROPOSAL_CUE_RE = re.compile(gw.PROPOSAL_CUE_RE.pattern[:-3] + '|' + SHALL_I + r')\b', re.I) \
            if gw.PROPOSAL_CUE_RE.pattern.endswith(')\\b') else re.compile(
                '(?:' + gw.PROPOSAL_CUE_RE.pattern + r')|\b(?:' + SHALL_I + r')\b', re.I)
        import dialogue_policy
        import time
        original_pending = dialogue_policy.pending_approval

        def pending(core, text):
            if original_pending(core, text):
                return True
            t = _normal(text)
            if not t or len(t.split()) > 8 or NEGATE.search(t) or not AFFIRM.search(t):
                return False
            action = getattr(core, 'pending_proposal_action', None)
            proposal = getattr(core, 'pending_proposal_text', '')
            if not action or not proposal or time.monotonic() - getattr(core, 'pending_proposal_at', 0) > 90:
                return False
            history = getattr(core, 'history', [])
            if not history or history[-1].get('role') != 'assistant' or history[-1].get('content') != proposal:
                return False
            if proposal.count('?') != 1 or core._proposal_mentions_multiple_actions(proposal):
                return False
            if gw.direct_vector_action(proposal, vector_stopped=False) != action:
                return False
            log(f'PATCH natural_approval bound {text!r} to {action[0]}')
            return True
        dialogue_policy.pending_approval = pending
        applied.append('natural_approval')

    if 'announce_reason' in names:
        original_confirmation = cls._grounded_confirmation

        def confirmation(self, ledger=None):
            receipt = original_confirmation(self, ledger)
            ctx = getattr(self, 'dialogue_thread', None)
            proposal = getattr(self, 'pending_proposal_text', '') or ''
            current = self.last_action_ledger if ledger is None else ledger
            executed = (current or {}).get('executed') or []
            if (ledger is not None or not getattr(ctx, 'approval', False) or not proposal or len(executed) != 1
                    or (current or {}).get('failed') or FAILURE_RECEIPT.search(receipt)):
                return receipt
            item = executed[0]
            if not self._verified_control(item.get('name', ''), item.get('args') or {}, item.get('result') or {}):
                return receipt
            sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', proposal) if s.strip()]
            story = [s for s in sentences if not s.endswith('?') and not gw.has_proposal_cue(s)
                     and not gw.direct_vector_action(s, vector_stopped=False)]
            if not story:
                return receipt
            reason = story[0]
            reply = re.sub(r'^Done\.\s*', '', receipt).rstrip('.') + '. ' + reason
            log('PATCH announce_reason added narrative reason to verified receipt')
            return reply
        cls._grounded_confirmation = confirmation
        applied.append('announce_reason')

    if 'status_answer' in names:
        _apply_status_answer(gw, cls, log)
        applied.append('status_answer')
    return applied


# --- status_answer -----------------------------------------------------------
# "So what changed?" after a change attempt is a question about the controller,
# not the story. Answer it from the action ledger, without an LLM call; after a
# failed or unconfirmed attempt, never turn a blocked claim into a new offer;
# and let honest "nothing changed" wording through the execution-claim gate.

STATUS_Q = re.compile(
    r"\b(?:what(?:'|’)?s|what (?:has|have|did)|what)\s+(?:just\s+|actually\s+|really\s+)?(?:changed?|happened)\b|"
    r"\b(?:did|has|have) (?:it|that|the change|anything|something|vector) (?:work|take|go through|change|happen|changed|worked|taken)\b|"
    r"\bwhat did you (?:do|change|just do)\b|\bis it (?:changed|set|on|done)\b|\bwhat(?:'|’)?s different\b|"
    r"\b(?:anything|something) (?:changed|different)\b", re.I)
CONTROL_VERB = re.compile(
    r"\b(?:make|set|switch|change it|change the|shift|move|try|turn|raise|lower|increase|decrease|again|instead|please do)\b", re.I)
HONEST_UNCHANGED = re.compile(
    rf"\b(?:(?:left|kept) (?:vector|it|everything|things|the \w+(?: \w+)?) (?:exactly |just )?(?:as|where) (?:it|they) (?:was|were|is|are)|"
    rf"nothing (?:has |actually |really )?changed|(?:is|are|remains?|stays?|stayed) (?:still )?unchanged|"
    rf"didn{A}t (?:take|go through|change|work|apply)|couldn{A}t (?:confirm|verify))\b", re.I)
LABELS = {
    'vector_set_variation': ('variation', 'variation'),
    'vector_set_texture': ('texture', 'texture'),
    'vector_set_top_focus': ('top focus', 'top_focus'),
    'vector_set_bottom_focus': ('bottom focus', 'bottom_focus'),
    'vector_set_targeting': ('targeting pattern', 'preset'),
    'vector_set_primary_spatial': ('spatial pattern', 'primary_spatial'),
    'vector_set_symphony_mix': ('symphony mix', 'symphony_mix'),
    'vector_set_prostate_harmony': ('prostate harmony', 'prostate_harmony'),   # 2026-12-12 (vector_harmony)
    'vector_trigger_event': ('effect', 'event'),
}
VALUE_LABELS = {
    'top_moving_focus': 'Moving Focus',
    'top_depth_spread': 'Depth Spread',
    'top_split_stroke_cascade': 'Split-Stroke Cascade',
    'mcb_tease': 'Tease',
    'mcb_calm': 'Calm',
    'mcb_release': 'Release',
    'clutch_tranquil': 'Tranquil',
    'clutch_pulse_wobble': 'Pulse wobble',
    'pulse_width_shift': 'Pulse-width shift',
    'mcb_throb': 'Throb',
    'mcb_intensity_build': 'Intensity build',
    'Unison (same as Primary)': 'Unison',   # 2026-12-12 prostate harmony labels, as she says them
    'Tidal Swell (lagging)': 'Tidal Swell',
}
STATUS_WINDOW_S = 180
STATUS_MAX_TURNS = 2


def _last_attempt(ledger):
    ledger = ledger or {}
    for key in ('failed', 'executed', 'requested'):
        items = ledger.get(key) or []
        if items:
            return key, items[-1]
    return None, None


def _outcome(core, ledger):
    """'verified' | 'unverified' | 'failed' | None for the last attempt in a ledger."""
    executed = (ledger or {}).get('executed') or []
    failed = (ledger or {}).get('failed') or []
    requested = (ledger or {}).get('requested') or []
    if executed:
        item = executed[-1]
        result = item.get('result') or {}
        accepted = result.get('accepted')
        if result.get('noop'):
            return 'noop'
        if (not result.get('ok') or result.get('error')
                or (isinstance(accepted, dict) and (accepted.get('ok') is False or accepted.get('error')))):
            return 'failed'
        try:
            ok = core._verified_control(item.get('name', ''), item.get('args') or {}, result)
        except Exception:
            ok = False
        return 'verified' if ok else 'unverified'
    if failed or requested:
        return 'failed'
    return None


def _status_reply(core, record):
    item = record['item'] or {}
    name = item.get('name', '')
    args = item.get('args') or {}
    label, key = LABELS.get(name, ('setting', None))
    wanted = args.get(key) if key else None
    wanted = VALUE_LABELS.get(wanted, wanted)
    state = getattr(core, 'current_vector_semantic', None) or {}
    current = state.get(key) if key else None
    current = VALUE_LABELS.get(current, current)
    outcome = record['outcome']
    if outcome == 'failed':
        if wanted and current and str(current).lower() != str(wanted).lower():
            return f"Nothing changed. The switch to {wanted} didn’t go through, so the {label} is still {current}."
        if wanted:
            return f"Nothing changed. The switch to {wanted} didn’t go through, so I’ve left the {label} as it was."
        return "Nothing changed. That switch didn’t go through, so I’ve left Vector as it was."
    if outcome == 'unverified':
        if wanted and current and str(current).lower() != str(wanted).lower():
            return (f"I can’t say it changed. Vector took the request, but I couldn’t confirm it: "
                    f"the {label} still reads {current}, not {wanted}.")
        return (f"I can’t say it changed. Vector took the request, but I couldn’t confirm the {label}"
                + (f" is now {wanted}." if wanted else "."))
    if outcome == 'noop':
        return f"Nothing needed changing. The {label} was already {wanted or current}." if (wanted or current) else \
            "Nothing needed changing; that setting was already active."
    if outcome == 'verified':
        return f"The {label} went to {wanted}." if wanted else "That change went through."
    return None


def _apply_status_answer(gw, cls, log):
    original_handle = cls.handle_text

    def handle_text(self, text, timings=None):
        record = getattr(self, '_status_record', None)
        t = str(text or '').strip()
        if record is not None:
            record['user_turns'] += 1
        is_status = (record is not None and STATUS_Q.search(t) and not CONTROL_VERB.search(t)
                     and len(t.split()) <= 10 and record['user_turns'] <= STATUS_MAX_TURNS
                     and time.monotonic() - record['at'] <= STATUS_WINDOW_S)
        if is_status:
            reply = _status_reply(self, record)
            if reply:
                log(f"PATCH status_answer answered {t!r} from ledger outcome={record['outcome']}")
                timings = timings or gw.Timings()
                # A status answer is not an offer; drop any stale pending offer too.
                self.pending_proposal_action = None
                self.pending_proposal_text = ''
                self.pending_proposal_at = 0.0
                self._emit_local_turn(t, reply, timings, 'TURN')
                return None
        result = original_handle(self, text, timings)
        ledger = getattr(self, 'last_action_ledger', None) or {}
        outcome = _outcome(self, ledger)
        if outcome:
            _, item = _last_attempt(ledger)
            self._status_record = {'outcome': outcome, 'item': dict(item or {}), 'at': time.monotonic(),
                                   'user_turns': 0}
        return result
    cls.handle_text = handle_text

    original_rewrite = cls._rewrite_unsupported_execution

    def rewrite(self, draft, base_messages, pending_action=None):
        record = getattr(self, '_status_record', None)
        if (pending_action and record and record['outcome'] in ('failed', 'unverified')
                and record['user_turns'] <= STATUS_MAX_TURNS):
            # The caller has already stored the inferred action as pending; clear
            # it so a later "yes" cannot execute an offer that was never spoken.
            self.pending_proposal_action = None
            self.pending_proposal_at = 0.0
            log('PATCH status_answer suppressed fallback proposal after a failed/unconfirmed change')
            return original_rewrite(self, draft, base_messages, None)
        return original_rewrite(self, draft, base_messages, pending_action)
    cls._rewrite_unsupported_execution = rewrite

    original_claim = cls._contains_unexecuted_action_claim

    def claim(text):
        pieces = re.split(r'(?<=[.!?])\s+|\n+', str(text or ''))
        kept = [p for p in pieces if p.strip() and not HONEST_UNCHANGED.search(p)]
        if len(kept) != len([p for p in pieces if p.strip()]):
            return original_claim(' '.join(kept)) if kept else False
        return original_claim(text)
    cls._contains_unexecuted_action_claim = staticmethod(claim)
