"""Dark mode theme for the main live Gwendolyn Tkinter window (matches Gwendolyn Studio).

Applies a clean dark slate palette (#0f172a / #1e293b / #e2e8f0) to both ttk and
classic tk widgets, and can be toggled live from Session Features or configured via
`config.json` ("dark_mode": true).
"""
from __future__ import annotations

from typing import Any

TAG = "PATCH dark_mode"

PALETTE: dict[str, str] = {
    "bg": "#0f172a",
    "surface": "#1e293b",
    "input_bg": "#0b1220",
    "fg": "#e2e8f0",
    "muted": "#94a3b8",
    "accent": "#38bdf8",
    "button_bg": "#334155",
    "button_active": "#475569",
    "select_bg": "#0284c7",
    "border": "#334155",
}


def apply_ttk_dark(root: Any) -> None:
    """Configure ttk.Style for dark mode."""
    from tkinter import ttk

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    p = PALETTE
    style.configure(".", background=p["bg"], foreground=p["fg"], fieldbackground=p["input_bg"])
    style.configure("TFrame", background=p["bg"])
    style.configure("TLabelframe", background=p["surface"], foreground=p["accent"], bordercolor=p["border"])
    style.configure("TLabelframe.Label", background=p["surface"], foreground=p["accent"])
    style.configure("TLabel", background=p["bg"], foreground=p["fg"])
    style.configure("TButton", background=p["button_bg"], foreground=p["fg"], bordercolor=p["border"])
    style.map("TButton", background=[("active", p["button_active"]), ("disabled", p["surface"])])
    style.configure("TCheckbutton", background=p["bg"], foreground=p["fg"])
    style.map("TCheckbutton", background=[("active", p["surface"])])
    style.configure("TRadiobutton", background=p["bg"], foreground=p["fg"])
    style.map("TRadiobutton", background=[("active", p["surface"])])
    style.configure("TEntry", fieldbackground=p["input_bg"], foreground=p["fg"], insertcolor=p["fg"])
    style.configure("TCombobox", fieldbackground=p["input_bg"], foreground=p["fg"], background=p["button_bg"], arrowcolor=p["fg"])
    style.map("TCombobox", fieldbackground=[("readonly", p["input_bg"])], selectbackground=[("readonly", p["select_bg"])])
    style.configure("TNotebook", background=p["bg"], bordercolor=p["border"])
    style.configure("TNotebook.Tab", background=p["surface"], foreground=p["muted"], padding=(10, 5))
    style.map("TNotebook.Tab", background=[("selected", p["button_bg"])], foreground=[("selected", p["fg"])])
    style.configure("Vertical.TScrollbar", background=p["surface"], troughcolor=p["bg"], arrowcolor=p["fg"])
    style.configure("Horizontal.TScrollbar", background=p["surface"], troughcolor=p["bg"], arrowcolor=p["fg"])


def _recolor_widget(widget: Any) -> None:
    p = PALETTE
    cls = ""
    try:
        cls = str(widget.winfo_class())
    except Exception:
        return

    try:
        if cls in ("Tk", "Toplevel", "Frame", "Canvas"):
            widget.configure(bg=p["bg"])
        elif cls == "Labelframe":
            widget.configure(bg=p["surface"], fg=p["accent"])
        elif cls == "Label":
            cur_fg = str(widget.cget("fg") or "").lower()
            opts = {"bg": p["bg"]}
            if cur_fg in ("", "black", "#000", "#000000", "systemwindowtext"):
                opts["fg"] = p["fg"]
            widget.configure(**opts)
        elif cls in ("Text", "Listbox", "Entry", "Spinbox"):
            widget.configure(bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"], selectbackground=p["select_bg"])
        elif cls == "Button":
            cur_bg = str(widget.cget("bg") or "").lower()
            if cur_bg in ("", "systembuttonface", "#f0f0f0", "#d9d9d9", "white", "#ffffff"):
                widget.configure(bg=p["button_bg"], fg=p["fg"], activebackground=p["button_active"], activeforeground=p["fg"])
        elif cls in ("Checkbutton", "Radiobutton"):
            widget.configure(bg=p["bg"], fg=p["fg"], selectcolor=p["input_bg"], activebackground=p["surface"], activeforeground=p["fg"])
    except Exception:
        pass

    try:
        for child in widget.winfo_children():
            _recolor_widget(child)
    except Exception:
        pass


def apply_dark_mode(root: Any) -> bool:
    """Apply dark mode across the entire Tk window tree."""
    if root is None:
        return False
    try:
        apply_ttk_dark(root)
        _recolor_widget(root)
        # Re-apply once after idle so late-mounted tabs/widgets inherit dark mode too.
        try:
            root.after(250, lambda: _recolor_widget(root))
        except Exception:
            pass
        return True
    except Exception:
        return False


def attach(app: Any, save_config: Any = None, parent: Any = None, log: Any = print) -> None:
    """Apply dark mode on startup if enabled and add a live Dark Mode checkbox to Session Features."""
    cfg = getattr(app, "cfg", None) or {}
    root = getattr(app, "root", None)
    enabled = bool(cfg.get("dark_mode", False))
    if enabled and root is not None:
        apply_dark_mode(root)
        try:
            log(f"{TAG} applied dark theme to main window")
        except Exception:
            pass

    if parent is None or root is None:
        return
    try:
        import tkinter as tk
        from tkinter import ttk

        box = ttk.LabelFrame(parent, text="Appearance · Dark Mode", padding=6)
        box.pack(fill="x", pady=(0, 6))
        var = tk.BooleanVar(master=root, value=enabled)
        status = tk.StringVar(master=root, value="Dark theme active ✓" if enabled else "Light theme (restart after turning off)")

        def _toggle() -> None:
            val = bool(var.get())
            for c in (getattr(app, "cfg", None), getattr(getattr(app, "core", None), "cfg", None)):
                if isinstance(c, dict):
                    c["dark_mode"] = val
            if callable(save_config):
                try:
                    save_config(app.cfg)
                except Exception:
                    pass
            if val:
                apply_dark_mode(root)
                status.set("Dark theme active ✓")
            else:
                status.set("Saved Light theme (takes full effect on next launch)")

        ttk.Checkbutton(box, text="Enable Dark Mode for main Gwendolyn window", variable=var, command=_toggle).pack(side="left")
        ttk.Label(box, textvariable=status).pack(side="right")
    except Exception:
        pass
