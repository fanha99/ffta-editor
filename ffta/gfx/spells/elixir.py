"""Elixir (animation 251): routine 0x081060FC.  Esuna's shape: particle
objects and two songs, then a box of tiles mirrored into four while two
palette scripts change its colours.  The target's reaction is not drawn.
"""
from ffta.gfx.spell import Box
from ffta.gfx.spells.esuna import Esuna
from ffta.gfx.spells.numbers import Num


class Elixir(Esuna):
    ANIMATION = 251
    SEQUENCE, LOADED = 0x083A01AC, 5
    MODEL = 0x088F468C
    SCRIPTS = ((0x08948994, 0), (0x08948B94, 0))    # from the box on
    BLEND, SOUND = 0x0894D690, 0x083A0268
    PARTICLES = 0x083A01E8
    COUNT = Num(0x081061A6, what='particles count')
    START = Num(0x08106206, what='frames from the objects to the box')

    _last = Box._last           # off with the blend and scripts, not the objects

    def sounds(self):
        return [e for i in range(2)
                for e in self.song_events(self.SOUND + 8 * i)]
