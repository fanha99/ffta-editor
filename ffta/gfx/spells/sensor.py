"""Sensor and Blitz (animations 81, 134): routine 0x080F38C4.

A picture on BG2 at the target with a palette script and a blend, four
particle objects and a song.  The target's reaction is not drawn.  The
routine's other two ids (112 Mog Peek, 174 Take Aim) go on after the
attacker's pose, whose length is the unit's: not played.
"""
from ffta.gfx.spell import Frame, Spell, _at, boxed

LOADER, LOADED = 0x0839AC1C, 5
PICTURE = 0x088F46F0                    # u8 wide, high, x, y
MAP = 0x5800
LIFT = 4                                # the picture above the target
OBJECTS, COUNT = 0x0839AC58, 4
SCRIPT, BLEND = 0x08949D48, 0x0894D69C
SOUND = 0x0839AD00
SETUP = 1                               # the frame it all starts on


class Sensor(Spell):
    IDS = (81, 134)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(LOADER, LOADED)

    def _picture(self):
        _, _, ax, ay = _at(self.rom, '<4B', PICTURE)
        return self.screen_map(MAP), ax, ay

    def _particles(self):
        return [self.object_entry(OBJECTS + 24 * i) for i in range(COUNT)]

    def sounds(self):
        return [(SETUP + t, s) for t, s in self.song_events(SOUND)]

    def frames(self):
        picture, ax, ay = self._picture()
        objects = self.objects(self._particles(), begin=SETUP + 1)
        scripts = {SETUP + t: v
                   for t, v in self.scripts([(SCRIPT, None)]).items()}
        control, alpha = self.blend_values(BLEND)
        sounds = self.sounds()
        last = max(max(objects), max(scripts))
        bg, out = list(self.bg_base), []
        for t in range(last + 2):
            f = Frame()
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            for first, colours, _ in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            if SETUP < t <= last:
                f.bg_map = picture
                f.scroll = (ax - self.x) & 511, (ay - self.y + LIFT) & 511
            f.objects = objects.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return ([('picture', boxed([self.map_dots(self._picture())]))]
                + [('particles %d' % (i + 1), boxed(
                    [self.object_dots(e, k) for k in dict.fromkeys(
                        c & 0x3F for c, _ in e['steps'])]))
                   for i, e in enumerate(self._particles())])
