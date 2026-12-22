"""The veils, Wood, Fire, Earth, Metal, Water (animations 146..150): routine
0x080FE594.

A picture on BG2 over the target with a blend, particle objects and a song.
The target's colours are not drawn.
"""
from ffta.gfx.spell import Burst, Spell, _at

SEQUENCES = 0x0839DA88      # u32 by variant: palette and tiles
LOADED = (4, 3, 3, 3, 4)    # entries of each
PARTICLES = 0x0839DB7C      # u32 by variant: particle objects
COUNTS = 0x0839DB90         # u8 by variant
PICTURES = 0x0839DC18       # u32 by variant: a BG model
BASES = 0x0839D8C8          # u16 by variant
BLENDS = 0x0839DC2C         # u32 by variant
SONGS = 0x0839DC40          # u16 by variant


class Veil(Burst):
    IDS = range(146, 151)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = 146 if animation is None else animation
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = animation - 146
        word = lambda table: _at(rom, '<I', table + 4 * self.v)[0]
        self.SEQUENCE, self.LOADED = word(SEQUENCES), LOADED[self.v]
        self.PARTICLES = word(PARTICLES)
        self.COUNT = _at(rom, '<B', COUNTS + self.v)[0]
        self.BURST, self.BLEND = word(PICTURES), word(BLENDS)
        self.BASE = _at(rom, '<H', BASES + 2 * self.v)[0]
        Spell.__init__(self, rom, x, y, palette)
        self.before = list(palette or [0] * 256)

    def sounds(self):
        return [(0, _at(self.rom, '<H', SONGS + 2 * self.v)[0])]

    def _scripts(self):
        """No palette script: only how long the blend runs."""
        return {len(self.blend_values(self.BLEND)[1]) - 1: []}
