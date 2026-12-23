"""Astra (animation 59): routine 0x080EF120 and its per-target child
0x080EEF98.
"""
from ffta.gfx.spell import Burst
from ffta.gfx.spells.numbers import Num


class Astra(Burst):
    ANIMATION = 59
    COUNT = Num(0x080EF01A, what='particles count')
    SEQUENCE = 0x083999E0
    BURST, BASE = 0x088ED7EC, 957
    SCRIPTS, BLEND, SOUND = (0x08949474,), 0x0894D690, 0x08399A1C
    PARTICLES = 0x08399A04
    HOLD = True
