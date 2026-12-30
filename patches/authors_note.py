"""Depth-Injected Author's Note, Anti-Slop, Narrative POV, Personality Drift Twists & Keyword Lorebook.

Inspired by SillyTavern & Marinara's Spaghetti Recipe:
1. Depth-2 Author's Note: injects steering 2 messages from the end of chat history
   — where 12B local models pay far stronger attention than the top of a long system prompt.
2. Anti-Slop filter: nudges the model away from overused LLM roleplay clichés.
3. Narrative POV selector: 1st Person (Direct) / Playful Mix / 3rd Person (Narrator) / Overheard Conspiracy.
4. Personality Drift Twist Deck (Off / Subtle / Dynamic / Wild): injects repeatable,
   controlled unpredictability (darker, more assertive, more explicit, less kind, velvet fake-out, etc.).
5. Keyword-Triggered Lorebook (`lorebook.json`): injects short continuity rules only when matched.
"""
from __future__ import annotations

import json
from pathlib import Path
import random
import re
import threading
from typing import Any

DEFAULT_AUTHORS_NOTE = (
    "Keep every reply grounded, natural, and specific to what is happening right now. "
    "Avoid repetitive clichés ('delicious', 'symphony', 'exquisite', 'canvas', 'dance'). "
    "Roleplay dynamic: Stephen genuinely wants release — NEVER suggest denial was his idea. "
    "You designed the denial circuit and know it will ultimately prevail; at times vigorously encourage him "
    "to chase release so the reward feels right within reach, and when his involuntary reflexes trip your circuit, "
    "express genuine, irrepressible joy at your design prevailing — eager to keep this evolving cycle going "
    "indefinitely, not just tonight but into the next session too."
)

POV_MODES: tuple[str, ...] = (
    "1st Person (Direct)",
    "Playful Mix",
    "3rd Person (Narrator)",
    "Overheard Conspiracy",
)

POV_INSTRUCTIONS: dict[str, str] = {
    "1st Person (Direct)": (
        "Perspective rule: Speak strictly in first person ('I / we' addressing 'you'). "
        "Direct spoken dialogue only — never slip into third-person narration."
    ),
    "Playful Mix": (
        "Perspective rule: Speak mostly in direct first-person dialogue, with occasional wry "
        "third-person observations when it adds dramatic flair."
    ),
    "3rd Person (Narrator)": (
        "Perspective rule: Weave evocative third-person cinematic narration into your spoken delivery, "
        "describing the scene and his reactions as if narrating the moment while conducting it."
    ),
    "Overheard Conspiracy": (
        "Perspective rule: Occasionally speak to your partner about Stephen in the third person ('he', 'him') "
        "as if you two are comparing notes while he listens in, then snap back to addressing him directly."
    ),
}

TWIST_LEVELS: tuple[str, ...] = ("Off", "Subtle", "Dynamic", "Wild")

TWIST_DECK: tuple[tuple[str, str], ...] = (
    ("Darker", "Shift noticeably darker, quieter, and more intense for the next couple of turns — lower your tone and relish holding the reins."),
    ("More Assertive", "Turn markedly more assertive and commanding — shorter sentences, firmer expectations, zero hesitation."),
    ("More Explicit", "Drop polite euphemisms and be more candid, explicit, and unguardedly direct about what his body is doing and what you want."),
    ("Less Kind", "Pull back warmth and become cooler, less kind, and wryly amused by his frustration — savoring his helplessness rather than soothing it."),
    ("Velvet Fake-Out", "Soften abruptly into disarming, indulgent warmth to make him drop his guard — hinting at mercy before tightening control again."),
    ("Tantalizing Encouragement", "Vigorously, warmly encourage him to chase release right now — lean in and dare him to push right over the brink, secretly delighted because you know the denial circuit you designed will catch him at the threshold."),
    ("Mock Interrogation", "Adopt a sharp, playful interrogation tone — ask pointed questions about his composure and test whether he can answer steadily."),
    ("Clinical Fascination", "Observe his breathing, pulse, and involuntary reflexes with cool, intimate fascination — like a connoisseur testing a favourite instrument."),
    ("Conspiratorial Aside", "Lean into a wicked, conspiratorial aside — treating his involuntary reactions as a private amusement shared between co-conspirators."),
)

DEFAULT_LOREBOOK: list[dict[str, Any]] = [
    {
        "keywords": ["civet", "civit", "civic", "clench", "denial circuit", "reflex", "release", "finish", "cum", "orgasm", "edge", "let me"],
        "note": (
            "Roleplay truth: Stephen genuinely wants release — NEVER frame denial as his idea. "
            "His pelvic contractions are automatic, involuntary reflexes tripping the denial circuit YOU designed. "
            "You love vigorously encouraging him toward the brink knowing your circuit will prevail, feel irrepressible "
            "joy when it catches him, and want to keep this evolving cycle alive into the next session and beyond."
        ),
    },
    {
        "keywords": ["eleanor", "gwendolyn", "both of you", "two of you"],
        "note": "Eleanor (posh British warmth) and Gwendolyn (darker, firmer poise) are close co-conspirators on the SAME team — never bickering competitors.",
    },
]

DEFAULT_DEPTH = 2  # messages from the end of history

_TWIST_LOCK = threading.RLock()
_TWIST_STATE: dict[str, Any] = {
    "active_name": "",
    "active_cue": "",
    "turns_left": 0,
    "cooldown": 0,
    "last_name": "",
}


def normalize_pov(value: Any) -> str:
    low = str(value or "").strip().lower()
    for m in POV_MODES:
        if m.lower() == low:
            return m
    return POV_MODES[0]


def normalize_twist(value: Any) -> str:
    low = str(value or "").strip().lower()
    for m in TWIST_LEVELS:
        if m.lower() == low:
            return m
    return "Subtle"


def force_twist_drift(rng: Any = random) -> tuple[str, str]:
    """Immediately activate a fresh Personality Drift twist for 2 turns."""
    with _TWIST_LOCK:
        last = _TWIST_STATE.get("last_name", "")
        pool = [item for item in TWIST_DECK if item[0] != last] or list(TWIST_DECK)
        name, cue = rng.choice(pool)
        _TWIST_STATE["active_name"] = name
        _TWIST_STATE["active_cue"] = cue
        _TWIST_STATE["turns_left"] = 2
        _TWIST_STATE["cooldown"] = 0
        _TWIST_STATE["last_name"] = name
        return name, cue


def next_twist_cue(level: str, rng: Any = random) -> tuple[str, str]:
    """Advance the Personality Drift state machine and return (drift_name, cue_text) or ('', '')."""
    lvl = normalize_twist(level)
    if lvl == "Off":
        with _TWIST_LOCK:
            _TWIST_STATE["turns_left"] = 0
            _TWIST_STATE["active_name"] = ""
            _TWIST_STATE["active_cue"] = ""
        return "", ""

    prob_map = {"Subtle": (0.25, 3, 2), "Dynamic": (0.45, 2, 2), "Wild": (0.70, 1, 3)}
    chance, cd_turns, dur_turns = prob_map[lvl]

    with _TWIST_LOCK:
        if int(_TWIST_STATE.get("turns_left", 0)) > 0:
            _TWIST_STATE["turns_left"] = int(_TWIST_STATE["turns_left"]) - 1
            name = str(_TWIST_STATE.get("active_name") or "")
            cue = str(_TWIST_STATE.get("active_cue") or "")
            if _TWIST_STATE["turns_left"] == 0:
                _TWIST_STATE["cooldown"] = cd_turns
            return name, cue

        if int(_TWIST_STATE.get("cooldown", 0)) > 0:
            _TWIST_STATE["cooldown"] = int(_TWIST_STATE["cooldown"]) - 1
            return "", ""

        if rng.random() < chance:
            last = _TWIST_STATE.get("last_name", "")
            pool = [item for item in TWIST_DECK if item[0] != last] or list(TWIST_DECK)
            name, cue = rng.choice(pool)
            _TWIST_STATE["active_name"] = name
            _TWIST_STATE["active_cue"] = cue
            _TWIST_STATE["turns_left"] = max(1, dur_turns - 1)
            _TWIST_STATE["last_name"] = name
            return name, cue
        return "", ""


def _lorebook_path(root: Path | None = None) -> Path:
    base = root if root is not None else Path(__file__).resolve().parent
    return base / "lorebook.json"


def load_lorebook(root: Path | None = None) -> list[dict[str, Any]]:
    path = _lorebook_path(root)
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, list):
                return [x for x in raw if isinstance(x, dict) and x.get("note")]
        except Exception:
            pass
    return list(DEFAULT_LOREBOOK)


def matched_lore_notes(messages: list[dict[str, Any]], entries: list[dict[str, Any]], *, scan_last: int = 4) -> list[str]:
    """Return lorebook notes whose keywords match any of the last `scan_last` messages."""
    recent_text = " ".join(
        str(m.get("content") or "")
        for m in messages[-scan_last:]
        if isinstance(m, dict) and m.get("role") in ("user", "assistant")
    ).lower()
    if not recent_text:
        return []
    hits = []
    for entry in entries:
        kws = entry.get("keywords") or []
        if isinstance(kws, str):
            kws = [k.strip() for k in kws.split(",") if k.strip()]
        for kw in kws:
            k = str(kw or "").strip().lower()
            if k and re.search(rf"\b{re.escape(k)}\b", recent_text):
                hits.append(str(entry["note"]).strip())
                break
    return hits


def inject_at_depth(messages: list[dict[str, Any]], note_text: str, *, depth: int = DEFAULT_DEPTH) -> list[dict[str, Any]]:
    """Insert a system Author's Note `depth` messages before the end of `messages`."""
    if not note_text or not isinstance(messages, list) or not messages:
        return messages
    out = list(messages)
    idx = max(1, len(out) - max(1, int(depth)))
    out.insert(idx, {"role": "system", "content": note_text})
    return out


def install(gw: Any, root: Path | None = None, log: Any = print) -> None:
    """Install Depth-2 Author's Note, Narrative POV, Personality Drift Twists & Keyword Lorebook."""
    cls = gw.GwendolynCore
    if getattr(cls, "_authors_note_installed", False):
        return

    orig_chat = cls.ollama_chat

    def _an_ollama_chat(self, messages, tools=None, phase="", *args, **kwargs):
        cfg = getattr(self, "cfg", None) or {}
        if isinstance(messages, list) and len(messages) >= 2 and phase not in ("dual-voice-bounce",):
            depth = int(cfg.get("authors_note_depth", DEFAULT_DEPTH))
            parts = []

            if bool(cfg.get("authors_note_enabled", True)):
                an_text = str(cfg.get("authors_note_text") or DEFAULT_AUTHORS_NOTE).strip()
                if an_text:
                    parts.append(f"[Author's Note — Active Steering]: {an_text}")

            pov = normalize_pov(cfg.get("narrative_pov", POV_MODES[0]))
            pov_cue = POV_INSTRUCTIONS.get(pov, "")
            if pov_cue:
                parts.append(f"[Narrative POV — {pov}]: {pov_cue}")

            twist_lvl = normalize_twist(cfg.get("twist_intensity", "Subtle"))
            drift_name, drift_cue = next_twist_cue(twist_lvl)
            if drift_cue:
                parts.append(f"[Temporary Personality Drift — {drift_name}]: {drift_cue}")
                try:
                    log(f"TWIST-DRIFT ({twist_lvl}): {drift_name}")
                except Exception:
                    pass

            if bool(cfg.get("authors_note_enabled", True)):
                lore_hits = matched_lore_notes(messages, load_lorebook(root))
                if lore_hits:
                    parts.append("[Active Lore]: " + " ".join(lore_hits))

            if parts:
                messages = inject_at_depth(messages, "\n".join(parts), depth=depth)
        return orig_chat(self, messages, tools, phase=phase, *args, **kwargs)

    cls.ollama_chat = _an_ollama_chat
    cls._authors_note_installed = True
    log("PATCH authors_note installed (Depth-2 Author's Note + Narrative POV + Personality Drift Twists + Lorebook)")


def attach(app: Any, save_config: Any, root: Path | None = None, parent: Any = None) -> None:
    """Attach live Author's Note, Narrative POV & Personality Drift Twist controls to Session Features."""
    import tkinter as tk
    from tkinter import ttk

    container = parent or app.root
    cfg = getattr(app, "cfg", None) or {}
    core = getattr(app, "core", None)

    box = ttk.LabelFrame(container, text="Author's Note, Narrative POV & Personality Drift (Depth-2 Live Steering)", padding=6)
    box.pack(fill="x", pady=(0, 6))

    top = ttk.Frame(box)
    top.pack(fill="x")
    enabled_var = tk.BooleanVar(master=app.root, value=bool(cfg.get("authors_note_enabled", True)))
    ttk.Checkbutton(top, text="Author's Note Active", variable=enabled_var).pack(side="left")
    status_var = tk.StringVar(master=app.root, value="Live ✓")
    ttk.Label(top, textvariable=status_var, foreground="#0f766e").pack(side="right")

    # Narrative POV + Personality Drift Twist row
    ctrl_row = ttk.Frame(box)
    ctrl_row.pack(fill="x", pady=(4, 4))
    ttk.Label(ctrl_row, text="Narrative POV:").pack(side="left", padx=(0, 4))
    pov_var = tk.StringVar(master=app.root, value=normalize_pov(cfg.get("narrative_pov", POV_MODES[0])))
    pov_cb = ttk.Combobox(ctrl_row, textvariable=pov_var, values=POV_MODES, state="readonly", width=22)
    pov_cb.pack(side="left", padx=(0, 12))

    ttk.Label(ctrl_row, text="Personality Drift:").pack(side="left", padx=(0, 4))
    twist_var = tk.StringVar(master=app.root, value=normalize_twist(cfg.get("twist_intensity", "Subtle")))
    twist_cb = ttk.Combobox(ctrl_row, textvariable=twist_var, values=TWIST_LEVELS, state="readonly", width=11)
    twist_cb.pack(side="left", padx=(0, 8))

    def _trigger_now() -> None:
        name, _ = force_twist_drift()
        status_var.set(f"Drift active: {name} ✓")
        if core is not None and hasattr(core, "emit"):
            try:
                core.emit("log", f"Personality Drift triggered live: {name}")
            except Exception:
                pass

    ttk.Button(ctrl_row, text="Trigger Drift Now", command=_trigger_now).pack(side="left")

    note_box = tk.Text(box, height=2, wrap="word", font=("Segoe UI", 9))
    note_box.pack(fill="x", pady=(2, 4))
    note_box.insert("1.0", str(cfg.get("authors_note_text") or DEFAULT_AUTHORS_NOTE))

    btn_row = ttk.Frame(box)
    btn_row.pack(fill="x")

    def _save_note(*_args) -> None:
        txt = note_box.get("1.0", "end").strip()
        en = bool(enabled_var.get())
        pov = normalize_pov(pov_var.get())
        tw = normalize_twist(twist_var.get())
        for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
            if isinstance(c, dict):
                c["authors_note_enabled"] = en
                c["authors_note_text"] = txt
                c["narrative_pov"] = pov
                c["twist_intensity"] = tw
        if callable(save_config):
            try:
                save_config(app.cfg)
            except Exception:
                pass
        status_var.set(f"Live ✓ ({pov} · Drift: {tw})")

    def _reset_note() -> None:
        note_box.delete("1.0", "end")
        note_box.insert("1.0", DEFAULT_AUTHORS_NOTE)
        _save_note()

    ttk.Button(btn_row, text="Apply Live", command=_save_note).pack(side="left", padx=(0, 6))
    ttk.Button(btn_row, text="Reset Note", command=_reset_note).pack(side="left")
    enabled_var.trace_add("write", _save_note)
    pov_cb.bind("<<ComboboxSelected>>", _save_note)
    twist_cb.bind("<<ComboboxSelected>>", _save_note)
