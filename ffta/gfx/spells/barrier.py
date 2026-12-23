"""Barrier (13): routine 0x080E56B0.  A burst on BG2 rises for two seconds,
then a second, on BG3, takes its place while its colours roll."""
from ffta.gfx.spell import Frame, Spell, _at, _ramp, boxed
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x08396FF4
RISING, HELD = (0x088EE8B0, 0x3B4, 7), (0x088ED5BC, 0x39B, 6)  # model, base, row
BLENDS = 0x0894D7F0, 0x0894D69C
PARTICLES = 0x08397030, 2, 0x08397060, 1        # table, count of each stage
SCRIPTS = 0x08949374, 0x08949F18                # roll of the burst, map flash
SOUNDS = 0x08397078                             # three of one event


class Barrier(Spell):
    RISE = Num(0x080E57B6, taken=True, what='rise, pixels')
    FRAMES = Num(0x080E57BC, what='rise, frames')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, 13):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, 5)

    def _steps(self, model):
        return self.steps(model + _at(self.rom, '<H', model + 2)[0])

    def _table(self, at, count):
        return [self.object_entry(at + 24 * i) for i in range(count)]

    def sounds(self):
        return [self.song_events(SOUNDS + 8 * i)[0] for i in range(3)]

    def frames(self):
        loop = [c for c, n in self._steps(RISING[0]) for _ in range(n)]
        held = 2 + self.FRAMES                     # the second stage starts
        roll = self.scripts([(SCRIPTS[0], held - 1)])
        flash = self.scripts([(SCRIPTS[1], held - 1)])
        gone = max(roll)                        # its burst is taken down
        particles = self.objects(self._table(*PARTICLES[:2]))
        later = self.objects(self._table(*PARTICLES[2:]), begin=held)
        for t, line in later.items():           # after the first's in OAM
            particles[t] = particles.get(t, []) + line
        sounds = self.sounds()
        control, alpha = self.blend_values(BLENDS[0])
        second, weights = self.blend_values(BLENDS[1])
        height = [self.y] + _ramp(self.y, self.y - self.RISE, self.FRAMES)
        cell = self.steps(HELD[0] + _at(self.rom, '<H', HELD[0] + 2)[0])[0][0]
        bg, add, out = list(self.bg_base), (0, 0, 0), []
        for t in range(max(gone, max(particles), max(flash)) + 2):
            f = Frame()
            for script in (roll, flash):
                for first, colours, change in script.get(t, ()):
                    bg[first:first + len(colours)] = colours
                    add = change or add
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            f.flash = add
            shown = None
            if t < held:
                f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
                if t:
                    shown = RISING, loop[(t - 1) % len(loop)]
                    y = height[min(t - 1, self.FRAMES)]
            else:
                f.blend = 0x3B48, weights[-1]   # the routine's own targets
                if t < gone:
                    shown, y, f.layer = (HELD, cell), self.y - 8, 3
            if shown:
                (model, base, row), k = shown
                f.bg_map, ax, ay = self.map_cell(model, k, base, row)
                f.scroll = (ax - self.x) & 511, (ay - y) & 511
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        dots = []
        for model, base, row in (RISING, HELD):
            cells = dict.fromkeys(c & 0x3F for c, _ in self._steps(model))
            dots += [self.map_dots(self.map_cell(model, k, base, row))
                     for k in cells]
        out = [('burst', boxed(dots))]
        tables = self._table(*PARTICLES[:2]) + self._table(*PARTICLES[2:])
        for i, e in enumerate(tables):
            cells = dict.fromkeys(c & 0x3F for c, _ in e['steps'])
            out.append(('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k) for k in cells])))
        return out
