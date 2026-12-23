"""`clip 20` of a scene (effect 382, routine 0x0811C860 as `clip 19`'s): rays
out of the unit of the clip's record, then a light closes over it (task
0x0811C50C) and under it the unit takes another sprite set, whose pictures
play out.

The unit first strikes a pose, which stands at its first event while the rays
are up and at its second until the light begins.

`clip 21` has rays of other colours; then the unit dissolves as under
`clip 19` (ffta.scene.beamfx's measured times) while eight things circle out
(task 0x0811C6B0), the camera moves, and they close in again.

Frames count from the `clip` instruction; `rays.lead` is the loader's.
"""
from ffta.gfx.spell import Frame, _ramp
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'rays'
CLIPS = (20, 21)
ANIMATION = 22              # the game's action 0x58, 4 each
RAYS, LIGHT = 0x5800, 0x5000            # VRAM offsets of the two maps
# object resources of `clip 21`: the window that cuts, the sparks, the things
_CUT, _SPARKS, _ORBIT = 0x085012BC, 0x08501564, 0x08507EE8
ORBITS = 8

PARTS = (
    effectfiles.Table('cue', 0x083A8194 + 4 * 19,
                      (('kind', 'B'), ('first', 'B'), ('second', 'B'),
                       ('other', 'B')), 2,
                      'the units of the records of clip 20, 21'),
    parts.entries(0x083A6C7C + 12, 5),
    parts.loads(0x083A6C44, 5),
    parts.colouring(0x083A6C2C, 2),
    parts.layout('layout', 0x083A6C6C),
    parts.head('head', 0x088F58EC),
    parts.Grid('map', 0x088F58EC, 'the rays'),
    parts.layout('layout_light', 0x083A6C74),
    parts.head('head_light', 0x088F469C),
    parts.Grid('map_light', 0x088F469C, 'the light, a quarter of it'),
    parts.Script('rays_a', 0x0894C7E4, 'colours of half the rays'),
    parts.Script('rays_b', 0x0894C818, 'colours of the other half'),
    parts.Script('flash', 0x0894AC90, 'what is added to the map\'s colours'),
    parts.Script('light', 0x0894C7A4, 'the light\'s colours'),
    parts.songs(0x083A6CDC, 2),
    parts.Script('rays_c', 0x0894A07C, 'clip 21: colours of half the rays'),
    parts.Script('rays_d', 0x0894A0B0, 'clip 21: colours of the other half'),
    parts.Blend('white', 0x0839565C, 'clip 21: the weights of the unit\'s '
                'white copy'),
    parts.particles('cut', 0x0839562C, 2),
    parts.Cells('cut_pictures', _CUT, range(12), 'the pieces that cut the '
                'copy away'),
    parts.Steps('cut_steps', _CUT, (0,), 'their pictures and frames'),
    parts.Cells('spark_pictures', _SPARKS, range(14), 'the pieces of the '
                'sparks'),
    parts.Steps('spark_steps', _SPARKS, (0,), 'their pictures and frames'),
    parts.Cells('orbit_pictures', _ORBIT, range(6), 'the pieces of the '
                'circling things'),
    parts.Steps('orbit_steps', _ORBIT, (0,), 'their pictures and frames'),
    effectfiles.Table('dissolve_sound', 0x08395668,
                      (('tick', 'H'), ('_a', 'B'), ('_b', 'B'), ('song', 'H'),
                       ('_c', 'H')), 1, 'clip 21: of the dissolving'),
)


class Light(parts.Played):
    """The clip on the unit at (x, y) of the screen; `marks` the frames the
    rays and the light begin."""

    def __init__(self, found, loaded, shared, marks, x=120, y=96,
                 palette=None):
        self.loaded_data, self.blend_rows, self.marks = loaded, shared, marks
        super().__init__(found, x, y, palette)

    def load(self):
        tiles, colours = self.loaded_data
        self.load_tiles(tiles)
        self.load_colours(colours)
        for offset, tail in ((RAYS, ''), (LIGHT, '_light')):
            (base, row), = self.found['layout' + tail]
            self.layer(offset, self.found['map' + tail],
                       self.found['head' + tail][0], base, row)

    def scripts_of(self, names, start):
        """{frame of the clip: changes} of the scripts, and the last frame."""
        out = {}
        for name in names:
            for k, changes in self.palette_frames(self.found[name]).items():
                out.setdefault(start + k, []).extend(changes)
        return out, max(out)

    def timeline(self):
        rays, light = self.marks
        first = self.scripts_of(('rays_a', 'rays_b', 'flash'), rays)
        second = self.scripts_of(('light',), light)
        return first, second

    def frames(self, length):
        rays, light = self.marks
        (first, rays_end), (second, light_end) = self.timeline()
        control, weights = self.weights(self.blend_rows)
        maps = self.screen_map(RAYS), self.screen_map(LIGHT)
        anchors = (self.found['head'][0][2:4],
                   self.found['head_light'][0][2:4])
        colours, out = list(self.bg_base), []
        for k in range(length):
            f = Frame()
            for changes in (first.get(k, ()), second.get(k, ())):
                for at, new, _ in changes:
                    colours[at:at + len(new)] = new
            f.bg_palette = list(colours)
            f.obj_palette = list(self.obj_base)
            for start, end, made, anchor in (
                    (rays, rays_end, maps[0], anchors[0]),
                    (light, light_end, maps[1], anchors[1])):
                if start <= k <= end:
                    f.bg_map = made
                    f.scroll = (anchor[0] - self.x, anchor[1] - self.y)
                    f.blend = (control,
                               weights[min(k - start, len(weights) - 1)])
            out.append(f)
        return out


class Ruin(Light):
    """`clip 21`: `marks` the frames the rays and the dissolving begin, from
    which the unit is at (x, y) of the screen."""

    def __init__(self, found, loaded, shared, marks, n, sines, x=120, y=96,
                 palette=None):
        self.n, self.sines = n, sines
        super().__init__(found, loaded, shared, marks, x, y, palette)

    def load(self):
        super().load()
        self.use_cells(_CUT, self.found['cut_pictures'])
        self.use_cells(_SPARKS, self.found['spark_pictures'])
        self.use_cells(_ORBIT, self.found['orbit_pictures'])
        # the game sets the tiles and palettes over the table's (0x080DF3C8):
        # where the loader put the window's and the sparks' tiles
        self.places = [(entry[4] - 0x06010000) // 32
                       for entry in self.found['entries'][2:4]]
        self.rows = [record[1] for record in self.found['colouring']]

    def _pieces(self, which, resource, begin):
        row = list(self.found['cut'][which])
        row[3], row[4] = self.places[which], self.rows[0]
        steps = self.found[('cut', 'spark')[which] + '_steps']
        return self.particle_frames(resource, [tuple(row)], steps,
                                    (self.x, self.y), begin)

    def hidden(self):
        """The frame the unit is gone and the copy starts to be cut."""
        n = self.n
        return self.marks[1] + n.beam_hide - n.beam_rays - n.beam_shown

    def turns(self):
        """[(radius, camera moves)] of the circle from the frame the unit
        goes: out, round while the camera moves, and in."""
        n = self.n
        out = [(r, False) for r in _ramp(0, n.orbit_radius, n.orbit_out)]
        held = [(n.orbit_radius, k == 0) for k in range(n.orbit_pan)]
        back = [(r, False) for r in _ramp(n.orbit_radius, 0, n.orbit_out)]
        return out + held + back

    def things(self):
        """{frame: [(attr0, attr1, attr2)]} of the circling things."""
        n, start = self.n, self.marks[1] + self.n.orbit_wait
        steps = [(cell, frames) for _, _, cell, frames
                 in self.found['orbit_steps']]
        length = sum(frames for _, frames in steps)
        out = {}
        for j, (radius, _) in enumerate(self.turns()):
            t = j % length
            for cell, frames in steps:
                if t < frames:
                    break
                t -= frames
            pieces = []
            for i in range(ORBITS):
                angle = (i * 256 // ORBITS + n.orbit_turn * j) & 255
                x = (n.orbit_across // 2
                     + (self.sines[angle + 64] * radius >> 8))
                y = n.orbit_y + (self.sines[angle] * radius >> 8)
                pieces += [
                    (a0 & 0xFF00 | (y + py) & 0xFF,
                     a1 & 0xFE00 | (x + px) & 0x1FF,
                     (self.found['entries'][4][4] - 0x06010000) // 32 + tile
                     + (self.rows[1] << 12))
                    for a0, a1, tile, px, py
                    in self.object_cell(_ORBIT, cell)]
            out[start + j] = pieces
        return out

    def weight(self, k):
        """Sixteenths of the white copy added on frame k, None when off."""
        n = self.n
        start = self.marks[1] + n.beam_whiten - n.beam_rays - n.beam_shown
        if not start <= k < self.hidden() + n.beam_copy:
            return None
        values = self.blend_values(self.place(
            parts.Blend.blob(self.found['white'])))[1]
        return values[min(k - start, len(values) - 1)] & 31

    def cut_away(self, k):
        """{(x, y) of the screen} where the window takes the copy away."""
        out = set()
        if not hasattr(self, 'window'):
            self.window = self._pieces(0, _CUT, self.hidden())
        for a0, a1, a2 in self.window.get(k, ()):
            x, y = a1 & 0x1FF, a0 & 0xFF
            x, y = x - 512 * (x >= 256), y - 256 * (y >= 160)
            out.update((i, j) for i, j, _ in
                       self._object_pixels(a0, a1, a2 & 0x3FF, x, y))
        return out

    def copy(self, k):
        """(weight, sixteenths towards white, cut) of the unit's white copy
        on frame k, or None."""
        eva = self.weight(k)
        return eva and (eva, self.n.beam_light, self.cut_away(k))

    def frames(self, length):
        rays = self.marks[0]
        first, rays_end = self.scripts_of(('rays_c', 'rays_d', 'flash'), rays)
        control, weights = self.weights(self.blend_rows)
        made, anchor = self.screen_map(RAYS), self.found['head'][0][2:4]
        sparks = self._pieces(1, _SPARKS, self.hidden())
        things = self.things()
        colours, out = list(self.bg_base), []
        for k in range(length):
            f = Frame()
            for at, new, _ in first.get(k, ()):
                colours[at:at + len(new)] = new
            f.bg_palette = list(colours)
            f.obj_palette = list(self.obj_base)
            if rays <= k <= rays_end:
                f.bg_map = made
                f.scroll = (anchor[0] - self.x, anchor[1] - self.y)
                f.blend = (control, weights[min(k - rays, len(weights) - 1)])
            f.objects = sparks.get(k, []) + things.get(k, [])
            out.append(f)
        return out


class Show:
    def __init__(self, found, loaded, shared, n, clip, sines):
        self.found, self.loaded, self.shared, self.n = \
            found, loaded, shared, n
        self.clip, self.sines = clip, sines
        self.actors = (found['cue'][clip - CLIPS[0]][1],)

    def start(self, stage, units):
        """The show of this scene: its times hang on the unit's pictures."""
        from ffta.scene.stage import action_of  # it imports this module
        out = Show(self.found, self.loaded, self.shared, self.n, self.clip,
                   self.sines)
        if self.clip == 21:
            return out._ruin()
        unit, n = units[0], self.n
        look = stage.sprite_set(unit)
        number = look[0]
        first = stage._ready(number, ANIMATION, unit.facing)
        second = stage._ready(number, ANIMATION, unit.facing, 2)
        rays = n.rays_lead + first
        light = Light(self.found, self.loaded, self.shared, (rays, 0),
                      palette=[0] * 256)
        closed = light.scripts_of(('rays_a', 'rays_b', 'flash'),
                                  rays)[1] + 1
        opens = closed + second - first + 1
        lit = Light(self.found, self.loaded, self.shared, (rays, opens),
                    palette=[0] * 256)
        light_end = lit.scripts_of(('light',), opens)[1]
        out.marks = rays, opens
        out.held = first, closed - (n.rays_lead + first)
        out.changes = opens + n.rays_wait
        pictures = stage.pictures(number,
                                  action_of(ANIMATION, unit.facing))
        events = [i for i, picture in enumerate(pictures) if picture[0] == 8]
        # the picture before the second event, as the drawing counts them
        out.stands = sum(picture[6] is not None
                         for picture in pictures[:events[1]]) - 1
        gone = sum(picture[1] for picture in stage.pictures(
            n.rays_set, action_of(n.rays_after // 4, unit.facing))
            if picture[0] == 1)
        out.length = max(light_end, out.changes + gone) + 4
        songs = self.found['sounds']
        out.sounds = [(rays + songs[0][0], songs[0][1]),
                      (closed + songs[1][0], songs[1][1])]
        return out

    def _ruin(self):
        n = self.n
        rays = n.rays_lead - 1          # no pose to wait for
        made = Ruin(self.found, self.loaded, self.shared, (rays, 0), n,
                    self.sines, palette=[0] * 256)
        gone = made.scripts_of(('rays_c', 'rays_d', 'flash'), rays)[1] + 1
        made.marks = rays, gone
        self.marks = made.marks
        self.changes = made.hidden()
        turns = made.turns()
        self.pans = gone + n.orbit_wait + next(
            j for j, (_, moves) in enumerate(turns) if moves)
        self.length = gone + n.orbit_wait + len(turns)
        tick, song = self.found['dissolve_sound'][0]
        first = self.found['sounds'][0]
        self.sounds = [(rays + first[0], first[1]),
                       (self.changes + tick, song)]
        return self

    def player(self, x=120, y=96, palette=None):
        if self.clip == 21:
            made = Ruin(self.found, self.loaded, self.shared, self.marks,
                        self.n, self.sines, x, y, palette or [0] * 256)
            return made, made.frames(self.length)
        light = Light(self.found, self.loaded, self.shared, self.marks, x, y,
                      palette or [0] * 256)
        return light, light.frames(self.length)

    def act(self, stage, units, k):
        unit = units[0]
        if self.clip == 21:
            if k == self.changes:
                unit.hidden = True
            if k == self.pans:
                stage.pan_to((self.n.orbit_camera_x, self.n.orbit_camera_y),
                             self.n.orbit_pan)
            return
        if k == self.n.rays_lead:
            stage.animate_actor(unit, ANIMATION, self.held)
        if k == self.marks[1]:
            stage.still_actor(unit, ANIMATION, self.stands)
        if k == self.changes:
            unit.form = self.n.rays_set
            stage.animate_actor(unit, self.n.rays_after // 4)


def of(data, n):
    found = effectfiles.load(data, NAME)
    blend = found and effectfiles.load(data, 'swallow')
    return blend and Show(found, parts.spell_data(data, found),
                          blend['blend'], numbers.of(data), n, data.sines())
