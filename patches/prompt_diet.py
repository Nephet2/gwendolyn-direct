"""prompt_diet: Cozplay-inspired token diet & latency guard for local 12B turns.

Addresses the three main latency bottlenecks observed in live 12B sessions:
1. Spoken-turn max_tokens cap: prevents 350+ token (~6.5s) rambles that vector_reply
   immediately trims to ~95 words, while allowing longer replies when the user asks
   for a brief/plan/summary/story. Never caps tool calls, care, or JSON/cue phases.
2. Dialogue history windowing: keeps the static top system prompt (messages[0]) intact
   for llama-server KV-cache prefix reuse and retains the last N conversation messages
   plus all trailing steering notes instead of letting prompts balloon to 36+ messages.
3. Compact foresight formatting: rewrites verbose raw JSON 'COMING UP NEXT IN THE VIDEO'
   blocks into concise bullet lines while preserving all audio quotes and visual details.

Opt-out via config.json: "prompt_diet_enabled": false
"""
from __future__ import annotations

import contextlib
import json
import re
import threading
from typing import Any

TAG = "PATCH prompt_diet"

LONG_SPOKEN_PHASES = frozenset({
    "first-pass", "post-tool", "vector-narration", "vector-autonomous-narration",
    "signal-narration", "proactive", "grounding-rewrite", "empty-response-retry",
    "noop-reroll",
})
SHORT_SPOKEN_PHASES = frozenset({
    "dual-voice-bounce", "vector-rotation-line", "vector-event-line",
    "vector-pressure", "acknowledgement", "signal-presence", "overlay-wait",
})
SPOKEN_DIET_PHASES = LONG_SPOKEN_PHASES | SHORT_SPOKEN_PHASES

ASKED_FOR_MORE_RE = re.compile(
    r"\b(?:brief|plan|summar\w*|explain|story|describe|tell me (?:about|more))\b",
    re.I,
)
FORESIGHT_MARKER = "COMING UP NEXT IN THE VIDEO"

DEFAULT_MAX_HISTORY = 14        # last 14 user/assistant messages (7 exchanges)
DEFAULT_LONG_MAX_TOKENS = 280   # ~190 words (headroom to finish sentences cleanly without clipping)
DEFAULT_ASKED_MAX_TOKENS = 420  # when user explicitly asks for brief/plan/summary
DEFAULT_SHORT_MAX_TOKENS = 210  # bounce / rotation / event / pressure lines

_LOCAL = threading.local()


def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages):
        if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
            return m["content"]
    return ""


def token_cap_for(phase: str, messages: list[dict[str, Any]], tools: Any, cfg: dict[str, Any] | None = None) -> int | None:
    """Return the max_tokens cap for this request, or None if it should not be capped."""
    if tools:
        return None
    p = str(phase or "")
    if p not in SPOKEN_DIET_PHASES:
        return None
    c = cfg or {}
    if p in SHORT_SPOKEN_PHASES:
        return int(c.get("prompt_diet_short_max_tokens", DEFAULT_SHORT_MAX_TOKENS))
    last_user = _last_user_text(messages)
    # Only check the user's actual utterance (before any appended ON SCREEN / FORESIGHT evidence)
    utterance = last_user.split("\n\nON SCREEN RIGHT NOW", 1)[0].split("\n\nMPC-HC VIDEO STATUS", 1)[0]
    if ASKED_FOR_MORE_RE.search(utterance):
        return int(c.get("prompt_diet_asked_max_tokens", DEFAULT_ASKED_MAX_TOKENS))
    return int(c.get("prompt_diet_max_tokens", DEFAULT_LONG_MAX_TOKENS))


def compact_foresight_text(content: str) -> str:
    """Rewrite a verbose JSON COMING UP NEXT block into compact lines, preserving all quotes."""
    if not isinstance(content, str) or FORESIGHT_MARKER not in content:
        return content
    idx = content.find(FORESIGHT_MARKER)
    nl = content.find("\n", idx)
    if nl == -1:
        return content
    header = content[idx:nl]
    tail = content[nl + 1:].strip()
    if not tail.startswith("{"):
        return content
    try:
        data = json.loads(tail)
    except Exception:
        return content
    if not isinstance(data, dict):
        return content

    lines = [header]
    windows = data.get("windows") or []
    for w in windows[:3]:
        if isinstance(w, dict) and w.get("text"):
            sec = int(round(float(w.get("in_seconds") or 0)))
            lines.append(f"+{sec}s: {str(w['text']).strip()}")
    scenes = data.get("scenes") or []
    upcoming_scenes = [s for s in scenes if isinstance(s, dict) and s.get("text") and not s.get("in_progress")]
    for s in upcoming_scenes[:2]:
        sec = int(round(float(s.get("in_seconds") or 0)))
        lines.append(f"Next (~+{sec}s): {str(s['text']).strip()}")

    rebuilt = "\n".join(lines)
    if len(rebuilt) >= len(content[idx:]):
        return content
    return content[:idx] + rebuilt


def trim_messages(messages: list[dict[str, Any]], *, max_history: int = DEFAULT_MAX_HISTORY) -> list[dict[str, Any]]:
    """Keep static top system prompt, last `max_history` dialogue turns, and all trailing system notes."""
    if not isinstance(messages, list) or len(messages) <= 3:
        return messages

    # Preserve leading static system prompt(s) untouched for KV-cache prefix reuse.
    lead_end = 0
    while lead_end < len(messages) and isinstance(messages[lead_end], dict) and messages[lead_end].get("role") == "system":
        lead_end += 1
    leading = list(messages[:lead_end])
    rest = list(messages[lead_end:])

    # Separate trailing system notes appended after the final user/assistant turn.
    tail_start = len(rest)
    while tail_start > 0 and isinstance(rest[tail_start - 1], dict) and rest[tail_start - 1].get("role") == "system":
        tail_start -= 1
    middle = rest[:tail_start]
    trailing = rest[tail_start:]

    # Trim older middle dialogue messages if over budget.
    dialogue_indices = [i for i, m in enumerate(middle) if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
    if len(dialogue_indices) > max_history:
        keep_from = dialogue_indices[-max_history]
        middle = middle[keep_from:]

    out = leading + middle + trailing

    # Compact raw JSON foresight blocks on user messages to save ~60% of foresight tokens.
    compacted = []
    for m in out:
        if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str) and FORESIGHT_MARKER in m["content"]:
            new_content = compact_foresight_text(m["content"])
            if new_content != m["content"]:
                compacted.append({**m, "content": new_content})
                continue
        compacted.append(m)
    return compacted


def apply_token_cap(body: dict[str, Any], cap: int) -> dict[str, Any]:
    """Apply a lower-only max_tokens / num_predict cap and compact any appended foresight JSON."""
    out = dict(body)
    if "max_tokens" in out and isinstance(out["max_tokens"], int):
        out["max_tokens"] = min(out["max_tokens"], cap)
    elif isinstance(out.get("options"), dict):
        opts = dict(out["options"])
        cur = opts.get("num_predict")
        opts["num_predict"] = min(cur, cap) if isinstance(cur, int) and cur > 0 else cap
        out["options"] = opts
    else:
        out["max_tokens"] = cap
    if isinstance(out.get("messages"), list):
        new_msgs = []
        changed = False
        for m in out["messages"]:
            if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str) and FORESIGHT_MARKER in m["content"]:
                comp = compact_foresight_text(m["content"])
                if comp != m["content"]:
                    new_msgs.append({**m, "content": comp})
                    changed = True
                    continue
            new_msgs.append(m)
        if changed:
            out["messages"] = new_msgs
    return out


@contextlib.contextmanager
def capping(cap: int | None):
    prev = getattr(_LOCAL, "cap", None)
    _LOCAL.cap = cap
    try:
        yield
    finally:
        _LOCAL.cap = prev


def install(gw: Any, log: Any = print, requests_module: Any = None) -> list[str]:
    """Install prompt_diet on GwendolynCore.ollama_chat and requests.Session.post."""
    if requests_module is None:
        import requests as requests_module

    session = requests_module.Session
    if not getattr(session.post, "_prompt_diet", False):
        orig_post = session.post

        def diet_post(self, url, *args, **kwargs):
            cap = getattr(_LOCAL, "cap", None)
            if cap and isinstance(kwargs.get("json"), dict) and "messages" in kwargs["json"]:
                kwargs["json"] = apply_token_cap(kwargs["json"], cap)
            return orig_post(self, url, *args, **kwargs)

        diet_post._prompt_diet = True
        session.post = diet_post

    cls = gw.GwendolynCore
    if getattr(cls, "_prompt_diet_installed", False):
        return ["prompt_diet"]

    orig_chat = cls.ollama_chat

    def _diet_ollama_chat(self, messages, tools=None, phase="turn", *args, **kwargs):
        cfg = getattr(self, "cfg", None) or {}
        if not bool(cfg.get("prompt_diet_enabled", True)):
            return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

        p = str(phase or "")
        cap = token_cap_for(p, messages if isinstance(messages, list) else [], tools, cfg)
        if p in SPOKEN_DIET_PHASES and not tools and isinstance(messages, list):
            max_hist = int(cfg.get("prompt_diet_max_history", DEFAULT_MAX_HISTORY))
            messages = trim_messages(messages, max_history=max_hist)

        with capping(cap):
            return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    cls.ollama_chat = _diet_ollama_chat
    cls._prompt_diet_installed = True
    log(f"{TAG} installed (spoken max_tokens cap + history window + compact foresight)")
    return ["prompt_diet"]
