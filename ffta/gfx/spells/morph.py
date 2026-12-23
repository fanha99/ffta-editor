"""The Morpher's morphs (animations 199..207): routine 0x08100E58, its task
0x080E3788.

The monster's picture on BG2 comes down 32 pixels in 120 frames over the
target, with a blend, a palette script and a song.  A unit facing 0 or 3 gets
one picture, 1 or 2 another (2 and 3 mirrored; tables 0x0839639C, 0x083963F8,
0x08396440 for the first); this draws facing 1, the other is not played.  The
target being hidden is not drawn.
"""
from ffta.gfx.spell import Burst, Spell, _at, _ramp
from ffta.gfx.spells.numbers import Num

SEQUENCES = 0x083963C0      # u32 by monster: palette and tiles
PICTURES = 0x0839641C       # u32 by monster: a BG model
BASES = 0x08396452          # u16 by monster
BLEND = 0x0894DE6C
SCRIPT = 0x0894CF34
SOUND = 0x0839646C          # u32: one event


class Morph(Burst):
    IDS = range(199, 208)
    SCRIPTS, BLEND, HOLD = (SCRIPT,), BLEND, True
    # pixels above the target at first, frames of the fall
    RISE = Num(0x080E387E, 0x080E3890, what='rise, pixels')
    FALL = Num(0x080E3882, 0x080E3892, what='fall, frames')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = 199 if animation is None else animation
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = animation - 199
        self.SEQUENCE = _at(rom, '<I', SEQUENCES + 4 * self.v)[0]
        self.LOADED = 2
        self.BURST = _at(rom, '<I', PICTURES + 4 * self.v)[0]
        self.BASE = _at(rom, '<H', BASES + 2 * self.v)[0]
        Spell.__init__(self, rom, x, y, palette)
        # the picture stays until the fall and the blend are over
        self.HOLD_TO = len(self.blend_values(BLEND)[1])
        self.before = list(palette or [0] * 256)

    def _particles(self):
        return []

    def sounds(self):
        return self.song_events(_at(self.rom, '<I', SOUND)[0])

    def frames(self):
        out = super().frames()
        above = [self.RISE] + _ramp(self.RISE, 0, self.FALL)
        for t, f in enumerate(out):
            if f.bg_map:
                up = above[min(max(t - 1, 0), self.FALL)]
                f.scroll = f.scroll[0], (f.scroll[1] + up) & 511
        return out
