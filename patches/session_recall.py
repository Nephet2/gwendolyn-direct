"""Per-Video & Cross-Session Denial Memory for Gwendolyn.

Passively records lightweight, concrete session highlights locally in
`session_features/memory/video_session_memory.json`:
  - Which video/funscript was playing
  - How many times the denial circuit caught him
  - Notable Vector control actions used (e.g., Split-Stroke Cascade, Rough, Prostate Focus)
  - Approximate duration & date

On a new session (or when a familiar video begins), injects ONE crisp, natural
memory cue so Gwendolyn can casually recall past sessions in character
("Ah, this video again — I remember how close you got last time before my circuit
caught you... maybe you'll have better luck tonight.") without reciting raw stats.
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import threading
import time
from typing import Any

STATE_REL = Path("session_features") / "memory" / "video_session_memory.json"
_LOCK = threading.RLock()


def _clean_video_title(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    # Strip path & file extensions (.funscript, .mp4, etc.)
    name = Path(s).name
    name = re.sub(r"\.(?:funscript|mp4|mkv|webm|mov|avi|m4v)$", "", name, flags=re.I)
    name = re.sub(r"\.(?:funscript|mp4|mkv|webm|mov|avi|m4v)$", "", name, flags=re.I)
    name = re.sub(r"[_\s]+", " ", name).strip()
    return name[:90]


def _extract_video_name(state: dict[str, Any] | None) -> str:
    if not isinstance(state, dict):
        return ""
    for path_keys in (
        ("timeline", "filename"),
        ("timeline", "title"),
        ("timeline", "file"),
        ("media", "filename"),
        ("media", "title"),
        ("mfp", "filename"),
    ):
        cur: Any = state
        for k in path_keys:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if isinstance(cur, str) and cur.strip():
            return _clean_video_title(cur)
    return ""


def _human_action(name: str, args: dict[str, Any] | None) -> str:
    if not isinstance(args, dict) or not args:
        return ""
    val = str(next(iter(args.values()), "")).strip()
    if not val:
        return ""
    if name == "vector_set_primary_spatial":
        return val.replace("top_", "").replace("_", " ").title()
    return val


class SessionRecallStore:
    def __init__(self, root: Path) -> None:
        self.path = Path(root) / STATE_REL
        self.started_at = time.monotonic()
        self.current_video = ""
        self.denial_catches = 0
        self.last_civet_mode = ""
        self.actions_used: list[str] = []
        self.recalled_keys: set[str] = set()
        self.last_saved_at = 0.0
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"version": 1, "videos": {}, "last_session": None}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if isinstance(d, dict):
                d.setdefault("videos", {})
                return d
        except Exception:
            pass
        return {"version": 1, "videos": {}, "last_session": None}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp.replace(self.path)
            self.last_saved_at = time.monotonic()
        except Exception:
            pass

    def observe_state(self, state: dict[str, Any] | None) -> None:
        if not isinstance(state, dict):
            return
        with _LOCK:
            vid = _extract_video_name(state)
            if vid and vid != self.current_video:
                self.current_video = vid
                self._persist_current(force=True)
            pc = state.get("pressure_control") or {}
            cm = str(pc.get("civet_mode") or "").lower()
            if cm == "denial" and self.last_civet_mode != "denial":
                self.denial_catches += 1
                self._persist_current(force=True)
            if cm:
                self.last_civet_mode = cm
            if time.monotonic() - self.last_saved_at >= 60.0 and (self.current_video or self.actions_used):
                self._persist_current(force=False)

    def observe_tool(self, name: str, args: dict[str, Any] | None) -> None:
        if not str(name or "").startswith("vector_set_"):
            return
        label = _human_action(name, args)
        if not label:
            return
        with _LOCK:
            if label not in self.actions_used:
                self.actions_used.append(label)
                if len(self.actions_used) > 8:
                    self.actions_used = self.actions_used[-8:]
            self._persist_current(force=False)

    def _persist_current(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self.last_saved_at) < 25.0:
            return
        mins = max(1, int(round((now - self.started_at) / 60.0)))
        today = datetime.now().strftime("%Y-%m-%d")
        rec = {
            "video": self.current_video or "(untitled session)",
            "date": today,
            "minutes": mins,
            "denial_catches": self.denial_catches,
            "highlights": list(self.actions_used[-5:]),
        }
        self.data["last_session"] = rec
        if self.current_video:
            key = self.current_video.casefold()
            prev = self.data["videos"].get(key) or {}
            # Increment play count only once per Python process per video
            if f"counted:{key}" not in self.recalled_keys:
                self.recalled_keys.add(f"counted:{key}")
                plays = int(prev.get("plays") or 0) + 1
            else:
                plays = max(1, int(prev.get("plays") or 1))
            entry = dict(rec)
            entry["plays"] = plays
            # Keep previous session snapshot separately so we can recall it during THIS run!
            if prev and f"prev_snap:{key}" not in self.recalled_keys:
                self.recalled_keys.add(f"prev_snap:{key}")
                entry["previous"] = {
                    "date": prev.get("date", ""),
                    "minutes": prev.get("minutes", 0),
                    "denial_catches": prev.get("denial_catches", 0),
                    "highlights": prev.get("highlights", []),
                }
            elif "previous" in prev:
                entry["previous"] = prev["previous"]
            self.data["videos"][key] = entry
        self._save()

    def build_recall_cue(self) -> str:
        """Return a one-shot natural recall prompt for the current video or last session, else ''."""
        with _LOCK:
            if self.current_video:
                key = self.current_video.casefold()
                if f"cue:{key}" in self.recalled_keys:
                    return ""
                entry = self.data.get("videos", {}).get(key)
                prev = (entry or {}).get("previous") if isinstance(entry, dict) else None
                if isinstance(prev, dict) and prev.get("date"):
                    self.recalled_keys.add(f"cue:{key}")
                    catches = int(prev.get("denial_catches") or 0)
                    hl = ", ".join(prev.get("highlights") or [])
                    hl_txt = f" while shifting through {hl}" if hl else ""
                    catch_txt = (
                        f"where your denial circuit caught him {catches} time(s) right as he got close"
                        if catches > 0
                        else "where you kept him right on the edge"
                    )
                    return (
                        f"[CROSS-SESSION MEMORY — FAMILIAR VIDEO: '{self.current_video}']: "
                        f"You have shared this video before (last on {prev['date']}), {catch_txt}{hl_txt}. "
                        "Casually recall this once in character with warm, wicked amusement "
                        "(e.g. 'Ah, this video again — I remember how close you got last time before my circuit "
                        "caught you… maybe you'll have better luck tonight.'). Do NOT recite raw counts or dates robotically."
                    )

            # Fallback: one-shot callback to previous session if no familiar video matched yet
            if "cue:_last" in self.recalled_keys:
                return ""
            last = self.data.get("last_session")
            if isinstance(last, dict) and last.get("date") and (time.monotonic() - self.started_at) < 180.0:
                # Don't recall the session we just wrote 10 seconds ago
                if last.get("video") == self.current_video and self.denial_catches == last.get("denial_catches"):
                    return ""
                self.recalled_keys.add("cue:_last")
                vname = last.get("video") or "our last session"
                hl = ", ".join(last.get("highlights") or [])
                hl_txt = f" ({hl})" if hl else ""
                return (
                    f"[CROSS-SESSION MEMORY — LAST SESSION]: Last time ({vname}{hl_txt}), you kept the long game "
                    "alive and your denial circuit prevailed when he got close. You may drop one casual, teasing callback "
                    "in character ('maybe you'll have better luck tonight') — keep it natural, no raw stats."
                )
            return ""


def install(gw: Any, root: Path | None = None, log: Any = print) -> None:
    cls = gw.GwendolynCore
    if getattr(cls, "_session_recall_installed", False):
        return

    base = Path(root) if root is not None else Path(__file__).resolve().parent
    store = SessionRecallStore(base)
    orig_chat = cls.ollama_chat
    orig_exec = getattr(cls, "_execute_tool", None)

    def _recall_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        store.observe_state(getattr(self, "last_live_state", None))
        if isinstance(messages, list) and messages and phase not in ("dual-voice-bounce", "vector-narration"):
            cue = store.build_recall_cue()
            if cue:
                patched = list(messages)
                if isinstance(patched[0], dict) and patched[0].get("role") == "system":
                    patched[0] = {**patched[0], "content": str(patched[0].get("content") or "") + "\n\n" + cue}
                else:
                    patched.insert(0, {"role": "system", "content": cue})
                messages = patched
                try:
                    log(f"SESSION-RECALL injected memory cue for '{store.current_video or 'last_session'}'")
                except Exception:
                    pass
        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    cls.ollama_chat = _recall_ollama_chat

    if callable(orig_exec):
        def _recall_exec(self, name, args, *a, **kw):
            res = orig_exec(self, name, args, *a, **kw)
            try:
                if isinstance(res, dict) and res.get("ok", True):
                    store.observe_tool(str(name), args if isinstance(args, dict) else {})
            except Exception:
                pass
            return res
        cls._execute_tool = _recall_exec

    cls._session_recall_installed = True
    log("PATCH session_recall installed (per-video & cross-session denial memory)")
