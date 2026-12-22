"""Flare (animation 63): routine 0x080F01E0.  A box of tiles above the target
with three groups of objects, and one more group later.
"""
from ffta.gfx.spells.esuna import Esuna

SECOND = 0x08399CFC                     # the later group
AFTER = 100                             # frames to it


class Flare(Esuna):
    ANIMATION = 63
    SEQUENCE = 0x08399C78
    MODEL = 0x088F469C
    SCRIPTS = ((0x089493BC, None), (0x0894B078, None))
    BLEND, SOUND = 0x0894D69C, 0x08399D28
    PARTICLES, COUNT = 0x08399CB4, 3
    START = 0

    def _particles(self):
        later = self.object_entry(SECOND)
        later['start'] += AFTER
        return super()._particles() + [later]

    def _lift(self):
        return -8

    def _last(self):
        return max(self._scripts())
