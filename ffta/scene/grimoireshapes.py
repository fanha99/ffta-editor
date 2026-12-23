"""The second part of `clip 51` (ffta.scene.grimoirefx; task 0x0811F5E0): an
affine picture on BG2 grows into the middle, then over the paper (BG3) seven
shapes of light open and turn, each in both windows: what is inside the second
and not inside the first is white (0x0811F28C).

Frames count from the `clip` instruction; `grimoire.shapes` is when it shows.
"""
from ffta.gfx.spell import _ramp
from ffta.scene import effectfiles, ppu
from ffta.scene import effectparts as parts
from ffta.scene import grimoirewindow as shape

NAME = 'grimoire_shapes'

_SEAL = 0x088F66E0          # the affine map: wide, high, its middle, the rows
_PAPER = 0x088F68CC         # the paper's map
_GLOW = 0x085088B4          # the object in the middle
_WHITE = 0x00BF             # BLDCNT: every layer towards white

PARTS = (
    parts.entries(0x083A73F8 + 12, 3),
    parts.loads(0x083A73D0, 3),
    parts.colouring(0x083A73B8, 2),
    parts.layout('seal_layout', 0x083A73E8),
    parts.head('seal_head', _SEAL),
    parts.Grid8('seal', _SEAL, 'the seal: the tile numbers of its affine map'),
    parts.layout('paper_layout', 0x083A73F0),
    parts.head('paper_head', _PAPER),
    parts.Grid('paper', _PAPER, 'the paper\'s map'),
    parts.Blend('seal_blend', 0x0894DEDC, 'the seal\'s weights as it appears'),
    parts.Blend('flash_blend', 0x0894DEE8, 'how a shape\'s light goes: eva is '
                'how white'),
    parts.Script('glow', 0x0894D018, 'the paper\'s colours over time'),
    effectfiles.Table('scale', 0x083A76A8, (('scale', 'H'),), 20,
                      'the seal\'s size a frame: 256 is its own, less is '
                      'larger'),
    effectfiles.Table('shapes', 0x083A76D0,
                      (('time', 'H'), ('mode', 'B'), ('_', 'B'), ('outer', 'h'),
                       ('outer_to', 'h'), ('inner', 'h'), ('inner_to', 'h'),
                       ('angle', 'h'), ('angle_to', 'h'), ('frames', 'H'),
                       ('_b', 'H')), 7,
                      'the shapes: when, which kind (0 1 ellipse, 2 3 '
                      'diamond, 4 square), the two sizes and the angle (256 '
                      'a turn) from and to, over how many frames'),
    parts.Cells('pictures', _GLOW, range(12), 'the pieces of the object in '
                'the middle'),
    parts.Steps('steps', _GLOW, (0,), 'its pictures and the frames of each'),
)


def _through(start, end, frames):
    """The value a shape draws on each of its frames."""
    return [start] + _ramp(start, end, frames - 1)


class Part:
    def __init__(self, clip, found, loaded):
        n = clip.n
        self.shown = n.grimoire_shapes
        clip.load(found, loaded, self.shown - 1)
        self.scales = [s for s, in found['scale']]
        self.paper_at = self.shown + 1 + len(self.scales) + n.grimoire_hold
        self.sines = clip.sines
        clip.script(found['glow'], self.paper_at - 1, n.grimoire_late)
        self.control, self.weights = clip.weights(found['seal_blend'])
        wide, _, x, y, _, _ = found['seal_head'][0]
        (base, _), = found['seal_layout']
        entries = [0xFF] * 1024             # the blank tile
        for r, line in found['seal']:
            for c, v in enumerate(line):
                if v != 0xFF:
                    entries[r * 32 + c] = (v + base) & 0xFF
        self.seal, self.middle = entries, (x, y)
        (base, row), = found['paper_layout']
        self.paper = [0x3FF] * 1024
        for r, line in found['paper']:
            for c, v in enumerate(line):
                if v != 0x3FF:
                    self.paper[r * 32 + c] = (v + base + (row << 12)) & 0xFFFF
        self.picture = None
        self.shapes = found['shapes']
        begin = self.paper_at + 1
        self.gone = begin + self.shapes[-1][0] + n.grimoire_last
        self.drawn = [(begin + s[0], s[1], _through(s[2], s[3], s[8]),
                       _through(s[4], s[5], s[8]),
                       _through(s[6], s[7], s[8]), s[8] - n.grimoire_fade)
                      for s in self.shapes]
        self.lights = [w & 31 for w in clip.weights(found['flash_blend'])[1]]
        pieces = {}
        for cell, _, a0, a1, tile in found['pictures']:
            pieces.setdefault(cell, []).append((a0, a1, tile))
        steps = [(cell, frames) for _, _, cell, frames in found['steps']]
        tile = (found['entries'][2][4] - 0x06010000) // 32
        bank = found['colouring'][1][1]
        self.glow = {}
        ppu.animate(self.glow, self.paper_at, steps, pieces,
                    tile + (bank << 12),
                    lambda k: (ppu.WIDE // 2, ppu.HIGH // 2))

    def _scaled(self, clip, k):
        """BG2 as it is `k` frames after it shows."""
        if self.picture is None:
            self.picture = ppu.byte_map(self.seal, 32,
                                        clip.chars(k, 0xC000, 8))
        scale = self.scales[min(max(k - self.shown - 1, 0),
                                len(self.scales) - 1)]
        x, y = self.middle
        return ppu.affine(self.picture, scale, 0, 0, scale,
                          (x << 8) - scale * (ppu.WIDE // 2),
                          (y << 8) - scale * (ppu.HIGH // 2))

    def _windows(self, k, screen):
        found = [d for d in self.drawn if d[0] <= k]
        if not found:
            return
        start, mode, outer, inner, angle, lit = found[-1]
        j = min(k - start, len(outer) - 1)
        tables = shape.empty(), shape.empty()
        sizes = [outer[j], inner[j]]
        x, y = ppu.WIDE // 2, ppu.HIGH // 2
        sines = self.sines
        if mode == 4:
            for table, a in zip(tables, sizes):
                shape.square(table, x, y, a, angle[j], sines)
        else:
            cosine = sines[(angle[j] & 0xFF) + 64]
            # the product is cut to 16 bits before the shift
            flat = [abs(((a * cosine + 0x8000 & 0xFFFF) - 0x8000) >> 8)
                    for a in sizes]
            if mode >= 2 and flat[1] >= flat[0]:
                flat[1] = 0
            draw = shape.diamond if mode >= 2 else shape.ellipse
            for table, a, b in zip(tables, sizes, flat):
                draw(table, x, y, b if mode & 1 else a, a if mode & 1 else b)
        # the second shape is window 0, plain; the first window 1, lit
        screen.window(ppu.lines(tables[1]), 0x1F, 0x1F)
        screen.window(ppu.lines(tables[0]), 0x3F, 0x1F)
        screen.control = _WHITE
        # it goes white to nothing from `lit` frames on
        screen.light = self.lights[min(max(k - start - lit, 0),
                                       len(self.lights) - 1)]

    def frame(self, clip, k, screen):
        if k < self.shown:
            return
        if k < self.paper_at:
            screen.layers.append((0, 2, self._scaled(clip, k)))
            screen.blend(self.control,
                         self.weights[min(k - self.shown, len(self.weights) - 1)])
            return
        screen.text(3, 1, self.paper, 32, 2)
        screen.objects += self.glow.get(k, [])
        if k < self.gone:
            self._windows(k, screen)
