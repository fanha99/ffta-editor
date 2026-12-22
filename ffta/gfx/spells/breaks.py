"""The break skills (animations 75..78, 120, 138, 142, 289): routine
0x080F2FFC.

Three particle objects at the target while the map flashes.  The attacker's
movement, the target's flashes and pose, and a second sound for some targets
are not drawn.
"""
from ffta.gfx.spell import Sparks, _at

# animation id -> variant
KINDS = {75: 0, 76: 1, 77: 2, 78: 3, 120: 4, 138: 5, 142: 6, 289: 7}
SEQUENCE = 0x0839AA30
COLOURS, ROWS = 0x0839AA48, 0x0839AA68      # block and its row, each variant
FLASHES = 0x0839AA70                        # palette script of each
SOUND = 0x0839AAC4
ARC, HIT = 0x084F6130, 0x084FF2AC           # object resources
PALETTE = 6
# (resource, sequence, height above the target, tile), in OAM order.  The
# routine places them in the map's space, where the screen's y is
# (x + z) / 4 - height / 2 (0x0801C984): 16 lower is 8 pixels down.
OBJECTS = (HIT, 0, 0, 0x359), (ARC, 4, -16, 0x39F), (ARC, 5, -16, 0x39F)


class Breaks(Sparks):
    IDS = tuple(KINDS)
    SOUND = SOUND                           # the one every target has

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        self.kind = KINDS[75 if animation is None else animation]
        super().__init__(rom, animation, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, 2)
        block = _at(self.rom, '<I', COLOURS + 4 * self.kind)[0]
        line = self.colour_rows(block)[_at(self.rom, '<B',
                                           ROWS + self.kind)[0]]
        at = PALETTE * 16 + 1
        self.obj_base[at:at + len(line)] = line

    def _particles(self):
        out = []
        for resource, index, height, base in OBJECTS:
            steps = resource + _at(self.rom, '<2H', resource)[1]
            out.append(dict(resource=resource, x=0, y=-height // 2, base=base,
                            palette=PALETTE, priority=2, start=0,
                            window=False, steps=self.steps(steps, index)))
        return out

    def _scripts(self):
        return self.scripts([(_at(self.rom, '<I', FLASHES + 4 * self.kind)[0],
                              None)])

    def frames(self):
        out = super().frames()
        # seen in mGBA, its cause in the sprite list not found
        last = [f for f in out if f.objects][-1]
        half = len(last.objects) // 2       # on their last frame the second
        last.objects = last.objects[half:] + last.objects[:half]    # arc is
        return out                                                  # on top
