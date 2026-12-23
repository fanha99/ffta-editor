"""Auto-Life and Aura (animations 8 and 96): routine 0x080E4628.

Esuna's box from the start, with objects twelve frames later.  Aura has its own
colours for the box, the map and the objects.
"""
from ffta.gfx.spells.esuna import Esuna
from ffta.gfx.spells.numbers import Num

COLOURS = 0x088EA7F0                    # Aura's objects, its sixth row
SCRIPTS = (((0x089486D4, 0), (0x0894ABA0, 0)),
           ((0x0894A490, 0), (0x08949DD8, None)))   # None: LATER


class AutoLife(Esuna):
    SEQUENCE = 0x08396B3C
    PARTICLES = 0x08396B78
    COUNT = Num(0x080E47BC, what='particles count')
    SOUND = 0x08396C08
    START = 0
    LATER = Num(0x080E4764, what='frames to the second colour script')
    LATE = Num(0x080E4794, what='frames before the objects')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = 8 if animation is None else animation
        if animation not in (8, 96):
            raise ValueError('animation %d is not of this routine' % animation)
        self.ANIMATION, self.aura = animation, animation == 96
        self.SCRIPTS = SCRIPTS[self.aura]
        super().__init__(rom, animation, x, y, palette)

    def _scripts(self):
        return self.scripts([(a, self.LATER if d is None else d)
                             for a, d in self.SCRIPTS])

    def load(self):
        super().load()
        if self.aura:                   # object rows 6 and 7
            line = self.colour_rows(COLOURS)[5]
            for row in (6, 7):
                self.obj_base[row * 16 + 1:row * 16 + 1 + len(line)] = line

    def _last(self):
        return super()._last() - 1      # a frame less after them than Esuna
