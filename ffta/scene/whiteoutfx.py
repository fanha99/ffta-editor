"""`clip 8` of a scene (routine 0x0811B764): beams of light, a picture 40
lines high shown four times as high, brighten over everything and turn white,
and the screen is left white until a script changes its brightness.

Frames count from the `clip` instruction; `whiteout.lead` is the loader's.
"""
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'whiteout'
CLIPS = (8,)
_MAP = 0x5800                       # VRAM offset of the light's map

PARTS = (
    parts.entries(0x083A6AB4, 2),
    parts.loads(0x083A6AA4, 1),
    parts.layout('layout', 0x083A6AAC),
    parts.head('head', 0x088F4D34),
    parts.Grid('map', 0x088F4D34, 'the light'),
    parts.Script('script', 0x0894C770, 'the light\'s colours over time'),
    parts.Blend('blend', 0x0894D69C, 'the light\'s weights'),
    effectfiles.Table('runs', 0x083A6ACC, (('lines', 'B'),), 40,
                      'runs of screen lines that show one line of the light'),
)


class Light(parts.Played):
    """The clip over the screen; `lead` frames of loading."""

    def __init__(self, found, tiles, lead):
        self.tiles, self.lead = tiles, lead
        super().__init__(found)

    def load(self):
        self.load_tiles(self.tiles)
        (base, row), = self.found['layout']
        self.layer(_MAP, self.found['map'], self.found['head'][0], base, row)

    def rows(self):
        """The line of the map each screen line shows."""
        out, value = [], -1
        for run, in self.found['runs']:
            value += 1
            for _ in range(run):
                if len(out) < 160:
                    out.append(len(out) + value)
                value -= 1
        return out

    def frames(self, length):
        """[(the map's colours in the row, weights) a frame]"""
        entries = self.screen_map(_MAP)
        lines = []
        for row in self.rows():
            line = []
            for x in range(240):
                entry = entries[(row >> 3 & 31) * 32 + (x >> 3)]
                px, py = x & 7, row & 7
                if entry & 0x400:
                    px = 7 - px
                if entry & 0x800:
                    py = 7 - py
                byte = self.vram[0x8000 + (entry & 0x3FF) * 32 + py * 4
                                 + px // 2]
                line.append(byte >> (4 * (px & 1)) & 15)
            lines.append(line)
        self.picture = lines
        changes = {}
        for k, made in self.palette_frames(self.found['script']).items():
            changes[self.lead + k] = made
        first = self.found['script'][0][1]
        weights = self.weights(self.found['blend'])[1][-1]
        colours, out = [0] * 16, []
        for k in range(length):
            for at, new, _ in changes.get(k, ()):
                colours[at - first + 1:at - first + 1 + len(new)] = new
            out.append((tuple(colours), weights) if k >= self.lead else None)
        return out

    def compose(self, frame, under):
        """`under` (rows of (r, g, b)) with the light added, as RGB bytes."""
        if frame is None:
            return None
        colours, weights = frame
        eva, evb = min(weights & 31, 16), min(weights >> 8 & 31, 16)
        light = [tuple(c >> at & 31 for at in (0, 5, 10)) for c in colours]
        out = bytearray()
        for picture, line in zip(self.picture, under):
            for index, rgb in zip(picture, line):
                if index:
                    rgb = [min(31, (a * eva + (b >> 3) * evb) >> 4) << 3
                           for a, b in zip(light[index], rgb)]
                out += bytes(rgb)
        return bytes(out)


class Show:
    actors = ()
    sounds = ()

    def __init__(self, found, tiles, n):
        self.found, self.tiles = found, tiles
        self.lead = n.whiteout_lead
        self.length = n.clip[8]
        head, *commands = found['script']
        # the light goes as its colours are done
        self.end = self.lead + head[4][0] + sum(c[3] for c in commands)

    def player(self, x=120, y=96, palette=None):
        light = Light(self.found, self.tiles, self.lead)
        return light, light.frames(self.end)

    def act(self, stage, units, k):
        if k >= self.end:           # the brightness stays all the way up
            stage.black = 0
            stage.fade = stage.frame, 1, 16, 16, True


def of(data, n):
    found = effectfiles.load(data, NAME)
    if not found:
        return None
    tiles = [effectfiles.spell_tiles(data, block)
             for block, _ in found['loads']]
    return Show(found, tiles, numbers.of(data))
