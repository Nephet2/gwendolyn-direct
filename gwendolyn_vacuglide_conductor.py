"""Bounded VacuGlide session decisions using Vector's authoritative state."""
import re
from threading import RLock
from time import monotonic
from urllib.parse import urlsplit


class VacuGlideConductor:
    INTERVAL = 90
    TRIM_STEP = 5

    def __init__(self, app, clock=monotonic):
        self.app = app
        self.clock = clock
        self.lock = RLock()
        self.active = False
        self.held = False
        self.timed = False
        self.preference = 0
        self.last_script = None
        self.phase = 0
        self.revision = None
        self.due = 0
        self.planned = None

    def request(self, action, *, guarded=False, **payload):
        base = str(self.app.cfg["vector_base"]).rstrip("/")
        parsed = urlsplit(base)
        if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("The conducted session requires the local Vector Director API.")
        if guarded:
            payload["expected_revision"] = self.revision
        try:
            response = self.app.session.post(base + "/v1/vacuglide", json={"action": action, **payload}, timeout=8)
            reply = response.json()
        except (OSError, ValueError) as exc:
            raise ValueError("Vector did not confirm the requested VacuGlide change.") from exc
        if not response.ok or reply.get("ok") is not True:
            raise ValueError(reply.get("error") or "Vector did not confirm the requested VacuGlide change.")
        self.app._journal_event("vacuglide_conducted_action", {"action": action, "result": reply.get("mode")})
        return reply

    def state(self):
        try:
            return self.app.vector_get("/v1/vacuglide", timeout=1.0)
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError("Vector's VacuGlide state is unavailable.") from exc

    def handle(self, text):
        with self.lock:
            return self._handle(text)

    def _handle(self, text):
        phrase = text.strip().lower().replace("’", "'").rstrip(".!?")
        phrase = re.sub(r"^(?:gwendolyn|natasha)[,\s]+", "", phrase)
        phrase = re.sub(r"^(?:(?:can|could|would) you |please )+", "", phrase)
        phrase = re.sub(r",? please$", "", phrase)
        from gwendolyn_vacuglide import uses_vacuglide
        explicit = re.fullmatch(r"(?:start|begin) (?:a )?conducted vacu(?:um )?\s*glid(?:e|er) session", phrase)
        generic = re.fullmatch(r"(?:start|begin) (?:a )?conducted session", phrase)
        start = bool(explicit or (generic and uses_vacuglide(getattr(self.app, "profile", {}))))
        if re.fullmatch(r"(?:start|begin) (?:an? )?(?:conducted|autonomous) vector session", phrase):
            self.active = False
            self.planned = None
            return None
        if not start and not self.active:
            return None
        try:
            if start:
                state = self.state()
                if not state.get("playing") or state.get("ownership") != "vector":
                    return "Start VacuGlide playback in Vector, then ask me to conduct the session."
                self.app.vector_autonomous_active = False
                self.app.vector_autonomous_held = False
                self.app.pending_proposal_action = None
                self.app.pending_proposal_text = ""
                self.app.pending_proposal_at = 0.0
                self.active, self.held, self.timed = True, False, False
                self.revision = state["stop_revision"]
                self.phase, self.preference, self.last_script = 0, 0, None
                self.planned = None
                self.due = self.clock() + self.INTERVAL
                self.app._journal_event("vacuglide_conducted_started", {"mode": state.get("mode")})
                return "I'll conduct VacuGlide from its current setting. I'll start by letting this rhythm settle."
            if re.fullmatch(r"(?:stop|end)(?: (?:the )?(?:conducted (?:vacuglide )?session|vacuum glide|vacuglide))?", phrase):
                self.active = False
                reply = self.request("stop")
                return ("The conducted session has ended and Vector confirmed the stop."
                        if reply.get("state") == "stopped" and reply.get("stop_verified") is True else "I ended the conducted session. The stop is unconfirmed.")
            if re.fullmatch(r"(?:mercy|pause|hold(?: it)?|give me a break)(?: (?:the )?(?:vacuum glide|vacuglide))?", phrase):
                self.held, self.timed = True, False
                self.planned = None
                reply = self.request("stop")
                self.revision = reply.get("stop_revision")
                return ("The device reports paused. I'll wait for you to ask me to restart."
                        if reply.get("state") == "stopped" and reply.get("stop_verified") is True else "I requested a pause. Vector hasn't confirmed the stop.")
            if re.fullmatch(r"(?:restart|resume|continue|start)(?: (?:the )?(?:conducted (?:vacuglide )?session|vacuum glide|vacuglide))?", phrase):
                if not (self.held or self.timed):
                    return "The conducted session is still running."
                state = self.state()
                if state.get("stop_revision") != self.revision:
                    self.active = False
                    return "The operator stopped this session. Start playback in Vector before conducting again."
                if state.get("mode") in ("mfp", "blend") and not state.get("mfp_motion_ready"):
                    return "MFP has no live motion yet. I'll stay paused."
                reply = self.request("start", guarded=True)
                if not reply.get("playing"):
                    return "Vector did not confirm that playback resumed."
                self.held, self.timed = False, False
                self.due = self.clock() + self.INTERVAL
                return "Vector restored the selected playback source."
            from gwendolyn_vacuglide import command_from_text
            command = command_from_text(text)
            if command and command[0] in ("trim", "trim_delta", "follow_manual"):
                self.planned = None
                if self.held or self.timed:
                    return "Playback is paused. Ask me to restart before changing the conducted setting."
                action, value = command
                if action == "follow_manual":
                    reply = self.request("conducted_manual", guarded=True)
                    applied = min(reply["manual_speed_percent"], reply["max_speed_percent"])
                    return f"Vector selected Manual Speed at {applied:g} percent."
                if action == "trim_delta":
                    value = max(0, min(100, self.state()["trim_percent"] + value))
                reply = self.request("conducted_trim", guarded=True, speed_percent=value)
                from gwendolyn_vacuglide import trim_confirmation
                return trim_confirmation(reply, self.state())
            if re.search(r"\b(?:too fast|too strong|too intense|go slower|slow (?:it|down)|gentler|less intense)\b", phrase):
                self.preference = -1
                self.planned = None
                return "I'll ease the next change."
            if re.search(r"\b(?:faster please|more of a challenge|too slow|a little faster)\b", phrase):
                self.preference = 1
                self.planned = None
                return "I'll use that when I choose the next change."
        except (ValueError, KeyError) as exc:
            return str(exc)
        return None

    def tick(self, state):
        with self.lock:
            if not self.active:
                return None
            if state.get("stop_revision") != self.revision or state.get("ownership") != "vector":
                self.active = False
                return "I'll end the conducted VacuGlide session here."
            if self.held:
                return None
            if self.timed:
                if state.get("timed_pause_active"):
                    return None
                self.timed = False
                if not state.get("playing"):
                    self.held = True
                self.due = self.clock() + self.INTERVAL
                return None
            if not state.get("playing"):
                self.active = False
                return "VacuGlide playback ended. I've ended the conducted session."
            if self.app.current_state != "READY" or self.app.recording:
                return None
            try:
                if self.planned is not None:
                    mode, trim, ready_at, action, args, confirm = self.planned
                    if state.get("mode") != mode or state.get("trim_percent") != trim:
                        self.planned = None
                        return None
                    if self.clock() >= ready_at and not getattr(self.app, "_vacuglide_feedback", None):
                        self.planned = None
                        return confirm(self.request(action, guarded=True, **args))
                    return None
                if self.clock() < self.due:
                    return None
                self.due = self.clock() + self.INTERVAL
                return self._next(state)
            except (ValueError, KeyError) as exc:
                return str(exc)

    def _plan(self, state, action, notice, confirm, **args):
        self.planned = (state["mode"], state["trim_percent"], self.clock() + 3, action, args, confirm)
        return notice

    def _next(self, state):
        trim = state["trim_percent"]
        if self.preference:
            target = max(0, min(100, trim + self.TRIM_STEP * self.preference))
            self.preference = 0

            def confirm(reply):
                from gwendolyn_vacuglide import trim_confirmation
                return trim_confirmation(reply, self.state())

            notice = "I'll ease the trim a little." if target < trim else "I'll raise the trim a little."
            return self._plan(state, "conducted_trim", notice, confirm, speed_percent=target)
        if self.phase == 0:
            entries = self.request("catalog").get("scripts", [])
            eligible = [item for item in entries if item["id"] != self.last_script] or entries
            if eligible:
                reference = state.get("targets_percent", {}).get("mfp", trim)
                chosen = min(eligible, key=lambda item: abs(trim * item["average_speed"] / item["peak_speed"] - reference))
                description = str(chosen.get("description") or "").strip()
                notice = f"I'll switch to {chosen['name']} for this part."
                if description:
                    notice += " " + description

                def confirm(reply):
                    if reply.get("mode") != "script":
                        raise ValueError("Vector did not confirm Script mode.")
                    self.last_script = chosen["id"]
                    self.phase = 1
                    return f"Vector confirmed {reply['script_name']} is selected."

                return self._plan(state, "load_script", notice, confirm, script_id=chosen["id"])
            self.phase = 1
        if self.phase == 1:
            def confirm(reply):
                if reply.get("mode") != "manual":
                    raise ValueError("Vector did not confirm Manual Speed.")
                self.phase = 2
                applied = min(reply["manual_speed_percent"], reply["max_speed_percent"])
                return f"Vector set Manual Speed to {applied:g} percent."

            return self._plan(state, "conducted_manual", "I'll settle into a steady Manual rhythm.", confirm)
        if self.phase == 2:
            def confirm(reply):
                self.revision = reply.get("stop_revision")
                if reply.get("state") != "stopped" or reply.get("stop_verified") is not True:
                    raise ValueError("Vector did not confirm the pause.")
                self.timed = True
                self.phase = 3
                return "The device reports paused. Vector will try to resume in thirty seconds."

            return self._plan(state, "timed_pause", "I'll pause for thirty seconds.", confirm)
        if state.get("mfp_motion_ready"):
            def confirm(reply):
                if reply.get("mode") != "mfp":
                    raise ValueError("Vector did not confirm Follow MFP.")
                self.phase = 0
                return "Vector switched back to MFP."

            return self._plan(state, "follow_mfp", "I'll go back to following MFP's rhythm.", confirm)
        return None


def conducted_command(app, text):
    controller = getattr(app, "_vacuglide_conductor", None)
    if controller is None:
        controller = app._vacuglide_conductor = VacuGlideConductor(app)
    return controller.handle(text)
