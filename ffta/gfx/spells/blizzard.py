"""Blizzard, Blizzara and Blizzaga (animations 30..32): routine 0x080E87C0 and
its per-target child 0x080E8590.
"""
from ffta.gfx.spell import BLANK, Strike, _at
from ffta.gfx.spells.numbers import Num

FIRST = 30
PARTICLES, COUNTS = 0x0839819C, 0x083981A8  # their entries, u8 how many
FROST = 0x0839801C                          # (map source, u32 entry) of BG3
CHILD_PALETTE = 0x088E9C40                  # copied into BG row 6


class Blizzard(Strike):
    FIRST = FIRST
    SEQUENCES, LOADED = 0x083980FC, 5
    SECOND = Num(0x080E869C, what='frames to the second script')
    MODELS, BASES = 0x083981C4, 0x083981D0
    SCRIPTS1, SCRIPTS2 = 0x083981AC, 0x083981B8
    BLENDS, SOUNDS = 0x083981D8, 0x08398220
    REACTION = 0x083981E8, 0x083981FC

    def load(self):
        super().load()
        self.load_palette(CHILD_PALETTE, self.bg_base, self.ROW * 16 + 1)

    def _particles(self):
        entries = self._word(PARTICLES)
        count = _at(self.rom, '<B', COUNTS + self.v)[0]
        return [self.object_entry(entries + 24 * i) for i in range(count)]

    def _delay2(self):
        return self.SECOND

    def _frost(self):
        """BG3: one tile of the loader's, in one palette row, all over."""
        value = _at(self.rom, '<I', FROST + 4)[0]
        entry = value & 0x3FF | (value >> 16) << 12
        return [entry] * 1024 if entry & 0x3FF != BLANK else None
