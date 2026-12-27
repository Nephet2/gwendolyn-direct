"""Standalone Offline Persona & Brief Preset Editor for Gwendolyn Direct.

Edit, create, duplicate, import/export, and activate named Persona & Brief
presets directly into `director_profile.json` WITHOUT starting Gemma, Ollama,
Breeze/TTS, or Vector.

Zero external dependencies (Python 3 standard library + Tkinter).
"""
from __future__ import annotations

import argparse
import base64
import html as _html
import json
from pathlib import Path
import re
import struct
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
    def __init__(
        self,
        profile_path: Path,
        presets_dir: Path,
        parent: tk.Misc | None = None,
        on_change=None,
        character_only: bool = False,
    ) -> None:
        self.profile_path = profile_path
        self.presets_dir = presets_dir
        self.presets_dir.mkdir(parents=True, exist_ok=True)
        self.presets: list[pp.PersonaPreset] = []
        self.current_key: str | None = None
        self._current_preset: pp.PersonaPreset | None = None
        self.on_change = on_change
        self._embedded = parent is not None
        self._character_only = character_only

        if parent is None:
            self.root = tk.Tk()
            self.root.title("Gwendolyn — Offline Persona & Brief Preset Editor (No LLM Required)")
            self.root.geometry("1080x760")
            self.root.minsize(900, 620)
            self.container: tk.Misc = self.root
        else:
            self.root = parent.winfo_toplevel()
            self.container = parent

        self._build_ui()
        self._reload_presets()

    def _notify_change(self) -> None:
        if callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass

    def _build_ui(self) -> None:
        card_dark = "#1e293b" if self._embedded else None
        fg_light = "#f1f5f9" if self._embedded else None
        text_bg = "#0b1220" if self._embedded else "white"
        text_fg = "#f1f5f9" if self._embedded else "#0f172a"
        insert_fg = "white" if self._embedded else "black"

        top_bar = ttk.Frame(self.container, padding=(10, 6, 10, 2))
        top_bar.pack(fill="x")
        ttk.Label(
            top_bar,
            text=f"Target profile: {self.profile_path}",
            foreground="#94a3b8" if self._embedded else "#475569",
        ).pack(anchor="w")

        btn_bar = ttk.Frame(self.container, padding=(10, 2, 10, 6))
        btn_bar.pack(fill="x")
        ttk.Button(btn_bar, text="Import SillyTavern Card…", command=self._import_sillytavern).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="Import JSON…", command=self._import_json).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="Export JSON…", command=self._export_json).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="Snapshot Current Profile", command=self._snapshot_current).pack(side="left")

        main = ttk.PanedWindow(self.container, orient="horizontal")
        main.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        left = ttk.Frame(main, padding=(0, 0, 8, 0))
        main.add(left, weight=1)
        ttk.Label(left, text="Persona & Brief Presets", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 4))
        lb_opts = {"exportselection": False, "width": 34}
        if self._embedded:
            lb_opts.update({"bg": card_dark, "fg": fg_light, "selectbackground": "#0284c7", "relief": "flat", "highlightthickness": 0, "font": ("Segoe UI", 9)})
        self.listbox = tk.Listbox(left, **lb_opts)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        l_btns = ttk.Frame(left)
        l_btns.pack(fill="x", pady=(6, 0))
        ttk.Button(l_btns, text="New / Duplicate", command=self._duplicate_preset).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(l_btns, text="Delete Custom", command=self._delete_preset).pack(side="left", fill="x", expand=True)

        right_outer = ttk.Frame(main, style="Card.TFrame" if self._embedded else "TFrame")
        main.add(right_outer, weight=3)

        canvas = tk.Canvas(right_outer, highlightthickness=0, borderwidth=0, bg=card_dark if self._embedded else None)
        vsb = ttk.Scrollbar(right_outer, orient="vertical", command=canvas.yview)
        form = ttk.Frame(canvas, padding=(10, 6), style="Card.TFrame" if self._embedded else "TFrame")
        win = canvas.create_window((0, 0), window=form, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        lbl_style = "Card.TLabel" if self._embedded else "TLabel"
        frm_style = "Card.TFrame" if self._embedded else "TFrame"

        meta = ttk.Frame(form, style=frm_style)
        meta.pack(fill="x", pady=(0, 8))
        ttk.Label(meta, text="Preset Name:", style=lbl_style).grid(row=0, column=0, sticky="w", padx=(0, 6), pady=3)
        self.label_var = tk.StringVar()
        ttk.Entry(meta, textvariable=self.label_var, width=42).grid(row=0, column=1, columnspan=3, sticky="ew", pady=3)

        ttk.Label(meta, text="Linked Tone:", style=lbl_style).grid(row=1, column=0, sticky="w", padx=(0, 6), pady=3)
        self.temp_var = tk.StringVar(value="composed_commanding")
        ttk.Combobox(meta, textvariable=self.temp_var, values=TEMPERAMENT_CHOICES, state="readonly", width=22).grid(row=1, column=1, sticky="w", pady=3)

        self.scen_var = tk.StringVar(value="none")
        if not self._character_only:
            ttk.Label(meta, text="Linked Scenario:", style=lbl_style).grid(row=1, column=2, sticky="e", padx=(12, 6), pady=3)
            ttk.Combobox(meta, textvariable=self.scen_var, values=SCENARIO_CHOICES, state="readonly", width=22).grid(row=1, column=3, sticky="w", pady=3)
        meta.columnconfigure(1, weight=1)
        meta.columnconfigure(3, weight=1)

        ttk.Label(form, text="Opening Line (optional):", style=lbl_style).pack(anchor="w")
        self.opening_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.opening_var).pack(fill="x", pady=(2, 8))

        self.text_widgets: dict[str, tk.Text] = {}
        if self._character_only:
            field_specs = (
                ("character_description", "Character Personality & Background", 6),
                ("roleplay_description", "Roleplay Relationship / Dynamic", 4),
                ("conversation_style", "Voice & Conversation Style", 4),
            )
        else:
            field_specs = (
                ("character_description", "Character Personality", 4),
                ("roleplay_description", "Roleplay Relationship", 3),
                ("director_role", "Director Role", 3),
                ("conversation_style", "Conversation Style", 3),
                ("persistent_narrative_preferences", "Persistent Narrative Preferences", 3),
                ("session_brief", "Session Brief", 4),
            )
        for field_name, heading, height in field_specs:
            ttk.Label(form, text=heading, style=lbl_style, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(2, 1))
            txt = tk.Text(form, height=height, wrap="word", bg=text_bg, fg=text_fg, insertbackground=insert_fg, relief="flat" if self._embedded else "sunken", padx=6, pady=4, font=("Segoe UI", 9))
            txt.pack(fill="x", pady=(0, 6))
            self.text_widgets[field_name] = txt

        bottom = ttk.Frame(self.container, padding=(10, 6))
        bottom.pack(fill="x")
        self.status_var = tk.StringVar(value="Ready — edit presets freely without starting Gemma.")
        ttk.Label(bottom, textvariable=self.status_var, foreground="#34d399" if self._embedded else "#334155").pack(side="left")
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
        self._notify_change()

    def _on_select(self, _event=None) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self.presets):
            self._load_preset_into_form(self.presets[idx])

    def _load_preset_into_form(self, preset: pp.PersonaPreset) -> None:
        self.current_key = preset.key
        self._current_preset = preset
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
        prev = self._current_preset

        def _val(fname: str) -> str:
            if fname in self.text_widgets:
                return self.text_widgets[fname].get("1.0", "end").strip()
            return getattr(prev, fname, "") if prev is not None else ""

        return pp.PersonaPreset(
            key=pp.slugify_key(key),
            label=label,
            temperament=self.temp_var.get().strip() or "composed_commanding",
            scenario=self.scen_var.get().strip() or "none",
            character_description=_val("character_description"),
            roleplay_description=_val("roleplay_description"),
            director_role=_val("director_role"),
            conversation_style=_val("conversation_style"),
            persistent_narrative_preferences=_val("persistent_narrative_preferences"),
            session_brief=_val("session_brief"),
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

    @staticmethod
    def _parse_sillytavern_card(src_path: Path) -> dict:
        """Read a SillyTavern V1/V2/V3 Character Card from .png (tEXt 'chara'/'ccv3') or .json."""
        if src_path.suffix.lower() == ".png":
            raw_bytes = src_path.read_bytes()
            if raw_bytes[:8] != b"\x89PNG\r\n\x1a\n":
                raise ValueError("Not a valid PNG file")
            pos = 8
            card_json = None
            while pos + 8 <= len(raw_bytes):
                length = struct.unpack(">I", raw_bytes[pos:pos + 4])[0]
                ctype = raw_bytes[pos + 4:pos + 8]
                chunk_data = raw_bytes[pos + 8:pos + 8 + length]
                pos += 12 + length
                if ctype == b"tEXt" and b"\x00" in chunk_data:
                    kw, val = chunk_data.split(b"\x00", 1)
                    if kw.decode("latin-1", errors="ignore").lower() in ("chara", "ccv3"):
                        card_json = json.loads(base64.b64decode(val).decode("utf-8"))
                        break
            if card_json is None:
                raise ValueError("No SillyTavern 'chara' metadata chunk found in this PNG")
        else:
            card_json = json.loads(src_path.read_text(encoding="utf-8-sig"))
        data = card_json.get("data") if isinstance(card_json.get("data"), dict) else card_json
        if not isinstance(data, dict) or not data.get("name"):
            raise ValueError("Missing character 'name' in SillyTavern card")
        return data

    @staticmethod
    def _clean_st_text(raw: str, char_name: str) -> str:
        """Strip HTML/img/editor markup (common on JanitorAI/Chub cards) & replace {{char}}/{{user}}."""
        s = str(raw or "")
        s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.I | re.S)
        s = re.sub(r"<img\b[^>]*>", " ", s, flags=re.I)
        s = re.sub(r"</(?:p|div|br|li|h[1-6])\s*>", "\n", s, flags=re.I)
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = _html.unescape(s)
        # Drop trailing "Tags: ..." blurbs often appended to JanitorAI card bios
        s = re.sub(r"\n\s*Tags\s*:.*$", "", s, flags=re.I | re.S)
        s = s.replace("{{char}}", char_name).replace("{{user}}", "Stephen")
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
        return "\n".join(ln for ln in lines if ln).strip()

    def _import_sillytavern(self) -> None:
        path = filedialog.askopenfilename(
            title="Import SillyTavern Character Card (.png or .json)",
            filetypes=[("SillyTavern Cards", "*.png *.json"), ("PNG images", "*.png"), ("JSON", "*.json")],
        )
        if not path:
            return
        try:
            data = self._parse_sillytavern_card(Path(path))
            name = str(data.get("name") or "Imported").strip()
            clean = lambda s: self._clean_st_text(s, name)
            key = re.sub(r"[^a-z0-9]+", "_", f"st_{name}".lower()).strip("_") or "st_imported"
            desc = clean(data.get("description"))
            pers = clean(data.get("personality"))
            scen = clean(data.get("scenario"))
            first_mes = clean(data.get("first_mes"))
            sys_prompt = clean(data.get("system_prompt"))
            preset = pp.PersonaPreset(
                key=key,
                label=f"[ST Card] {name}",
                temperament="composed_commanding",
                scenario="none",
                character_description=(desc + ("\n" + pers if pers else "")).strip()[:1600],
                roleplay_description=(scen or f"Roleplay as {name}, staying faithfully in character.").strip()[:800],
                director_role=(sys_prompt or f"Guide the session pacing in character as {name}.").strip()[:600],
                conversation_style=f"Speak naturally in character as {name} without clinical jargon or repetitive AI clichés.",
                persistent_narrative_preferences=pers[:600] if pers else "",
                session_brief=scen[:900] if scen else desc[:600],
                opening_line=first_mes[:400] if first_mes else "",
                custom=True,
            )
            pp.save_preset(preset, self.presets_dir)
            self._reload_presets(select_key=preset.key)
            self.status_var.set(f"Imported SillyTavern card '{name}'!")
        except Exception as exc:
            messagebox.showerror("SillyTavern Import Failed", str(exc))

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
