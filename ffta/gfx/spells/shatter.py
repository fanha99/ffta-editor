"""Break (animation 15): routine 0x080E5F50.  A sphere (one picture on BG2) on
the target, four particle objects, two palette scripts, a blend and a song.
Its variant for scenes (effect 395, `clip 33`) takes other colours and another
blend.  The target's own reaction is not drawn.
"""
from ffta.gfx.spell import Box, _at
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x08397280
PLACE = 0x088F46F0                  # u8, u8, then the picture's anchor
PARTICLES = 0x083972BC
SOUND = 0x0839731C
TURNING, MAP_COLOURS = 0x0894968C, 0x0894AC40
SCENE_TURNING, SCENE_COLOURS = 0x0894C6BC, 0x08949DD8
BLEND, SCENE_BLEND = 0x0894D7CC, 0x0894DD30
# frames before the map's colours change
LATER = Num(0x080E611E, what='frames before the map colours change')
# the scene variant's object rows 6 and 7: (colour block, its row)
SCENE_ROWS = (0x088E9C70, 5), (0x088EA4C4, 1)


class Break(Box):
    ANIMATION = 15
    SEQUENCE, LOADED = SEQUENCE, 5
    MODEL = PLACE
    PARTICLES = PARTICLES
    COUNT = Num(0x080E60BC, what='particles count')
    SOUND = SOUND
    BLEND = BLEND
    SCRIPTS = (TURNING, 0), (MAP_COLOURS, LATER)

    def _model(self):
        return PLACE

    def _last(self):
        """The map stays until the routine ends: after its particles."""
        return max(super()._last(), max(self.objects(self._particles())) + 2)

    def _cell(self, k):
        ax, ay = _at(self.rom, '<2B', PLACE + 2)
        return self.screen_map(self.SCREEN), ax, ay


class SceneBreak(Break):
    """`clip 33`: the unit of the clip is the target."""

    ANIMATION = None
    BLEND = SCENE_BLEND
    # 54 frames and then 46 of the script's own
    SCRIPTS = (SCENE_TURNING, 0), (SCENE_COLOURS, LATER)

    def load(self):
        super().load()
        for row, (block, line) in enumerate(SCENE_ROWS, 6):
            colours = self.colour_rows(block)[line]
            self.obj_base[row * 16 + 1:row * 16 + 1 + len(colours)] = colours
