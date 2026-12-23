"""Fire, Bolt and Ice Breath (animations 124..126): routine 0x081086D0.  A map
sprite on BG2 from the breather, two palette scripts, a blend and a song.
The tables hold a sprite for each element and way the breather faces; the
player takes the captured battle's facing 1.  Poses and the targets' colours
(0x08108630) are not drawn.
"""
from ffta.gfx.spell import Burst, _at
from ffta.gfx.spells.numbers import Num, Own

FIRST = 124
LOADERS = 0x083A1038                # u32 by element * 2 + facing side
SPRITES = 0x083A1058
BASES = 0x083A1070                  # u16
COLOURS = 0x083A1094                # u32: the second script, 16 frames on
ALWAYS = 0x0894A26C
BLEND = 0x0894D69C
SOUNDS = 0x083A10C4                 # by element
# facing 1 or 2 (0x080DBC88)
SIDE = Own('caster.side', 1, '124..126: facing of the caster, 1 or 2',
           least=1, most=2)


class Breath(Burst):
    IDS = tuple(range(FIRST, FIRST + 3))
    ROW = 6
    BLEND = BLEND
    COUNT = 0
    LATER = Num(0x08108882, what='second script delay')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = FIRST if animation is None else animation
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        element = animation - FIRST
        kind = 2 * element + SIDE()
        self.SEQUENCE = _at(rom, '<I', LOADERS + 4 * kind)[0]
        self.BURST = _at(rom, '<I', SPRITES + 4 * kind)[0]
        self.BASE = _at(rom, '<H', BASES + 2 * kind)[0]
        self.SCRIPT = _at(rom, '<I', COLOURS + 4 * kind)[0]
        self.SOUND = SOUNDS + 8 * element
        super().__init__(rom, None, x, y, palette)

    def load(self):
        self.load_sequence(self.SEQUENCE, 2)

    def _scripts(self):
        return self.scripts([(ALWAYS, None), (self.SCRIPT, self.LATER)])

    def _particles(self):
        return []

    def parts(self):
        return super().parts()[:1]
