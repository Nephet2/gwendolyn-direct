"""Signal Lab conversation fixes (Gwendolyn-Turn-AB study, 2026-11-24). Signal mode only.

verified_receipt  A Signal Lab control change is spoken as done only when the app's own
                  strict live-readback check (_verified_control) passes. An accepted but
                  unconfirmed change gets a plain "couldn't confirm" receipt instead of
                  "Done", and is kept out of the ledger's executed list so later
                  narration cannot describe it as felt. Also fixes the neutral check:
                  the player publishes an empty lane as None, the check expected {}.
hedged_approval   "Yes, but not yet", "yeah, wait" and similar never approve a pending
                  Signal Lab offer.
natural_consent   A short spoken consent to a Conducted Session ("Yes, please begin.",
                  "Okay, go ahead.") starts it; hedges still do not.
signal_status     "So what changed?" soon after a control attempt is answered from the
                  verified outcome, in lane terms, with no LLM call and no new offer.
                  Also covers Conducted Session changes: a verified conductor change whose
                  announcement the user cut into is reported as having happened, and the
                  model is told it is live so a free-form reply cannot deny it.
conductor_noop    A Conducted Session design identical to what is already playing is not
                  sent, announced or narrated; the conductor simply waits for its next turn.
Heard tracking (heard_history / heard_store / heard_recap) is the Vector module
heard_tracking.py, unchanged.
"""
import re
import time

A = "(?:'|’)"
HEDGE = re.compile(
    r"\b(?:not yet|not now|not right now|not ready|wait|hold on|hang on|later|in a (?:minute|moment|bit|second)|"
    r"first|but|maybe|perhaps|actually|instead|rather|no|nope|don t|dont|do not|stop|leave)\b")
CONSENT = re.compile(
    r"(?:(?:ok|okay|alright|all right|right|mm+|well|then)\s+)*"
    r"(?:(?:yes|yeah|yep|yup|sure|absolutely|please|go ahead|do it|lets go|let s go)\s+)*"
    r"(?:yes|yeah|yep|yup|sure|absolutely|please|go ahead|do it|go on|lets go|let s go|"
    r"(?:i m |im |i am )?ready(?:\s+(?:to\s+(?:begin|start|go|proceed)|when you are|now|please))?|"
    r"(?:please\s+)?(?:begin|start|proceed)(?:\s+(?:it|now|then|please|the (?:conducted )?session|"
    r"your (?:conducted )?session|the conducted session please|your session please))?|"
    r"let s (?:begin|start|do it))(?:\s+(?:please|now|then))?")
UNVERIFIED_RECEIPT = {
    'signal_lab_apply': ("I sent that change to Signal Lab, but the live signal didn’t show it, so I can’t call it done. "
                         "Treat both lanes as still at their last verified state."),
    'signal_lab_heart_tempo': ("I asked Signal Lab to follow your heartbeat on the {target} lane, but its live rate didn’t "
                               "confirm it, so I can’t call it done. Treat that lane as unchanged."),
    'signal_lab_neutral': "Signal Lab did not confirm neutral, so please stop it manually.",
}
HONEST_RECEIPT = re.compile(
    rf"^(?:I sent that change to Signal Lab|I asked Signal Lab to follow|Signal Lab did not confirm|"
    rf"That (?:Signal Lab )?change didn{A}t take|The \w+ lane heart-tempo request was accepted|"
    rf"I don{A}t have a fresh Heart Phase reading|I couldn{A}t complete that Signal Lab design|Nothing changed\.|"
    rf"I can{A}t say it changed)", re.I)
STATUS_Q = re.compile(
    r"\b(?:what(?:'|’)?s|what (?:has|have|did)|what)\s+(?:just\s+|actually\s+|really\s+)?(?:changed?|happened)\b|"
    r"\b(?:did|has|have) (?:it|that|the change|anything|something|the signal) (?:work|take|go through|change|happen|"
    r"changed|worked|taken|actually (?:happen|change|work))\b|\bwhat did you (?:do|change|just do)\b|"
    r"\bis it (?:changed|set|on|done|neutral)\b|\bwhat(?:'|’)?s different\b|\b(?:anything|something) (?:changed|different)\b",
    re.I)
CONTROL_VERB = re.compile(
    r"\b(?:make|set|switch|change it|change the|shift|move|try|turn|raise|lower|increase|decrease|again|instead|"
    r"please do|match|sync|neutral(?:ise|ize)?)\b", re.I)
STATUS_WINDOW_S, STATUS_MAX_TURNS = 180, 2
CONTROL_TOOLS = {'signal_lab_apply', 'signal_lab_heart_tempo', 'signal_lab_neutral'}


def _normal(text):
    t = re.sub(r"let['’]s", 'let s', str(text or '').lower())
    return ' '.join(re.sub(r"[^a-z\s]", ' ', t).split())


def _neutral_lanes_ok(state):
    live = (state or {}).get('live') or {}
    return live.get('left_signal') in (None, {}) and live.get('right_signal') in (None, {})


def apply(gw, names, log=print):
    cls = gw.GwendolynCore
    applied = []
    if 'verified_receipt' in names:
        original_verified = cls._verified_control

        def verified_control(self, name, args, result):
            if original_verified(self, name, args, result):
                return True
            if name == 'signal_lab_neutral' and isinstance(result, dict):
                # The player publishes an emptied lane as None (signal_lab.py _publish_live_state);
                # the original check required {}. Everything else is still required.
                state = result.get('verification_state') or {}
                live = state.get('live') or {}
                return bool(result.get('status') == 'neutral_offline' and state.get('ok')
                            and state.get('last_command') is None and _neutral_lanes_ok(state)
                            and live.get('playing') is False
                            and (live.get('headphone_monitor') or {}).get('audible') is False)
            return False
        cls._verified_control = verified_control

        original_execute = cls.execute_tool

        def execute_tool(self, name, args):
            result = original_execute(self, name, args)
            if name in CONTROL_TOOLS and isinstance(result, dict) and result.get('ok'):
                verified = self._verified_control(name, args, result)
                self._signal_last_control = {'name': name, 'args': dict(args or {}), 'result': result,
                                             'outcome': 'verified' if verified else 'unverified',
                                             'at': time.monotonic()}
                ledger = getattr(self, 'last_action_ledger', None) or {}
                executed = ledger.get('executed') or []
                for item in reversed(executed):
                    if item.get('name') == name:
                        item['result'] = result  # keep the readback the check used
                        if not verified:
                            executed.remove(item)
                            ledger.setdefault('unverified', []).append(item)
                            log(f'PATCH verified_receipt held unconfirmed {name} out of the executed ledger')
                        break
            elif name in CONTROL_TOOLS:
                self._signal_last_control = {'name': name, 'args': dict(args or {}), 'result': result,
                                             'outcome': 'failed', 'at': time.monotonic()}
            return result
        cls.execute_tool = execute_tool

        original_confirmation = cls._grounded_confirmation

        def confirmation(self, ledger=None):
            current = self.last_action_ledger if ledger is None else ledger
            unverified = (current or {}).get('unverified') or []
            if unverified and not (current or {}).get('executed'):
                item = unverified[-1]
                target = str((item.get('args') or {}).get('target') or 'chosen')
                return UNVERIFIED_RECEIPT.get(item.get('name'), UNVERIFIED_RECEIPT['signal_lab_apply']).format(target=target)
            return original_confirmation(self, ledger)
        cls._grounded_confirmation = confirmation

        original_claim = cls._contains_unexecuted_action_claim

        def claim(text):
            if HONEST_RECEIPT.search(str(text or '').strip()):
                return False
            return original_claim(text)
        cls._contains_unexecuted_action_claim = staticmethod(claim)
        applied.append('verified_receipt')

    if 'hedged_approval' in names:
        original_approval = cls._looks_like_approval

        def looks_like_approval(text):
            if not original_approval(text):
                return False
            if HEDGE.search(_normal(text)):
                log(f'PATCH hedged_approval did not treat {text!r} as approval')
                return False
            return True
        cls._looks_like_approval = staticmethod(looks_like_approval)
        applied.append('hedged_approval')

    if 'natural_consent' in names:
        original_consent = cls._looks_like_conducted_consent

        def looks_like_consent(text):
            if original_consent(text):
                return True
            t = _normal(text)
            if not t or len(t.split()) > 8 or HEDGE.search(t):
                return False
            ok = bool(CONSENT.fullmatch(t))
            if ok:
                log(f'PATCH natural_consent accepted {text!r}')
            return ok
        cls._looks_like_conducted_consent = staticmethod(looks_like_consent)
        applied.append('natural_consent')

    if 'signal_status' in names:
        _apply_status(gw, cls, log)
        applied.append('signal_status')

    if 'conductor_noop' in names:
        # Outermost wrapper: an identical conductor design is never sent, so it is neither
        # announced, narrated nor recorded as the latest change.
        inner_execute = cls.execute_tool

        def execute_tool(self, name, args):
            if (name == 'signal_lab_apply' and getattr(self, 'conducted_session_active', False)
                    and getattr(getattr(self, 'director_thread', None), 'generation', None) is not None
                    and _same_as_live(gw, self, args)):
                log('PATCH conductor_noop skipped a conductor design identical to the live signal')
                return {'ok': False, 'noop': True, 'status': 'unchanged',
                        'error': 'conductor design matches the current signal; nothing sent'}
            return inner_execute(self, name, args)
        cls.execute_tool = execute_tool
        applied.append('conductor_noop')
    return applied


NOOP_TOLERANCE = 0.5  # semantic points out of 100


def _same_as_live(gw, core, args):
    try:
        state = core.signal_lab_get('/v1/state', timeout=1.0)
        # The Balance Trial holds a fixed level, so strength alone is not an audible change there.
        live = (state or {}).get('live') or {}
        # With the staged player's level band ticked, strength moves the level inside the band.
        fixed_level = live.get('texture_only_level') is not None and not (live.get('level_band') or {}).get('enabled')
        for lane in ('left', 'right'):
            current = gw._signal_semantic_baseline(state, lane)
            requested = (args or {}).get(lane) or {}
            for key, value in current.items():
                if fixed_level and key == 'intensity':
                    continue
                if abs(float(requested.get(key, value)) - float(value)) > NOOP_TOLERANCE:
                    return False
        return True
    except Exception:
        return False  # when in doubt, let the app's own path decide


# --- signal_status -------------------------------------------------------------
HELD = re.compile(rf"^(?:I don{A}t have a fresh Heart Phase reading|I couldn{A}t complete that Signal Lab design)")


def _lane_words(core, args, result=None):
    try:
        # The real readback lets a player-specific receipt (balance_trial) describe what actually changed.
        text = core._grounded_confirmation({'executed': [{'name': 'signal_lab_apply', 'args': args,
                                                          'result': result or {}}], 'failed': []})
        return re.sub(r'^Done\.\s*', '', text).split(' Signal Lab will')[0]
    except Exception:
        return ''


def _status_reply(core, record):
    name, args, outcome = record['name'], record.get('args') or {}, record['outcome']
    target = str(args.get('target') or 'left')
    if name == 'reference_rotation':  # Balance Trial reference rotation (balance_trial.py)
        if outcome == 'verified':
            return f"Yes. The {target} lane is now playing a texture from one of your reference files."
        if outcome == 'cancelled':
            return f"No. You cut in before I made that change, so the {target} lane kept its texture."
        return (f"I can’t say it changed. Signal Lab didn’t confirm the new reference on the {target} lane, "
                "so treat it as unchanged.")
    if name == 'game_level':  # Balance Trial level games (level_overlay.py trial_overlay)
        cue = str(args.get('cue') or '').strip()
        offset = round(float(args.get('offset') or 0.0))
        if cue == 'stop':
            return ("Yes. The game is over and both lanes are back at your baseline." if outcome == 'verified' else
                    "I can’t confirm the level went back to your baseline. Please check the trial window.")
        if cue == 'mercy' or (cue.lower().startswith('back to') and offset == 0):
            # level_overlay.py: mercy, or the end of a red light
            if outcome == 'verified':
                return "Yes. Both lanes are back at your baseline."
            if outcome == 'cancelled':
                return "No. You cut in before I finished, so the level stayed where it was."
            return "I can’t confirm the level went back to your baseline. Please check the trial window."
        if outcome == 'verified' and args.get('left') is not None and args.get('right') is not None \
                and abs(float(args['left']) - float(args['right'])) >= 0.5:
            # Per-lane intensity (2026-11-30): the lanes were set apart.
            # Where each lane now is, without claiming she set a lane that did not move (review M1).
            def where_lane(value):
                value = round(float(value))
                return ('at your baseline' if value == 0 else
                        f"{abs(value)}% {'above' if value > 0 else 'below'} your baseline")
            return (f"Yes. After “{cue.rstrip('.')}”, the left lane is {where_lane(args['left'])} "
                    f"and the right lane is {where_lane(args['right'])}.")
        if outcome == 'verified':
            where = ('back to your baseline' if offset == 0 else
                     f"to {abs(offset)}% {'above' if offset > 0 else 'below'} your baseline")
            return f"Yes. On “{cue.rstrip('.')}” I set both lanes {where}."
        if outcome == 'cancelled':
            return f"No. You cut in before “{cue.rstrip('.')}” finished, so the level stayed where it was."
        return f"I can’t say it changed. Signal Lab didn’t confirm the level for “{cue.rstrip('.')}”, so treat it as unchanged."
    if outcome == 'held':
        return "Nothing changed. I held that one back, so the signal is still where it was."
    if outcome == 'failed':
        return ("Nothing changed. Signal Lab rejected that request, so the signal is still at its last verified state."
                if name != 'signal_lab_neutral' else
                "Nothing changed. Signal Lab rejected neutral, so please stop it manually.")
    if outcome == 'unverified':
        if name == 'signal_lab_heart_tempo':
            return (f"I can’t say it changed. Signal Lab took the request, but the {target} lane’s live rate never "
                    "moved to your heartbeat, so treat it as unchanged.")
        if name == 'signal_lab_neutral':
            return "I can’t confirm neutral. Please stop Signal Lab manually."
        return ("I can’t say it changed. Signal Lab took the request, but the live signal still shows the earlier state, "
                "so treat both lanes as unchanged.")
    if outcome == 'verified':
        if name == 'signal_lab_heart_tempo':
            return (f"The {target} lane is now following your heartbeat." if args.get('mode') != 'off'
                    else "The heartbeat lock is off again.")
        if name == 'signal_lab_neutral':
            return "Signal Lab went to neutral; nothing is playing now."
        words = _lane_words(core, args, record.get('result'))
        return ("That change went through. " + words) if words else "That change went through."
    return None


PENDING_NOTE = (
    "\n\nVERIFIED SIGNAL LAB CHANGE ALREADY LIVE: Signal Lab verified this change and it is playing now, even though "
    "The user cut into its announcement: “{pending}” The app re-says that sentence just before your reply, so do "
    "not repeat it. Do not deny, doubt or apologise for that change, and do not claim any further change you have not "
    "made with a tool in this turn.")


def _pending_announcement(core):
    conductor = getattr(core, 'conductor', None)
    try:
        return (conductor.pending_text() or '').strip() if conductor is not None else ''
    except Exception:
        return ''


def _apply_status(gw, cls, log):
    original_handle = cls.handle_text

    def handle_text(self, text, timings=None):
        record = getattr(self, '_signal_status', None)
        last = getattr(self, '_signal_last_control', None)
        if last is not None and (record is None or last.get('at', 0) > record.get('control_at', record.get('at', 0))):
            # A change made outside a user turn (Conducted Session conductor) becomes the one to report.
            record = self._signal_status = dict(last, user_turns=0, at=time.monotonic(), control_at=last.get('at', 0),
                                                autonomous=True)
        t = str(text or '').strip()
        if record is not None:
            record['user_turns'] += 1
        conducted = getattr(self, 'conducted_session_active', False)
        if (record is not None and STATUS_Q.search(t) and not CONTROL_VERB.search(t) and len(t.split()) <= 12
                and record['user_turns'] <= STATUS_MAX_TURNS and time.monotonic() - record['at'] <= STATUS_WINDOW_S
                and (not conducted or record.get('autonomous'))):
            reply = _status_reply(self, record)
            if reply and record['outcome'] == 'verified' and _pending_announcement(self):
                # The interrupted announcement is re-said in front of this reply by _publish_reply.
                reply = "Yes, that change went through and it’s playing now."
            if reply:
                log(f"PATCH signal_status answered {t!r} from outcome={record['outcome']}")
                self.pending_signal_lab_proposal = ''  # an answer is not an offer
                self._emit_local_turn(t, reply, timings or gw.Timings(), 'TURN')
                return None
        before = last
        pending = _pending_announcement(self) if (record or {}).get('outcome') == 'verified' and (record or {}).get('autonomous') else ''
        original_prompt = self.system_prompt
        if pending:
            log('PATCH signal_status told the model an interrupted announcement is already live')
            self.system_prompt = original_prompt + PENDING_NOTE.format(pending=pending)
        try:
            result = original_handle(self, text, timings)
        finally:
            if pending and self.system_prompt != original_prompt:
                self.system_prompt = original_prompt
        after = getattr(self, '_signal_last_control', None)
        if after is not None and after is not before:
            self._signal_status = dict(after, user_turns=0, at=time.monotonic(), control_at=after.get('at', 0))
        else:
            last = next((h.get('content', '') for h in reversed(getattr(self, 'history', []))
                         if h.get('role') == 'assistant'), '')
            if last and HELD.search(last):
                self._signal_status = {'name': '', 'args': {}, 'outcome': 'held', 'at': time.monotonic(), 'user_turns': 0}
        return result
    cls.handle_text = handle_text
