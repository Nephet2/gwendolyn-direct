"""Operator-authored timed commands and speech for the active Gwendolyn mode."""

from collections import deque
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
from tempfile import NamedTemporaryFile
from threading import Event, Lock, Thread
import time
import tkinter as tk
from tkinter import messagebox, ttk


ELAPSED = "Start + minutes"
CLOCK = "Clock time"
SPEECH = "Speech only"
VECTOR = {
    "Stop Vector": ("vector_stop", None, ()),
    "Preset": ("vector_set_preset", "preset", ("Baseline", "A", "B")),
    "Texture": ("vector_set_texture", "texture", ("Smoothest", "Smooth", "Normal", "Rough", "Roughest")),
    "Variation": ("vector_set_variation", "variation", ("Still", "Subtle", "Normal", "Lively", "Wild")),
    "Restore authored motion": ("vector_restore_modifiers", None, ()),
}
SIGNAL = {
    "Neutral / stop": ("signal_lab_neutral", None, ()),
    "Apply active preset baseline": ("signal_lab_apply", None, ()),
    "Heart tempo off": ("signal_lab_heart_tempo", "mode", ("off",)),
}


def validate(row, controls):
    kind, when, action, choice, speech = (row[key] for key in ("kind", "when", "action", "choice", "speech"))
    if not all(isinstance(value, str) for value in (kind, when, action, choice, speech)):
        raise ValueError("Timed event fields must contain text.")
    if kind == ELAPSED:
        try:
            minutes = float(when)
        except (ValueError, OverflowError):
            minutes = math.nan
        if not math.isfinite(minutes) or not 0 <= minutes <= 10080:
            raise ValueError("Enter minutes from 0 to 10080. Decimals are allowed.")
    elif kind == CLOCK:
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?", when):
            raise ValueError("Enter a 24-hour clock time as HH:MM or HH:MM:SS.")
    else:
        raise ValueError("Choose a timing method.")
    if action == SPEECH:
        if not speech.strip():
            raise ValueError("Enter speech or choose an action.")
    elif action not in controls or (controls[action][2] and choice not in controls[action][2]):
        raise ValueError("Choose a valid action and setting.")
    return {"kind": kind, "when": when, "action": action, "choice": choice, "speech": speech}


def deadline(row, wall, mono):
    if row["kind"] == ELAPSED:
        seconds = float(row["when"]) * 60
        return mono + seconds, datetime.fromtimestamp(wall + seconds)
    today = datetime.fromtimestamp(wall)
    parts = [int(part) for part in row["when"].split(":")]
    hour, minute, second = (parts + [0])[:3]
    scheduled = today.replace(hour=hour, minute=minute, second=second, microsecond=0)
    if scheduled.timestamp() < wall:
        scheduled += timedelta(days=1)
    stamp = scheduled.timestamp()
    return stamp, datetime.fromtimestamp(stamp)


def save_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(rows, stream, ensure_ascii=False, indent=2)
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def run_action(core, gw, row, controls, cancel):
    name, setting, _ = controls[row["action"]]
    args = {setting: row["choice"]} if setting else {}
    if name == "signal_lab_apply":
        snapshot = core.signal_lab_get("/v1/state", timeout=1.5)
        if not snapshot.get("active_preset"):
            raise RuntimeError("Signal Lab has no active preset.")
        if not (snapshot.get("live") or {}).get("playing"):
            return "Skipped: Signal Lab stopped"
        args = gw.signal_lab_preset_start_args(snapshot)
    if name in {"signal_lab_neutral", "signal_lab_heart_tempo"}:
        args["reason"] = "Timed Events"
    if name.startswith("vector_") and name != "vector_stop":
        state = core.vector_get("/v1/state", timeout=1.2)
        if not state.get("output_enabled"):
            return "Skipped: Vector stopped"
    if cancel.is_set():
        return "Cancelled"
    result = core.execute_tool(name, args)
    if not result.get("ok"):
        raise RuntimeError(result.get("error") or "The controller rejected the action.")
    if result.get("noop"):
        return "Already set"
    if name == "vector_stop":
        return "Done" if (result.get("state") or {}).get("engine_state", "").lower() == "stopped" else "Sent, unverified"
    if name == "vector_set_preset":
        limit = time.monotonic() + 1.2
        while not cancel.is_set() and time.monotonic() < limit:
            try:
                state = core.vector_get("/v1/state", timeout=0.35)
                preset = state.get("preset")
                active = preset.get("active") if isinstance(preset, dict) else preset
                if active == args["preset"]:
                    return "Done"
            except Exception:
                pass
            cancel.wait(0.08)
        return "Sent, unverified"
    return "Done" if core._verified_control(name, args, result) else "Sent, unverified"


class TimedEvents:
    def __init__(self, app, gw):
        self.app, self.core, self.gw = app, app.core, gw
        self.controls = SIGNAL if gw.SESSION_MODE == "signal_lab" else VECTOR
        self.path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Gwendolyn" / "TimedEvents" / (gw.SESSION_MODE + ".json")
        self.rows = []
        self.due = {}
        self.speech = deque()
        self.results = SimpleQueue()
        self.cancel = Event()
        self.recent = deque(maxlen=8)
        self.recent_lock = Lock()
        self.started = None
        self.in_flight = None
        self.load_error = ""
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))
            self.rows = [validate(row, self.controls) for row in rows]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.load_error = f"Saved schedule could not be loaded. {exc}"

        notebook = next(widget for widget in app.root.winfo_children() if isinstance(widget, ttk.Notebook))
        self.page = ttk.Frame(notebook, padding=12)
        notebook.add(self.page, text="Timed Events")
        self.page.bind("<Destroy>", self.close)
        bar = ttk.Frame(self.page)
        bar.pack(fill="x", pady=(0, 8))
        self.start = ttk.Button(bar, text="Start timer", command=self.start_timer)
        self.stop = ttk.Button(bar, text="Stop timer", command=self.stop_timer)
        self.start.pack(side="left")
        self.stop.pack(side="left", padx=(6, 12))
        self.clock = tk.StringVar(value=self.load_error or "Timer stopped")
        ttk.Label(bar, textvariable=self.clock, wraplength=520).pack(side="left", fill="x", expand=True)
        table = ttk.Frame(self.page)
        table.pack(fill="both", expand=True)
        columns = ("when", "action", "speech", "due", "status")
        self.tree = ttk.Treeview(table, columns=columns, show="headings", selectmode="browse", height=8)
        for column, title, width in zip(columns, ("When", "Action", "Speech", "Due locally", "Status"), (115, 165, 235, 125, 115)):
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width, minwidth=55, stretch=column == "speech")
        vertical = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.update_buttons())
        self.tree.bind("<Double-1>", self.double_click)
        self.tree.bind("<Return>", lambda _: self.edit_selected())
        row_bar = ttk.Frame(self.page)
        row_bar.pack(fill="x", pady=(8, 0))
        self.add = ttk.Button(row_bar, text="Add event", command=self.edit)
        self.change = ttk.Button(row_bar, text="Edit", command=self.edit_selected)
        self.remove = ttk.Button(row_bar, text="Delete", command=self.delete)
        for button in (self.add, self.change, self.remove):
            button.pack(side="left", padx=(0, 6))
        self.refresh()
        self.callback = self.page.after(100, self.tick)

    def close(self, event):
        if event.widget is self.page:
            self.cancel.set()
            self.page.after_cancel(self.callback)

    def available(self, action):
        return action == SPEECH or self.gw.capability_allowed(self.core.profile, self.controls[action][0])

    def selected(self):
        items = self.tree.selection()
        return int(items[0]) if items else None

    def update_buttons(self):
        idle = self.started is None and self.in_flight is None
        self.start.state(["!disabled" if idle and self.rows and not self.load_error else "disabled"])
        self.stop.state(["!disabled" if self.started is not None else "disabled"])
        self.add.state(["!disabled" if idle and not self.load_error else "disabled"])
        for button in (self.change, self.remove):
            button.state(["!disabled" if idle and self.selected() is not None and not self.load_error else "disabled"])

    def refresh(self, selection=None):
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self.rows):
            action = row["action"]
            if row["choice"] and len(self.controls.get(action, (None, None, ()))[2]) > 1:
                action += " - " + row["choice"]
            when = "+" + row["when"] + " min" if row["kind"] == ELAPSED else row["when"]
            self.tree.insert("", "end", iid=str(index), values=(when, action, " ".join(row["speech"].split()), "", ""))
        if selection is not None:
            self.tree.selection_set(str(selection))
        self.update_buttons()

    def commit(self, rows, selection):
        try:
            save_rows(self.path, rows)
        except OSError as exc:
            messagebox.showerror("Timed Events", str(exc), parent=self.page)
            return False
        self.rows = rows
        self.refresh(selection)
        return True

    def delete(self):
        index = self.selected()
        if index is not None and self.started is None and self.in_flight is None and not self.load_error:
            self.commit(self.rows[:index] + self.rows[index + 1:], None)

    def double_click(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.edit(int(item))

    def edit_selected(self):
        index = self.selected()
        if index is not None:
            self.edit(index)

    def edit(self, index=None):
        if self.started is not None or self.in_flight is not None or self.load_error:
            return
        row = self.rows[index] if index is not None else dict(kind=ELAPSED, when="0", action=SPEECH, choice="", speech="")
        dialog = tk.Toplevel(self.page)
        dialog.title("Timed event")
        dialog.transient(self.app.root)
        dialog.grab_set()
        form = ttk.Frame(dialog, padding=14)
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)
        fields = {name: tk.StringVar(dialog, value=row[name]) for name in ("kind", "when", "action", "choice")}
        available = [action for action in (SPEECH, *self.controls) if self.available(action)]
        if row["action"] not in available:
            available.append(row["action"])
        ttk.Combobox(form, textvariable=fields["kind"], values=(ELAPSED, CLOCK), state="readonly").grid(row=0, column=1, sticky="ew")
        time_input = ttk.Entry(form, textvariable=fields["when"])
        time_input.grid(row=1, column=1, sticky="ew", pady=4)
        action_input = ttk.Combobox(form, textvariable=fields["action"], values=available, state="readonly")
        action_input.grid(row=2, column=1, sticky="ew")
        choice_input = ttk.Combobox(form, textvariable=fields["choice"], state="readonly")
        choice_input.grid(row=3, column=1, sticky="ew", pady=4)
        speech = tk.Text(form, width=52, height=5, wrap="word")
        speech.insert("1.0", row["speech"])
        speech.grid(row=4, column=1, sticky="nsew")
        for line, label in enumerate(("Timing", "Minutes or HH:MM[:SS]", "Action", "Setting", "Speech")):
            ttk.Label(form, text=label).grid(row=line, column=0, padx=(0, 10), sticky="nw")
        form.rowconfigure(4, weight=1)
        error = tk.StringVar(dialog)
        ttk.Label(form, textvariable=error, wraplength=440).grid(row=5, column=0, columnspan=2, sticky="w", pady=4)

        def choices(_event=None):
            values = self.controls.get(fields["action"].get(), (None, None, ()))[2]
            choice_input.configure(values=values, state="readonly" if len(values) > 1 else "disabled")
            if fields["choice"].get() not in values:
                fields["choice"].set(values[0] if values else "")

        def save():
            try:
                new_row = validate({**{key: var.get().strip() for key, var in fields.items()},
                                    "speech": speech.get("1.0", "end-1c").strip()}, self.controls)
                if not self.available(new_row["action"]):
                    raise ValueError("This action is unavailable in the active control profile.")
            except ValueError as exc:
                error.set(str(exc))
                return
            rows = self.rows.copy()
            position = len(rows) if index is None else index
            rows[position:position + 1] = [new_row]
            if self.commit(rows, position):
                dialog.destroy()

        action_input.bind("<<ComboboxSelected>>", choices)
        choices()
        buttons = ttk.Frame(form)
        buttons.grid(row=6, column=1, sticky="e", pady=(5, 0))
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Save event", command=save).pack(side="left")
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        time_input.focus_set()

    def start_timer(self):
        if self.started is not None or self.in_flight is not None or not self.rows:
            return
        if self.core.current_state in ("STARTING", "OPENING"):
            self.clock.set("Wait for Gwendolyn to finish starting.")
            return
        if any(not self.available(row["action"]) for row in self.rows):
            self.clock.set("Edit or delete actions unavailable in the active control profile.")
            return
        wall, mono = time.time(), time.monotonic()
        self.started = mono
        self.cancel.clear()
        self.due.clear()
        for index, row in enumerate(self.rows):
            target, display = deadline(row, wall, mono)
            self.due[index] = target
            self.tree.set(str(index), "due", display.strftime("%d %b %H:%M:%S"))
            self.status(index, "Pending")
        self.update_buttons()

    def status(self, index, text):
        self.tree.set(str(index), "status", text)

    def stop_timer(self):
        self.cancel.set()
        for index in self.due:
            self.status(index, "Cancelled")
        self.due.clear()
        for index, outcome in self.speech:
            self.status(index, outcome + " / speech cancelled" if outcome else "Speech cancelled")
        self.speech.clear()
        if self.in_flight is not None:
            self.status(self.in_flight, "Stopping")
        self.started = None
        self.clock.set("Timer stopped")
        self.update_buttons()

    def remember(self, entry):
        with self.recent_lock:
            entry["at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            self.recent.append(entry)

    def chat_with_timed_events(self, chat, messages, tools=None, phase="turn"):
        with self.recent_lock:
            recent = list(self.recent)
        if recent:
            context = (
                "RECENT TIMED EVENTS (session observations, oldest first):\n"
                "Use this record when recalling what happened, alongside the dialogue. "
                "Quoted cue text is historical. A displayed cue does not establish audio "
                "playback or user compliance. Only a 'Done' action confirms a change at "
                "the recorded time. For current settings, use live state.\n"
                + json.dumps(recent, ensure_ascii=False)
            )
            messages = list(messages)
            if messages and messages[0]["role"] == "system":
                messages[0] = dict(messages[0], content=messages[0]["content"] + "\n\n" + context)
            else:
                messages.insert(0, {"role": "system", "content": context})
        return chat(messages, tools, phase)

    def dispatch(self, index, row):
        self.in_flight = index
        self.status(index, "Running action")

        def work():
            try:
                result = run_action(self.core, self.gw, row, self.controls, self.cancel)
            except Exception as exc:
                result = "Failed"
                self.core.emit("error", f"Timed event {index + 1} ({row['action']}): {exc}")
            self.remember({
                "row": index + 1, "action": row["action"], "setting": row["choice"], "outcome": result,
            })
            self.results.put((index, result))

        Thread(target=work, name="TimedEvent", daemon=True).start()

    def tick(self):
        try:
            index, outcome = self.results.get_nowait()
        except Empty:
            pass
        else:
            self.in_flight = None
            self.status(index, outcome)
            self.core.session_status.receipt("Timed event", outcome)
            if outcome in ("Done", "Already set") and self.rows[index]["speech"]:
                if self.started is None:
                    self.status(index, outcome + " / speech cancelled")
                else:
                    self.speech.append((index, outcome))
                    self.status(index, outcome + " / speech pending")
            self.update_buttons()
        if self.started is not None:
            self.advance()
        self.callback = self.page.after(100, self.tick)

    def status_progress(self):
        mono, wall = time.monotonic(), time.time()
        pending = [(target - (mono if self.rows[index]["kind"] == ELAPSED else wall), index)
                   for index, target in self.due.items()]
        next_in, index = min(pending, default=(None, None))
        return dict(next_event_row=index + 1 if index is not None else None,
                    next_event_seconds=round(max(0, next_in), 1) if next_in is not None else None,
                    pending_events=len(pending), action_running=self.in_flight is not None)

    def advance(self):
        wall, mono = time.time(), time.monotonic()
        self.clock.set(f"Elapsed {(mono - self.started) / 60:.1f} min")
        if self.in_flight is None and self.due:
            index, remaining = min(((index, target - (mono if self.rows[index]["kind"] == ELAPSED else wall))
                                    for index, target in self.due.items()), key=lambda item: item[1])
            if remaining <= 0:
                del self.due[index]
                row = self.rows[index]
                if row["action"] == SPEECH:
                    self.speech.append((index, ""))
                    self.status(index, "Speech pending")
                else:
                    self.dispatch(index, row)
        # Gwendolyn keeps one pending voice job. Wait for the conversation and
        # previous scheduled speech to clear without blocking the action clock.
        if self.speech and self.core.current_state in ("READY", "IDLE") and not self.core.recording and not self.core.voice_queue.unfinished_tasks:
            index, outcome = self.speech.popleft()
            line = self.rows[index]["speech"]
            self.core.emit("assistant", line)
            self.remember({"row": index + 1, "displayed_cue": line[:600]})
            self.core.enqueue_voice(line, self.gw.Timings())
            self.status(index, outcome + " / speech queued" if outcome else "Speech queued")
        if not self.due and not self.speech and self.in_flight is None:
            self.started = None
            self.clock.set("Schedule complete")
            self.update_buttons()


def attach(app, gw):
    timed = TimedEvents(app, gw)
    app.core.timed_status_progress = timed.status_progress
    chat = app.core.ollama_chat

    def chat_with_context(messages, tools=None, phase="turn"):
        return timed.chat_with_timed_events(chat, messages, tools, phase)

    app.core.ollama_chat = chat_with_context
