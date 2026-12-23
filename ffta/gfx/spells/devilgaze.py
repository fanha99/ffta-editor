"""Devil Gaze (animation 297): routine 0x0810D470 and its per-target child
0x0810D34C.  An animated picture on BG2 above the target, blended, and a song.
The target's reaction is not drawn.
"""
from ffta.gfx.spell import Burst
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x083A2700               # two loader entries
SPRITE = 0x088F2D60
BLEND = 0x0894DE24
SOUND = 0x083A272C


class DevilGaze(Burst):
    ANIMATION = 297
    SEQUENCE, LOADED = SEQUENCE, 2
    BURST, BASE = SPRITE, 0x3C5
    BLEND = BLEND
    SOUND = SOUND
    HEIGHT = Num(0x0810D398, what='picture above the target')   # a `subs`

    def _lift(self):
        return self.HEIGHT

    def _burst_frames(self):
        """The last cell stays until the blend has faded it out."""
        out = self._played()
        last = max(out)
        end = len(self.blend_values(self.BLEND)[1])
        out.update({t: out[last] for t in range(last + 1, end + 1)})
        return out

    def _particles(self):
        return []

    def _scripts(self):
        return {0: []}
