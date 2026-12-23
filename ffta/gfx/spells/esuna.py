"""Esuna (animation 5): routine 0x080E4054, which starts the blend, and its
per-target child 0x080E3E84.

Objects first, then a box of tiles mirrored into four while its colours change.
"""
from ffta.gfx.spell import Box
from ffta.gfx.spells.numbers import Num


class Esuna(Box):
    ANIMATION = 5
    SEQUENCE, LOADED = 0x08396884, 5
    MODEL = 0x088F4680
    # the colour scripts and their frames after START (the autolife's: 0)
    SCRIPTS = ((0x089486D4, 0),
               (0x08948684, Num(0x080E3FD6,
                                what='frames to the second colour script')))
    BLEND, SOUND = 0x0894D690, 0x08396944
    PARTICLES = 0x083968C0
    COUNT = Num(0x080E3EFA, what='particles count')
    START = Num(0x080E3F64, what='frames from the objects to the box')

    def _scripts(self):
        return self.scripts([(a, d if d is None else self.START + d)
                             for a, d in self.SCRIPTS])

    def _last(self):
        end = max(self.objects(self._particles()))
        return max(end, max(self._scripts())) + 2

    def parts(self):
        """The box in the fullest colours its script gives it: none are
        loaded."""
        loaded = self.bg_base
        self.bg_base = max((f.bg_palette for f in self.frames() if f.bg_map),
                           key=lambda p: sum(map(bool, p[96:112])))
        try:
            return super().parts()
        finally:
            self.bg_base = loaded
