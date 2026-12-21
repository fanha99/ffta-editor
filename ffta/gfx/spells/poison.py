"""Poison (animation 64): routine 0x080F0594 and its per-target child
0x080F03D0.  Bubbles, and the burst half a second later.
"""
from ffta.gfx.spell import Burst


class Poison(Burst):
    ANIMATION = 64
    SEQUENCE = 0x08399D58
    BURST, BASE, COLOURS = 0x088EDF1C, 977, 0x088EA4E0
    SCRIPTS, BLEND, SOUND = (0x08949750,), 0x0894D6A8, 0x08399DA8
    PARTICLES = 0x08399D7C
    START = 30
