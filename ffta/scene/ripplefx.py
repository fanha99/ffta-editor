"""`clip 9` of a scene (routine 0x0811B888): a flat ring, a full layer seen
through two oval windows, spreads from a point of the map and fades, the units
fading with it; then they are hidden.

Frames count from the `clip` instruction; `ripple.lead` is the loader's.
"""
from ffta.gfx.spell import _ramp
from ffta.scene import effectfiles, grimoirewindow, numbers
from ffta.scene import effectparts as parts

NAME = 'ripple'
CLIPS = (9,)
_MAP = 0x5800                       # VRAM offset of the layer's map
_ROW = 6                            # its palette row

PARTS = (
    parts.entries(0x083A6B04, 2),
    parts.loads(0x083A6AF4, 1),
    parts.layout('layout', 0x083A6AFC),
    parts.head('head', 0x088F46CC),
    parts.Grid('map', 0x088F46CC, 'the layer'),
    parts.Blend('blend', 0x0894DDAC, 'the ring\'s and the units\' weights'),
    effectfiles.Colours('colour', 0x0811B8E8, 1, 'the ring'),
    parts.songs(0x083A6B1C, 1),
)


class Ring(parts.Played):
    def __init__(self, found, tiles, show):
        self.tiles, self.shown = tiles, show
        super().__init__(found)

    def load(self):
        self.load_tiles(self.tiles)
        (base, row), = self.found['layout']
        self.layer(_MAP, self.found['map'], self.found['head'][0], base, row)

    def compose(self, frame, under):
        """`under` (rows of (r, g, b)) with the ring over it, as RGB bytes."""
        if frame is None:
            return None
        table, eva, evb = frame
        colour = self.found['colour'][0]
        top = [colour >> at & 31 for at in (0, 5, 10)]
        picture = parts.picture(self, _MAP, range(160))
        out = bytearray()
        for dots, (inner, outer), line in zip(picture, table, under):
            for x, rgb in enumerate(line):
                if outer[0] <= x < outer[1] and \
                        not inner[0] <= x < inner[1] and dots[x]:
                    rgb = [min(31, (a * eva + (b >> 3) * evb) >> 4) << 3
                           for a, b in zip(top, rgb)]
                out += bytes(rgb)
        return bytes(out)


class Show:
    actors = ()

    def __init__(self, found, tiles, n):
        self.found, self.tiles, self.n = found, tiles, n
        self.place = n.ripple_x, 2 * n.ripple_half_y    # a point of the map
        self.length = n.clip[9]
        self.sounds = [(n.ripple_lead + tick, song)
                       for tick, song in found['sounds']]
        control, eva, evb = found['blend'][0][1:]
        self.weights = [(eva, evb)]
        for _, frames, a, b in found['blend'][1:]:
            self.weights += list(zip(
                *(_ramp(x, y, frames) if x != y else [x] * frames
                  for x, y in ((eva, a), (evb, b)))))
            eva, evb = a, b
        self.end = n.ripple_lead + len(self.weights)

    def _weights(self, k):
        j = k - self.n.ripple_lead
        return self.weights[j] if 0 <= j < len(self.weights) else None

    def fade(self, k):
        """How much of the units shows, 0..16."""
        made = self._weights(k)
        return 16 if made is None else made[0]

    def player(self, x=120, y=96, palette=None):
        n = self.n
        ring = Ring(self.found, self.tiles, self)
        outer = _ramp(0, n.ripple_outer, n.ripple_outer_grow)
        inner = _ramp(0, n.ripple_inner, n.ripple_inner_grow)
        rise = _ramp(0, n.ripple_rise, n.ripple_inner_grow)
        frames = []
        for k in range(self.end):
            j = k - n.ripple_lead
            if j <= 0:
                frames.append(None)
                continue
            tables = []
            for ramp, i, up in ((inner, j - n.ripple_wait, rise),
                                (outer, j, None)):
                table = grimoirewindow.empty()
                if i > 0:
                    i = min(i, len(ramp)) - 1
                    grimoirewindow.ellipse(
                        table, x, y - (up[i] if up else 0), ramp[i],
                        ramp[i] >> 1)
                tables.append(table)
            frames.append((list(zip(*tables)), *self._weights(k)))
        return ring, frames

    def act(self, stage, units, k):
        if k >= self.end:
            for actor in [*stage.extras, *stage.actors.values()]:
                actor.hidden = True


def of(data, n):
    found = effectfiles.load(data, NAME)
    if not found:
        return None
    tiles = [effectfiles.spell_tiles(data, block)
             for block, _ in found['loads']]
    return Show(found, tiles, numbers.of(data))
