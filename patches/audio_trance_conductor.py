"""Audio-Trance Silent Conductor: syncs pre-analysed .trance.json audio tracks to /stage & Vector.

When MPC-HC plays an audio track with a matching `.trance.json` (created by
`analyse_audio_trance.py`), this conductor:
1. Drives Vector 1A's `/stage` spiral Act & live keyword flashes directly from the audio track.
2. Runs **Silent Conductor Mode**: holds Gwendolyn's unprompted voice lines whenever the
   audio performer is actively speaking so she never talks over the hypno/ASMR voice
   (while still answering if you speak directly to her).
3. Optionally sends bounded, cooldown-throttled Vector Director cues (`depth_spread`,
   `smooth`, `build`, `edge`, `denial`) synced to the audio's trigger words—even with no funscript.

Opt-in via config.json / Studio Tab 3: "silent_conductor_mode": true
"""
from __future__ import annotations

import html
import json
from pathlib import Path
import re
import threading
import time
from typing import Any
import urllib.request

TAG = "PATCH audio_trance_conductor"

_VAR_RE = re.compile(r'<p\s+id="([^"]+)">(.*?)</p>', re.I | re.S)
_UNPROMPTED_PREFIXES = ("VECTOR-", "CIVET", "NARRATION", "DUAL-", "OVERLAY-CUE", "PROACTIVE")

HINT_TO_CATEGORY: dict[str, str] = {
    "denial": "civet_denial",
    "edge": "civet_denial",
    "build": "civet_escalate",
    "calm": "civet_deescalate",
    "smooth": "warm_up",
    "depth_spread": "heated",
    "command": "heated",
    "trance": "vector_event",
    "steady": "warm_up",
}

HINT_TO_VECTOR_ACTION: dict[str, tuple[str, dict[str, Any]]] = {
    "depth_spread": ("/v1/semantic/primary-spatial", {"value": "Top — Depth Spread"}),
    "smooth": ("/v1/semantic/texture", {"value": "Smooth"}),
    "calm": ("/v1/semantic/texture", {"value": "Smooth"}),
    "build": ("/v1/event", {"name": "mcb_intensity_build", "duration_s": 14}),
    "edge": ("/v1/event", {"name": "mcb_edge", "duration_s": 12}),
    "denial": ("/v1/semantic/civet-mode", {"mode": "denial"}),
}


def _http_post_json(url: str, payload: dict[str, Any], timeout: float = 0.45) -> bool:
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout).close()
        return True
    except Exception:
        return False


def _poll_mpchc(port: int = 13579, timeout: float = 0.4) -> dict[str, Any]:
    url = f"http://127.0.0.1:{int(port)}/variables.html"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "GwendolynTrance/1.0"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        vals = {m.group(1).strip().lower(): html.unescape(m.group(2)).strip() for m in _VAR_RE.finditer(raw)}
        pos_ms = vals.get("position", "")
        return {
            "connected": bool(vals),
            "playing": vals.get("state", "") == "2",
            "position_s": float(pos_ms) / 1000.0 if pos_ms.isdigit() else None,
            "filepath": vals.get("filepath") or vals.get("file") or "",
        }
    except Exception:
        return {"connected": False, "playing": False, "position_s": None, "filepath": ""}


def load_trance_doc(audio_path: str, cache_dir: Path) -> dict[str, Any] | None:
    """Locate `<stem>.trance.json` beside the audio file or inside `trance-cache/`."""
    if not audio_path:
        return None
    ap = Path(audio_path)
    for cand in (ap.with_suffix(".trance.json"), Path(cache_dir) / f"{ap.stem}.trance.json"):
        try:
            if cand.is_file():
                doc = json.loads(cand.read_text(encoding="utf-8-sig"))
                if isinstance(doc, dict) and isinstance(doc.get("segments"), list):
                    return doc
        except Exception:
            pass
    return None


def is_speaking_at(doc: dict[str, Any] | None, pos_s: float | None, *, pad_before: float = 0.3, pad_after: float = 0.5) -> bool:
    """True when `pos_s` falls inside a spoken segment of the hypno/ASMR audio track."""
    if not doc or pos_s is None:
        return False
    p = float(pos_s)
    for seg in doc.get("segments") or ():
        st = float(seg.get("start", 0.0)) - pad_before
        en = float(seg.get("end", 0.0)) + pad_after
        if st <= p <= en:
            return True
        if st > p:
            break
    return False


def due_cue_at(doc: dict[str, Any] | None, pos_s: float | None, *, window_s: float = 1.6) -> dict[str, Any] | None:
    """Return the cue starting within [pos_s - window_s, pos_s + 0.3], if any."""
    if not doc or pos_s is None:
        return None
    p = float(pos_s)
    match = None
    for cue in doc.get("cues") or ():
        at = float(cue.get("at", -999.0))
        if p - window_s <= at <= p + 0.3:
            match = cue
        elif at > p + 0.3:
            break
    return match


class AudioTranceConductor:
    def __init__(
        self,
        cache_dir: Path,
        *,
        vector_base: str = "http://127.0.0.1:11436",
        mpc_port: int = 13579,
        log: Any = print,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.vector_base = vector_base.rstrip("/")
        self.mpc_port = int(mpc_port)
        self.log = log

        self._lock = threading.RLock()
        self._started = False
        self._active = False
        self._speaking_now = False
        self._cur_file = ""
        self._doc: dict[str, Any] | None = None
        self._last_cue_at = -1.0
        self._last_flash_ts = 0.0
        self._last_vector_ts = 0.0
        self._vector_cues_enabled = True

    def ensure_started(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        threading.Thread(target=self._loop, daemon=True, name="AudioTranceConductor").start()

    def is_audio_speaking(self) -> bool:
        with self._lock:
            return bool(self._active and self._speaking_now)

    def _dispatch_cue(self, cue: dict[str, Any]) -> None:
        now = time.monotonic()
        hint = str(cue.get("vector_hint") or "steady")
        cat = HINT_TO_CATEGORY.get(hint, "heated")
        if now - self._last_flash_ts >= 5.5:
            self._last_flash_ts = now
            _http_post_json(
                f"{self.vector_base}/stage/control",
                {
                    "act": str(cue.get("act") or "act2"),
                    "text": str(cue.get("flash") or ""),
                    "category": cat,
                    "duration_s": 8.0,
                },
            )
            try:
                self.log(f"AUDIO-TRANCE stage [{cue.get('act')}]: {cue.get('flash')!r} (from: {str(cue.get('text') or '')[:50]})")
            except Exception:
                pass
        if self._vector_cues_enabled and hint in HINT_TO_VECTOR_ACTION and (now - self._last_vector_ts >= 25.0):
            self._last_vector_ts = now
            path, body = HINT_TO_VECTOR_ACTION[hint]
            _http_post_json(f"{self.vector_base}{path}", body)

    def _loop(self) -> None:
        while True:
            try:
                snap = _poll_mpchc(self.mpc_port)
                fp = str(snap.get("filepath") or "")
                pos = snap.get("position_s")
                if snap.get("connected") and snap.get("playing") and fp and pos is not None:
                    if fp != self._cur_file:
                        self._cur_file = fp
                        self._doc = load_trance_doc(fp, self.cache_dir)
                        self._last_cue_at = -1.0
                    doc = self._doc
                    speaking = is_speaking_at(doc, pos)
                    with self._lock:
                        self._active = doc is not None
                        self._speaking_now = speaking
                    if doc is not None:
                        cue = due_cue_at(doc, pos)
                        if cue is not None and float(cue.get("at", -1.0)) != self._last_cue_at:
                            self._last_cue_at = float(cue["at"])
                            self._dispatch_cue(cue)
                else:
                    with self._lock:
                        self._active = False
                        self._speaking_now = False
            except Exception:
                pass
            time.sleep(0.5)


def should_suppress_voice(voice_id: str, audio_speaking: bool, silent_mode: bool) -> bool:
    """True when Silent Conductor should hold an unprompted voice line to avoid talking over audio."""
    if not (silent_mode and audio_speaking):
        return False
    vid = str(voice_id or "").upper()
    return vid.startswith(_UNPROMPTED_PREFIXES)


def install(gw: Any, root: Path | None = None, log: Any = print) -> list[str]:
    """Install Audio-Trance Silent Conductor on GwendolynCore.enqueue_voice."""
    cls = gw.GwendolynCore
    if getattr(cls, "_audio_trance_installed", False):
        return ["audio_trance_conductor"]

    base = Path(root) if root is not None else Path(__file__).resolve().parent
    cache_dir = base / "trance-cache"
    conductor_box: dict[str, AudioTranceConductor | None] = {"c": None}
    orig_enqueue = cls.enqueue_voice

    def _trance_enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        cfg = getattr(self, "cfg", None) or {}
        silent = bool(cfg.get("silent_conductor_mode", False))
        if silent:
            c = conductor_box["c"]
            if c is None:
                c = AudioTranceConductor(
                    cache_dir=Path(str(cfg.get("trance_cache_dir") or cache_dir)),
                    vector_base=str(cfg.get("vector_base") or "http://127.0.0.1:11436"),
                    mpc_port=int(cfg.get("mpc_port", 13579)),
                    log=log,
                )
                conductor_box["c"] = c
            c._vector_cues_enabled = bool(cfg.get("audio_trance_vector_cues", True))
            c.ensure_started()
            if should_suppress_voice(str(voice_id or ""), c.is_audio_speaking(), silent):
                try:
                    log(f"SILENT CONDUCTOR held {voice_id or 'voice'} while hypno audio is speaking")
                except Exception:
                    pass
                return None
        return orig_enqueue(self, text, timings, voice_id=voice_id, *args, **kwargs)

    cls.enqueue_voice = _trance_enqueue_voice
    cls._audio_trance_installed = True
    log(f"{TAG} installed (opt-in Silent Conductor & Audio-Trance /stage sync)")
    return ["audio_trance_conductor"]
