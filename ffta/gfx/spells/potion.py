"""Potion, Hi-Potion, X-Potion (animations 247..249): routine 0x08105D40.

One particle object on the target, then three more after a wait, and two
songs.  The target's pose and its colours are not drawn.
"""
from ffta.gfx.spell import Sparks, _at

SEQUENCES = 0x0839FEBC      # u32 by variant: palette and two tile blocks
FIRST = 0x0839FF14          # u32 by variant: one particle object
SECOND = 0x0839FFF8         # u32 by variant: three particle objects
WAITS = 0x083A0004          # u8 by variant: frames between the two
SOUNDS = 0x083A0064         # u32 by variant: two events, 8 bytes each


class Potion(Sparks):
    IDS = range(247, 250)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        self.v = (animation or 247) - 247
        super().__init__(rom, animation, x, y, palette)

    def _word(self, table):
        return _at(self.rom, '<I', table + 4 * self.v)[0]

    def load(self):
        self.load_sequence(self._word(SEQUENCES), 3)

    def _particles(self):
        out = [self.object_entry(self._word(FIRST))]
        wait = _at(self.rom, '<B', WAITS + self.v)[0]
        for i in range(3):
            e = self.object_entry(self._word(SECOND) + 24 * i)
            e['start'] += wait
            out.append(e)
        return out

    def sounds(self):
        return [event for i in range(2)
                for event in self.song_events(self._word(SOUNDS) + 8 * i)]
