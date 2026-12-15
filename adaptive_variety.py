"""Creative suggestions and verified recent outcomes, never actuator commands."""
import random

PALETTES = {
    'texture contrast': 'Explore a different carrier relationship: separated lanes or a shared texture, preserving rhythm and intensity.',
    'primary rhythm': 'Explore slower movement, distinct tapping, or a contrasting primary rhythm on one lane; preserve intensity.',
    'primary depth': 'Explore a different primary pulse depth while preserving rhythm, texture and intensity.',
    'secondary rhythm': 'Develop or simplify the secondary rhythm relationship without changing intensity.',
    'secondary depth': 'Add subtle secondary movement or strip it back, preserving the other dimensions.',
    'FM movement': 'Explore a different FM movement character, preserving intensity and the useful rhythmic foundation.',
    'lane dialogue': 'Change one character dimension on one lane so the lanes answer rather than duplicate each other.',
    'return and reinterpret': 'Revisit a previously successful character with one new variation; avoid repeating its entire state.',
    'contrast and relief': 'Consider a gentler character contrast or relief rather than further escalation. Intensity need not increase.',
}

def suggestion(recent, rng=None):
    rng = rng or random
    excluded = {x.get('approach') for x in recent[-2:]}
    options = [key for key in PALETTES if key not in excluded]
    selected = rng.choice(options)
    return selected, PALETTES[selected]

def record(recent, approach, command):
    entry = {'approach': approach, 'command': command}
    return (recent + [entry])[-6:]
