"""Real-time click-through transparent caption overlay for Gwendolyn + Vector.

Renders short 2-5 word visual flashes directly over MPC-HC / desktop video with:
- Zero VRAM (pure Tkinter + Windows WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)
- Click-through & focus-preserving (never steals focus from MPC-HC or Vector)
- Hardware & voice synced: flashes on Civet transitions, Vector events, and heated turns
- User-editable hot-reloading `overlay_captions.json` (Velvet + Full On packs)
- Opt-in via config.json: "caption_overlay_enabled": true
"""
from __future__ import annotations

import atexit
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import queue
import random
import re
import subprocess
import sys
import threading
import time
from typing import Any

TAG = "PATCH caption_overlay"

STYLE_COLORS: dict[str, str] = {
    "civet_denial": "#fb7185",     # crimson / rose
    "civet_escalate": "#f59e0b",   # warm amber
    "civet_deescalate": "#2dd4bf", # calm teal
    "vector_event": "#c084fc",     # electric violet
    "heated": "#f472b6",           # vivid rose-pink
    "warm_up": "#f8fafc",          # crisp ivory
}

_DENIAL_RE = re.compile(r"\b(?:denial|denied|caught you|circuit|not yet|brink|edge)\b", re.I)
_ESCALATE_RE = re.compile(r"\b(?:escalat|climb|chase|harder|deeper|higher|build)\b", re.I)
_DEESCALATE_RE = re.compile(r"\b(?:de-?escalat|ease|soften|cool|afterglow|settle)\b", re.I)

_LOCK = threading.RLock()
_CACHE: dict[str, Any] = {"path": "", "mtime": -1.0, "data": None}
_LAST_PICK: dict[str, int] = {}
_LATEST: dict[str, Any] = {"text": "", "category": "", "color": "#f8fafc", "ts": 0.0, "duration_s": 0.0}
_LAST_SPOKEN_FLASH_AT = 0.0
_LAST_CIVET_FLASH_AT = 0.0
DEFAULT_DURATION_S = 10.0
DEFAULT_FADE_OUT_S = 2.0
DEFAULT_VOICE_DELAY_S = 1.0
DEFAULT_SPOKEN_COOLDOWN_S = 18.0
DEFAULT_CIVET_COOLDOWN_S = 8.0


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    s = str(hex_color or "#f8fafc").lstrip("#")
    if len(s) != 6:
        return (248, 250, 252)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _blend_hex(fg_hex: str, bg_hex: str, t: float) -> str:
    """Linearly blend fg_hex -> bg_hex as t goes 0.0 -> 1.0 (avoiding exact bg_key until cleared)."""
    t = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = _hex_to_rgb(fg_hex)
    r2, g2, b2 = _hex_to_rgb(bg_hex)
    r = int(round(r1 + (r2 - r1) * t))
    g = int(round(g1 + (g2 - g1) * t))
    b = int(round(b1 + (b2 - b1) * t))
    return f"#{r:02x}{g:02x}{b:02x}"


def _captions_path(root: Path | None = None) -> Path:
    base = root if root is not None else Path(__file__).resolve().parent
    return base / "overlay_captions.json"


def load_overlay_captions(root: Path | None = None) -> dict[str, Any]:
    """Load user-editable overlay_captions.json with mtime hot-reload and safe fallback."""
    path = _captions_path(root)
    key = str(path)
    try:
        if path.is_file():
            mtime = path.stat().st_mtime
            with _LOCK:
                if _CACHE["path"] == key and _CACHE["mtime"] == mtime and isinstance(_CACHE["data"], dict):
                    return _CACHE["data"]
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and isinstance(raw.get("packs"), dict):
                with _LOCK:
                    _CACHE.update(path=key, mtime=mtime, data=raw)
                return raw
    except Exception:
        pass
    return {
        "version": 1,
        "packs": {
            "velvet": {
                "warm_up": ["EYES ON SCREEN", "FOLLOW MY PACE"],
                "heated": ["STAY WITH IT", "DEEPER NOW"],
                "civet_denial": ["CAUGHT YOU", "NOT YET", "DENIED"],
                "civet_escalate": ["CLIMB HIGHER", "CHASE IT"],
                "civet_deescalate": ["EASE BACK", "SOFT LANDING"],
                "vector_event": ["FEEL THIS SHIFT", "RIDE THE WAVE"],
            }
        },
    }


def pick_caption(category: str, pack: str = "velvet", *, root: Path | None = None, rng: Any = random) -> str:
    """Pick a non-repeating short caption for (pack, category)."""
    data = load_overlay_captions(root)
    packs = data.get("packs") if isinstance(data.get("packs"), dict) else {}
    pk = "full_on" if str(pack or "").strip().lower() in ("full_on", "fullon", "explicit", "nsfw") else "velvet"
    cat = str(category or "heated").strip().lower()
    pack_obj = packs.get(pk) or packs.get("velvet") or {}
    pool = [str(x).strip() for x in (pack_obj.get(cat) or pack_obj.get("heated") or ()) if str(x).strip()]
    if not pool:
        return ""
    rot_key = f"{pk}:{cat}"
    with _LOCK:
        last = _LAST_PICK.get(rot_key, -1)
        idxs = [i for i in range(len(pool)) if i != last] or list(range(len(pool)))
        idx = rng.choice(idxs)
        _LAST_PICK[rot_key] = idx
        return pool[idx]


def classify_voice_trigger(voice_id: str, spoken_text: str) -> str:
    """Infer the overlay caption category from voice_id + spoken line."""
    vid = str(voice_id or "").upper()
    txt = str(spoken_text or "")
    if vid.startswith("CIVET"):
        if _DENIAL_RE.search(txt):
            return "civet_denial"
        if _DEESCALATE_RE.search(txt):
            return "civet_deescalate"
        return "civet_escalate"
    if "EVENT" in vid or "ROTATION" in vid:
        return "vector_event"
    if _DENIAL_RE.search(txt):
        return "civet_denial"
    if _ESCALATE_RE.search(txt):
        return "heated"
    if _DEESCALATE_RE.search(txt):
        return "civet_deescalate"
    return "warm_up"


def latest_caption() -> dict[str, Any]:
    """Return the most recent caption event (also consumable by Vector /hud or VR HUD)."""
    with _LOCK:
        return dict(_LATEST)


def _find_mpchc_rect() -> tuple[int, int, int, int] | None:
    """Return (left, top, width, height) of a visible MPC-HC window on Windows, or None."""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        found: list[tuple[int, int, int, int]] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cls_buf, 128)
            cls_name = cls_buf.value
            if cls_name == "MediaPlayerClassicW" and not user32.IsIconic(hwnd):
                rect = wintypes.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    w = rect.right - rect.left
                    h = rect.bottom - rect.top
                    if w >= 300 and h >= 200 and rect.left > -10000 and rect.top > -10000:
                        found.append((rect.left, rect.top, w, h))
                        return False
            return True

        user32.EnumWindows(_enum_cb, 0)
        return found[0] if found else None
    except Exception:
        return None


def _run_overlay_daemon() -> None:
    """Standalone main-thread Tkinter transparent click-through overlay reading JSON lines on stdin."""
    import tkinter as tk

    bg_key = "#010101"
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    try:
        root.attributes("-transparentcolor", bg_key)
    except Exception:
        pass
    root.configure(bg=bg_key)

    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    w = min(1100, int(sw * 0.80))
    h = 160
    x = (sw - w) // 2
    y = int(sh * 0.72)
    root.geometry(f"{w}x{h}+{x}+{y}")

    canvas = tk.Canvas(root, width=w, height=h, bg=bg_key, highlightthickness=0, bd=0)
    canvas.pack(fill="both", expand=True)
    shadow_id = canvas.create_text(w // 2 + 3, h // 2 + 3, text="", fill="#000000", font=("Impact", 48), anchor="center")
    text_id = canvas.create_text(w // 2, h // 2, text="", fill="#f8fafc", font=("Impact", 48), anchor="center")

    def _apply_win32_clickthrough_once() -> None:
        if sys.platform != "win32":
            return
        try:
            user32 = ctypes.windll.user32
            hwnd = root.winfo_id()
            parent = user32.GetParent(hwnd)
            if parent:
                hwnd = parent
            gwl_exstyle = -20
            ws_ex_transparent = 0x00000020
            ws_ex_toolwindow = 0x00000080
            ws_ex_noactivate = 0x08000000
            style = user32.GetWindowLongW(hwnd, gwl_exstyle)
            user32.SetWindowLongW(hwnd, gwl_exstyle, style | ws_ex_transparent | ws_ex_toolwindow | ws_ex_noactivate)
            # HWND_TOPMOST = -1; SWP_NOSIZE|SWP_NOMOVE|SWP_NOACTIVATE|SWP_FRAMECHANGED|SWP_SHOWWINDOW
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0020 | 0x0040)
        except Exception:
            pass

    def _raise_topmost() -> None:
        try:
            root.attributes("-topmost", True)
            root.lift()
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                user32 = ctypes.windll.user32
                hwnd = root.winfo_id()
                parent = user32.GetParent(hwnd)
                if parent:
                    hwnd = parent
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            except Exception:
                pass

    root.update_idletasks()
    _apply_win32_clickthrough_once()

    q: "queue.Queue[dict[str, Any] | None]" = queue.Queue()

    def _stdin_reader() -> None:
        try:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    q.put_nowait(json.loads(line))
                except Exception:
                    pass
        finally:
            q.put_nowait(None)

    threading.Thread(target=_stdin_reader, daemon=True).start()

    state = {
        "visible": False,
        "fade_start": 0.0,
        "hide_at": 0.0,
        "fg": "#f8fafc",
        "w": w,
        "h": h,
    }

    def _reposition() -> None:
        rect = _find_mpchc_rect()
        if rect is not None:
            ml, mt, mw, mh = rect
            nw = min(1100, max(400, int(mw * 0.88)))
            nh = 160
            nx = ml + (mw - nw) // 2
            ny = mt + int(mh * 0.72)
        else:
            nw = min(1100, int(root.winfo_screenwidth() * 0.80))
            nh = 160
            nx = (root.winfo_screenwidth() - nw) // 2
            ny = int(root.winfo_screenheight() * 0.72)
        if nw != state["w"] or nh != state["h"]:
            state["w"], state["h"] = nw, nh
            canvas.configure(width=nw, height=nh)
            canvas.coords(shadow_id, nw // 2 + 3, nh // 2 + 3)
            canvas.coords(text_id, nw // 2, nh // 2)
        root.geometry(f"{nw}x{nh}+{nx}+{ny}")

    def tick() -> None:
        try:
            while True:
                item = q.get_nowait()
                if item is None:
                    root.destroy()
                    return
                txt = str(item.get("text") or "").strip()
                col = str(item.get("color") or "#f8fafc")
                dur = max(1.0, float(item.get("duration_s") or DEFAULT_DURATION_S))
                fade_s = min(dur * 0.4, max(0.5, float(item.get("fade_out_s") or DEFAULT_FADE_OUT_S)))
                if txt:
                    _reposition()
                    canvas.itemconfigure(shadow_id, text=txt, fill="#000000")
                    canvas.itemconfigure(text_id, text=txt, fill=col)
                    _raise_topmost()
                    root.update_idletasks()
                    now = time.monotonic()
                    state["visible"] = True
                    state["fg"] = col
                    state["fade_start"] = now + max(0.5, dur - fade_s)
                    state["hide_at"] = now + dur
        except queue.Empty:
            pass

        if state["visible"]:
            now = time.monotonic()
            if now >= state["hide_at"]:
                state["visible"] = False
                canvas.itemconfigure(shadow_id, text="")
                canvas.itemconfigure(text_id, text="")
                root.update_idletasks()
            elif now >= state["fade_start"]:
                span = max(0.1, state["hide_at"] - state["fade_start"])
                progress = min(1.0, (now - state["fade_start"]) / span)
                # Smoothly dim text and shadow into the transparent key color
                faded_fg = _blend_hex(state["fg"], "#101010", progress)
                faded_sh = _blend_hex("#000000", "#101010", progress)
                canvas.itemconfigure(text_id, fill=faded_fg)
                canvas.itemconfigure(shadow_id, fill=faded_sh)

        root.after(40, tick)

    root.after(40, tick)
    try:
        root.mainloop()
    except Exception:
        pass


class _TransparentOverlayWorker:
    """Spawns a dedicated subprocess for the transparent Tk window (avoids Windows Tcl thread issues)."""

    def __init__(self) -> None:
        self._proc: Any = None
        self._lock = threading.Lock()
        atexit.register(self.stop)

    def _ensure_proc(self) -> Any:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        self._proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--daemon"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            **kwargs,
        )
        return self._proc

    def flash(self, text: str, color: str = "#f8fafc", duration_s: float = 2.2, max_alpha: float = 0.88) -> None:
        if not text:
            return
        payload = json.dumps({
            "text": text,
            "color": color,
            "duration_s": max(0.6, float(duration_s)),
            "max_alpha": min(0.98, max(0.2, float(max_alpha))),
        }, ensure_ascii=False)
        with self._lock:
            try:
                proc = self._ensure_proc()
                if proc and proc.stdin:
                    proc.stdin.write(payload + "\n")
                    proc.stdin.flush()
            except Exception:
                self._proc = None

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
                proc.terminate()
            except Exception:
                pass


_WORKER = _TransparentOverlayWorker()


def _mirror_to_vector_stage(entry: dict[str, Any]) -> None:
    """Best-effort fire-and-forget mirror to Vector 1A's /stage web visualizer."""
    def _post() -> None:
        try:
            import urllib.request
            req = urllib.request.Request(
                "http://127.0.0.1:11436/stage/control",
                data=json.dumps({
                    "text": entry["text"],
                    "category": entry["category"],
                    "color": entry["color"],
                    "duration_s": entry["duration_s"],
                }, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=0.35).close()
        except Exception:
            pass
    threading.Thread(target=_post, daemon=True, name="StageFlashMirror").start()


def flash(
    text: str,
    *,
    category: str = "heated",
    duration_s: float = DEFAULT_DURATION_S,
    max_alpha: float = 0.88,
    show_ui: bool = True,
) -> dict[str, Any]:
    """Record and optionally display a real-time overlay caption flash."""
    color = STYLE_COLORS.get(category, "#f8fafc")
    entry = {
        "text": str(text or "").strip(),
        "category": str(category or "heated"),
        "color": color,
        "ts": time.time(),
        "duration_s": float(duration_s),
    }
    with _LOCK:
        _LATEST.update(entry)
    if show_ui and entry["text"]:
        _WORKER.flash(entry["text"], color=color, duration_s=duration_s, max_alpha=max_alpha)
        _mirror_to_vector_stage(entry)
    return entry


def flash_for_event(
    category: str,
    cfg: dict[str, Any] | None = None,
    *,
    root: Path | None = None,
    show_ui: bool = True,
) -> dict[str, Any] | None:
    """Pick a pack-appropriate caption for `category` and flash it if overlay is enabled."""
    c = cfg or {}
    if not bool(c.get("caption_overlay_enabled", False)):
        return None
    pack = str(c.get("voice_exemplars_pack") or "velvet")
    txt = pick_caption(category, pack=pack, root=root)
    if not txt:
        return None
    dur = float(c.get("caption_overlay_duration_s", DEFAULT_DURATION_S))
    alpha = float(c.get("caption_overlay_opacity", 0.88))
    return flash(txt, category=category, duration_s=dur, max_alpha=alpha, show_ui=show_ui)


def flash_civet_transition(
    to_mode: str,
    reason: str = "",
    cfg: dict[str, Any] | None = None,
    *,
    root: Path | None = None,
    show_ui: bool = True,
    log: Any = None,
) -> dict[str, Any] | None:
    """Directly flash the overlay (and /stage) on a Civet state transition without waiting for speech."""
    global _LAST_CIVET_FLASH_AT, _LAST_SPOKEN_FLASH_AT
    c = cfg or {}
    if not bool(c.get("caption_overlay_enabled", False)):
        return None
    to = str(to_mode or "").strip().lower()
    rsn = str(reason or "").strip().lower()
    if to == "denial" or "civhigh" in rsn:
        cat = "civet_denial"
    elif to == "escalate":
        cat = "civet_escalate"
    elif to == "deescalate":
        cat = "civet_deescalate"
    else:
        return None
    now = time.monotonic()
    min_gap = float(c.get("caption_overlay_civet_cooldown_s", DEFAULT_CIVET_COOLDOWN_S))
    with _LOCK:
        if (now - _LAST_CIVET_FLASH_AT) < min_gap:
            return None
        _LAST_CIVET_FLASH_AT = now
        _LAST_SPOKEN_FLASH_AT = now
    flashed = flash_for_event(cat, c, root=root, show_ui=show_ui)
    if flashed and callable(log):
        try:
            log(f"CAPTION OVERLAY [direct civet -> {cat}]: {flashed['text']!r}")
        except Exception:
            pass
    return flashed


def install(gw: Any, root: Path | None = None, log: Any = print) -> list[str]:
    """Hook GwendolynCore.enqueue_voice to trigger synced real-time caption flashes."""
    cls = gw.GwendolynCore
    if getattr(cls, "_caption_overlay_installed", False):
        return ["caption_overlay"]

    orig_enqueue = cls.enqueue_voice

    def _overlay_enqueue_voice(self, text, timings, voice_id=None, *args, **kwargs):
        global _LAST_SPOKEN_FLASH_AT
        cfg = getattr(self, "cfg", None) or {}
        if bool(cfg.get("caption_overlay_enabled", False)):
            vid = str(voice_id or "")
            if not vid.upper().startswith(("PREVIEW", "ACK", "ERROR", "STOP")):
                cat = classify_voice_trigger(vid, str(text or ""))
                now = time.monotonic()
                cooldown = float(cfg.get("caption_overlay_cooldown_s", DEFAULT_SPOKEN_COOLDOWN_S))
                is_priority = cat in ("civet_denial", "civet_escalate", "vector_event")
                recent_direct_civet = cat in ("civet_denial", "civet_escalate", "civet_deescalate") and (now - _LAST_CIVET_FLASH_AT) < 10.0
                if not recent_direct_civet and (is_priority or (now - _LAST_SPOKEN_FLASH_AT >= cooldown)):
                    _LAST_SPOKEN_FLASH_AT = now
                    delay_s = float(cfg.get("caption_overlay_delay_s", DEFAULT_VOICE_DELAY_S))
                    cfg_snap = dict(cfg)

                    def _delayed_flash() -> None:
                        try:
                            if delay_s > 0:
                                time.sleep(delay_s)
                            flashed = flash_for_event(cat, cfg_snap, root=root, show_ui=True)
                            if flashed:
                                log(f"CAPTION OVERLAY flash [{cat}]: {flashed['text']!r}")
                        except Exception:
                            pass

                    threading.Thread(target=_delayed_flash, daemon=True, name="CaptionFlashDelay").start()
        return orig_enqueue(self, text, timings, voice_id=voice_id, *args, **kwargs)

    cls.enqueue_voice = _overlay_enqueue_voice
    cls._caption_overlay_installed = True
    log(f"{TAG} installed (opt-in transparent click-through overlay synced to Civet/Vector/Voice)")
    return ["caption_overlay"]


if __name__ == "__main__":
    if "--daemon" in sys.argv:
        _run_overlay_daemon()
