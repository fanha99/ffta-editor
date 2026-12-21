"""Aero and White Wind (animations 17 and 303): routine 0x080E691C and its
per-target child 0x080E6714.

The burst plays over and over for as long as the blend lasts, two parts of its
colours turning.
"""
from ffta.gfx.spell import Strike, _at

ANIMATIONS = (17, 303)
PARTICLES, COUNTS = 0x083974C8, 0x083974D0  # their entries, u8 how many
COLOURS = 0x088EA31C                        # rows for BG row 6
ROWS = (0, 2)                               # the row of each variant
BURST = 0x088EDB7C                          # one model for both
BASE = 0x3C6
ROTATIONS = (0x08949554, 0x08949564)        # palette scripts
BLEND = 0x0894D7BC
SOUNDS = 0x0839750C


class Aero(Strike):
    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = ANIMATIONS[0] if animation is None else animation
        if animation not in ANIMATIONS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = ANIMATIONS.index(animation)
        super(Strike, self).__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(0x08397408, 4)
        line = self.colour_rows(COLOURS)[ROWS[self.v]]
        self.bg_base[self.ROW * 16 + 1:self.ROW * 16 + 1 + len(line)] = line

    def _burst_steps(self):
        return self.steps(BURST + _at(self.rom, '<H', BURST + 2)[0])

    def _cell(self, k):
        return self.map_cell(BURST, k, BASE, self.ROW)

    def _burst_frames(self):
        length = len(self.blend_values(BLEND)[1])
        cells = [c for c, n in self._burst_steps() for _ in range(n)]
        return {1 + t: cells[t % len(cells)] for t in range(length)}

    def _scripts(self):
        return self.scripts([(s, None) for s in ROTATIONS],
                            max(self._burst_frames()))

    def _particles(self):
        entries = self._word(PARTICLES)
        count = _at(self.rom, '<B', COUNTS + self.v)[0]
        return [self.object_entry(entries + 24 * i) for i in range(count)]

    def _blends(self, frames):
        control, alpha = self.blend_values(BLEND)
        return [(control, alpha[min(max(t - 1, 0), len(alpha) - 1)])
                for t in range(frames)]

    def sounds(self):
        return self.song_events(self._word(SOUNDS))
