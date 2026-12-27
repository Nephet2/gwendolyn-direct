"""Offline Scenario & Dual-Voice Narrative Arc Editor for Gwendolyn Direct.

Lets you write, clone, edit, import, and export custom 4-act Scenario Packs
(including optional Dual-Voice Eleanor & Gwendolyn per-act directions) without
launching Gemma or touching raw JSON. Saved `.json` files are picked up
automatically by Gwendolyn's Scenario Packs dropdown and the Session Orchestrator.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

HERE = Path(__file__).resolve().parent
for _p in (HERE / "patches", HERE):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import scenarios as sc

TEMPERAMENTS = [
    "composed_commanding",
    "warm_intimate",
    "playful_witty",
    "strict_distant",
    "sensual_hypnotic",
    "clinical_curious",
    "tender_firm",
    "poetic_dramatic",
]
NARRATIVE_ARCS = ["Slow burn", "Contrast / restraint", "Steady build", "Automatic"]
DUAL_MODES = ["", "Alternate + Bounce", "Eleanor + Chime-in", "Alternate Only"]

AI_SCENARIO_PROMPT = """Write a custom 4-act Gwendolyn Direct Scenario Pack as a single valid JSON object (no markdown fences) matching this exact schema:
{
  "key": "short_snake_case_id",
  "label": "Title — Short Subtitle",
  "tagline": "One-sentence summary of the mood and arc.",
  "temperament": "composed_commanding",
  "narrative_arc": "Contrast / restraint",
  "dual_voice_mode": "Alternate + Bounce",
  "opening_cue": "How to open the session and plant a motif.",
  "acts": {
    "opening": "Act 1 beat...",
    "escalation": "Act 2 beat...",
    "culmination": "Act 3 beat...",
    "denouement": "Act 4 beat..."
  },
  "closing_cue": "How to close in afterglow.",
  "dual_voice_acts": {
    "opening": {"eleanor": "...", "gwendolyn": "..."},
    "escalation": {"eleanor": "...", "gwendolyn": "..."},
    "culmination": {"eleanor": "...", "gwendolyn": "..."},
    "denouement": {"eleanor": "...", "gwendolyn": "..."}
  }
}

Theme I want: [DESCRIBE YOUR THEME / DYNAMIC HERE, e.g. "Edging Interrogation — Eleanor plays sympathetic observer while Gwendolyn plays the exacting interrogator"]
"""


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")
    return s or "custom_arc"


class ScenarioEditorApp:
    def __init__(self, parent: tk.Misc | None = None, on_change=None, on_use_for_launch=None) -> None:
        self.on_change = on_change
        self.on_use_for_launch = on_use_for_launch
        self._embedded = parent is not None
        if parent is None:
            self.root = tk.Tk()
            self.root.title("Gwendolyn Scenario & Narrative Arc Editor (Offline)")
            self.root.geometry("1040x760")
            self.root.configure(bg="#0f172a")
            self.container: tk.Misc = self.root
            style = ttk.Style(self.root)
            style.theme_use("clam")
            style.configure("TFrame", background="#0f172a")
            style.configure("Card.TFrame", background="#1e293b")
            style.configure("TLabel", background="#0f172a", foreground="#f1f5f9", font=("Segoe UI", 10))
            style.configure("Card.TLabel", background="#1e293b", foreground="#e2e8f0", font=("Segoe UI", 9, "bold"))
            style.configure("Head.TLabel", background="#0f172a", foreground="#38bdf8", font=("Segoe UI", 14, "bold"))
        else:
            self.root = parent.winfo_toplevel()
            self.container = parent

        self.packs: list[sc.ScenarioPack] = []
        self.current: sc.ScenarioPack | None = None

        top = ttk.Frame(self.container, padding=(12, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Scenario & Dual-Voice Narrative Arcs", style="Head.TLabel").pack(side="left")
        tk.Button(top, text="Copy AI Arc Prompt", bg="#4f46e5", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=10, pady=5, command=self.copy_ai_prompt).pack(side="right", padx=(6, 0))
        tk.Button(top, text="Export .json", bg="#334155", fg="white", font=("Segoe UI", 9),
                  relief="flat", padx=10, pady=5, command=self.export_json).pack(side="right", padx=(6, 0))
        tk.Button(top, text="Import .json", bg="#334155", fg="white", font=("Segoe UI", 9),
                  relief="flat", padx=10, pady=5, command=self.import_json).pack(side="right")

        body = ttk.Frame(self.container, padding=(12, 0, 12, 12))
        body.pack(fill="both", expand=True)

        # Left list
        left = ttk.Frame(body, width=300)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)

        self.listbox = tk.Listbox(left, bg="#1e293b", fg="#f1f5f9", selectbackground="#0284c7",
                                  font=("Segoe UI", 10), relief="flat", highlightthickness=0)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self.on_select)

        lbtns = ttk.Frame(left)
        lbtns.pack(fill="x", pady=(8, 0))
        tk.Button(lbtns, text="+ New", bg="#0d9488", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=8, pady=5, command=self.new_arc).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(lbtns, text="Clone", bg="#0284c7", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=8, pady=5, command=self.clone_selected).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(lbtns, text="Delete", bg="#991b1b", fg="white", font=("Segoe UI", 9),
                  relief="flat", padx=8, pady=5, command=self.delete_selected).pack(side="left", fill="x", expand=True)

        # Right scrollable form
        right_outer = ttk.Frame(body, style="Card.TFrame")
        right_outer.pack(side="left", fill="both", expand=True)
        canvas = tk.Canvas(right_outer, bg="#1e293b", highlightthickness=0)
        vsb = ttk.Scrollbar(right_outer, orient="vertical", command=canvas.yview)
        self.form = ttk.Frame(canvas, style="Card.TFrame", padding=12)
        win = canvas.create_window((0, 0), window=self.form, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        self.vars: dict[str, tk.StringVar] = {}
        self.texts: dict[str, tk.Text] = {}

        self._add_entry("key", "Key (filename id, e.g. interrogation_edging)")
        self._add_entry("label", "Title (shown in Scenario Packs dropdown)")
        self._add_entry("tagline", "Tagline (1-sentence summary)")

        row_meta = ttk.Frame(self.form, style="Card.TFrame")
        row_meta.pack(fill="x", pady=(4, 8))
        for col, (k, lbl, vals) in enumerate((
            ("temperament", "Temperament", TEMPERAMENTS),
            ("narrative_arc", "Narrative Arc", NARRATIVE_ARCS),
            ("dual_voice_mode", "Dual-Voice Auto", DUAL_MODES),
        )):
            f = ttk.Frame(row_meta, style="Card.TFrame")
            f.pack(side="left", fill="x", expand=True, padx=(0 if col == 0 else 8, 0))
            ttk.Label(f, text=lbl, style="Card.TLabel").pack(anchor="w")
            v = tk.StringVar(value=vals[0])
            self.vars[k] = v
            ttk.Combobox(f, textvariable=v, values=vals, state="readonly").pack(fill="x", pady=(2, 0))

        self._add_text("opening_cue", "Scenario Premise / Opening Motif", height=3)

        self.simple_mode_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            self.form,
            text="Simple Scenario only — leave Acts 1–4 blank and let the cast improvise the arc",
            variable=self.simple_mode_var,
            bg="#1e293b",
            fg="#38bdf8",
            selectcolor="#0f172a",
            activebackground="#1e293b",
            activeforeground="#38bdf8",
            font=("Segoe UI", 9, "bold"),
            command=self._toggle_acts_visibility,
        ).pack(anchor="w", pady=(6, 4))

        self.acts_container = ttk.Frame(self.form, style="Card.TFrame")
        self.acts_container.pack(fill="x")

        self._add_text("act_opening", "Act 1 — Opening Beat", height=2, parent=self.acts_container)
        self._add_text("act_escalation", "Act 2 — Escalation Beat", height=2, parent=self.acts_container)
        self._add_text("act_culmination", "Act 3 — Culmination Beat", height=2, parent=self.acts_container)
        self._add_text("act_denouement", "Act 4 — Denouement / Afterglow", height=2, parent=self.acts_container)
        self._add_text("closing_cue", "Closing Motif", height=2, parent=self.acts_container)

        ttk.Label(self.acts_container, text="Optional Dual-Voice Per-Act Directions (Protagonist 1 vs Protagonist 2)",
                  background="#1e293b", foreground="#38bdf8", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 4))
        for act_key, act_title in (("opening", "Act 1"), ("escalation", "Act 2"), ("culmination", "Act 3"), ("denouement", "Act 4")):
            pair = ttk.Frame(self.acts_container, style="Card.TFrame")
            pair.pack(fill="x", pady=(2, 6))
            for idx, (sp, sp_lbl) in enumerate((("eleanor", f"{act_title} — Protagonist 1"), ("gwendolyn", f"{act_title} — Protagonist 2"))):
                col = ttk.Frame(pair, style="Card.TFrame")
                col.pack(side="left", fill="x", expand=True, padx=(0 if idx == 0 else 8, 0))
                ttk.Label(col, text=sp_lbl, style="Card.TLabel").pack(anchor="w")
                t = tk.Text(col, height=2, bg="#0f172a", fg="#f1f5f9", insertbackground="white",
                            font=("Segoe UI", 9), relief="flat", wrap="word", padx=6, pady=4)
                t.pack(fill="x", pady=(2, 0))
                self.texts[f"dv_{act_key}_{sp}"] = t

        self._save_row = ttk.Frame(self.form, style="Card.TFrame")
        save_row = self._save_row
        save_row.pack(fill="x", pady=(10, 4))
        tk.Button(save_row, text="Save Custom Scenario Pack", bg="#0d9488", fg="white",
                  font=("Segoe UI", 10, "bold"), relief="flat", padx=14, pady=7, command=self.save_current).pack(side="left")
        if callable(self.on_use_for_launch):
            tk.Button(save_row, text="Select for Launch →", bg="#0284c7", fg="white",
                      font=("Segoe UI", 10, "bold"), relief="flat", padx=14, pady=7,
                      command=self._select_for_launch).pack(side="left", padx=(8, 0))
        self.status_var = tk.StringVar(value="")
        ttk.Label(save_row, textvariable=self.status_var, background="#1e293b", foreground="#34d399").pack(side="left", padx=12)

        self.refresh_list()
        if self.packs:
            self.listbox.selection_set(0)
            self.load_pack(self.packs[0])

    def _add_entry(self, key: str, label: str) -> None:
        ttk.Label(self.form, text=label, style="Card.TLabel").pack(anchor="w", pady=(4, 0))
        v = tk.StringVar()
        self.vars[key] = v
        e = tk.Entry(self.form, textvariable=v, bg="#0f172a", fg="#f1f5f9", insertbackground="white",
                     font=("Segoe UI", 10), relief="flat")
        e.pack(fill="x", pady=(2, 4), ipady=4)

    def _toggle_acts_visibility(self) -> None:
        if self.simple_mode_var.get():
            self.acts_container.pack_forget()
        else:
            self.acts_container.pack(fill="x", before=self._save_row)

    def _add_text(self, key: str, label: str, height: int = 2, parent: tk.Misc | None = None) -> None:
        host = parent if parent is not None else self.form
        ttk.Label(host, text=label, style="Card.TLabel").pack(anchor="w", pady=(4, 0))
        t = tk.Text(host, height=height, bg="#0f172a", fg="#f1f5f9", insertbackground="white",
                    font=("Segoe UI", 9), relief="flat", wrap="word", padx=6, pady=4)
        t.pack(fill="x", pady=(2, 4))
        self.texts[key] = t

    def _set_text(self, key: str, val: str) -> None:
        t = self.texts[key]
        t.delete("1.0", "end")
        t.insert("1.0", str(val or ""))

    def _get_text(self, key: str) -> str:
        return self.texts[key].get("1.0", "end").strip()

    def refresh_list(self, select_key: str | None = None) -> None:
        self.packs = sc.list_scenarios()
        self.listbox.delete(0, "end")
        sel_idx = 0
        for idx, p in enumerate(self.packs):
            tag = "[Custom] " if p.custom else ""
            self.listbox.insert("end", f"{tag}{p.label}")
            if select_key and p.key == select_key:
                sel_idx = idx
        if self.packs:
            self.listbox.selection_set(sel_idx)
            self.load_pack(self.packs[sel_idx])
        if callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass

    def _select_for_launch(self) -> None:
        if callable(self.on_use_for_launch) and self.current:
            self.on_use_for_launch(self.current.key, self.current.label)
            self.status_var.set(f"Selected '{self.current.label}' for Launch!")

    def on_select(self, _e=None) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        self.load_pack(self.packs[sel[0]])

    def load_pack(self, pack: sc.ScenarioPack) -> None:
        self.current = pack
        self.vars["key"].set(pack.key)
        self.vars["label"].set(pack.label)
        self.vars["tagline"].set(pack.tagline)
        self.vars["temperament"].set(pack.temperament if pack.temperament in TEMPERAMENTS else TEMPERAMENTS[0])
        self.vars["narrative_arc"].set(pack.narrative_arc if pack.narrative_arc in NARRATIVE_ARCS else NARRATIVE_ARCS[0])
        self.vars["dual_voice_mode"].set(pack.dual_voice_mode if pack.dual_voice_mode in DUAL_MODES else "")
        self._set_text("opening_cue", pack.opening_cue)
        self._set_text("closing_cue", pack.closing_cue)
        for act in ("opening", "escalation", "culmination", "denouement"):
            self._set_text(f"act_{act}", pack.acts.get(act, ""))
            dv = (pack.dual_voice_acts or {}).get(act) or {}
            self._set_text(f"dv_{act}_eleanor", dv.get("eleanor", ""))
            self._set_text(f"dv_{act}_gwendolyn", dv.get("gwendolyn", ""))
        has_any_act = any(bool((pack.acts or {}).get(a, "").strip()) for a in ("opening", "escalation", "culmination", "denouement"))
        self.simple_mode_var.set(not has_any_act and bool(pack.custom))
        self._toggle_acts_visibility()
        self.status_var.set("Built-in pack (saving writes a custom override)" if not pack.custom else "Custom pack")
        if callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass

    def new_arc(self) -> None:
        blank = sc.ScenarioPack(
            key="custom_arc",
            label="My Custom Arc — Subtitle",
            tagline="Describe the mood and pacing in one sentence.",
            temperament="composed_commanding",
            narrative_arc="Contrast / restraint",
            opening_cue="",
            acts={"opening": "", "escalation": "", "culmination": "", "denouement": ""},
            closing_cue="",
            dual_voice_mode="Alternate + Bounce",
            dual_voice_acts={},
            custom=True,
        )
        self.load_pack(blank)
        self.status_var.set("New draft — fill in your acts and click Save.")

    def clone_selected(self) -> None:
        if not self.current:
            return
        p = self.current
        cloned = sc.ScenarioPack(
            key=_slug(p.key + "_custom"),
            label=p.label + " (Custom)",
            tagline=p.tagline,
            temperament=p.temperament,
            narrative_arc=p.narrative_arc,
            opening_cue=p.opening_cue,
            acts=dict(p.acts),
            closing_cue=p.closing_cue,
            sensory_preferences=dict(p.sensory_preferences),
            mood_drift=tuple(p.mood_drift),
            dual_voice_mode=p.dual_voice_mode,
            dual_voice_acts={k: dict(v) for k, v in (p.dual_voice_acts or {}).items()},
            custom=True,
        )
        self.load_pack(cloned)
        self.status_var.set("Cloned — edit as desired and click Save.")

    def _build_pack_from_form(self) -> sc.ScenarioPack:
        key = _slug(self.vars["key"].get())
        label = self.vars["label"].get().strip()
        if not label:
            raise ValueError("Title cannot be empty")
        if self.simple_mode_var.get():
            acts = {a: "" for a in ("opening", "escalation", "culmination", "denouement")}
            dv_acts = {}
            closing = ""
        else:
            acts = {a: self._get_text(f"act_{a}") for a in ("opening", "escalation", "culmination", "denouement")}
            dv_acts = {}
            for a in ("opening", "escalation", "culmination", "denouement"):
                e = self._get_text(f"dv_{a}_eleanor")
                g = self._get_text(f"dv_{a}_gwendolyn")
                if e or g:
                    dv_acts[a] = {k: v for k, v in (("eleanor", e), ("gwendolyn", g)) if v}
            closing = self._get_text("closing_cue")
        prefs = dict(self.current.sensory_preferences) if self.current else {}
        drift = tuple(self.current.mood_drift) if self.current else ()
        return sc.ScenarioPack(
            key=key,
            label=label,
            tagline=self.vars["tagline"].get().strip(),
            temperament=self.vars["temperament"].get(),
            narrative_arc=self.vars["narrative_arc"].get(),
            opening_cue=self._get_text("opening_cue"),
            acts=acts,
            closing_cue=closing,
            sensory_preferences=prefs,
            mood_drift=drift,
            dual_voice_mode=self.vars["dual_voice_mode"].get(),
            dual_voice_acts=dv_acts,
            custom=True,
        )

    def save_current(self) -> None:
        try:
            pack = self._build_pack_from_form()
            sdir = sc._custom_scenarios_dir()
            sdir.mkdir(parents=True, exist_ok=True)
            dest = sdir / f"{pack.key}.json"
            sc.export_scenario_json(pack, dest)
            self.refresh_list(select_key=pack.key)
            self.status_var.set(f"Saved: {dest.name}")
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.root)

    def delete_selected(self) -> None:
        if not self.current or not self.current.custom:
            messagebox.showinfo("Built-in Pack", "Built-in scenarios can't be deleted (clone them to customize).", parent=self.root)
            return
        dest = sc._custom_scenarios_dir() / f"{self.current.key}.json"
        if dest.is_file() and messagebox.askyesno("Delete Scenario", f"Delete custom scenario '{self.current.label}'?", parent=self.root):
            dest.unlink()
            self.refresh_list()

    def import_json(self) -> None:
        src = filedialog.askopenfilename(title="Import Scenario Pack (.json)", filetypes=[("JSON files", "*.json")])
        if not src:
            return
        try:
            pack = sc.import_scenario_json(src)
            self.refresh_list(select_key=pack.key)
            self.status_var.set(f"Imported: {pack.label}")
        except Exception as exc:
            messagebox.showerror("Import failed", str(exc), parent=self.root)

    def export_json(self) -> None:
        try:
            pack = self._build_pack_from_form()
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc), parent=self.root)
            return
        dest = filedialog.asksaveasfilename(title="Export Scenario Pack", defaultextension=".json",
                                            initialfile=f"{pack.key}.json", filetypes=[("JSON files", "*.json")])
        if dest:
            sc.export_scenario_json(pack, dest)
            self.status_var.set(f"Exported to {Path(dest).name}")

    def copy_ai_prompt(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(AI_SCENARIO_PROMPT)
        self.root.update_idletasks()
        self.status_var.set("Copied AI Arc Prompt to clipboard — paste into Claude/ChatGPT/Gemini!")

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    ScenarioEditorApp().run()
