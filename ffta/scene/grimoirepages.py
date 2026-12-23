"""The last part of `clip 51` (ffta.scene.grimoirefx; tasks 0x081204A8 and
those it starts): five pages over the paper.  Each shows a title (BG1, an
object shrinking over it, 0x0811F95C), then a drawing crosses the screen as a
shadow (BG0, wiped in and out by a window, 0x0811FFD8 and 0x0811FD74) while
small drawings appear on it (0x08120398).  A white fade ends it.

Frames count from the `clip` instruction; `grimoire.page` is when the first
title shows, the rest follows from the data.
"""
from ffta.gfx.spell import _ramp
from ffta.scene import effectfiles, ppu
from ffta.scene import effectparts as parts

NAME = 'grimoire_pages'
PAGES = 5

_PICTURES = ((0x08509F18, 347), (0x0850CA78, 462), (0x08510438, 431),
             (0x08513A18, 607), (0x085185F8, 205))     # address, tiles
_MAPS = ((0x08519F98, 15, 38), (0x0851A40C, 18, 32), (0x0851A88C, 37, 23),
         (0x0851AF7C, 16, 50), (0x0851B5BC, 18, 20))   # address, wide, high
_COLOURS = (0x088EBF6C, 0x088EC150, 0x088EC334, 0x088EC518, 0x088EC6FC)
_OWN_A = (0x0894D40C, 0x0894D438, 0x0894D464, 0x0894D490, 0x0894D4BC)
_OWN_B = (0x0894D4E8, 0x0894D514, 0x0894D540, 0x0894D56C, 0x0894D598)
_BLENDS = (0x0894DEF4, 0x0894DF04, 0x0894DF14, 0x0894DF24, 0x0894DF34)
_MAP_PAGE = 0x088F6994          # the titles' text map
_SPRITE = 0x088F3D90            # the pictures behind a title
_ZOOM = 0x0850903C              # the object shrinking over it
_DRAWING, _MASK = 0x08509094, 0x0850939C
_CHUNK = 0x1000                 # bytes of a picture loaded a frame


def _column(name, address, letter, rows, what, column):
    return effectfiles.Table(name, address, ((column, letter),), rows, what)


PARTS = (
    parts.entries(0x083A7498 + 12, 7),
    parts.loads(0x083A7458, 7),
    parts.colouring(0x083A7440, 2),
    parts.layout('page_layout', 0x083A7490),
    parts.head('page_head', _MAP_PAGE),
    parts.Grid('page', _MAP_PAGE, 'the titles\' text map'),
    parts.Model('sprite', _SPRITE, 6, 'the pictures behind a title, a tile '
                'number each'),
    parts.ModelSteps('sprite_steps', _SPRITE, 'which picture for which page'),
    parts.Script('title', 0x0894D17C, 'a title\'s colours as it shows'),
    parts.Script('title_light', 0x0894D18C, 'a title\'s colours after'),
    parts.Script('object_light', 0x0894D3B0, 'the shrinking object\'s '
                 'colours'),
    parts.Blend('add', 0x0894D69C, 'the titles\' weights at first'),
    parts.Blend('end', 0x0894DF44, 'the white fade at the end: eva is how '
                'white'),
    *(parts.Script('own_a%d' % (i + 1), a, 'colours of page %d' % (i + 1))
      for i, a in enumerate(_OWN_A)),
    *(parts.Script('own_b%d' % (i + 1), a, 'colours of page %d' % (i + 1))
      for i, a in enumerate(_OWN_B)),
    *(parts.Blend('blend%d' % (i + 1), a, 'the weights of page %d\'s title'
                  % (i + 1)) for i, a in enumerate(_BLENDS)),
    *(effectfiles.Colours('colours%d' % (i + 1), a, 16,
                          'the object colours of page %d' % (i + 1))
      for i, a in enumerate(_COLOURS)),
    *(effectfiles.Tiles('drawing%d' % (i + 1), a, 4, n,
                        'the tiles of page %d\'s drawing' % (i + 1))
      for i, (a, n) in enumerate(_PICTURES)),
    *(effectfiles.Table('map%d' % (i + 1), a,
                        tuple(('c%d' % c, 'H') for c in range(wide)), high,
                        'the text map of page %d\'s drawing' % (i + 1))
      for i, (a, wide, high) in enumerate(_MAPS)),
    parts.Cells('zoom_pictures', _ZOOM, range(5), 'the pieces of the '
                'shrinking object, a cell a page'),
    parts.Steps('zoom_steps', _ZOOM, range(5), 'its pictures'),
    _column('zoom', 0x083A77E0, 'H', 84, 'its size a frame: 256 is its own, '
            'more is smaller', 'scale'),
    parts.Cells('pictures', _DRAWING, range(20), 'the pieces of the small '
                'drawings'),
    parts.Steps('steps', _DRAWING, range(20), 'their pictures'),
    parts.Cells('mask_pictures', _MASK, range(48), 'the pieces of the '
                'shapes that hide a small drawing as it appears'),
    parts.Steps('mask_steps', _MASK, range(4), 'their pictures and frames'),
    effectfiles.Table('drawings', 0x083A796C,
                      (('sequence', 'B'), ('mask', 'B'), ('x', 'h'),
                       ('y', 'h'), ('_', 'H')), 4 * PAGES,
                      'the small drawings, four a page: which, with which '
                      'mask (its sequence less one), where'),
    effectfiles.Table('delays', 0x083A7A0C,
                      tuple((n, 'B') for n in ('a', 'b', 'c', 'd')), PAGES,
                      'when each of a page\'s four appears'),
    effectfiles.Table('from', 0x083A7928, (('x', 'h'), ('y', 'h')), PAGES,
                      'where a page\'s drawing starts'),
    effectfiles.Table('to', 0x083A793C, (('x', 'h'), ('y', 'h')), PAGES,
                      'and where it goes'),
    _column('sizes', 0x083A7950, 'B', PAGES, 'its map: 0 32x32 tiles, 1 '
            '64x32, 2 32x64', 'size'),
    _column('sides', 0x083A7955, 'B', PAGES, 'whether it is wiped from the '
            'right', 'from_right'),
    _column('wipes', 0x083A795A, 'B', PAGES, 'the second wipe starts so many '
            'frames before the drawing stops', 'before_end'),
    _column('slants', 0x083A7960, 'h', PAGES, 'the slant of the wipe\'s '
            'front, pixels over the screen', 'slant'),
    _column('ragged', 0x083A7888, 'B', 160, 'the front, a line each', 'pixels'),
)


def _values(start, steps):
    """The value on each frame of ramps (target, frames), one after another."""
    out = [start]
    for target, frames in steps:
        out += _ramp(out[-1], target, frames) if out[-1] != target \
            else [target] * frames
    return out


def _at(values, i):
    return values[min(max(i, 0), len(values) - 1)]


def _cells(rows):
    out = {}
    for cell, _, a0, a1, tile in rows:
        out.setdefault(cell, []).append((a0, a1, tile))
    return out


def _sequences(rows):
    out = {}
    for sequence, _, cell, frames in rows:
        out.setdefault(sequence, []).append((cell, frames))
    return out


def _place(entries, rows, wide, change):
    for r, line in rows:
        for c, v in enumerate(line):
            if v != 0x3FF:
                entries[r * wide + c] = change(v)
    return entries


class Page:
    """One page: its frames and what it has of its own."""

    def __init__(self, clip, found, loaded, i, on):
        n = clip.n
        self.i, self.on = i, on
        tiles = found['drawing%d' % (i + 1)]
        data = bytes(a | b << 4 for a, b in zip(tiles[::2], tiles[1::2]))
        title = clip.duration(found['title'])
        chunks = (len(data) + _CHUNK - 1) // _CHUNK
        self.behind = on + title if i else None
        self.object = on + title + 2 + chunks
        clip.write(self.object - 1, 0, data)

        self.weights = clip.weights(found['blend%d' % (i + 1)])[1]
        length = len(self.weights) - 1
        for name in ('title_light', 'own_a%d' % (i + 1),
                     'own_b%d' % (i + 1), 'object_light'):
            length = max(length, clip.duration(found[name]))
        self.off = self.object + length
        self.shadow = self.off + n.grimoire_after + 1
        self.next = self.shadow + n.grimoire_scroll + n.grimoire_turn

        clip.loads.append((on - 1, 96, [0] * 16))
        clip.loads.append((on - 1, 256 + 112, [0x7FFF] * 16))
        clip.loads.append((on + 2, 256 + 96,
                           list(found['colours%d' % (i + 1)])))
        clip.script(found['title'], on - 1)
        for name in ('title_light', 'own_a%d' % (i + 1),
                     'own_b%d' % (i + 1), 'object_light'):
            clip.script(found[name], self.object - 1)

        self._drawing(clip, found)
        self._title(clip, found, loaded)
        self._objects(clip, found)

    def _title(self, clip, found, loaded):
        self.sprite = None
        if not self.i:
            return
        cell = found['sprite_steps'][self.i - 1][1]
        # its tiles are the first of the loader's, its colours the row after
        # the title's and the drawing's
        tile = (found['entries'][0][4] - 0x06008000) // 32
        bank = 8
        rows = [(r, line) for c, r, line in found['sprite'] if c == cell]
        self.sprite = _place([0x3FF] * 1024, rows, 32,
                             lambda v: (v + tile + (bank << 12)) & 0xFFFF)

    def _drawing(self, clip, found):
        n, i = clip.n, self.i
        size, = found['sizes'][i]
        self.wide = 64 if size == 1 else 32
        high = 64 if size == 2 else 32
        self.map = [0] * (self.wide * high)
        for r, line in enumerate(found['map%d' % (i + 1)]):
            for c, v in enumerate(line):
                self.map[r * self.wide + c] = 0 if v == 0x3FF else v
        (x, y), (to_x, to_y) = found['from'][i], found['to'][i]
        scroll = n.grimoire_scroll
        self.x = _values(x, [(to_x, scroll)])
        self.y = _values(y, [(to_y, scroll)])
        # evb: it darkens, lifts a little, and goes
        dark = _values(n.grimoire_darken_from,
                       [(n.grimoire_darken, n.grimoire_darken_frames),
                        (n.grimoire_lift, n.grimoire_lift_frames)])
        last = n.grimoire_fade_at
        dark += [dark[-1]] * (last + 1 - len(dark))
        self.dark = dark[:last + 1] + _values(
            n.grimoire_lift, [(n.grimoire_lift_to,
                               n.grimoire_fade_frames)])[1:]

        side, = found['sides'][i]
        slant, = found['slants'][i]
        ragged = [r for r, in found['ragged']]
        skew = _values(0, [(-slant, 159)]) if slant < 0 \
            else _values(slant, [(0, 159)])
        if side:
            edges = [r + ppu.WIDE + s for r, s in zip(ragged, skew)]
        else:
            edges = [-r - s for r, s in zip(ragged, skew)]
        sweep = _values(0, [(ppu.WIDE + 64, n.grimoire_wipe)])
        before, = found['wipes'][i]
        # (first frame, whether it hides, the lines of each frame)
        self.wipes = []
        for start, hides in ((self.shadow, False),
                             (self.shadow + scroll - before, True)):
            frames = []
            for s in sweep:
                lines = []
                for edge in edges:
                    at = edge - s if side else edge + s
                    at = min(max(at, 0), ppu.WIDE)
                    # the side of the line that moves
                    if side != hides:
                        lines.append((0, at))
                    else:
                        lines.append((at, ppu.WIDE))
                frames.append(lines)
            self.wipes.append((start, hides, frames))

    def _objects(self, clip, found):
        """{frame: OAM entries} of the small drawings and their masks."""
        n, i = clip.n, self.i
        self.objects = {}
        drawings, masks = _cells(found['pictures']), \
            _cells(found['mask_pictures'])
        steps, shapes = _sequences(found['steps']), \
            _sequences(found['mask_steps'])
        _, _, _, _, dest = found['entries'][4]
        first = (dest - 0x06010000) // 32
        _, _, _, _, dest = found['entries'][6]
        second = (dest - 0x06010000) // 32
        bank = 6 << 12 | 1 << 10
        # the next page takes them down; the last's stay to the end
        gone = self.next + 3 if i < PAGES - 1 else clip.n.clip[51]
        for j, delay in enumerate(found['delays'][i]):
            sequence, mask, x, y = found['drawings'][4 * i + j]
            born = self.shadow + delay + n.grimoire_drawing
            where = lambda k, at=(x + 64, y): at
            held = list(steps[sequence])
            cell, _ = held[-1]
            held[-1] = cell, max(1, gone - born - 1 -
                                 sum(f for _, f in held[:-1]))
            ppu.animate(self.objects, born, held, drawings, first + bank,
                        where)
            ppu.animate(self.objects, born, shapes[mask + 1],
                        {c: [(a0 | 0x800, a1, t) for a0, a1, t in p]
                         for c, p in masks.items()}, second + bank, where)


class Part:
    def __init__(self, clip, found, loaded):
        n = clip.n
        on = n.grimoire_page
        clip.load(found, loaded, on - 1)
        (base, row), = found['page_layout']
        self.title = _place([0x3FF] * 1024, found['page'], 32,
                            lambda v: (v + base + (row << 12)) & 0xFFFF)
        self.pages = []
        for i in range(PAGES):
            self.pages.append(Page(clip, found, loaded, i, on))
            on = self.pages[-1].next
        self.end = on - 1
        self.add = clip.weights(found['add'])[1][-1]
        self.control, self.white = clip.weights(found['end'])
        self.zoom = [s for s, in found['zoom']]
        cells, steps = _cells(found['zoom_pictures']), \
            _sequences(found['zoom_steps'])
        self.pieces = [cells[steps[i][0][0]] for i in range(PAGES)]
        _, _, _, _, dest = found['entries'][3]
        self.zoom_tile = (dest - 0x06010000) // 32 + (7 << 12)

    def frame(self, clip, k, screen):
        if k >= self.end:
            screen.blend(self.control, 0)
            screen.light = _at(self.white, k - self.end) & 31
        page = next((p for p in reversed(self.pages) if p.on <= k), None)
        if page is None:
            return
        if k >= self.end:
            pass
        elif k < page.off:
            self._title_frame(page, k, screen)
        elif k >= page.shadow and k < page.shadow + clip.n.grimoire_scroll:
            self._shadow_frame(clip, page, k, screen)
        for other in self.pages:
            screen.objects += other.objects.get(k, [])
        # the picture behind a title stays in BG2 until the next one
        behind = next((p.sprite for p in reversed(self.pages)
                       if p.sprite and p.behind <= k), None)
        if behind:
            screen.text(2, 1, behind, 32, 2)

    def _title_frame(self, page, k, screen):
        screen.text(1, 0, self.title, 32, 2)
        if k < page.object:
            screen.blend(0x3F42, self.add)
            return
        screen.blend(0x3F42, _at(page.weights, k - page.object))
        scale = 256 if k == page.object else \
            _at(self.zoom, k - page.object - 1)
        for a0, a1, tile in self.pieces[page.i]:
            screen.scales[len(screen.objects)] = scale, scale
            screen.objects.append(
                ((a0 & 0xFF00 | 0x100) | (a0 + ppu.HIGH // 2) & 0xFF,
                 a1 & 0xFE00 | (a1 + ppu.WIDE // 2) & 0x1FF,
                 (tile + self.zoom_tile) & 0xFFFF))

    def _shadow_frame(self, clip, page, k, screen):
        j = k - page.shadow
        screen.text(0, 0, page.map, page.wide, 0, -_at(page.x, j),
                    -_at(page.y, j))
        screen.blend(0x3E41, _at(page.dark, j) << 8)
        for start, _, frames in page.wipes:
            if start <= k < start + clip.n.grimoire_wipe:
                screen.window(ppu.lines(frames[k - start]), 0x3E, 0x3F)
        # the masks of the small drawings hide the objects in them
        screen.window(None, 0x2F, 0x3F)
