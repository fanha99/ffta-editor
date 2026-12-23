"""Holy (12): routine 0x080E54C8.  Twelve orbs, scaled sprites, close on the
target (0x080E4EB0); then a pillar of light on BG2, its 40 lines shown four
screen lines each (0x080E5310)."""
from ffta.gfx.spell import Frame, Spell, _at, _ramp, boxed
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x08396DDC, 5
ORB = 0x084FAB20, 0x3FB, 7          # resource, tile, palette
SCALES = 0x08396E78                 # u16 matrix value per step
SINES = 0x08149568                  # s16 per 1/256 turn; the cosine is +64
ORB_SOUND, PILLAR_SOUND = 0x08396FA4, 0x08396FAC
ORB_SCRIPT, PILLAR_SCRIPT = 0x0894ADAC, 0x08949498
BEAM = 0x088ED968, 0x31B, 6         # model, base, row
RINGS = 0x08396E18, 4               # particle objects
STRETCH = 0x08396F68                # screen lines of each line of the map
BLEND = 0x0894D69C


def _path(start, target, duration, count):
    """A ramp's value before each of `count` steps."""
    values = [start] + _ramp(start, target, duration)
    return [values[min(k, duration)] for k in range(count)]


class Holy(Spell):
    # frames of the first part, then what its five ramps end on
    ORBS = Num(0x080E4EE0, 0x080E4EEA, 0x080E4F06, 0x080E4F14,
               0x080E4F22, what='frames of the orbs')
    RADIUS = Num(0x080E4EE6, what='orbs radius at first')
    TURNING = Num(0x080E4EF8, what='frames of one turn of the orbs')
    CENTRE = Num(0x080E4F04, what='orbs centre, screen y')
    STEP = Num(0x080E4F12, what='orbs last size step')
    SPIN = Num(0x080E4F20, what='orbs spin, 1/256 turns')

    @property
    def PILLAR(self):           # the second part's first frame
        return self.ORBS + 1

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, 12):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(*SEQUENCE)

    def _turn(self, table, angle):
        return _at(self.rom, '<h', SINES + 2 * (angle % 256 + table))[0]

    def _orbit(self, radius, height, angle, y, side):
        """[(x, y)] of two opposite orbs; `side` 1 or -1 is the way the
        first is tilted on the right of the centre."""
        dx = self._turn(64, angle) * radius >> 8
        dy = self._turn(0, angle) * radius >> 9
        ratio = (abs(dx) << 16) // abs(radius) if radius else 0
        tilt = height * (ratio if radius > 0 else -ratio) >> 16
        if dx * side < 0:
            tilt = -tilt
        return (120 + dx, y + dy + tilt), (120 - dx, y - dy - tilt)

    def _orbs(self):
        """[(matrix value, [(x, y)] of the twelve)] of each frame of the part,
        the upper and lower ones in turn as OAM holds them."""
        frames = self.ORBS
        radius = _path(self.RADIUS, 0, frames, frames)
        turn = _path(0, 255, self.TURNING, self.TURNING)
        centre = _path(0, self.CENTRE, frames, frames)
        step = _path(0, self.STEP, frames, frames)
        spin = _path(0, self.SPIN, frames, frames)
        out = []
        for k in range(frames):
            r = radius[k] * self._turn(64, spin[k]) >> 8
            h = radius[k] * self._turn(0, spin[k]) >> 8
            upper, lower = [None] * 6, [None] * 6
            for i in range(3):
                angle = (turn[k % self.TURNING] + 0x2A * i) % 256
                upper[i], upper[i + 3] = self._orbit(r, h, angle, centre[k], 1)
                lower[i], lower[i + 3] = self._orbit(r, h, 0xEA - angle,
                                                     centre[k], -1)
            if not spin[k] & 0x3F:          # the lower ones are put away
                lower = [(x, 0xB0) for x, _ in lower]
            places = [p for pair in zip(upper, lower) for p in pair]
            out.append((_at(self.rom, '<H', SCALES + 2 * step[k])[0], places))
        return out

    def _orb(self, x, y):
        """Its OAM entry: affine, in a box of twice its size."""
        resource, base, palette = ORB
        a0, a1, n, px, py = self.object_cell(resource, 0)[0]
        x, y = x + self.x - 120 + 2 * px, y + self.y - 96 + 2 * py
        return ((a0 & 0xFF00) | 0x300 | y & 0xFF, (a1 & 0xC000) | x & 0x1FF,
                (base + n) & 0x3FF | palette << 12)

    def _rings(self):
        table, count = RINGS
        return [self.object_entry(table + 24 * i) for i in range(count)]

    def _beam_steps(self):
        model = BEAM[0]
        return self.steps(model + _at(self.rom, '<H', model + 2)[0])

    def _cell(self, k):
        model, base, row = BEAM
        return self.map_cell(model, k, base, row)

    def sounds(self):
        return ([(1, self.song_events(ORB_SOUND)[0][1])]
                + [(self.PILLAR, self.song_events(PILLAR_SOUND)[0][1])])

    def frames(self):
        orbs = self._orbs()
        beam = [c for c, n in self._beam_steps() for _ in range(n)]
        rings = self.objects(self._rings(), begin=self.PILLAR)
        first = self.scripts([(ORB_SCRIPT, None)])
        second = {t + self.PILLAR - 1: line for t, line in
                  self.scripts([(PILLAR_SCRIPT, None)]).items()}
        sounds = self.sounds()
        alpha = self.blend_values(BLEND)[1]
        stretch = _at(self.rom, '<B', STRETCH)[0]
        last = max(self.PILLAR + len(beam), max(rings), max(first), max(second))
        bg, add, out = list(self.bg_base), (0, 0, 0), []
        for t in range(last + 2):
            f = Frame()
            for script in (first, second):
                for start, colours, change in script.get(t, ()):
                    bg[start:start + len(colours)] = colours
                    add = change or add
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            f.flash = add
            f.blend = 0x3B44, alpha[-1]
            if self.PILLAR <= t < self.PILLAR + len(beam):
                f.bg_map = self._cell(beam[t - self.PILLAR])[0]
                f.scroll = (120 - self.x) & 511, 0
                f.stretch = stretch
            if 0 < t <= self.ORBS:
                scale, places = orbs[t - 1]
                f.objects = [self._orb(*p) for p in places]
                f.matrix = scale, 0, 0, scale
            f.objects = f.objects + rings.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        cells = dict.fromkeys(c & 0x3F for c, _ in self._beam_steps())
        out = [('burst', boxed([self.map_dots(self._cell(k)) for k in cells]))]
        resource, base, palette = ORB
        orb = dict(resource=resource, base=base, palette=palette)
        out.append(('particles 1', boxed([self.object_dots(orb, 0)])))
        for i, e in enumerate(self._rings()):
            cells = dict.fromkeys(c & 0x3F for c, _ in e['steps'])
            out.append(('particles %d' % (i + 2), boxed(
                [self.object_dots(e, k) for k in cells])))
        return out
