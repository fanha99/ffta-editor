"""Life, Full-Life, Revive (6, 7, 102): routine 0x080E41E4.  A light comes
down on the target on BG2, two objects circle it, and a glow on BG3 bursts."""
from ffta.gfx.spell import BLANK, Frame, Spell, _at, boxed
from ffta.gfx.spells.numbers import Num

SEQUENCES = 0x08396A24          # u32 per variant; Revive takes Life's
LOADED = 0x08396A2C             # u8 entries
PARTICLES, COUNTS = 0x08396A90, 0x08396A98
DELAYS = 0x08396A9A             # u8 before the last script, per kind
SOUNDS = 0x08396AFC             # u32: two sound definitions
LIGHT = 0x088ED538, 0x3E3, 6    # model, base, row
GLOW = 0x3DA, 6, 24, 32         # first tile, row, anchor
OBJECTS = 0x084F6130, 0x39F, 6  # resource, tile, palette
EXTRA = 0x088EA7F0              # Revive's object colours
BLEND = 0x0894D69C
SCRIPTS = 0x08948D48, 0x08948D70, 0x0894A458, 0x0894ABA0


def _line(start, target, steps):
    """The positions of the game's line stepper (0x080076A0)."""
    value, wide, total, half = start, abs(target - start), 0, steps >> 1
    out = [value]
    for _ in range(steps):
        total += wide
        while total >= steps:
            value += 1
            total -= steps
        if half > 0 and total >= half:
            total -= steps
            value += 1
        out.append(value)
    return out


class Life(Spell):
    # steps of the way down, frames of it used; above the target: from, to
    FALL = Num(0x080E4324, what='steps of the way down')
    COUNTDOWN = Num(0x080E43F0, what='frames of the way down')
    RISE = (Num(0x080E4320, taken=True, what='light from, pixels above'),
            Num(0x080E4322, taken=True, what='light to, pixels above'))

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = 6 if animation is None else animation
        if animation not in (6, 7, 102):
            raise ValueError('animation %d is not of this routine' % animation)
        self.kind = 2 if animation == 102 else animation - 6
        self.v = 0 if self.kind == 2 else self.kind
        super().__init__(rom, x, y, palette)

    def load(self):
        entry = _at(self.rom, '<I', SEQUENCES + 4 * self.v)[0]
        count = _at(self.rom, '<B', LOADED + self.v)[0]
        self.load_sequence(entry, 7 if self.kind == 2 else count)
        if self.kind == 2:                  # object rows 6 and 7
            line = self.colour_rows(EXTRA)[5]
            for row in (6, 7):
                self.obj_base[row * 16 + 1:row * 16 + 1 + len(line)] = line

    def _light(self):
        model, base, row = LIGHT
        return self.steps(model + _at(self.rom, '<H', model + 2)[0])

    def _cell(self, k):
        model, base, row = LIGHT
        return self.map_cell(model, k, base, row)

    def _glow(self):
        """(32x32 map, anchor x, anchor y): a 3x3 quarter mirrored."""
        first, row, ax, ay = GLOW
        entries = [BLANK] * 1024
        for r in range(6):
            for c in range(6):
                tile = first + min(r, 5 - r) * 3 + min(c, 5 - c)
                entries[r * 32 + c] = (tile | row << 12 | (c > 2) << 10
                                       | (r > 2) << 11)
        return entries, ax, ay

    def _particles(self):
        table = _at(self.rom, '<I', PARTICLES + 4 * self.v)[0]
        count = _at(self.rom, '<B', COUNTS + self.v)[0]
        return [self.object_entry(table + 24 * i) for i in range(count)]

    def _circling(self):
        resource, base, palette = OBJECTS
        rel = _at(self.rom, '<H', resource + 2)[0]
        return [dict(resource=resource, x=0, y=0, base=base, palette=palette,
                     priority=2, start=0, window=False,
                     steps=self.steps(resource + rel, k)) for k in (2, 3)]

    def sounds(self):
        at = _at(self.rom, '<I', SOUNDS + 4 * self.v)[0]
        return [self.song_events(at + 8 * i)[0] for i in range(2)]

    def frames(self):
        called = 1 + self.COUNTDOWN              # particles and objects start
        first = self.scripts([(SCRIPTS[0], 0)])
        burst = max(first) + 1              # the light goes, the glow comes
        second = self.scripts([(SCRIPTS[2 if self.kind == 2 else 1],
                                burst - 1)])
        delay = _at(self.rom, '<B', DELAYS + self.kind)[0]
        third = self.scripts([(SCRIPTS[3], called - 1 + delay)])
        particles = self.objects(self._particles(), begin=called)
        for t, line in self.objects(self._circling(), begin=called).items():
            particles[t] = particles.get(t, []) + line
        sounds = self.sounds()
        control, alpha = self.blend_values(BLEND)
        loop = [c for c, n in self._light() for _ in range(n)]
        height = _line(self.y - self.RISE[0], self.y - self.RISE[1], self.FALL)
        glow, gx, gy = self._glow()
        scripts = (first, second, third)
        last = max(max(particles), *(max(s) for s in scripts))
        bg, add, out = list(self.bg_base), (0, 0, 0), []
        for t in range(last + 2):
            f = Frame()
            for script in scripts:
                for start, colours, change in script.get(t, ()):
                    bg[start:start + len(colours)] = colours
                    add = change or add
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            f.flash = add
            f.blend = 0x3B4C, alpha[-1]     # the routine's own targets
            if 0 < t < burst:
                f.bg_map, ax, ay = self._cell(loop[(t - 1) % len(loop)])
                y = height[min(t - 1, self.COUNTDOWN)]
                f.scroll = (ax - self.x) & 511, (ay - y) & 511
            elif burst <= t <= max(last, burst):
                f.bg_map, f.layer = glow, 3
                f.scroll = (gx - self.x) & 511, (gy - self.y) & 511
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
