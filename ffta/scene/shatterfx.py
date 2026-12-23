"""`clip 1` to `4` of a scene (routine 0x0811AF98, each with its own place): a
crystal of the map turns white and shatters among sparks, and is taken out of
the map.

A layer of one colour shows only inside the pieces of the crystal's picture,
which are window objects; as they break apart the crystal's tiles are cleared
and the map's colours flash.  The layer is `clip 9`'s (ffta.scene.ripplefx),
the sparks' pictures `clip 32`'s.  Frames count from the `clip` instruction;
`shatter.lead` is the loader's.
"""
from ffta.gfx.spell import Frame, _ramp
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'shatter'
CLIPS = (1, 2, 3, 4)
_PICTURES, _SPARKS = 0x08507828, 0x0850341C     # object resources
_TILE = 0x34C                       # the pieces' first tile
_MAP = 0x5800                       # VRAM offset of the layer's map

PARTS = (
    parts.entries(0x083A6898, 4),
    parts.loads(0x083A686C, 3),
    parts.colouring(0x083A685C, 1),
    parts.layout('layout', 0x083A6884),
    parts.Blend('whiten', 0x083A6988, 'the layer\'s weights as the crystal '
                'whitens'),
    parts.Blend('clear', 0x083A6992, 'and as its pieces go'),
    parts.Script('colour_script', 0x0894C744, 'the layer\'s colour over time'),
    parts.Script('flash', 0x08949F18, 'what is added to the map\'s colours'),
    effectfiles.Colours('colour', 0x0811AFFC, 1, 'the layer'),
    parts.particles('sparks', 0x083A68C8, 8),
    effectfiles.Table('places', 0x083A69A4, (('x', 'h'), ('y', 'h')), 4,
                      'the crystal\'s point of the map, a row a clip'),
    effectfiles.Table('sequences', 0x083A69B4, (('sequence', 'B'),), 4,
                      'and the pictures it breaks in'),
    effectfiles.Table('tiles_cleared', 0x083A69B8,
                      (('left', 'h'), ('top', 'h'), ('right', 'h'),
                       ('bottom', 'h'), ('wide', 'h'), ('high', 'h')), 4,
                      'and its cells of the props layer'),
    parts.Cells('pictures', _PICTURES, range(14), 'the pieces of the '
                'crystal\'s pictures'),
    parts.Steps('steps', _PICTURES, (0, 1, 2, 3), 'pictures and frames of '
                'each step'),
    parts.songs(0x083A699C, 1),
)


class Shatter(parts.Played):
    def __init__(self, found, tiles, colours, shared, x, y, palette):
        self.tiles, self.rows, self.shared = tiles, colours, shared
        super().__init__(found, x, y, palette)

    def load(self):
        parts.load_valued(self, self.tiles)
        self.load_colours(self.rows)
        self.bg_base[97] = self.found['colour'][0]
        (base, row), = self.found['layout']
        ripple = self.shared['ripple']
        self.layer(_MAP, ripple['map'], ripple['head'][0], base, row)
        self.use_cells(_PICTURES, self.found['pictures'])
        self.use_cells(_SPARKS, self.shared['arrival']['pictures'])


class Show:
    actors = ()

    def __init__(self, found, tiles, colours, shared, clip, n):
        self.found, self.tiles, self.rows, self.shared = \
            found, tiles, colours, shared
        self.n, self.at = n, clip - 1
        self.place = found['places'][self.at]
        self.length = n.clip[clip]
        self.sounds = [(n.shatter_lead + n.shatter_song_wait + tick, song)
                       for tick, song in found['sounds']]
        whiten = found['whiten']
        self.cleared = n.shatter_lead + sum(row[1] for row in whiten[1:])

    def player(self, x=120, y=96, palette=None):
        found, lead = self.found, self.n.shatter_lead
        made = Shatter(found, self.tiles, self.rows, self.shared, x, y,
                       palette or [0] * 256)
        control, first = made.weights(found['whiten'])
        _, second = made.weights(found['clear'])
        weights = first[1:] + second[1:]
        sequence = found['sequences'][self.at][0]
        objects = made.particle_frames(
            _PICTURES, [(sequence, 0, 0, _TILE, 0, 0x8000, 0, 0)],
            found['steps'], (x, y), lead)
        sparks = made.particle_frames(
            _SPARKS, found['sparks'], self.shared['arrival']['steps'], (x, y),
            lead)
        changes = {}
        for script, start in ((found['colour_script'], lead),
                              (found['flash'], self.cleared)):
            for k, new in made.palette_frames(script).items():
                changes.setdefault(start + k, []).extend(new)
        layer, out = made.screen_map(_MAP), []
        colours = list(made.bg_base)
        for k in range(self.length):
            for start, new, _ in changes.get(k, ()):
                colours[start:start + len(new)] = new
            f = Frame()
            f.bg_palette = list(colours)
            f.obj_palette = list(made.obj_base)
            f.objects = objects.get(k, []) + sparks.get(k, [])
            if 0 <= k - lead < len(weights):
                f.frost = layer
                f.blend = (control, weights[k - lead])
            out.append(f)
        return made, out

    def act(self, stage, units, k):
        if k == self.cleared:
            cells = self.found['tiles_cleared'][self.at][:4]
            if cells not in stage.cleared:
                stage.cleared += (cells,)


def of(data, n):
    found = effectfiles.load(data, NAME)
    arrival = found and effectfiles.load(data, 'arrival')
    ripple = arrival and effectfiles.load(data, 'ripple')
    if not ripple:
        return None
    tiles, colours = parts.spell_data(data, found)
    return Show(found, tiles, colours, dict(arrival=arrival, ripple=ripple),
                n, numbers.of(data))
