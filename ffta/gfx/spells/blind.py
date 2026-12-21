"""Blind (animation 19): routine 0x080E6FA0.  A burst and three palette
scripts, no particle objects.
"""
from ffta.gfx.spell import Burst


class Blind(Burst):
    ANIMATION = 19
    SEQUENCE, LOADED = 0x083976A4, 2
    BURST, BASE = 0x088EDC04, 0x3CB
    SCRIPTS = (0x08949714, 0x08949728, 0x0894973C)
    BLEND, SOUND = 0x0894D7E4, 0x083976D0
    COUNT = 0
