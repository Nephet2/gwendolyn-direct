"""Gwendolyn for Vector: the app plus every Vector feature patch, in the order they were tested.

Start it with START_GWENDOLYN_VECTOR.bat (or: .venv\\Scripts\\python.exe gwendolyn_vector.py).
Signal Lab, video vision, camera sight and the Session Desk are not part of this public build.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATCHES = ROOT / 'patches'
RUN = ROOT / 'run'                       # session-only files (reliability log, strategy state); not shared
RUN.mkdir(exist_ok=True)
os.environ.setdefault('GWENDOLYN_SESSION_MODE', 'vector')
sys.path[:0] = [str(ROOT), str(PATCHES)]

import gwendolyn_direct as gw

if gw.SESSION_MODE != 'vector':
    raise SystemExit('This public build runs Vector sessions only (GWENDOLYN_SESSION_MODE=vector).')

# Settings changed in the app's panels survive a restart (patches/session_features/state/user-prefs.json).
from user_prefs import wrap_save_config
gw.save_config = wrap_save_config(gw.save_config, gw.SESSION_MODE, PATCHES)
if not hasattr(gw.GwendolynCore, 'get_state'):
    gw.GwendolynCore.get_state = lambda self: 'IDLE' if self.current_state == 'READY' else self.current_state

# The session voice runtime (continuous capture, echo rejection, speech pre-roll) replaces the
# app's interactive_voice before the creative hooks load it.
import importlib.util
_spec = importlib.util.spec_from_file_location('interactive_voice', PATCHES / 'voice_runtime.py')
_voice = importlib.util.module_from_spec(_spec)
sys.modules['interactive_voice'] = _voice
_spec.loader.exec_module(_voice)
import creative_entry

# How she speaks and what she is called on screen.
from voice_style import install as install_voice_style
install_voice_style(gw, gw.log)
from temperament import install as install_temperament
install_temperament(gw, gw.log)
from scenarios import install as install_scenarios, attach as attach_scenarios
install_scenarios(gw, gw.log)
from dual_voice import install as install_dual_voice, attach as attach_dual_voice
install_dual_voice(gw, gw.log)
from authors_note import install as install_authors_note, attach as attach_authors_note
install_authors_note(gw, root=PATCHES, log=gw.log)
from session_recall import install as install_session_recall
install_session_recall(gw, root=PATCHES, log=gw.log)
from civet_modes import install as install_civet_modes
install_civet_modes(gw, gw.log)
from motion_modes import install as install_motion_modes
install_motion_modes(gw, gw.log)
from sensor_scope import install as install_sensor_scope, attach as attach_sensor_scope
install_sensor_scope(gw, gw.log)
from persona_presets import install as install_persona_presets, attach as attach_persona_presets
install_persona_presets(gw, profile_path=gw.PROFILE_PATH, presets_dir=ROOT / 'persona_presets', log=gw.log)
from persona_label import install as install_persona_label
install_persona_label(gw, gw.log)
# Turn reliability, strategy, persona, passages and the dynamic conductor.
from reliability_hooks import install as install_reliability
install_reliability(gw, RUN)
from strategic_intelligence import install as install_strategy, attach as attach_strategy
install_strategy(gw, RUN)
from roleplay_persona import install as install_persona, attach as attach_persona
install_persona(gw)
from passage_control import install as install_passages
install_passages(gw)
from dynamic_conductor import install as install_dynamic, attach as attach_dynamic
install_dynamic(gw)
from acknowledgement_reply import install as install_acknowledgement
install_acknowledgement(gw)
# Next-session planning from the director profile.
from next_session import configure as configure_planning, promote_pending, install as install_planning, attach as attach_planning
configure_planning(gw.PROFILE_PATH, gw.SESSION_MODE)
promote_pending(gw.PROFILE_PATH)
install_planning(gw)
# Spoken respellings and voice pacing.
from spoken_words import install as install_spoken_words
install_spoken_words(gw, gw.log)
from voice_pace import install as install_voice_pace
install_voice_pace(gw, gw.log)
# Conversation fixes and every Vector feature, in tested order.
from conversation_fixes import install as install_conversation_fixes
install_conversation_fixes(gw)
from vector_variety import install as install_vector_variety
install_vector_variety(gw, gw.log)            # before vector_band
from vector_band import install as install_vector_band
install_vector_band(gw, gw.log)
from vector_fixes import install as install_vector_fixes
install_vector_fixes(gw, gw.log)
from vector_narration import install as install_vector_narration
install_vector_narration(gw, gw.log)
from vector_pressure import install as install_vector_pressure
install_vector_pressure(gw, gw.log)           # Civet pressure sensor (optional hardware)
from vector_motion import install as install_vector_motion
install_vector_motion(gw, gw.log)             # DG-Lab Pawprints movement (optional hardware)
from vector_still_game import install as install_vector_still_game
install_vector_still_game(gw, gw.log)
from voice_games import install as install_voice_games, attach as attach_voice_games
install_voice_games(gw, gw.log)
from vector_events import install as install_vector_events
install_vector_events(gw, gw.log)
from vector_harmony import install as install_vector_harmony
install_vector_harmony(gw, gw.log)
from vector_shaping import install as install_vector_shaping
install_vector_shaping(gw, gw.log)            # after vector_harmony
from vector_feel import install as install_vector_feel
install_vector_feel(gw, gw.log)               # after vector_shaping
from vector_lookahead import install as install_vector_lookahead
install_vector_lookahead(gw, gw.log)          # after vector_feel
from cue_format import install as install_cue_format
install_cue_format(gw, gw.log)
import vector_band
from care_advisor import install as install_care
install_care(gw, gw.log, lo=vector_band.LO, mode='vector')   # last
from arc_memory import install as install_arc_memory
install_arc_memory(gw, root=PATCHES, log=gw.log)
from flight_recorder import install as install_flight_recorder, attach as attach_flight_recorder
install_flight_recorder(gw, RUN, log=gw.log)
from prompt_diet import install as install_prompt_diet
install_prompt_diet(gw, gw.log)
from caption_overlay import install as install_caption_overlay
install_caption_overlay(gw, root=PATCHES, log=gw.log)
from binaural_bed import install as install_binaural_bed
install_binaural_bed(gw, log=gw.log)
from video_vision import install as install_video_vision
install_video_vision(gw, root=ROOT, log=gw.log)
from audio_trance_conductor import install as install_audio_trance
install_audio_trance(gw, root=ROOT, log=gw.log)
from coyote_conductor import install as install_coyote_conductor
install_coyote_conductor(gw, log=gw.log)

# Outermost safety guard: read-only / diagnostic / prohibited-change prompts never trigger fast-path tools.
_wrapped_direct_action = gw.direct_vector_action
def _guarded_direct_vector_action(text, vector_stopped=False):
    if gw.is_read_only_or_prohibited_request(text):
        return None
    return _wrapped_direct_action(text, vector_stopped=vector_stopped)
gw.direct_vector_action = _guarded_direct_vector_action

original_voice_panel = creative_entry.voice_panel


def _features_tab(application):
    """A scrollable Session Features tab, so the extra panels never crowd the conversation."""
    import tkinter as tk
    from tkinter import ttk
    notebook = next((w for w in application.root.winfo_children() if isinstance(w, ttk.Notebook)), None)
    if notebook is None:
        return None
    outer = ttk.Frame(notebook)
    notebook.add(outer, text='Session Features')
    canvas = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
    bar = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview)
    inner = ttk.Frame(canvas, padding=8)
    window = canvas.create_window((0, 0), window=inner, anchor='nw')
    canvas.configure(yscrollcommand=bar.set)
    canvas.pack(side='left', fill='both', expand=True)
    bar.pack(side='right', fill='y')

    def sync(_event=None):
        # A Combobox dropdown holds the grab; reflowing then closes it on Windows.
        if canvas.winfo_exists() and canvas.grab_current() is None:
            canvas.configure(scrollregion=canvas.bbox('all'))

    def resize(event):
        if canvas.winfo_exists() and canvas.grab_current() is None:
            canvas.itemconfigure(window, width=event.width)

    def wheel(event):
        widget = getattr(event, 'widget', None)
        try:
            if widget is not None and widget.winfo_class() in ('TCombobox', 'Listbox'):
                return
        except Exception:
            pass
        if canvas.winfo_exists() and canvas.grab_current() is None:
            canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')

    inner.bind('<Configure>', lambda _e: canvas.after(60, sync))
    canvas.bind('<Configure>', resize)
    canvas.bind('<Enter>', lambda _e: canvas.bind_all('<MouseWheel>', wheel))
    canvas.bind('<Leave>', lambda _e: canvas.unbind_all('<MouseWheel>'))
    return inner


def session_features_panel(application, save_config):
    tab = _features_tab(application)
    from easy_mode import attach as attach_easy_mode
    attach_easy_mode(application, save_config, parent=tab)
    original_voice_panel(application, save_config, parent=tab)
    from narration_density import attach as attach_narration_density
    attach_narration_density(application, save_config, parent=tab)
    attach_dual_voice(application, save_config, parent=tab)
    attach_authors_note(application, save_config, root=PATCHES, parent=tab)
    try:
        from vr_hud_bridge import start_bridge as _start_vr_hud_bridge
        _start_vr_hud_bridge(application, save_config)
    except Exception:
        pass
    attach_strategy(application, save_config, parent=tab)
    from arc_memory import attach as attach_arc_memory
    attach_arc_memory(application, save_config, app_dir=ROOT, root=PATCHES, parent=tab)
    from care_advisor import attach as attach_care
    attach_care(application, save_config, parent=tab)
    attach_persona(application, parent=tab)
    attach_scenarios(application, save_config, parent=tab)
    attach_persona_presets(application, save_config, profile_path=gw.PROFILE_PATH, presets_dir=ROOT / 'persona_presets', parent=tab)
    attach_planning(application)
    attach_dynamic(application, save_config, parent=tab)
    from vector_still_game import attach as attach_still_game
    attach_still_game(application, save_config, parent=tab)
    attach_voice_games(application, save_config, parent=tab)
    attach_flight_recorder(application, save_config, RUN, parent=tab)
    from dark_mode import attach as attach_dark_mode
    attach_dark_mode(application, save_config, parent=tab, log=gw.log)


creative_entry.voice_panel = session_features_panel
# The one-voice narration patches replace the older 35 s narrator; hide its checkbox.
if hasattr(creative_entry, 'dialogue_panel'):
    creative_entry.dialogue_panel = lambda application, save_config: None

if __name__ == '__main__':
    creative_entry.main()
