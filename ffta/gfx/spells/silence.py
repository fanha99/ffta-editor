"""Silence (animation 41): routine 0x080EA2D8 and its per-target child
0x080EA1F8.  Four groups of particle objects and a song.
"""
from ffta.gfx.spells.bio import Bio


class Silence(Bio):
    ANIMATION = 41
    SEQUENCE, PARTICLES, COUNT = 0x083988E0, 0x083988F8, 4
    SOUND = 0x08398958
