"""`clip 20` of a scene (effect 382, routine 0x0811C860 as `clip 19`'s): rays
out of the unit of the clip's record, then a light closes over it (task
0x0811C50C) and under it the unit takes another sprite set, whose pictures
play out.

The unit first strikes a pose, which stands at its first event while the rays
are up and at its second until the light begins.

Frames count from the `clip` instruction; `rays.lead` is the loader's.
"""
from ffta.gfx.spell import Frame
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'rays'
CLIPS = (20,)
ANIMATION = 22              # the game's action 0x58, 4 each
RAYS, LIGHT = 0x5800, 0x5000            # VRAM offsets of the two maps

PARTS = (
    parts.cue(20),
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


class Show:
    def __init__(self, found, loaded, shared, n):
        self.found, self.loaded, self.shared, self.n = \
            found, loaded, shared, n
        (_, first, _, _), = found['cue']
        self.actors = (first,)

    def start(self, stage, units):
        """The show of this scene: its times hang on the unit's pictures."""
        from ffta.scene.stage import action_of  # it imports this module
        out = Show(self.found, self.loaded, self.shared, self.n)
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

    def player(self, x=120, y=96, palette=None):
        light = Light(self.found, self.loaded, self.shared, self.marks, x, y,
                      palette or [0] * 256)
        return light, light.frames(self.length)

    def act(self, stage, units, k):
        unit = units[0]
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
                          blend['blend'], numbers.of(data))
