"""Easy Mode toggle for Gwendolyn Direct's Session Features tab.

Lets newcomers hide the advanced tuning/diagnostics cards behind a single
checkbox and see only the 3-step Quick Start, Scenario Packs, Persona Presets,
and Interactive Voice Games — with a 1-click "Copy AI Setup Guide" button.
"""
from __future__ import annotations

from typing import Any

AI_SETUP_GUIDE = (
    "I am setting up Gwendolyn Direct (a local AI Director) with Vector 1A and ReStim. "
    "Please walk me through setup step by step.\n\n"
    "The 3-Piece Local Stack:\n"
    "1. ReStim: Enable WebSocket on ws://127.0.0.1:12346 (Primary) and optional 12347 (Prostate).\n"
    "2. Vector 1A: Start in Easy Mode. Connect ReStim, load a Funscript (or connect MultiFunPlayer on UDP 12345), "
    "and leave Vector's Director API running on http://127.0.0.1:11436.\n"
    "3. Gwendolyn Direct: In Director Setup, pick your local LLM (LM Studio, Ollama, or llama.cpp), click Detect model, "
    "and Save LLM. On an 8 GB VRAM GPU, tick 'Compact prompt / Low-VRAM mode'. Start text-only first, then enable Kokoro or Chatterbox TTS.\n\n"
    "Ask me what GPU/VRAM and local LLM app I use, and guide me one step at a time."
)

# Card titles kept visible in Easy Mode
EASY_KEEP_TITLES = (
    "Quick Start & Easy Mode",
    "Narration Density",
    "Dual-Voice Counterpoint",
    "Author's Note",
    "Scenario Packs",
    "Persona & Brief Presets",
    "Interactive Voice Games",
)


def attach(app: Any, save_config: Any, parent: Any = None) -> None:
    """Attach the Easy Mode toggle + Quick Start bar at the top of Session Features."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    container = parent or app.root
    cfg = getattr(app, "cfg", None) or {}
    easy_var = tk.BooleanVar(value=bool(cfg.get("gwendolyn_easy_mode", True)))

    bar = ttk.LabelFrame(container, text="Quick Start & Easy Mode", padding=8)
    bar.pack(fill="x", pady=(0, 8))

    row1 = ttk.Frame(bar)
    row1.pack(fill="x")

    def _apply_visibility(*, save: bool = True) -> None:
        easy = bool(easy_var.get())
        for target in (getattr(app, "cfg", None), getattr(getattr(app, "core", None), "cfg", None)):
            if isinstance(target, dict):
                target["gwendolyn_easy_mode"] = easy
        if save and callable(save_config):
            try:
                save_config(app.cfg)
            except Exception:
                pass
        for child in container.winfo_children():
            if child is bar:
                continue
            title = ""
            try:
                title = str(child.cget("text") or "")
            except Exception:
                title = ""
            keep = any(k in title for k in EASY_KEEP_TITLES)
            if easy and not keep:
                child.pack_forget()
            elif not child.winfo_manager():
                child.pack(fill="x", pady=(0, 6))
        hint_var.set(
            "Easy Mode ON — showing only Scenario Packs, Persona Presets & Voice Games. Uncheck to reveal all advanced cards."
            if easy else "Full Mode — all Session Features cards visible. Check Easy Mode for a simpler layout."
        )

    def _copy_ai_guide() -> None:
        try:
            app.root.clipboard_clear()
            app.root.clipboard_append(AI_SETUP_GUIDE)
            app.root.update_idletasks()
            messagebox.showinfo(
                "AI Setup Guide Copied",
                "Copied the Gwendolyn + Vector 1A setup context to your clipboard.\n\n"
                "Paste it into Claude, ChatGPT, or Gemini and ask it to walk you through setup step by step!",
            )
        except Exception:
            pass

    ttk.Checkbutton(
        row1,
        text="Easy Mode (hide advanced cards)",
        variable=easy_var,
        command=lambda: _apply_visibility(save=True),
    ).pack(side="left")
    ttk.Button(
        row1,
        text="Copy AI Setup Guide (Claude / ChatGPT)",
        command=_copy_ai_guide,
    ).pack(side="right")

    hint_var = tk.StringVar(value="")
    ttk.Label(bar, textvariable=hint_var, foreground="#334155", wraplength=850).pack(anchor="w", pady=(4, 0))
    app._apply_gwendolyn_easy_mode = _apply_visibility

    def _select_session_features_tab() -> None:
        try:
            nb = next((w for w in app.root.winfo_children() if isinstance(w, ttk.Notebook)), None)
            if nb is None:
                return
            for tab_id in nb.tabs():
                if nb.tab(tab_id, "text") == "Session Features":
                    nb.select(tab_id)
                    break
        except Exception:
            pass

    # Run once after all sibling cards have been packed, and open on Session Features tab
    app.root.after(100, lambda: _apply_visibility(save=False))
    app.root.after(150, _select_session_features_tab)
