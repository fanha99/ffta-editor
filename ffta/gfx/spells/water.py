"""Water (16): routine 0x080E6590, its child 0x080E61E4.  A ball of water
fills from the bottom: two backgrounds of one colour each, cut out by the two
windows line by line.  BG3 is the body, BG2 the surface, an ellipse."""
from ffta.gfx.spell import Frame, Spell, _at, _ramp, boxed
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x0839735C               # palettes, tiles, then the two maps
LOADED = 4
MAPS = 5, 4                         # entries of the body's and surface's maps
ROWS = (0x088EA2CC, 6), (0x088E9C70, 7)
DROPS = 0x083973A4                  # a particle object
BLEND = 0x0894D7A8
SCRIPT = 0x08949538
SOUND = 0x083973D0
SPANS = 0x0894DF50                  # u16 count, {u8 first, past last} a line


def _ellipse(x, y, wide, high):
    """{line: (start, end)} the game's window ellipse writes, wide > high."""
    size, xs, ys = wide << 4, 0x100, (wide * wide << 8) // (high * high)
    width, offset, out = wide, 0, {}
    down = -32 * size + xs + 2 * ys
    across = -64 * size + 2 * xs + ys
    while width > 0:
        line = max(x - width, 0), min(x + width + 1, 240)
        out[y + offset] = out[y - offset] = line
        if down < 0:
            offset += 1
            change = (ys << 2) * offset
            down += change + 2 * ys
            across += change
        elif across >= 0:
            width -= 1
            change = xs * width << 2
            down -= change
            across -= change - 2 * xs
        else:
            width -= 1
            offset += 1
            change = (ys * offset - xs * width) << 1
            down += (change + ys) << 1
            across += (change + xs) << 1
    return out


class Water(Spell):
    FILL = Num(0x080E630A, what='frames the ball takes to fill')
    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, 16):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)
        self.before = list(palette or [0] * 256)

    def load(self):
        self.load_sequence(SEQUENCE, LOADED)
        for block, row in ROWS:
            self.load_palette(block, self.bg_base, row * 16 + 1)

    def _map(self, entry):
        """A map of the sequence: one tile all over."""
        source = _at(self.rom, '<I', SEQUENCE + 12 * entry + 4)[0]
        value = _at(self.rom, '<I', source + 4)[0]
        return [(value & 0xFFFF) + (value >> 16 << 12)] * 1024

    def _spans(self):
        """[(first, past last)] of each line of the ball, from its left."""
        count = _at(self.rom, '<H', SPANS)[0]
        return [_at(self.rom, '<2B', SPANS + 2 + 2 * i)
                for i in range(count)]

    def _water(self, line, ripple=None):
        """(body, surface) pixels with the ball full down from `line`, the
        surface drawn at line `ripple`."""
        spans, left, top = self._spans(), self.x - 20, self.y - 32
        surface = set()
        if ripple is not None:
            first, last = spans[ripple]
            wide = (last - first) >> 1
            high = (wide >> 2) + (wide >> 3)
            if wide and high:
                for y, (a, b) in _ellipse(self.x, top + ripple + 1,
                                          wide, high).items():
                    if top <= y < top + len(spans) and 0 <= y < 160:
                        surface.update(range(y * 240 + a, y * 240 + b))
        body = {(top + i) * 240 + x
                for i in range(line, len(spans)) if 0 <= top + i < 160
                for x in range(max(left + spans[i][0], 0),
                               min(left + spans[i][1], 240))}
        return body - surface, surface

    def _drops(self):
        return [self.object_entry(DROPS)]

    def sounds(self):
        return self.song_events(SOUND)

    def frames(self):
        count = len(self._spans())
        lines = _ramp(count, 0, self.FILL)
        drops = self.objects(self._drops())
        scripts = self.scripts([(SCRIPT, None)])
        control, alpha = self.blend_values(BLEND)
        sounds = self.sounds()
        body_map, surface_map = map(self._map, MAPS)
        last = max(len(alpha) + 1, max(drops), max(scripts))
        bg, out = list(self.bg_base), []
        for t in range(last + 2):
            f = Frame()
            for first, colours, _ in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            if not t:               # the child loads its rows afterwards
                f.bg_palette = list(self.before)
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            if 1 < t <= len(alpha):
                k = t - 2
                # the last step fills the ball and draws no new surface
                ripple = lines[min(k, self.FILL - 2)] if k < self.FILL else None
                body, surface = self._water(lines[min(k, self.FILL - 1)], ripple)
                f.windows = [(body_map, body)]
                if surface:
                    f.windows.append((surface_map, surface))
            f.objects = drops.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        half_way = len(self._spans()) // 2
        body, surface = self._water(half_way, half_way)
        full = self._water(0)[0]

        def dots(pixels, entries):
            colour = self.bg_base[next(self._map_pixels(entries))[2]]
            return {(p % 240 - self.x, p // 240 - self.y): colour
                    for p in pixels}

        body_map, surface_map = map(self._map, MAPS)
        half = dots(body, body_map)
        half.update(dots(surface, surface_map))
        out = [('burst', boxed([half, dots(full, body_map)]))]
        drops = self._drops()[0]
        cells = dict.fromkeys(c & 0x3F for c, _ in drops['steps'])
        out.append(('particles 1', boxed(
            [self.object_dots(drops, k) for k in cells])))
        return out
