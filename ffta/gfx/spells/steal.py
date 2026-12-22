"""The Thief's Steal skills (animations 160..167): routine 0x080FEE60.

Three particle objects, the same for all, in the colours of what is stolen;
Gil, JP and EXP add a fourth.  The thief's own movement is not drawn.
"""
from ffta.gfx.spell import Sparks, _at

FIRST = 160
SHARED = 0x0839DF1C, 3                  # tiles of the three: loader sequence
KINDS, COUNTS = 0x0839DFC4, 0x0839DFE8  # sequence of each kind, its entries
THREE = 0x0839DFF4
FOURTH = {5: 0x0839E0CC, 6: 0x0839E0E4, 7: 0x0839E0E4}
SOUND = 0x0839E1BC
SECOND = {5: 0x0839E1C4, 6: 0x0839E1CC, 7: 0x0839E1CC}      # sound of the 4th


class Steal(Sparks):
    IDS = range(FIRST, FIRST + 8)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        self.kind = (FIRST if animation is None else animation) - FIRST
        super().__init__(rom, animation, x, y, palette)

    def load(self):
        self.load_sequence(*SHARED)
        self.load_sequence(_at(self.rom, '<I', KINDS + 4 * self.kind)[0],
                           _at(self.rom, '<B', COUNTS + self.kind)[0])

    def _particles(self):
        out = [self.object_entry(THREE + 24 * i) for i in range(3)]
        if self.kind in FOURTH:
            out.append(self.object_entry(FOURTH[self.kind]))
        return out

    def sounds(self):
        out = self.song_events(SOUND)
        if self.kind in SECOND:
            out += self.song_events(SECOND[self.kind])
        return out
