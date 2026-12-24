"""Fire, Fira and Firaga (animations 24..26): routine 0x080E7F4C and its
per-target child 0x080E7D20.
"""
from ffta.gfx.spell import Strike, _at

FIRST = 24                  # the animation id of variant 0
WINDOWS = 0x08397C94
CHILD_PALETTE = 0x088E9C0C  # copied into BG row 6


class Fire(Strike):
    FIRST = FIRST
    SEQUENCES, LOADED = 0x08397BF4, 4
    MODELS, BASES = 0x08397CC0, 0x08397CCC
    SCRIPTS1, SCRIPTS2, DELAYS2 = 0x08397CA4, 0x08397CB0, 0x08397CBC
    BLENDS, SOUNDS = 0x08397CD4, 0x08397D1C
    REACTION = 0x08397CE4, 0x08397CF8

    def load(self):
        super().load()
        self.load_palette(CHILD_PALETTE, self.bg_base, self.ROW * 16 + 1)

    def _particles(self):
        entries = self._word(WINDOWS)
        return [self.object_entry(entries + 24 * i) for i in range(2)]
