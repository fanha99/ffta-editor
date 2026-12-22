"""The Beastmaster's skills, one for each monster (animations 186..198):
routine 0x08100D00.

Four particle objects, five frames apart, and a song; the same for every id.
The target's pose and, for some units, its colours are not drawn.
"""
from ffta.gfx.spell import Sparks


class Beastmaster(Sparks):
    IDS = range(186, 199)
    SEQUENCE = 0x0839EA24
    PARTICLES, COUNT = 0x0839EA3C, 4
    SOUND = 0x0839EA9C
