"""Animations 37 (no name; an ability row "-") and 97 Expert Guard: routine
0x080E9554.  A shield (one 5x5 picture on BG2, its colours coming in by a
script) over the target, one particle object, a flash of the map's colours and
a song.  Its variant for scenes (effect 396, `clip 34`) is silent.
"""
from ffta.gfx.spell import Burst
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x083947B4               # the effect system's common tiles
MODEL = 0x088ED5BC                  # a map sprite: one cell
ROW = 9                             # BG row the colour script is moved to
COLOURS = 0x088EA1F4                # object row 9
PARTICLES = 0x083985A8
SOUND = 0x083985C0
TURNING, MAP_COLOURS = 0x08949374, 0x08949F18
BLEND = 0x0894D69C


class Guard(Burst):
    IDS = (37, 97)
    SEQUENCE, LOADED = SEQUENCE, 3
    BURST, BASE, ROW = MODEL, 0x240, ROW
    PARTICLES = PARTICLES
    COUNT = Num(0x080E96D6, what='particles count')
    LIFT = Num(0x080E9690, least=0, what='picture lift, pixels')
    SOUND = SOUND
    BLEND = BLEND

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation in self.IDS:
            animation = None        # the routine draws both the same
        super().__init__(rom, animation, x, y, palette)

    def load(self):
        super().load()
        colours = self.colour_rows(COLOURS)[0]
        self.obj_base[ROW * 16 + 1:ROW * 16 + 1 + len(colours)] = colours

    def _lift(self):
        return self.LIFT

    def _commands(self, script):
        start, count, delay, commands = super()._commands(script)
        if script == TURNING:       # the routine gives it another row
            start = ROW * 16 + (start & 15)
        return start, count, delay, commands

    def _scripts(self):
        return self.scripts([(TURNING, None), (MAP_COLOURS, None)])

    def _burst_frames(self):
        return {t: 0 for t in range(1, max(self._scripts()) + 1)}


class SceneGuard(Guard):
    """`clip 34`: the unit of the clip, no song."""

    def sounds(self):
        return []
