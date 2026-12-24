"""Thunder, Thundara and Thundaga (animations 27..29): routine 0x080E8384 and
its per-target child 0x080E8158.
"""
from ffta.gfx.spell import Strike, _at

FIRST = 27
PARTICLES, COUNTS = 0x08397F2C, 0x08397F38  # their entries, u8 how many
LIFTS = 0x08397F6C                          # s16 added to the burst's y


class Thunder(Strike):
    FIRST = FIRST
    SEQUENCES, LOADED = 0x08397E44, 5
    MODELS, BASES = 0x08397F3C, 0x08397F48
    SCRIPTS2, DELAYS2 = 0x08397F50, 0x08397F5C
    BLENDS, SOUNDS = 0x08397F60, 0x08397FB0
    REACTION = 0x08397F78, 0x08397F8C

    def _particles(self):
        entries = self._word(PARTICLES)
        count = _at(self.rom, '<B', COUNTS + self.v)[0]
        return [self.object_entry(entries + 24 * i) for i in range(count)]

    def _lift(self):
        return _at(self.rom, '<h', LIFTS + 2 * self.v)[0]
