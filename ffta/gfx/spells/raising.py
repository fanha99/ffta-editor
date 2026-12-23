"""Raise (animation 20): routine 0x080E72B4 and its per-target child
0x080E7130.

Life's light comes down on the target while objects play, a glow from the
loader's map takes its place on BG3, then two objects circle the target.
"""
from ffta.gfx.spell import Frame, Spell, _at, _ramp, boxed
from ffta.gfx.spells.numbers import Num, Own

SEQUENCE, LOADED = 0x08397718, 6
PARTICLES, COUNT = 0x08397760, 2
LIGHT = 0x088ED538, 0x3E3, 6        # model, base, row
GLOW, SCREEN = 0x088F54A0, 0x5000   # its anchor, the map the loader makes
OBJECTS = 0x084F6130, 0x34D, 7      # resource, tile, palette of the circling
SCRIPTS = 0x08949574                # the light's colours
GLOWS = 0x0894959C, 0x089495FC      # the glow's
FLASH = 0x08948684                  # the map's, from the glow on
BLEND = 0x0894D69C
SOUND, LAST_SOUND = 0x083977CC, 0x083977DC


class Raise(Spell):
    CALL = Own('child.raise', 1, '24: frames to start the child')
    FLASH_AT = Num(0x080E722C, what='flash delay, frames')
    # screen y from, to, over frames
    FALL = (Num(0x080E7370, what='light from, screen y'),
            Num(0x080E7372, what='light to, screen y'),
            Num(0x080E7374, what='light over, frames'))
    LIFT = Num(0x080E7484, taken=True, least=0, what='glow lift, pixels')
    WAIT = Num(0x080E74B6, what='frames of glow before the circling')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, 20):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, LOADED)

    def _light(self):
        model = LIGHT[0]
        return self.steps(model + _at(self.rom, '<H', model + 2)[0])

    def _cell(self, k):
        model, base, row = LIGHT
        return self.map_cell(model, k, base, row)

    def _glow(self):
        _, _, ax, ay = _at(self.rom, '<4B', GLOW)
        return self.screen_map(SCREEN), ax, ay

    def _particles(self):
        return [self.object_entry(PARTICLES + 24 * i) for i in range(COUNT)]

    def _circling(self):
        resource, base, palette = OBJECTS
        rel = _at(self.rom, '<H', resource + 2)[0]
        return [dict(resource=resource, x=0, y=0, base=base, palette=palette,
                     priority=2, start=0, window=False,
                     steps=self.steps(resource + rel, k)) for k in (4, 5)]

    def _times(self):
        """(frame the glow comes, frame the circling starts)."""
        glow = max(max(self.scripts([(SCRIPTS, 0)])), self.FALL[2] + 1) + 1
        end = max(self.objects(self._particles()))
        return glow, max(glow + self.WAIT, end) + self.CALL

    def sounds(self):
        _, circle = self._times()
        return self.song_events(SOUND) + [
            (circle + t - 1, s) for t, s in self.song_events(LAST_SOUND)]

    def frames(self):
        burst, circle = self._times()
        first = self.scripts([(SCRIPTS, 0)])
        later = self.scripts([(s, burst - 1) for s in GLOWS])
        flash = self.scripts([(FLASH, burst - 1 + self.FLASH_AT)])
        particles = self.objects(self._particles())
        for t, line in self.objects(self._circling(), begin=circle).items():
            particles[t] = particles.get(t, []) + line
        sounds = self.sounds()
        control, alpha = self.blend_values(BLEND)
        loop = [c for c, n in self._light() for _ in range(n)]
        height = [self.FALL[0]] + _ramp(*self.FALL)
        glow, gx, gy = self._glow()
        ends = max(max(later), max(flash))
        bg, add, out = list(self.bg_base), (0, 0, 0), []
        for t in range(max(ends, max(particles)) + 2):
            f = Frame()
            for script in (first, later, flash):
                for start, colours, change in script.get(t, ()):
                    bg[start:start + len(colours)] = colours
                    add = change or add
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            f.flash = add
            f.blend = 0x3B4C, alpha[-1]     # the routine's own targets
            if 0 < t < burst:
                f.bg_map, ax, ay = self._cell(loop[(t - 1) % len(loop)])
                y = self.y - 96 + height[min(t - 1, len(height) - 1)]
                f.scroll = (ax - self.x) & 511, (ay - y) & 511
            elif burst <= t <= ends:
                f.bg_map, f.layer = glow, 3
                f.scroll = (gx - self.x) & 511, (gy - self.y + self.LIFT) & 511
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        light = dict.fromkeys(c & 0x3F for c, _ in self._light())
        out = [('burst', boxed([self.map_dots(self._cell(k)) for k in light]
                               + [self.map_dots(self._glow())]))]
        for i, e in enumerate(self._particles() + self._circling()):
            cells = dict.fromkeys(c & 0x3F for c, _ in e['steps'])
            out.append(('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k) for k in cells])))
        return out
