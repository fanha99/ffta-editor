"""Poison (animation 64): routine 0x080F0594 and its per-target child
0x080F03D0.  Bubbles, and the burst half a second later.
"""
from ffta.gfx.spell import Burst
from ffta.gfx.spells.numbers import Num


class Poison(Burst):
    ANIMATION = 64
    SEQUENCE = 0x08399D58
    BURST, BASE, COLOURS = 0x088EDF1C, 977, 0x088EA4E0
    SCRIPTS, BLEND, SOUND = (0x08949750,), 0x0894D6A8, 0x08399DA8
    PARTICLES = 0x08399D7C
    COUNT = Num(0x080F0434, what='particles count')
    START = Num(0x080F0492, what='frames from the bubbles to the burst')
