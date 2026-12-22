"""Mog Guard and Mog Shield (animations 130, 133): routine 0x080FB35C.

A picture on BG2 at the target with a palette script, a blend and two songs.
The attacker's pose and the lift of the target are not drawn.
"""
from ffta.gfx.spell import Frame, Spell, _at, boxed

LOADERS = 0x0839CC74        # u32 by variant: loader sequence
COUNTS = 0x0839CC7C         # u8 by variant
PICTURES = 0x0839CC80       # u32 by variant: u8 wide, high, x, y
SOUNDS = 0x0839CC88         # two events, 8 bytes each
SCRIPT, BLEND = 0x0894A6E8, 0x0894D9F4
MAP = 0x5800


class MogGuard(Spell):
    IDS = (130, 133)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = 130 if animation is None else animation
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        # the ability's number: 0x85 takes the second set
        self.v = int(animation == 133)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(_at(self.rom, '<I', LOADERS + 4 * self.v)[0],
                           _at(self.rom, '<B', COUNTS + self.v)[0])

    def _picture(self):
        """(32x32 map, x, y)."""
        at = _at(self.rom, '<I', PICTURES + 4 * self.v)[0]
        _, _, ax, ay = _at(self.rom, '<4B', at)
        return self.screen_map(MAP), ax, ay

    def sounds(self):
        return [event for i in range(2)
                for event in self.song_events(SOUNDS + 8 * i)]

    def frames(self):
        picture, ax, ay = self._picture()
        control, alpha = self.blend_values(BLEND)
        scripts = self.scripts([(SCRIPT, None)])
        sounds = self.sounds()
        last = max(len(alpha), max(scripts))
        bg, out = list(self.bg_base), []
        for t in range(last + 2):
            f = Frame()
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            for first, colours, _ in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            if 1 <= t <= last:
                f.bg_map = picture
                f.scroll = (ax - self.x) & 511, (ay - self.y) & 511
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return [('picture', boxed(
            [self.map_dots(self._picture())]))]
