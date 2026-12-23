"""Slow and Haste (animations 35, 42; routine 0x080E921C, its child
0x080E8F3C): a picture of 256 colours on a rotated background grows out of the
target, two particle objects come, and it shrinks back (Slow) or spins faster
(Haste).

The target's reaction is not drawn.  The particles are for a target that is
shown (0x080DD580), which the captured unit is.
"""
from ffta.gfx.spell import Frame, Spell, _at, bg_affine, boxed
from ffta.gfx.spells.numbers import Num

SLOW = 35
SEQUENCE = 0x083983D8               # palette, tiles, the map
ENTRIES = 5
MAP = 0x5800
PICTURE = 0x088F4ED0                # u8 wide, high, anchor x, anchor y
SCALES = 0x08398444                 # s16 BgAffineSet scale of each frame
BLEND = 0x0894D730
SOUNDS = 0x083984BC                 # Slow's, Haste's
PARTICLES = 0x08398414              # two particle objects
# Slow's own colours: (block, row of it, palette bank, palette row)
OWN_COLOURS = ((0x088EA0D8, 1, False, 6), (0x088EA0D8, 1, True, 7),
        (0x088E9C14, 2, True, 8))


class Speed(Spell):
    LIFT = Num(0x080E8FB4, 0x080E909E, 0x080E90F8, 0x080E9194, taken=True)
    GROW = Num(0x080E9044)          # frames before the particles
    HOLD = Num(0x080E9148)          # then before it goes
    TURN = Num(0x080E8FEE, 0x080E90D4, shift=4, most=4080, least=16)
    SPIN = Num(0x080E917A, shift=5, most=8160, least=32)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = SLOW if animation is None else animation
        if animation not in (35, 42):
            raise ValueError('animation %d is not of this routine' % animation)
        self.fast = animation != SLOW
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, ENTRIES)
        if not self.fast:
            for block, row, objects, at in OWN_COLOURS:
                line = self.colour_rows(block)[row]
                pal = self.obj_base if objects else self.bg_base
                pal[at * 16 + 1:at * 16 + 1 + len(line)] = line

    def _matrix(self, scale, angle):
        _, _, ax, ay = _at(self.rom, '<4B', PICTURE)
        return bg_affine((ax, ay), (self.x, self.y - self.LIFT), (scale, scale),
                         angle & 0xFFFF)

    def _scale(self, k):
        return _at(self.rom, '<h', SCALES + 2 * k)[0]

    def _pictures(self):
        """([matrix of each frame from frame 1], frame the particles start)."""
        fast, angle, k = self.fast, 0, 0
        out = [self._matrix(self._scale(0), 0)]
        k, angle = 1, self.TURN * fast
        for t in range(self.GROW):
            if k <= 31:             # the table's last
                out.append(self._matrix(self._scale(k), angle))
                k += 1
                angle += self.TURN * fast
            else:
                out.append(self._matrix(256, 0))
        start, wait, k = len(out), self.HOLD, 31
        for t in range(len(self._alpha()) + 1 - len(out)):
            if wait:
                wait -= 1
            elif fast:
                angle += self.SPIN
            elif k:
                k -= 1
            out.append(self._matrix(self._scale(k), angle))
        return out, start

    def _alpha(self):
        return self.blend_values(BLEND)[1]

    def _particles(self):
        return [self.object_entry(PARTICLES + 24 * i) for i in range(2)]

    def sounds(self):
        table = _at(self.rom, '<I', SOUNDS + 4 * self.fast)[0]
        return [(1 + t, song) for t, song in self.song_events(table)]

    def frames(self):
        pictures, start = self._pictures()
        particles = self.objects(self._particles(), begin=start)
        control, alpha = self.blend_values(BLEND)
        sounds, picture = self.sounds(), self.affine_screen(MAP)
        last = max(len(alpha), max(particles))
        out = []
        for t in range(last + 2):
            f = Frame()
            f.bg_palette, f.obj_palette = list(self.bg_base), \
                list(self.obj_base)
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            if 1 <= t <= len(alpha):
                f.affine = picture, pictures[t - 1]
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        image = self.affine_map(self.affine_screen(MAP))
        _, _, ax, ay = _at(self.rom, '<4B', PICTURE)
        dots = {(x - ax, y - ay): self.bg_base[c]
                for y, row in enumerate(image)
                for x, c in enumerate(row) if c}
        return [('picture', boxed([dots]))] + [
            ('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k)
                 for k in dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(self._particles())]
