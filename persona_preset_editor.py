"""Standalone Offline Persona & Brief Preset Editor for Gwendolyn Direct.

Edit, create, duplicate, import/export, and activate named Persona & Brief
presets directly into `director_profile.json` WITHOUT starting Gemma, Ollama,
Breeze/TTS, or Vector.

Zero external dependencies (Python 3 standard library + Tkinter).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

ROOT = Path(__file__).resolve().parent
if str(ROOT / "patches") not in sys.path:
    sys.path.insert(0, str(ROOT / "patches"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import persona_presets as pp

TEMPERAMENT_CHOICES = (
    "warm_intimate",
    "playful_witty",
    "composed_commanding",
    "strict_distant",
    "sensual_hypnotic",
    "clinical_curious",
    "tender_firm",
    "poetic_dramatic",
)

SCENARIO_CHOICES = (
    "none",
    "after_hours",
    "velvet_tease",
    "quiet_study",
    "iron_velvet",
    "deep_focus",
    "calibration_lab",
    "guiding_hand",
    "midnight_overture",
)


class OfflinePersonaEditor:
    def __init__(self, profile_path: Path, presets_dir: Path) -> None:
        self.profile_path = profile_path
        self.presets_dir = presets_dir
        self.presets_dir.mkdir(parents=True, exist_ok=True)
        self.presets: list[pp.PersonaPreset] = []
        self.current_key: str | None = None

        self.root = tk.Tk()
        self.root.title("Gwendolyn — Offline Persona & Brief Preset Editor (No LLM Required)")
        self.root.geometry("1080x760")
        self.root.minsize(900, 620)

        self._build_ui()
        self._reload_presets()

    def _build_ui(self) -> None:
        top_bar = ttk.Frame(self.root, padding=(10, 8))
        top_bar.pack(fill="x")
        ttk.Label(
            top_bar,
            text=f"Target profile: {self.profile_path}",
            foreground="#475569",
        ).pack(side="left")
        ttk.Button(top_bar, text="Snapshot Current Profile", command=self._snapshot_current).pack(side="right", padx=(6, 0))
        ttk.Button(top_bar, text="Export JSON…", command=self._export_json).pack(side="right", padx=(6, 0))
        ttk.Button(top_bar, text="Import JSON…", command=self._import_json).pack(side="right")

        main = ttk.PanedWindow(self.root, orient="horizontal")
        main.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        # Left pane: preset list
        left = ttk.Frame(main, padding=(0, 0, 8, 0))
        main.add(left, weight=1)
        ttk.Label(left, text="Persona & Brief Presets", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(0, 4))
        self.listbox = tk.Listbox(left, exportselection=False, width=34)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        l_btns = ttk.Frame(left)
        l_btns.pack(fill="x", pady=(6, 0))
        ttk.Button(l_btns, text="New / Duplicate", command=self._duplicate_preset).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(l_btns, text="Delete Custom", command=self._delete_preset).pack(side="left", fill="x", expand=True)

        # Right pane: scrollable editor form
        right_outer = ttk.Frame(main)
        main.add(right_outer, weight=3)

        canvas = tk.Canvas(right_outer, highlightthickness=0, borderwidth=0)
        vsb = ttk.Scrollbar(right_outer, orient="vertical", command=canvas.yview)
        form = ttk.Frame(canvas, padding=(8, 4))
        win = canvas.create_window((0, 0), window=form, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        meta = ttk.Frame(form)
        meta.pack(fill="x", pady=(0, 8))
        ttk.Label(meta, text="Preset Name:").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=3)
        self.label_var = tk.StringVar()
        ttk.Entry(meta, textvariable=self.label_var, width=42).grid(row=0, column=1, columnspan=3, sticky="ew", pady=3)

        ttk.Label(meta, text="Linked Tone:").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=3)
        self.temp_var = tk.StringVar(value="composed_commanding")
        ttk.Combobox(meta, textvariable=self.temp_var, values=TEMPERAMENT_CHOICES, state="readonly", width=22).grid(row=1, column=1, sticky="w", pady=3)

        ttk.Label(meta, text="Linked Scenario:").grid(row=1, column=2, sticky="e", padx=(12, 6), pady=3)
        self.scen_var = tk.StringVar(value="none")
        ttk.Combobox(meta, textvariable=self.scen_var, values=SCENARIO_CHOICES, state="readonly", width=22).grid(row=1, column=3, sticky="w", pady=3)
        meta.columnconfigure(1, weight=1)
        meta.columnconfigure(3, weight=1)

        ttk.Label(form, text="Opening Line (optional):").pack(anchor="w")
        self.opening_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.opening_var).pack(fill="x", pady=(2, 8))

        self.text_widgets: dict[str, tk.Text] = {}
        field_specs = (
            ("character_description", "Character Personality", 4),
            ("roleplay_description", "Roleplay Relationship", 4),
            ("director_role", "Director Role", 4),
            ("conversation_style", "Conversation Style", 4),
            ("persistent_narrative_preferences", "Persistent Narrative Preferences", 4),
            ("session_brief", "Session Brief", 5),
        )
        for field_name, heading, height in field_specs:
            ttk.Label(form, text=heading, font=("TkDefaultFont", 9, "bold")).pack(anchor="w", pady=(2, 1))
            txt = tk.Text(form, height=height, wrap="word")
            txt.pack(fill="x", pady=(0, 6))
            self.text_widgets[field_name] = txt

        bottom = ttk.Frame(self.root, padding=(10, 6))
        bottom.pack(fill="x")
        self.status_var = tk.StringVar(value="Ready — edit presets freely without starting Gemma.")
        ttk.Label(bottom, textvariable=self.status_var, foreground="#334155").pack(side="left")
        ttk.Button(bottom, text="Apply to Gwendolyn Profile", command=self._apply_to_profile).pack(side="right", padx=(6, 0))
        ttk.Button(bottom, text="Save Preset", command=self._save_current_preset).pack(side="right")

    def _reload_presets(self, select_key: str | None = None) -> None:
        self.presets = pp.list_presets(self.presets_dir)
        self.listbox.delete(0, "end")
        sel_idx = 0
        for idx, p in enumerate(self.presets):
            tag = " [Custom]" if p.custom else ""
            self.listbox.insert("end", f"{p.label}{tag}")
            if select_key and p.key == select_key:
                sel_idx = idx
        if self.presets:
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(sel_idx)
            self.listbox.see(sel_idx)
            self._load_preset_into_form(self.presets[sel_idx])

    def _on_select(self, _event=None) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self.presets):
            self._load_preset_into_form(self.presets[idx])

    def _load_preset_into_form(self, preset: pp.PersonaPreset) -> None:
        self.current_key = preset.key
        self.label_var.set(preset.label)
        self.temp_var.set(preset.temperament)
        self.scen_var.set(preset.scenario)
        self.opening_var.set(preset.opening_line)
        for fname, widget in self.text_widgets.items():
            widget.delete("1.0", "end")
            widget.insert("1.0", getattr(preset, fname))
        self.status_var.set(f"Loaded '{preset.label}' ({'custom' if preset.custom else 'starter pack'})")

    def _collect_from_form(self, *, key_override: str | None = None) -> pp.PersonaPreset:
        label = self.label_var.get().strip()
        if not label:
            raise ValueError("Preset Name cannot be empty.")
        key = key_override or self.current_key or pp.slugify_key(label)
        return pp.PersonaPreset(
            key=pp.slugify_key(key),
            label=label,
            temperament=self.temp_var.get().strip() or "composed_commanding",
            scenario=self.scen_var.get().strip() or "none",
            character_description=self.text_widgets["character_description"].get("1.0", "end").strip(),
            roleplay_description=self.text_widgets["roleplay_description"].get("1.0", "end").strip(),
            director_role=self.text_widgets["director_role"].get("1.0", "end").strip(),
            conversation_style=self.text_widgets["conversation_style"].get("1.0", "end").strip(),
            persistent_narrative_preferences=self.text_widgets["persistent_narrative_preferences"].get("1.0", "end").strip(),
            session_brief=self.text_widgets["session_brief"].get("1.0", "end").strip(),
            opening_line=self.opening_var.get().strip(),
            custom=True,
        )

    def _save_current_preset(self) -> None:
        try:
            preset = self._collect_from_form()
            dest = pp.save_preset(preset, self.presets_dir)
            self._reload_presets(select_key=preset.key)
            self.status_var.set(f"Saved '{preset.label}' -> {dest.name}")
        except Exception as exc:
            messagebox.showerror("Save Failed", str(exc))

    def _duplicate_preset(self) -> None:
        name = simpledialog.askstring("New / Duplicate Preset", "Enter name for the new preset:", parent=self.root)
        if not name or not name.strip():
            return
        self.label_var.set(name.strip())
        try:
            preset = self._collect_from_form(key_override=pp.slugify_key(name))
            pp.save_preset(preset, self.presets_dir)
            self._reload_presets(select_key=preset.key)
            self.status_var.set(f"Created new preset '{preset.label}'")
        except Exception as exc:
            messagebox.showerror("Create Failed", str(exc))

    def _delete_preset(self) -> None:
        if not self.current_key:
            return
        if not messagebox.askyesno("Delete Preset", f"Delete custom file for '{self.label_var.get()}'?\n(Built-in starters will revert to defaults.)"):
            return
        if pp.delete_preset(self.current_key, self.presets_dir):
            self._reload_presets()
            self.status_var.set("Deleted custom preset file.")
        else:
            messagebox.showinfo("Built-in Starter", "That preset is a built-in starter with no custom override file.")

    def _apply_to_profile(self) -> None:
        try:
            preset = self._collect_from_form()
            pp.apply_preset_to_profile_file(preset, self.profile_path)
            self.status_var.set(f"Applied '{preset.label}' to {self.profile_path.name} (ready for next session!)")
            messagebox.showinfo("Applied Offline", f"Applied '{preset.label}' to:\n{self.profile_path}\n\nNext time you launch Gwendolyn, she will use this preset automatically.")
        except Exception as exc:
            messagebox.showerror("Apply Failed", str(exc))

    def _snapshot_current(self) -> None:
        name = simpledialog.askstring("Snapshot Current Profile", "Name for your current director_profile.json snapshot:", parent=self.root)
        if not name or not name.strip():
            return
        snap = pp.snapshot_profile_as_preset(
            self.profile_path,
            self.presets_dir,
            key=pp.slugify_key(name),
            label=name.strip(),
            overwrite=True,
        )
        if snap is None:
            messagebox.showwarning("No Profile Found", f"Could not read {self.profile_path}")
            return
        self._reload_presets(select_key=snap.key)
        self.status_var.set(f"Snapshotted current profile as '{snap.label}'")

    def _import_json(self) -> None:
        path = filedialog.askopenfilename(title="Import Persona Preset (.json)", filetypes=[("JSON", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            preset = pp.PersonaPreset.from_dict(raw, custom=True)
            pp.save_preset(preset, self.presets_dir)
            self._reload_presets(select_key=preset.key)
            self.status_var.set(f"Imported '{preset.label}'")
        except Exception as exc:
            messagebox.showerror("Import Failed", str(exc))

    def _export_json(self) -> None:
        try:
            preset = self._collect_from_form()
        except Exception as exc:
            messagebox.showerror("Export Failed", str(exc))
            return
        path = filedialog.asksaveasfilename(
            title="Export Persona Preset (.json)",
            initialfile=f"{preset.key}.json",
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        Path(path).write_text(json.dumps(preset.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.status_var.set(f"Exported '{preset.label}' to {Path(path).name}")

    def run(self) -> None:
        self.root.mainloop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline Persona & Brief Preset Editor for Gwendolyn Direct")
    parser.add_argument("--profile", type=Path, default=ROOT / "director_profile.json")
    parser.add_argument("--presets-dir", type=Path, default=ROOT / "persona_presets")
    args = parser.parse_args(argv)
    OfflinePersonaEditor(args.profile, args.presets_dir).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
