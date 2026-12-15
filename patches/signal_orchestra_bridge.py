"""Gwendolyn integration bridge for Signal Lab v0.9 (Semantic Presets, Funscript Orchestra, Symphony Mixer, and per-channel ±15%)."""
from __future__ import annotations

import ast
import json
import re
import time
from typing import Any


SEMANTIC_PRESETS = ("Smoothest", "Smooth", "Normal", "Rough", "Roughest")

ORCHESTRA_STYLES = (
    "velvet_unison",
    "octave_counterpoint",
    "hemiola_weave",
    "shimmer_swell",
    "call_and_response",
    "tidal_surge",
    "syncopated_spark",
    "deep_undertow",
    "flutter_cascade",
    "crescendo_lock",
)

SYMPHONY_MIXES = (
    "Balanced Classic",
    "Velvet Drift",
    "Kinetic Pulse",
    "Invert Counterpoint",
)

EXTRA_SIGNAL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "signal_lab_set_preset",
            "description": (
                "Select one of Signal Lab's semantic signal presets (Smoothest, Smooth, Normal, Rough, Roughest) "
                "which also sets its linked Channel B Harmony style and safe modulation envelope."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": list(SEMANTIC_PRESETS)},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "signal_lab_set_orchestra",
            "description": (
                "Adjust Funscript Orchestra mode: Channel B Harmony style (10 styles), Symphony Mix routing, "
                "or Volume & Response primary_ceiling (0.1-1.0) / rest_level (0.0-1.0)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "orchestra_style": {"type": "string", "enum": list(ORCHESTRA_STYLES)},
                    "symphony_mix": {"type": "string", "enum": list(SYMPHONY_MIXES)},
                    "primary_ceiling": {"type": "number", "minimum": 0.1, "maximum": 1.0},
                    "rest_level": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "signal_lab_set_level",
            "description": (
                "Adjust Channel A (left) and/or Channel B (right) output level within the operator's ±15% band "
                "during Gwendolyn or Funscript Orchestra playback (respecting Ch A / Ch B permissions)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "left": {"type": "number", "minimum": -15, "maximum": 15},
                    "right": {"type": "number", "minimum": -15, "maximum": 15},
                    "transition_seconds": {"type": "number", "minimum": 0.2, "maximum": 5.0},
                },
            },
        },
    },
]


def _vocab_prompt(live_state: dict[str, Any] | None) -> str:
    live = (live_state or {}).get("live") or {}
    mode = str(live.get("texture_mode") or "")
    orch = live.get("orchestra") or {}
    band = live.get("level_band") or {}
    parts = [
        "SIGNAL LAB VOCABULARY:",
        "- Semantic Presets (`signal_lab_set_preset`): Smoothest, Smooth, Normal, Rough, Roughest.",
    ]
    if mode == "Funscript Orchestra" or orch.get("active"):
        parts.append(
            f"- FUNSCRIPT ORCHESTRA ACTIVE: L0={orch.get('l0_position')}%, cadence={orch.get('stroke_hz')} Hz, "
            f"energy={orch.get('energy')}, Ch B Harmony='{orch.get('style_label')}', Symphony Mix='{orch.get('symphony_mix')}'."
        )
        parts.append(
            "- You can shape Funscript Orchestra live with `signal_lab_set_orchestra` "
            "(10 Ch B Harmony styles: velvet_unison, octave_counterpoint, hemiola_weave, shimmer_swell, "
            "call_and_response, tidal_surge, syncopated_spark, deep_undertow, flutter_cascade, crescendo_lock; "
            "4 Symphony Mixes: Balanced Classic, Velvet Drift, Kinetic Pulse, Invert Counterpoint; plus primary_ceiling / rest_level)."
        )
    if band.get("enabled"):
        ch_a = "ON" if band.get("left_enabled", True) else "OFF"
        ch_b = "ON" if band.get("right_enabled", True) else "OFF"
        parts.append(
            f"- ±15% LEVEL BAND ENABLED (Ch A: {ch_a}, Ch B: {ch_b}): use `signal_lab_set_level` for independent Channel A/B adjustments."
        )
    return "\n".join(parts)


def install(gw: Any, log: Any = print) -> None:
    """Install Signal Lab v0.9 tools and vocabulary onto GwendolynCore."""
    cls = gw.GwendolynCore
    if getattr(cls, "_signal_orchestra_bridge_installed", False):
        return
    cls._signal_orchestra_bridge_installed = True

    if isinstance(getattr(gw, "TOOLS", None), list) and isinstance(getattr(gw, "TOOLS_BY_NAME", None), dict):
        for extra in EXTRA_SIGNAL_TOOLS:
            ename = extra["function"]["name"]
            if ename not in gw.TOOLS_BY_NAME:
                gw.TOOLS.append(extra)
                gw.TOOLS_BY_NAME[ename] = extra

    orig_conducted = getattr(gw, "is_conducted_session_start_command", None)
    if callable(orig_conducted):
        def is_conducted_session_start_command(text):
            if orig_conducted(text):
                return True
            t = str(text or "").lower()
            return bool(re.search(r"\bconduct\b.*\b(?:session|funscript|orchestra|autonomously|autonomous|it|this)\b", t))
        gw.is_conducted_session_start_command = is_conducted_session_start_command

    orig_intent = getattr(gw, "is_signal_lab_intent", None)
    if callable(orig_intent):
        def is_signal_lab_intent(text):
            if orig_intent(text):
                return True
            if getattr(gw, "SESSION_MODE", "") == "signal_lab":
                norm = re.sub(r"[^a-z0-9.]+", " ", str(text or "").lower())
                if re.search(
                    r"\b(?:preset|smoothest|smooth|normal|rough|roughest|symphony|harmony|orchestra|"
                    r"funscript|volume|louder|quieter|softer|stronger|channel a|channel b|ch a|ch b|"
                    r"ceiling|rest level|tidal|hemiola|counterpoint|unison|shimmer|undertow|spark|cascade|crescendo)\b",
                    norm,
                ):
                    return True
            return False
        gw.is_signal_lab_intent = is_signal_lab_intent

    orig_select = getattr(gw, "select_tools_for_turn", None)
    if callable(orig_select):
        def select_tools_for_turn(text, pending_proposal=""):
            tools = list(orig_select(text, pending_proposal) or [])
            if getattr(gw, "SESSION_MODE", "") == "signal_lab" and tools:
                existing = {
                    (t.get("function") or {}).get("name")
                    for t in tools
                    if isinstance(t, dict)
                }
                for extra in EXTRA_SIGNAL_TOOLS:
                    if extra["function"]["name"] not in existing:
                        tools.append(extra)
            return tools
        gw.select_tools_for_turn = select_tools_for_turn

    def _record_action(core: Any, name: str, args: dict[str, Any], before_state: Any, res: dict[str, Any]) -> None:
        after_state = core._control_state_snapshot(name) if hasattr(core, "_control_state_snapshot") else None
        journal_event = getattr(core, "_journal_event", None)
        if callable(journal_event):
            journal_event(
                "control_action_executed" if res.get("ok") else "control_action_failed",
                {
                    "name": name,
                    "args": dict(args or {}),
                    "ok": bool(res.get("ok")),
                    "verified": bool(res.get("ok")),
                    "verification_status": "verified" if res.get("ok") else "unverified",
                    "status": res.get("status"),
                    "noop": False,
                    "error": res.get("error"),
                    "before_state": before_state,
                    "after_state": after_state,
                },
            )
        if res.get("ok") and hasattr(core, "conducted_decision_count"):
            core.conducted_decision_count = int(getattr(core, "conducted_decision_count", 0) or 0) + 1

    orig_exec = cls.execute_tool
    def execute_tool(self, name, args):
        if name == "signal_lab_set_preset":
            before_state = self._control_state_snapshot(name) if hasattr(self, "_control_state_snapshot") else None
            preset_name = str((args or {}).get("name") or "").strip()
            try:
                res = self.signal_lab_post("/v1/director/preset", {"name": preset_name})
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            _record_action(self, name, {"name": preset_name}, before_state, res)
            log(f"SIGNAL ORCHESTRA BRIDGE preset -> {preset_name} ok={res.get('ok')}")
            return res
        if name == "signal_lab_set_orchestra":
            before_state = self._control_state_snapshot(name) if hasattr(self, "_control_state_snapshot") else None
            payload = {k: v for k, v in (args or {}).items() if v is not None}
            if "primary_ceiling" in payload:
                payload["primary_ceiling"] = max(0.1, min(1.0, float(payload["primary_ceiling"])))
            if "rest_level" in payload:
                payload["rest_level"] = max(0.0, min(1.0, float(payload["rest_level"])))
            try:
                res = self.signal_lab_post("/v1/director/orchestra", payload)
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            _record_action(self, name, payload, before_state, res)
            log(f"SIGNAL ORCHESTRA BRIDGE orchestra -> {payload} ok={res.get('ok')}")
            return res
        if name == "signal_lab_set_level":
            before_state = self._control_state_snapshot(name) if hasattr(self, "_control_state_snapshot") else None
            payload = {k: v for k, v in (args or {}).items() if v is not None}
            payload.setdefault("transition_seconds", 1.5)
            try:
                res = self.signal_lab_post("/v1/director/level", payload)
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            _record_action(self, name, payload, before_state, res)
            log(f"SIGNAL ORCHESTRA BRIDGE level -> {payload} ok={res.get('ok')}")
            return res
        if name == "signal_lab_apply" and getattr(gw, "SESSION_MODE", "") == "signal_lab":
            try:
                snap = self.signal_lab_get("/v1/state", timeout=0.6) or {}
            except Exception:
                snap = {}
            if (snap.get("live") or {}).get("texture_mode") == "Funscript Orchestra":
                # Translate legacy signal_lab_apply into Funscript Orchestra preset instead of failing 400
                tex = float(((args or {}).get("left") or {}).get("texture", 50.0))
                idx = min(4, max(0, int(round((100.0 - tex) / 25.0))))
                chosen = SEMANTIC_PRESETS[idx]
                log(f"SIGNAL ORCHESTRA BRIDGE translated signal_lab_apply(tex={tex}) -> preset={chosen}")
                return self.execute_tool("signal_lab_set_preset", {"name": chosen})
        return orig_exec(self, name, args)
    cls.execute_tool = execute_tool

    orig_handle = getattr(cls, "_handle_current_text", None)
    if callable(orig_handle):
        def _handle_current_text(self, text, timings, *args, **kwargs):
            if getattr(gw, "SESSION_MODE", "") == "signal_lab" and gw.is_signal_lab_intent(text):
                if not gw.is_conducted_session_start_command(text) and not re.search(r"\b(?:neutral|clear|reset)\b", str(text or ""), re.I):
                    try:
                        snap = self.signal_lab_get("/v1/state", timeout=0.8) or {}
                    except Exception:
                        snap = {}
                    if (snap.get("live") or {}).get("texture_mode") == "Funscript Orchestra":
                        reply = conduct_funscript_orchestra(self, snap, log, user_request=text)
                        if reply:
                            self._emit_local_turn(text, reply, timings, "SIGNAL-ORCHESTRA")
                            return
            return orig_handle(self, text, timings, *args, **kwargs)
        cls._handle_current_text = _handle_current_text

    orig_chat = getattr(cls, "ollama_chat", None)
    if callable(orig_chat):
        def ollama_chat(self, messages, tools=None, phase="turn"):
            if getattr(gw, "SESSION_MODE", "") == "signal_lab" and str(phase or "") in ("first-pass", "turn"):
                try:
                    snap = self.signal_lab_get("/v1/state", timeout=0.6) or {}
                except Exception:
                    snap = {}
                note = _vocab_prompt(snap)
                messages = list(messages) + [{"role": "system", "content": note}]
            return orig_chat(self, messages, tools, phase=phase)
        cls.ollama_chat = ollama_chat

    log("SIGNAL ORCHESTRA BRIDGE installed (semantic presets, 10 Orchestra styles, Symphony Mix, Ch A/B ±15%)")


def conduct_funscript_orchestra(
    core: Any,
    snapshot: dict[str, Any],
    log: Any = print,
    *,
    user_request: str = "",
) -> str:
    """Autonomous or user-requested conductor turn when Signal Lab is in Funscript Orchestra mode."""
    live = (snapshot or {}).get("live") or {}
    if live.get("texture_mode") != "Funscript Orchestra":
        return ""
    band = live.get("level_band") or {}
    orch = live.get("orchestra") or {}
    band_on = bool(band.get("enabled"))
    ch_a_on = bool(band.get("left_enabled", True))
    ch_b_on = bool(band.get("right_enabled", True))
    level_hint = (
        f"±15% level band is ENABLED (Ch A={ch_a_on}, Ch B={ch_b_on}). "
        "You may include `left` and/or `right` (-15..+15) to shape volume."
        if band_on
        else "±15% level band is OFF (omit `left`/`right`, use `primary_ceiling`/`rest_level` if needed)."
    )
    recent_styles = list(getattr(core, "_recent_orchestra_styles", []) or [])
    avoid_line = (
        f" Avoid repeating recent styles ({', '.join(recent_styles[-4:])}); explore other styles from the 10 options."
        if recent_styles else ""
    )
    req_line = f"USER REQUEST: {user_request}\n" if user_request else (
        f"AUTONOMOUS EVOLUTION: Do NOT repeat the current style ({orch.get('style')}) or symphony_mix ({orch.get('symphony_mix')})."
        + avoid_line
        + " Make at least 1-2 purposeful changes (preset, orchestra_style, symphony_mix, primary_ceiling, rest_level, or left/right ±15%) to shape the arc.\n"
    )
    prompt = (
        "FUNSCRIPT ORCHESTRA CONDUCTOR STEP. Signal Lab is in Funscript Orchestra mode "
        f"(currently L0={orch.get('l0_position')}%, cadence={orch.get('stroke_hz')} Hz, energy={orch.get('energy')}, "
        f"preset={(snapshot.get('active_preset') or {}).get('name')}, style={orch.get('style_label')}, "
        f"symphony_mix={orch.get('symphony_mix')}).\n"
        + req_line
        + "Return ONLY one JSON object selecting how to shape the feel:\n"
        '- "preset": ("Smoothest" | "Smooth" | "Normal" | "Rough" | "Roughest")\n'
        '- "orchestra_style": (one of ' + ", ".join(ORCHESTRA_STYLES) + ')\n'
        '- "symphony_mix": ("Balanced Classic" | "Velvet Drift" | "Kinetic Pulse" | "Invert Counterpoint")\n'
        '- "primary_ceiling": optional (0.2-1.0)\n'
        '- "rest_level": optional (0.0-0.8)\n'
        '- "left": optional (-15..15), "right": optional (-15..15)\n'
        '- "reply": 1 concise in-character sentence confirming the change for the user (never mention JSON/tools).\n'
        + level_hint
        + " Output pure JSON only."
    )
    messages = [
        {"role": "system", "content": str(getattr(core, "system_prompt", ""))},
        {"role": "system", "content": "SIGNAL LAB STATE:\n" + json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))},
        *list(getattr(core, "history", []) or [])[-6:],
        {"role": "user", "content": prompt},
    ]
    resp = core.ollama_chat(messages, tools=None, phase="signal-composer")
    raw = str(resp.get("content") or "") if isinstance(resp, dict) else str(resp or "")
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        log(f"SIGNAL ORCHESTRA CONDUCTOR: no JSON in {raw[:160]!r}")
        return ""
    try:
        plan = json.loads(m.group(0))
    except Exception as exc:
        try:
            cleaned = re.sub(r",(\s*[}\]])", r"\1", m.group(0))
            cleaned = re.sub(r"([{\[,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:", r'\1"\2":', cleaned)
            plan = json.loads(cleaned)
        except Exception:
            try:
                plan = ast.literal_eval(m.group(0))
                if not isinstance(plan, dict):
                    raise ValueError("not a dict")
            except Exception:
                log(f"SIGNAL ORCHESTRA CONDUCTOR: JSON parse failed ({exc!r})")
                return ""

    applied_parts: list[str] = []
    if plan.get("preset") in SEMANTIC_PRESETS and plan.get("preset") != (snapshot.get("active_preset") or {}).get("name"):
        res = core.execute_tool("signal_lab_set_preset", {"name": plan["preset"]})
        if res.get("ok"):
            applied_parts.append(f"preset={plan['preset']}")
    orch_args = {}
    if plan.get("orchestra_style") in ORCHESTRA_STYLES and plan.get("orchestra_style") != orch.get("style"):
        orch_args["orchestra_style"] = plan["orchestra_style"]
    if plan.get("symphony_mix") in SYMPHONY_MIXES and plan.get("symphony_mix") != orch.get("symphony_mix"):
        orch_args["symphony_mix"] = plan["symphony_mix"]
    for k in ("primary_ceiling", "rest_level"):
        if plan.get(k) is not None:
            orch_args[k] = plan[k]
    if orch_args:
        res = core.execute_tool("signal_lab_set_orchestra", orch_args)
        if res.get("ok"):
            applied_parts.append(f"orchestra={orch_args}")
            if orch_args.get("orchestra_style"):
                hist = list(getattr(core, "_recent_orchestra_styles", []) or [])
                hist.append(str(orch_args["orchestra_style"]))
                core._recent_orchestra_styles = hist[-6:]
    if band_on and (plan.get("left") is not None or plan.get("right") is not None):
        lvl = {}
        if ch_a_on and plan.get("left") is not None:
            lvl["left"] = max(-15.0, min(15.0, float(plan["left"])))
        if ch_b_on and plan.get("right") is not None:
            lvl["right"] = max(-15.0, min(15.0, float(plan["right"])))
        if lvl:
            res = core.execute_tool("signal_lab_set_level", lvl)
            if res.get("ok"):
                applied_parts.append(f"level={lvl}")

    # On autonomous turns, ensure a real change happens if Gemma returned static text
    if not user_request and not applied_parts:
        cur_style = str(orch.get("style") or "velvet_unison")
        next_style = ORCHESTRA_STYLES[(ORCHESTRA_STYLES.index(cur_style) + 1) % len(ORCHESTRA_STYLES)] if cur_style in ORCHESTRA_STYLES else "hemiola_weave"
        res = core.execute_tool("signal_lab_set_orchestra", {"orchestra_style": next_style})
        if res.get("ok"):
            applied_parts.append(f"orchestra={{'orchestra_style': '{next_style}'}}")

    core.last_conducted_decision_at = time.monotonic()
    log(f"SIGNAL ORCHESTRA CONDUCTOR applied ({', '.join(applied_parts) or 'none'}): {plan}")
    reply = str(plan.get("reply") or plan.get("note") or "").strip()
    if not reply and applied_parts:
        reply = "I've shifted the Orchestra arrangement to keep the session moving."
    return reply
