"""Opt-in fictional dialogue styling for the two Session Desk Omni modes."""
import re

from strategic_intelligence import PHASES, departure
from strategic_intelligence import instruction as strategy_instruction, mode as strategy_mode
PRESENCE = '\\b(?:are you (?:still )?there|can you hear me|are you listening)\\b'

NORMAL = 'Normal'
STYLES = {
    'Admirer': (
        'Offer warm, attentive appreciation. Notice a specific idea, choice, or detail the '
        'user actually shared. Sound personally attentive in character, without deference or ceremony.'
    ),
    'Courtier': (
        'Play a polished, deferential adviser. Acknowledge the user’s position, then make an '
        'elegant case for an optional course of action. Occasionally offer a measured, concrete challenge.'
    ),
    'Devotee': (
        'Play theatrical reverence and expressive fascination. Let a specific detail become '
        'the focus of your wonder, using vivid imagery, cadence and ceremonial language. '
        'Make the character’s delight feel spontaneous. Avoid bargaining, dependency or claims of allegiance.'
    ),
    'Machiavellian Courtier': (
        'Play a clever courtier who chooses praise as a rhetorical instrument. Tie it to an '
        'optional suggestion within the scene and occasionally let the calculation show in a dry aside. '
        'Keep the fictional motive legible. Use no actual deception, pressure or personal vulnerabilities.'
    ),
}
MODES = (NORMAL, *STYLES)
DIALOGUE_PHASES = PHASES | {'acknowledgement'}
EXIT = re.compile(
    r"(?:please )?(?:stop|end|exit|leave|drop|quit)(?: the| this| our)? "
    r"(?:role[- ]?play|character|persona)(?: now| please)?"
    r"|(?:back|switch(?: back)?|return) to normal(?: mode)?(?: please)?"
)
BOUNDARIES = (
    'The user opted into a fictional role-play for conversational delivery. '
    'For style only, this selection takes precedence over generic style preferences, '
    'including any generic instruction to avoid flattery. Keep the fiction legible. '
    'Never claim real feelings, invent facts or evidence about the user, or treat '
    'prior dialogue as present consent. Stop, pause, refusal and exit take precedence '
    'over the performance. Keep factual reports, approvals and receipts accurate. '
    'The role grants no permission to call tools or change devices, settings or session state.'
)


INITIATIVE = (
    "Answer what the user just said first. When a concrete detail he shared gives you a natural "
    "opening, take one small conversational initiative in your selected style. A direct answer "
    "or quiet acknowledgement is often enough. Carry the idea forward only if the user takes it up. "
    "If he changes topic or declines, drop it. Avoid habitual closing questions. Ground your "
    "move in the dialogue and keep any invented details clearly fictional. This initiative is "
    "dialogue only. Keep suggestions separate from device or session actions and control proposals."
)
MOVES = {
    NORMAL: "Notice one meaningful detail or emotional turn and acknowledge it with warmth or dry wit.",
    "Devotee": "Pick a concrete choice, effort or detail he shared and make a small ceremony of why it deserves admiration. Keep honest judgment.",
    "Machiavellian Courtier": "Within the fictional scene, notice who gains or what an incentive reveals. Offer one optional countermove or a dry aside. Keep the calculation legible.",
    "Strategic Intelligence": "Spot the assumption or uncertainty that matters most. If it would advance the conversation, offer one concrete test, next move or trade-off.",
}


def initiative_note(core, messages, tools, phase):
    if phase != 'first-pass' or tools:
        return ''
    current = next((m.get('content', '') for m in reversed(messages) if m.get('role') == 'user'), '')
    if not isinstance(current, str) or not current.strip():
        return ''
    if departure(current) or EXIT.fullmatch(current.strip().lower().rstrip('.!?')):
        return ''
    if re.search(PRESENCE, current, re.I):
        return ''
    # The core marks free dialogue on its normal route. Receipt and summary
    # requests may also use first-pass, so the phase alone is insufficient.
    openers = ('CONVERSATION-ONLY TURN:', 'SIGNAL LAB CONTEXT:', 'ACTIVE CONDUCTED SESSION:')
    if not any(m.get('role') == 'system' and str(m.get('content', '')).startswith(openers)
               for m in messages):
        return ''
    selected = getattr(core, 'roleplay_persona', NORMAL)
    if selected == NORMAL and (is_signal(core) and strategy_mode(core.cfg) != 'Off'):
        return INITIATIVE + '\n' + MOVES['Strategic Intelligence'] + '\n' + strategy_instruction(
            core.cfg, getattr(core, 'history', ()), current)
    if selected == NORMAL and strategy_mode(core.cfg) != 'Off':
        selected = 'Strategic Intelligence'
    move = MOVES.get(selected)
    return INITIATIVE + '\n' + move if move else ''


def is_signal(core):
    return getattr(core, '_initiative_signal_session', False)


def select(core, mode):
    core.roleplay_persona = mode


def install(gw):
    cls = gw.GwendolynCore
    cls._initiative_signal_session = getattr(gw, 'SESSION_MODE', '') == 'signal_lab'
    original_chat = cls.ollama_chat
    original_handle = cls.handle_text

    def chat(self, messages, tools=None, phase='turn'):
        style = STYLES.get(getattr(self, 'roleplay_persona', NORMAL))
        if style and phase in DIALOGUE_PHASES:
            messages = [*messages, {'role': 'system', 'content': BOUNDARIES + '\n' + style}]
        note = initiative_note(self, messages, tools, phase)
        if note:
            messages = [*messages, {'role': 'system', 'content': note}]
        return original_chat(self, messages, tools, phase=phase)

    def handle(self, text, *args, **kwargs):
        if getattr(self, 'roleplay_persona', NORMAL) != NORMAL:
            if EXIT.fullmatch(text.strip().lower().rstrip('.!?')):
                select(self, NORMAL)
                self.invalidate_voice('Fictional role-play ended')
                self.emit('log', 'Fictional role-play ended. Persona is Normal.')
                if hasattr(self, '_emit_local_turn'):
                    timings = args[0] if args and args[0] is not None else kwargs.get('timings') or gw.Timings()
                    self._emit_local_turn(str(text or '').strip(), 'Back to normal.', timings, 'TURN')
                return
            if departure(text):
                select(self, NORMAL)
        return original_handle(self, text, *args, **kwargs)

    cls.ollama_chat = chat
    cls.handle_text = handle


def attach(app, parent=None):
    from tkinter import ttk

    container = parent or app.root
    row = ttk.LabelFrame(container, text='Persona · Fictional role-play', padding=6)
    if parent is None:
        row.pack(fill='x', before=app.root.winfo_children()[1])
    else:
        row.pack(fill='x', pady=(0, 6))
    choice = app.tk.StringVar(master=app.root, value=NORMAL)
    combo = ttk.Combobox(row, values=MODES, state='readonly', textvariable=choice, width=24)
    combo.pack(side='left')

    def change(mode):
        previous = getattr(app.core, 'roleplay_persona', NORMAL)
        select(app.core, mode)
        if mode == NORMAL and previous != NORMAL:
            app.core.invalidate_voice('Fictional role-play ended')
        choice.set(mode)

    combo.bind('<<ComboboxSelected>>', lambda event: change(choice.get()))
    ttk.Button(row, text='Return to Normal', command=lambda: change(NORMAL)).pack(side='left', padx=8)
    ttk.Label(row, text='Applies to the next reply').pack(side='left')

    def refresh():
        mode = getattr(app.core, 'roleplay_persona', NORMAL)
        if choice.get() != mode:
            choice.set(mode)
        row.after(150, refresh)

    refresh()

