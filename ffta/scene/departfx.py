"""`clip 31` of a scene (routine 0x0811DA64): the unit of the clip's record
flashes as rays turn behind it (task 0x0811D5FC), rises and whitens as it
dissolves among sparks (0x0811D73C, the dissolve 0x080DF31C), and a light
opens over it, cuts it away and bursts (0x0811D8A4).

The dissolve's window and sparks are `clip 21`'s records, the sparks'
pictures partly `clip 32`'s.  Frames count from the `clip` instruction;
`depart.lead` is the loader's.
"""
from ffta.gfx.spell import Frame
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'depart'
CLIPS = (31,)
RAYS_BLEND = 0x0894D6A8             # a blend record spells/ holds
_MODEL = 0x088F1B54                 # the rays' background model
# object resources
_FIRST, _SECOND, _RING = 0x08507F3C, 0x08503B78, 0x084F33FC
_SPARKS, _CUT = 0x0850341C, 0x085012BC
_CUT_SPARKS = 0x08501564
# the dissolve's window and sparks: the loader's entries of their tiles, and
# the colouring record of their row
_PLACES, _ROW = (5, 6), 2
_LIGHT = 0x5800                     # VRAM offset of the light's map

PARTS = (
    parts.cue(31),
    parts.entries(0x083A6EB4 + 12, 9),
    parts.loads(0x083A6E6C, 8),
    parts.colouring(0x083A6E44, 4),
    parts.layout('layout', 0x083A6EAC),
    parts.head('head', 0x088F53DC),
    parts.Grid('map', 0x088F53DC, 'the light, a quarter of it'),
    parts.Model('rays', _MODEL, 2, 'the rays\' pictures'),
    parts.ModelSteps('rays_steps', _MODEL, 'picture and frames of each step '
                     'of the rays'),
    parts.Script('rays_script', 0x0894C9B0, 'the rays\' colours over time'),
    parts.Blend('light', 0x0894DDBC, 'the light\'s weights'),
    parts.particles('rising', 0x083A6F2C, 7),
    parts.particles('first', 0x083A6FD4, 1),
    parts.particles('second', 0x083A6FEC, 1),
    parts.particles('third', 0x083A7004, 7),
    parts.Cells('first_pictures', _FIRST, range(10), 'the pieces of the first '
                'burst\'s and the rising star\'s pictures'),
    parts.Steps('first_steps', _FIRST, (0, 1), 'their pictures and frames'),
    parts.Cells('second_pictures', _SECOND, range(30), 'the pieces of the '
                'second burst\'s pictures'),
    parts.Steps('second_steps', _SECOND, (0,), 'their pictures and frames'),
    parts.Cells('ring_pictures', _RING, range(6), 'the pieces of one object '
                'of the last burst'),
    parts.Steps('ring_steps', _RING, (4,), 'its pictures and frames'),
    parts.songs(0x083A70AC, 4),
)


class Light(parts.Played):
    """The clip on the unit at (x, y) of the screen; `times` its frames."""

    def __init__(self, found, loaded, shared, times, n, rom, x=120, y=96,
                 palette=None):
        self.loaded_data, self.shared, self.times, self.n = \
            loaded, shared, times, n
        self.image = rom
        super().__init__(found, x, y, palette)

    def load(self):
        tiles, colours = self.loaded_data
        parts.load_valued(self, tiles)
        self.load_colours(colours)
        (base, row), = self.found['layout']
        self.layer(_LIGHT, self.found['map'], self.found['head'][0], base, row)
        for resource, name in ((_FIRST, 'first'), (_SECOND, 'second'),
                               (_RING, 'ring')):
            self.use_cells(resource, self.found[name + '_pictures'])
        arrival, rays = self.shared['arrival'], self.shared['rays']
        self.use_cells(_SPARKS, arrival['pictures'])
        self.use_cells(_CUT, rays['cut_pictures'])
        self.use_cells(_CUT_SPARKS, rays['spark_pictures'])

    def rays_map(self, cell):
        """The 32x32 map of a cell of the rays' model."""
        # its tiles are the loader's first, its row the script's colours
        base = (self.found['entries'][0][4] - 0x06008000) // 32
        row = self.found['rays_script'][0][1] // 16
        lines = [v for c, _, v in self.found['rays'] if c == cell]
        entries = [0x3FF] * 1024
        for r, line in enumerate(lines):
            for c, value in enumerate(line):
                if value != 0x3FF:
                    entries[r * 32 + c] = (value + base + (row << 12)) & 0xFFFF
        return entries

    def bursts(self):
        """{frame: objects}"""
        t, n, found = self.times, self.n, self.found
        x, y = self.x, self.y
        arrival = self.shared['arrival']
        out = {}

        def put(rows, resource, steps, at, begin):
            if rows:
                for k, objects in self.particle_frames(
                        resource, rows, steps, at, begin).items():
                    out.setdefault(k, []).extend(objects)

        sparks = found['rising'][:-1]
        put(sparks, _SPARKS, arrival['steps'], (x, y), t['go'])
        put(found['rising'][-1:], _FIRST, found['first_steps'], (x, y),
            t['go'])
        put(found['first'], _FIRST, found['first_steps'],
            (x, y - n.depart_first_y), t['light'])
        put(found['second'], _SECOND, found['second_steps'],
            (x, y - n.depart_second_y), t['second'])
        third = found['third']
        ring = [row for i, row in enumerate(third) if i == 4]
        put([row for i, row in enumerate(third) if i != 4], _SPARKS,
            arrival['steps'], (x, y - n.depart_second_y), t['third'])
        put(ring, _RING, found['ring_steps'], (x, y - n.depart_second_y),
            t['third'])
        return out

    def pieces(self, which, resource, y):
        """The window (0) or the sparks (1) of the dissolve, from the cut."""
        row = list(self.shared['rays']['cut'][which])
        row[3] = (self.found['entries'][_PLACES[which]][4]
                  - 0x06010000) // 32
        row[4] = self.found['colouring'][_ROW][1]
        steps = self.shared['rays'][('cut', 'spark')[which] + '_steps']
        return self.particle_frames(resource, [tuple(row)], steps,
                                    (self.x, y), self.times['cut'])

    def cut_away(self, k):
        """{(x, y) of the screen} where the window takes the unit away."""
        if not hasattr(self, 'window'):
            self.window = self.pieces(0, _CUT, self.y - self.n.depart_up)
        out = set()
        for a0, a1, a2 in self.window.get(k, ()):
            x, y = a1 & 0x1FF, a0 & 0xFF
            x, y = x - 512 * (x >= 256), y - 256 * (y >= 160)
            out.update((i, j) for i, j, _ in
                       self._object_pixels(a0, a1, a2 & 0x3FF, x, y))
        return out

    def risen(self, k):
        """(pixels up, share of the way to white, cut, shadow rows) of the
        unit while it is drawn by the clip, or None."""
        t, n = self.times, self.n
        if not t['go'] <= k < t['cut'] + n.beam_copy:
            return None
        since = k - t['go']
        up = min(since * n.depart_up // n.depart_rise, n.depart_up)
        steps = 15              # of the palette's way, as the game moves it
        step = min(since * steps // n.depart_whiten, steps)
        light = n.depart_white * step / (16 * steps)
        i = since * 5 // n.depart_rise
        shadow = (n.shadow_rows if not i else
                  getattr(n, 'depart_shadow%d' % i) if i < 5 else None)
        return up, light, self.cut_away(k), shadow

    def frames(self, length):
        t, found = self.times, self.found
        rays_cells = [c for _, c, held in found['rays_steps']
                      for _ in range(held)]
        maps = {c: self.rays_map(c) for c in set(rays_cells)}
        control, weights = self.weights_at(RAYS_BLEND)
        light_control, light = self.weights(found['light'])
        flash = self.shared['rays']['flash']
        changes = {}
        # the scripts run a frame before the map they colour shows
        for script, start in ((found['rays_script'], t['rays'] - 1),
                              (flash, t['rays'] - 1),
                              (flash, t['second'] - 1)):
            for k, made in self.palette_frames(script).items():
                changes.setdefault(start + k, []).extend(made)
        lit = self.screen_map(_LIGHT)
        anchor = found['head'][0][2:4]
        objects = self.bursts()
        sparks = self.pieces(1, _CUT_SPARKS, self.y - self.n.depart_up)
        colours, out = list(self.bg_base), []
        for k in range(length):
            f = Frame()
            for first, new, _ in changes.get(k, ()):
                colours[first:first + len(new)] = new
            f.bg_palette = list(colours)
            f.obj_palette = list(self.obj_base)
            i = k - t['rays']
            if 0 <= i < len(rays_cells):
                f.bg_map = maps[rays_cells[i]]
                f.blend = (control & ~0x3F | 0x08, weights[0])
            elif 0 <= k - t['light'] < len(light):
                f.bg_map = lit
                f.scroll = (anchor[0] - self.x,
                            anchor[1] - (self.y - self.n.depart_map_y))
                f.blend = (light_control, light[k - t['light']])
            f.objects = objects.get(k, []) + sparks.get(k, [])
            out.append(f)
        return out

    def weights_at(self, address):
        """(BLDCNT, [BLDALPHA]) of a blend record of the effects' image."""
        rom, self.rom = self.rom, self.image
        made = self.blend_values(address)
        self.rom = rom
        return made


class Show:
    def __init__(self, found, loaded, shared, rom, n):
        self.found, self.loaded, self.shared, self.rom, self.n = \
            found, loaded, shared, rom, n
        (_, first, _, _), = found['cue']
        self.actors = (first,)
        rays = n.depart_lead
        turning = sum(held for _, _, held in found['rays_steps'])
        go = rays + turning + n.depart_copy + n.depart_wait
        light = go + n.depart_rise + n.depart_light
        first_burst = self._length('first', 'first_steps')
        second = light + first_burst + n.depart_turn
        third = second + self._length('second', 'second_steps') \
            + n.depart_turn
        self.times = dict(rays=rays, go=go, light=light, second=second,
                          cut=second + 1, third=third)
        self.length = n.clip[31]
        songs = found['sounds']
        self.sounds = [(start + tick, song) for start, (tick, song) in
                       zip((rays, go, light, second), songs)]
        self.sounds += [(self.times['cut'] + t, s)
                        for t, s in shared['rays']['dissolve_sound']]

    def _length(self, rows, steps):
        sequence = self.found[rows][0][0]
        return sum(f for s, _, _, f in self.found[steps] if s == sequence)

    def player(self, x=120, y=96, palette=None):
        light = Light(self.found, self.loaded, self.shared, self.times,
                      self.n, self.rom, x, y, palette or [0] * 256)
        return light, light.frames(self.length)

    def tint(self, k):
        """(level, of, much, own, towards) of the unit's flash, or None."""
        i = k - self.times['rays']
        level = i if i <= 6 else min(6, 16 - i)
        return (level, 6, *self.n.depart_tint) if level > 0 else None

    def act(self, stage, units, k):
        if k == self.times['go']:       # the clip draws it from here
            units[0].hidden = True


def of(data, n):
    found = effectfiles.load(data, NAME)
    arrival = found and effectfiles.load(data, 'arrival')
    rays = arrival and effectfiles.load(data, 'rays')
    rom = rays and data.effect_image()
    if not rom:
        return None
    shared = dict(arrival=arrival, rays=rays)
    return Show(found, parts.spell_data(data, found), shared, rom,
                numbers.of(data))
