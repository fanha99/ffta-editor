"""`clip 10` and `11` of a scene (effects 372 and 373, routine 0x0811BB08): a
round window opens on a picture, the unit of the clip's record comes down in
it, the window closes and the unit stands on the map.

The window is WIN0, a circle that lets BG2 through; BG2 is the picture, its
lines waved up and down.  The unit inside is a picture of its own on BG3,
added over everything while it comes, solid at the end; a palette script
changes its colours.  When the window is shut the map's unit is shown under it
and BG3 fades away.

Frames of `t` count from the first blend step on the screen, `descent.lead`
after the `clip` instruction.
"""
from ffta.gfx.spell import _ramp
from ffta.scene import effectfiles, numbers, portalfx
from ffta.scene import effectparts as parts

NAME = 'descent'
CLIPS = (10, 11)
_PICTURE = 0x5800                   # VRAM offset of the picture's map
_MIRRORED = (10,)                   # the routine flips the unit of effect 372

PARTS = (
    effectfiles.Table('cue', 0x083A8194 + 4 * 9,
                      (('kind', 'B'), ('first', 'B'), ('second', 'B'),
                       ('other', 'B')), 2,
                      'the units of the records of clip 10, 11'),
    parts.loads(0x083A6B3C, 3),
    parts.colouring(0x083A6B24, 2),
    parts.entries(0x083A6B70, 2),
    parts.entries(0x083A6BA0, 2, 'entries_2'),
    parts.layout('layout', 0x083A6B54),
    parts.head('head', 0x088F65D4),
    parts.Grid('map', 0x088F65D4, 'clip 10: the picture'),
    parts.layout('layout_2', 0x083A6B5C),
    parts.head('head_2', 0x088F6620),
    parts.Grid('map_2', 0x088F6620, 'clip 11: the picture'),
    parts.Model('unit', 0x088F1B34, 1, 'the unit in the window'),
    effectfiles.Table('unit_anchor', 0x088F1B3C, (('x', 'B'), ('y', 'B')), 1,
                      'the point of that picture which is the unit\'s '
                      'position'),
    effectfiles.Table('points', 0x08149F94, (('x', 'h'), ('y', 'h')), 2,
                      'clip 10, 11: the middle of the window on the map'),
    effectfiles.Table('dx', 0x08149F9C, (('dx', 'h'),), 2,
                      'and the unit\'s way from there, across'),
    effectfiles.Table('dy', 0x08149FA0, (('dy', 'h'),), 2, 'and down'),
    parts.Blend('blend', 0x0894DD98, 'the unit\'s weights while the window is '
                'up'),
    parts.Blend('leave', 0x083A6BC8, 'and as it fades off the map\'s unit'),
    parts.Script('script', 0x0894C850, 'what the unit\'s colours do'),
    effectfiles.Table('wave', 0x083A6BC4,
                      (('frame_step', 'B'), ('line_step', 'B'),
                       ('amplitude', 'B'), ('phase', 'B')), 1,
                      'the up and down of the picture\'s lines'),
    parts.songs(0x083A6BD4, 1),
)


def _offset(sine, amplitude):
    """A line's offset (0x080D8E00); other amplitudes move none."""
    if amplitude == 12:
        return (sine >> 5) + (sine >> 6)
    return sine >> {1: 8, 2: 7}[amplitude] if amplitude in (1, 2) else 0


class Window(parts.Played):
    """The layers of one `clip`: `way` 0 for clip 10, 1 for 11."""

    def __init__(self, show):
        self.show = show
        super().__init__(show.found)

    def load(self):
        found, way = self.found, self.show.way
        tail = ('', '_2')[way]
        picture = self.show.tiles[1 + way]
        for pixels, (_, _, size, _, dest) in zip(
                (self.show.tiles[0], picture), found['entries' + tail]):
            data = bytes(a | b << 4 for a, b in
                         zip(pixels[::2], pixels[1::2]))[:size]
            self.vram[dest - 0x06000000:dest - 0x06000000 + size] = data
        self.load_colours(self.show.colours)
        (base, row), = found['layout' + tail]
        self.layer(_PICTURE, found['map' + tail], found['head' + tail][0],
                   base, row)
        self.picture = {(x, y): c for x, y, c in
                        self._map_pixels(self.screen_map(_PICTURE))}
        self.unit = self._unit()
        self.changes = self.palette_frames(found['script'])

    def _unit(self):
        """{(x, y) from the unit's position: colour number} of its picture."""
        rows = [line for _, _, line in self.found['unit']]
        first = (self.found['entries'][0][4] - 0x06008000) // 32
        row = self.found['colouring'][1][1]
        entries = [0x3FF] * 1024
        for j, line in enumerate(rows):
            for i, value in enumerate(line):
                if value != 0x3FF:
                    entries[32 * j + i] = (first + value) | row << 12
        (ax, ay), = self.found['unit_anchor']
        out = {}
        for x, y, colour in self._map_pixels(entries):
            if self.show.clip in _MIRRORED:
                out[ax - 1 - x, y - ay] = colour
            else:
                out[x - ax, y - ay] = colour
        return out

    def compose(self, frame, under):
        """`under` (rows of (r, g, b)) with the window and the unit, as RGB
        bytes."""
        if frame is None:
            return None
        hole, (hofs, vofs), wave, (ux, uy), colours, (eva, evb) = frame
        out = [[tuple(c >> 3 for c in rgb) for rgb in line] for line in under]
        for y, (left, right) in hole.items():
            line = (y + vofs + wave[y]) & 255
            for x in range(left, right):
                colour = self.picture.get(((x + hofs) & 255, line))
                if colour is not None:
                    value = colours[colour]
                    out[y][x] = tuple(value >> at & 31 for at in (0, 5, 10))
        for (dx, dy), colour in self.unit.items():
            x, y = ux + dx, uy + dy
            if 0 <= x < 240 and 0 <= y < 160:
                value = colours[colour]
                out[y][x] = tuple(
                    min(31, ((value >> at & 31) * eva + b * evb) >> 4)
                    for at, b in zip((0, 5, 10), out[y][x]))
        return bytes(c << 3 for line in out for rgb in line for c in rgb)


class Show:
    def __init__(self, found, tiles, colours, n, sines=None, clip=10):
        self.found, self.tiles, self.colours = found, tiles, colours
        self.n, self.sines, self.clip = n, sines, clip
        self.way = CLIPS.index(clip)
        self.actors = (found['cue'][self.way][1],)
        self.sounds = [(n.descent_lead + tick, song)
                       for tick, song in found['sounds']]
        self.blend = parts.weighted(found['blend'])[1]
        self.leave = parts.weighted(found['leave'])[1]
        # the window is shut and the blend has run: the map's unit shows
        self.exit = max(len(self.blend),
                        n.descent_wait + n.descent_fall + n.descent_grow)
        self.length = n.descent_lead + self.exit + len(self.leave) + 1
        self.at = 120, 80

    def start(self, stage, units):
        """The show of this scene: the window's place on its screen."""
        out = Show(self.found, self.tiles, self.colours, self.n, self.sines,
                   self.clip)
        x, y = self.found['points'][self.way]
        out.at = x - stage.camera[0], y - stage.camera[1]
        return out

    def radius(self, t):
        """The window's radius on frame t."""
        peak, grow = self.n.descent_radius, self.n.descent_grow
        close = t - self.n.descent_wait - self.n.descent_fall
        if close >= 0:
            return _ramp(peak, 0, grow)[min(close, grow - 1)]
        return _ramp(0, peak, grow)[min(t, grow) - 1] if t > 0 else 0

    def place(self, t):
        """Where on the screen the unit's position is on frame t."""
        x, y = self.at
        (dx,), (dy,) = self.found['dx'][self.way], self.found['dy'][self.way]
        start = x, y + self.n.descent_below
        step = min(t - self.n.descent_wait, self.n.descent_fall - 1)
        if step < 0:
            return start
        return tuple(_ramp(a, a + d, self.n.descent_fall)[step] if d else a
                     for a, d in zip(start, (dx, dy)))

    def player(self, x=120, y=96, palette=None):
        window = Window(self)
        (frame_step, line_step, amplitude, phase), = self.found['wave']
        (_, _, mx, my, _, _), = self.found['head' + ('', '_2')[self.way]]
        colours = list(window.bg_base)
        frames = [None] * self.n.descent_lead
        changed = 0
        for t in range(self.exit + len(self.leave)):
            # the script began with the task, a frame before the blend
            for j in range(changed, t + 2):
                for first, values, _ in window.changes.get(j, ()):
                    colours[first:first + len(values)] = values
            changed = t + 2
            sx, sy = self.at
            up = t < self.exit
            hole = portalfx.circle(sx, sy, self.radius(t)) \
                if up and self.radius(t) else {}
            # it moves from the frame after the lines are set up
            angle = phase + frame_step * (t - 1)
            wave = [_offset(self.sines[(angle + line_step * line) & 255],
                            amplitude) for line in range(160)]
            value = self.blend[t] if up else self.leave[t - self.exit]
            frames.append((hole, (mx - sx, my - sy), wave,
                           self.place(t), list(colours),
                           (value & 31, value >> 8 & 31)))
        return window, frames

    def act(self, stage, units, k):
        if k == self.n.descent_lead + self.exit:
            units[0].hidden = False


def of(data, n):
    """The Show of `clip n`."""
    found = effectfiles.load(data, NAME)
    if not found:
        return None
    tiles = [effectfiles.spell_tiles(data, block)
             for block, _ in found['loads']]
    colours = [effectfiles.spell_colours(data, block)[first:first + rows]
               for block, _, _, first, rows in found['colouring']]
    return Show(found, tiles, colours, numbers.of(data), data.sines(), n)
