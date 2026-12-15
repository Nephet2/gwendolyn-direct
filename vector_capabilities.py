FULL = 'Full configuration'
PRIMARY = 'Primary three-phase only'
ALLOWED = {
    'vector_get_state', 'vector_stop', 'vector_neutral', 'vector_resume',
    'vector_set_texture', 'vector_set_variation', 'vector_set_symphony_mix',
    'vector_top_spatial_gain',
    'vector_adjust_stroke_range', 'vector_set_targeting', 'vector_tempo_window',
    'vector_restore_modifiers', 'vector_cancel_events',
    'vector_generated_motion_plan', 'vector_generated_motion_hold',
    'vector_generated_motion_resume', 'vector_use_authored_tcode',
}
PATHS = {
    '/v1/stop', '/v1/neutral', '/v1/resume', '/v1/semantic/texture',
    '/v1/semantic/variation', '/v1/semantic/symphony-mix', '/v1/spatial-gain/top', '/v1/modifier/stroke-range',
    '/v1/modifier/target', '/v1/modifier/tempo', '/v1/modifier/restore',
    '/v1/event/cancel', '/v1/generated-motion/plan', '/v1/generated-motion/hold',
    '/v1/generated-motion/resume', '/v1/generated-motion/authored',
}
def restricted(profile):
    return profile.get('vector_control_profile', FULL) == PRIMARY

def allowed(profile, name):
    return not restricted(profile) or not name.startswith('vector_') or name in ALLOWED

def require_path(profile, path):
    if restricted(profile) and path not in PATHS:
        raise ValueError('Unavailable in Primary three-phase only control profile: ' + path)

def guidance(profile):
    if not restricted(profile):
        return ''
    return '''ACTIVE VECTOR CONTROL PROFILE: Primary three-phase only.
This capability restriction takes precedence over historical configuration, saved focus readback and examples elsewhere in the prompt.
Only the primary ReStim output is physically used. A=top, B=middle, C=base; ABCBA means top-middle-base-middle-top. Secondary/prostate output and four-phase E1-E4 output are unused.
Available: texture, applicable variation, symphony mix, primary volume through vector_top_spatial_gain, authored stroke range/targeting/tempo/restore, generated primary motion, stop/neutral/resume and state inspection.
Unavailable: primary spatial models, top/bottom anatomical focus tools, secondary gain, whole-configuration presets, rolling-variety toggles and custom event triggers (their mixed effects are not audited for this profile).
Variation changes may contain unused four-phase settings; describe only confirmed applicable effects. Top spatial gain means primary output volume, not anatomical focus.
Do not offer or claim unavailable actions. Do not interpret top/bottom output names as A/C electrode regions. Targeting presets alter authored position; do not promise a specific anatomical region until its mapping is verified. Confirm changes from actual readback. No CES feedback exists unless separately connected and reported.'''
