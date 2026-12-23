"""`clip 23` of a scene (effect 383, routine 0x0811DDF0): the unit of the
clip's record strikes a pose, sparks rise beside it, a light opens there and
both units of the record are gone under it.

Frames count from the `clip` instruction; `swallow.lead` is the loader's.
"""
from ffta.gfx.spell import Frame
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'swallow'
CLIPS = (23,)
ANIMATION = 22              # the game's action 0x58, 4 each
LAYER = 0x5800              # VRAM offset of the light's map
_PICTURES = 0x084F29F8      # the sparks' object resource

PARTS = (
    parts.cue(23),
    parts.entries(0x083A7248 + 12, 2),
    parts.loads(0x083A7230, 2),
    parts.colouring(0x083A7220, 1),
    parts.layout('layout', 0x083A7240),
    parts.head('head', 0x088F4E9C),
    parts.Grid('map', 0x088F4E9C, 'the light\'s map, a quarter of it'),
    parts.particles('sparks', 0x083A7278, 2),
    parts.Cells('pictures', _PICTURES, range(16), 'the pieces of the sparks\' '
                'pictures'),
    parts.Steps('steps', _PICTURES, (0, 1), 'picture and frames of each step '
                'of the sparks'),
    parts.Script('script', 0x0894C93C, 'the light\'s colours over time'),
    parts.Blend('blend', 0x0894D69C, 'the light\'s weights (clip 19 blends by '
                'the same record)'),
    parts.songs(0x083A72A8, 2),
)


class Light(parts.Played):
    """The clip with the point the light is on at (x, y) of the screen."""

    def __init__(self, found, loaded, n, x=120, y=96, palette=None):
        self.loaded_data, self.n = loaded, n
        super().__init__(found, x, y, palette)

    def load(self):
        tiles, colours = self.loaded_data
        self.load_tiles(tiles)
        self.load_colours(colours)
        (base, row), = self.found['layout']
        self.layer(LAYER, self.found['map'], self.found['head'][0], base, row)
        self.use_cells(_PICTURES, self.found['pictures'])

    def frames(self):
        n = self.n
        lit = n.swallow_lead + n.swallow_wait
        opens = lit + n.swallow_light
        sparks = self.particle_frames(_PICTURES, self.found['sparks'],
                                      self.found['steps'], (self.x, self.y),
                                      lit)
        colours_at = self.palette_frames(self.found['script'])
        control, weights = self.weights(self.found['blend'])
        made = self.screen_map(LAYER)
        anchor = self.found['head'][0][2:4]     # its pixel that goes on us
        shown = max(colours_at, default=0) + 1
        end = max(opens + shown, max(sparks, default=0) + 1,
                  opens + n.swallow_gone + 1)
        colours, out = list(self.bg_base), []
        for k in range(end):
            f = Frame()
            for first, new, _ in colours_at.get(k - opens, ()):
                colours[first:first + len(new)] = new
            f.bg_palette = list(colours)
            f.obj_palette = list(self.obj_base)
            if opens <= k < opens + shown:
                f.bg_map = made
                f.scroll = (anchor[0] - self.x, anchor[1] - self.y)
                f.blend = (control, weights[min(k - opens, len(weights) - 1)])
            f.objects = sparks.get(k, [])
            out.append(f)
        return out


class Show:
    def __init__(self, found, loaded, n):
        self.found, self.loaded, self.n = found, loaded, n
        (_, first, second, _), = found['cue']
        self.actors = (first, second)
        self.length = len(self.player()[1]) + 1     # the task ends
        lead, lit = n.swallow_lead, n.swallow_lead + n.swallow_wait
        sounds = found['sounds']
        self.sounds = [(lead + tick, song) for tick, song in sounds[1:]] + \
            [(lit + tick, song) for tick, song in sounds[:1]]

    def player(self, x=120, y=96, palette=None):
        """(the Spell for the unit at (x, y), its frames)."""
        light = Light(self.found, self.loaded, self.n, x + self.n.swallow_x,
                      y - self.n.swallow_y, palette or [0] * 256)
        return light, light.frames()

    def act(self, stage, units, k):
        n = self.n
        if k == n.swallow_lead:
            stage.animate_actor(units[0], ANIMATION)
        if k == n.swallow_lead + n.swallow_wait + n.swallow_light \
                + n.swallow_gone:
            for unit in units:
                unit.hidden = True


def of(data, n):
    found = effectfiles.load(data, NAME)
    return found and Show(found, parts.spell_data(data, found),
                          numbers.of(data))
