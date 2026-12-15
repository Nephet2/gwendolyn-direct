"""Operator-paced narrative directions. No controller or voice commands."""
import json
import os
import threading
import uuid
from pathlib import Path

DEFAULTS = ['Establish a calm, attentive foundation.',
            'Introduce contrast between the lanes.',
            'Build anticipation through rhythm rather than intensity.',
            'Ease back while retaining some tension.',
            'Revisit the earlier pattern with a different character.']

class CueList:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.index = -1
        self.enabled = False
        self.items = list(DEFAULTS)
        self.load_error = ''
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                self.items = self.validate(data['items'])
            except (ValueError, KeyError, TypeError, OSError) as exc:
                self.items = []
                self.load_error = 'Could not load saved cues; original file preserved. ' + str(exc)
        self.edge = None
        self.last_press = -10.

    @staticmethod
    def validate(items):
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError('Use up to 100 cues, one per line.')
        if any(not isinstance(x,str) or len(x.strip()) > 1000 for x in items):
            raise ValueError('Keep each cue under 1,000 characters.')
        return [x.strip() for x in items if x.strip()]

    def save(self, text):
        items = self.validate(text.splitlines())
        temp = self.path.with_name(self.path.name + '.' + uuid.uuid4().hex + '.tmp')
        with self.lock:
            try:
                temp.write_text(json.dumps({'items':items},ensure_ascii=False,indent=2),encoding='utf-8')
                os.replace(temp,self.path)
            finally:
                if temp.exists(): temp.unlink()
            self.items = items
            self.load_error = ''
            self.index = -1

    def snapshot(self):
        with self.lock:
            return {'enabled':self.enabled, 'position':self.index+1, 'total':len(self.items),
                    'current':self.items[self.index] if 0 <= self.index < len(self.items) else '',
                    'next':self.items[self.index+1] if self.index+1 < len(self.items) else '',
                    'items':list(self.items)}

    def advance(self):
        with self.lock:
            if not self.enabled or self.index+1 >= len(self.items): return False
            self.index += 1
            return True

    def poll(self, connected, pressed, now, allow=True):
        with self.lock:
            if not connected:
                self.edge = None
                return False
            previous, self.edge = self.edge, bool(pressed)
            if previous is False and pressed and allow and now-self.last_press >= .35:
                self.last_press = now
                return self.advance()
            return False

    def context(self):
        state = self.snapshot()
        if not state['enabled'] or not state['current']: return ''
        cue = json.dumps(state['current'],ensure_ascii=False)
        return ('\nOPERATOR NARRATIVE DIRECTION: The current manually selected cue is '+cue+
                '. Keep this direction active until the operator advances it. Interpret it naturally in conversation and any already-authorized autonomous adaptation. '
                'Do not read the cue aloud or routinely mention the button or cue list. Latest spoken feedback, hold/stop requests and preset limits take priority. '
                'This is creative direction, never authorization to start autonomy, replace a source, override limits or claim an unverified action.\n')

def build_tab(app, notebook):
    import tkinter as tk
    from tkinter import ttk, messagebox
    tab = ttk.Frame(notebook,padding=12)
    notebook.add(tab,text='Narrative Cues')
    ttk.Label(tab,text='One cue per line. Save the list, enable it, then press Xbox RB or Next cue.\nThe final cue stays active; the list never loops automatically.',wraplength=760).pack(anchor='w')
    enabled = tk.BooleanVar(value=False)
    def toggle():
        app.core.cues.enabled = enabled.get()
        app.core.cue_changed()
    ttk.Checkbutton(tab,text='Enable narrative cues (Xbox RB in Signal Lab)',variable=enabled,command=toggle).pack(anchor='w',pady=8)
    status = tk.StringVar()
    ttk.Label(tab,textvariable=status,wraplength=780,justify='left').pack(anchor='w',pady=8)
    editor = tk.Text(tab,height=12,wrap='word')
    editor.insert('1.0','\n'.join(app.core.cues.snapshot()['items']))
    editor.pack(fill='both',expand=True)
    buttons = ttk.Frame(tab); buttons.pack(fill='x',pady=8)
    def save():
        try:
            app.core.cues.save(editor.get('1.0','end-1c'))
            app.core.cue_changed()
        except Exception as exc: messagebox.showerror('Narrative cues',str(exc),parent=app.root)
    def reset():
        with app.core.cues.lock: app.core.cues.index = -1
        app.core.cue_changed()
    ttk.Button(buttons,text='Save list / reset position',command=save).pack(side='left')
    ttk.Button(buttons,text='Next cue',command=app.core.advance_cue).pack(side='left',padx=8)
    ttk.Button(buttons,text='Reset position',command=reset).pack(side='left')
    def refresh():
        state = app.core.cues.snapshot()
        status.set(app.core.cues.load_error + ('\n' if app.core.cues.load_error else '') + f"Cue {state['position']} of {state['total']}\nCurrent: {state['current'] or 'No cue selected'}\nNext: {state['next'] or 'End of list'}")
    app.refresh_cue_view = refresh
    refresh()
