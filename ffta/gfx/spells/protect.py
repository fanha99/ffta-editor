"""Shell and Protect (animations 9, 10): routine 0x080E4A14 and its
per-target child 0x080E4844.

Objects first, then a shield: a box of tiles mirrored into four, for as long
as its colours turn.
"""
from ffta.gfx.spell import Box, _at
from ffta.gfx.spells.numbers import Num

FIRST = 9
SEQUENCES, LOADED = 0x08396CB8, 4       # loader sequences, entries of each
COLOURS = 0x08396CDC                    # rows for the shield
MODELS = 0x08396CE4                     # u8 wide, high, anchor x, anchor y
FLASHES = 0x08396CEC                    # palette scripts of the map
SOUNDS = 0x08396D04
TURN = 0x08948D38                       # the script turning its colours


class Protect(Box):
    BLEND = 0x0894D6D4
    PARTICLES = 0x08396CC4
    COUNT = Num(0x080E48B8, what='particles count')
    FLASH_AT = Num(0x080E4900, what='flash delay, frames')
    START = Num(0x080E4908, what='frames from the objects to the shield')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = FIRST if animation is None else animation
        if animation not in (FIRST, FIRST + 1):
            raise ValueError('animation %d is not of this routine' % animation)
        self.ANIMATION, v = animation, animation - FIRST
        self.of = v
        super().__init__(rom, animation, x, y, palette)
        self.SOUND = self._table(SOUNDS)

    def _table(self, table):
        return _at(self.rom, '<I', table + 4 * self.of)[0]

    def load(self):
        self.load_sequence(self._table(SEQUENCES), LOADED)
        self.load_palette(self._table(COLOURS), self.bg_base, self.ROW * 16 + 1)

    def _model(self):
        return self._table(MODELS)

    def _last(self):
        return max(self.scripts([(TURN, self.START)]))

    def _scripts(self):
        return self.scripts([(self._table(FLASHES), self.FLASH_AT),
                             (TURN, self.START)])
