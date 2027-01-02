"""Persistent user-preference overlay for Omni sessions.

Omni sessions copy app/config.json into a throwaway Temp run folder so session-only
ports/URLs never mutate the base app's config. This module mirrors user-facing UI
preferences (audio devices, mic/barge-in tuning, Hold-Still game, Strategic
Intelligence, Dynamic Conductor, Care Advisor toggles, window geometry) to
VectorOmni/session_features/state/user-prefs.json so choices survive relaunch.
"""
import json
import threading
import uuid
from pathlib import Path

STATE_REL = Path('session_features') / 'state' / 'user-prefs.json'
LOCK = threading.RLock()

PERSIST_KEYS = frozenset({
    'microphone_device', 'microphone_device_label',
    'speaker_device', 'speaker_device_label',
    'interactive_energy', 'interactive_barge_multiplier',
    'interactive_barge_onset_blocks', 'interactive_buffered_streaming',
    'interactive_priming_ms',
    'still_game_start', 'still_game_slip', 'still_game_success',
    'still_game_step', 'still_game_hold', 'still_game_strict',
    'strategic_intelligence', 'strategic_session_continuity',
    'dynamic_conductor', 'dynamic_conductor_review_seconds',
    'care_enabled', 'care_life_notes', 'care_checkins',
    'care_ease', 'care_aftercare',
    'creative_direction_enabled', 'creative_auto_refresh',
    'conversational_muse_enabled', 'window_geometry',
    'breathing_lab_auto_open',
    'breeze_delivery_mode', 'breeze_cfg_scale',
    'breeze_custom_instructions', 'breeze_llm_directed',
    'breeze_spoken_steering',
    'arc_memory_enabled',
    'signal_composer_pace',
    'signal_heart_tempo_allowed',
    'signal_heart_tempo_mode',
    'signal_heart_offset_bpm',
    'vector_autonomous_autostart',
    'signal_lab_conducted_autostart',
    'narration_density',
    'dual_voice_mode',
    'dual_voice_slot1',
    'dual_voice_slot2',
    'dual_voice_voice1',
    'dual_voice_voice2',
    'active_scenario',
    'authors_note_enabled',
    'authors_note_text',
    'narrative_pov',
    'twist_intensity',
    'use_civet_sensor',
    'use_pawprints_sensor',
    'use_restim_imu',
    'use_restim_as5311',
    'movement_game_mode',
    'voice_exemplars_mode',
    'voice_exemplars_pack',
    'narration_seeds_enabled',
    'prompt_diet_enabled',
    'caption_overlay_enabled',
    'caption_overlay_duration_s',
    'caption_overlay_opacity',
    'caption_overlay_cooldown_s',
    'binaural_bed_enabled',
    'binaural_bed_level_db',
    'binaural_bed_carrier_hz',
    'dark_mode',
    'video_vision_enabled',
    'video_vision_cache_dir',
    'mpc_port',
    'silent_conductor_mode',
    'audio_trance_vector_cues',
    'stim_backend',
})


def default_path(root=None):
    base = Path(root) if root is not None else Path(__file__).resolve().parent
    return base / STATE_REL


def _read_all(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_all(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    temp.replace(path)


def load(mode, root=None, path=None):
    """Return saved persistent preferences for `mode` ('vector' or 'signal_lab')."""
    target = Path(path) if path is not None else default_path(root)
    with LOCK:
        data = _read_all(target)
    section = data.get(mode)
    if not isinstance(section, dict):
        return {}
    return {k: v for k, v in section.items() if k in PERSIST_KEYS}


def apply(config, mode, root=None, path=None):
    """Merge saved user preferences into `config` in place, returning the merged keys."""
    saved = load(mode, root=root, path=path)
    if saved:
        config.update(saved)
    return saved


def save(config, mode, root=None, path=None):
    """Persist only user-facing preference keys from `config` under `mode`."""
    target = Path(path) if path is not None else default_path(root)
    subset = {k: config[k] for k in PERSIST_KEYS if k in config}
    if not subset:
        return {}
    with LOCK:
        data = _read_all(target)
        existing = data.get(mode) if isinstance(data.get(mode), dict) else {}
        existing.update(subset)
        data[mode] = existing
        _write_all(target, data)
    return subset


def wrap_save_config(original_save, mode, root=None, path=None):
    """Wrap gw.save_config so UI saves write both session config and persistent user prefs."""
    def save_config(cfg):
        result = original_save(cfg)
        try:
            save(cfg, mode, root=root, path=path)
        except Exception:
            pass
        return result
    save_config._user_prefs = True
    return save_config
