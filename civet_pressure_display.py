"""Read-only display of the active application pressure settings."""
import math

def conversational_context(reader, config):
    """Measured narrative context; does not grant signal-control authority."""
    state = reader.snapshot()
    control = state.get('pressure_control') or {}
    settings = control.get('settings') or {}
    a, b = settings.get('lower'), settings.get('upper')
    valid = (isinstance(a, (int, float)) and isinstance(b, (int, float))
             and math.isfinite(a) and math.isfinite(b) and a < b)
    pressure = state.get('pressure_kpa')
    position = 'unavailable'
    if state.get('fresh') and pressure is not None and valid:
        position = 'at or above B' if pressure >= b else ('at or below A' if pressure <= a else 'between A and B')
    return {'read_only': True, 'connected': bool(state.get('connected')),
            'fresh': bool(state.get('fresh')), 'pressure_kpa': pressure if state.get('fresh') else None,
            'reading_age_seconds': state.get('age_seconds'),
            'battery_percent': state.get('battery_percent', state.get('battery')),
            'volume_control': {
                'enabled': control.get('enabled'),
                'state': ('unavailable' if not state.get('fresh') else
                          'held at zero' if control.get('fault') else
                          'off' if not control.get('enabled') else
                          'reduced' if control.get('reduced') else 'normal'),
                'output_multiplier': control.get('volume_factor') if state.get('fresh') else None,
                'A_restore_kpa': settings.get('lower'),
                'B_reduce_kpa': settings.get('upper'),
                'reduction_percent': settings.get('reduction')},
            'A_restore_kpa': a if valid else None, 'B_reduce_kpa': b if valid else None,
            'threshold_position': position,
            'instruction': 'Use fresh measured pressure and the actual volume-control state as optional context for conversation and proactive narration. Acknowledge it naturally when relevant; avoid reciting numbers every turn unless asked. Do not invent a trend from a single reading. Never infer arousal, comfort, readiness, consent or orgasm from pressure. Do not use this telemetry to choose, propose or execute signal changes or compensate for reduction. If not fresh, live pressure is unavailable. Volume-control A is the lower restore threshold and B the upper reduce threshold. These settings come from the active application.'}


def build_civet_tab(app, notebook, save_config):
    from tkinter import ttk
    tk = app.tk
    tab = ttk.Frame(notebook, padding=12)
    notebook.add(tab, text='Sensors')
    ttk.Label(tab, text='DG-LAB Civet pressure', font=('Segoe UI', 12, 'bold')).pack(anchor='w')
    reading = tk.StringVar(value='Waiting for sensor')
    ttk.Label(tab, textvariable=reading, wraplength=800).pack(anchor='w', pady=10)
    form = ttk.Frame(tab)
    form.pack(anchor='w', pady=8)
    fields = {}
    for row, (key, label) in enumerate([
        ('A_restore_kpa', 'A · restore at kPa'),
        ('B_reduce_kpa', 'B · reduce at kPa'),
        ('reduction_percent', 'Reduce volume by %')]):
        ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', padx=(0,12), pady=4)
        fields[key] = tk.StringVar(value='Unavailable')
        ttk.Label(form, textvariable=fields[key], width=16).grid(row=row, column=1, sticky='w')
    band = tk.StringVar(value='Waiting for live readings')
    ttk.Label(tab, textvariable=band, font=('Segoe UI', 11, 'bold')).pack(anchor='w', pady=10)
    ttk.Label(tab, text='At B: reduce volume. Hold until A: restore normal volume.', wraplength=800).pack(anchor='w')
    ttk.Label(tab, text='Settings follow the active app. Change them in its Civet pressure volume control window.', wraplength=800).pack(anchor='w', pady=8)
    def refresh():
        context = conversational_context(app.core.civet_sensor, app.cfg)
        control = context['volume_control']
        pressure, age = context['pressure_kpa'], context['reading_age_seconds']
        details = f'Live · {pressure:.2f} kPa' if pressure is not None else 'Live pressure unavailable'
        if age is not None: details += f' · Reading age {age:.1f}s'
        reading.set(details)
        for key, variable in fields.items():
            value = control.get(key)
            variable.set(f'{value:g}' if isinstance(value, (int, float)) else 'Unavailable')
        status = control['state'].upper()
        factor = control.get('output_multiplier')
        if factor is not None: status += f' · Output multiplier {factor*100:.0f}%'
        band.set(status)
        app.root.after(500, refresh)
    app.root.after(500, refresh)
