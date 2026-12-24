#!/usr/bin/env python3
"""Put edited screen sheets (screens/banks/<name>/sheet.png, banks.py) back
into the tiles.  Part of screens_import: plan() here.

Only pixels that differ from what the ROM draws are written, into the tile
each comes from, however the piece is flipped.  A tile shown in several places
(of these sheets, a tile sheet or a tilemapped picture) takes the one change
made to it; two different changes are refused, as are pixels no piece covers,
another size and other colours.  screens/banks/coverage.json says which tile
sheets the banks cover.
"""
import json
import os

import numpy as np

from ffta.gfx import banks
from ffta.gfx import screens_assets as A
from ffta.gfx import screens_export as X
from ffta.gfx.screens_gba import read_indexed, tile
from ffta.pic.bgr import same

INDEX = 'banks/coverage.json'


def value(pixel):
    """The colour a tile pixel holds now.  A pixel is (resource, byte offset,
    nibble or None)."""
    r, at, high = pixel
    return r.data[at] if high is None else r.data[at] >> 4 * high & 15


def put(pixel, v):
    r, at, high = pixel
    if high is None:
        r.data[at] = v
    else:
        r.data[at] = r.data[at] & 0x0F | v << 4 if high \
            else r.data[at] & 0xF0 | v


def pixel(r, off, bpp, i, j):
    """Pixel (i, j) of the tile at byte `off` of a resource."""
    if bpp == 8:
        return r, off + 8 * j + i, None
    return r, off + 4 * j + i // 2, i & 1


class Picture:
    """A bank's sheet.png.  name: its path under screens/ without '.png'.
    pieces: (resource, byte offset, x, y, hflip, vflip, palette bank) of the
    8x8 tiles, the bottom one first."""

    def __init__(self, name, bpp, width, height, colours, pieces):
        self.name, self.bpp = name, bpp
        self.width, self.height = width, height
        self.colours, self.pieces = colours, pieces
        self._places = None

    def _inside(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def render(self):
        rows = [bytearray(self.width) for _ in range(self.height)]
        size = 8 * self.bpp
        for r, off, x, y, hf, vf, bank in self.pieces:
            found = tile(r.data[off:off + size], 0, self.bpp)
            for j in range(8):
                row = found[7 - j if vf else j]
                for i in range(8):
                    v = row[7 - i if hf else i]
                    if v and self._inside(x + i, y + j):
                        rows[y + j][x + i] = v + 16 * bank
        return rows

    @property
    def places(self):
        """{(x, y): [(pixel, palette bank), ...]} bottom first."""
        if self._places is None:
            self._places = out = {}
            for r, off, x, y, hf, vf, bank in self.pieces:
                for j in range(8):
                    for i in range(8):
                        if self._inside(x + i, y + j):
                            out.setdefault((x + i, y + j), []).append((pixel(
                                r, off, self.bpp, 7 - i if hf else i,
                                7 - j if vf else j), bank))
        return self._places


def _shown(picture, sources, wanted):
    """(index, pixel that gives it) with the edits `wanted` made."""
    for source, bank in reversed(sources):
        v = wanted[source][0] if source in wanted else value(source)
        if v:
            return v + 16 * bank if picture.bpp == 4 else v, source
    return 0, None


def picture(rom, store, entry):
    """The Picture of one bank, or None if it shows nothing."""
    made = banks.layout(rom, banks.vram(store, entry), entry)
    if made is None:
        return None
    backing = {}                    # VRAM byte -> (resource, offset)
    for t in entry['tiles']:
        r = store.get(int(t['source'], 16), t['codec'],
                      t['length'] if t['codec'] == 'raw' else None)
        at = int(t['vram'], 16) - banks.vram_base(entry)
        for k in range(min(t['length'], len(r.data))):
            backing[at + k] = r, k
    add = entry.get('tile_add', 0)
    width, height = made['width'], made['height']
    pieces, bpp = [], 4
    for n in made['shown']:
        column, row = made['cells'][n]
        cx = column * width - made['left']
        cy = row * height - made['top']
        for number, x, y, wide, high, hf, vf, bank, bpp in \
                reversed(made['found'][n]):
            step = bpp // 4
            first = (number + add) // step
            for k in range(wide * high):
                c, q = k % wide, k // wide
                if hf:
                    c = wide - 1 - c
                if vf:
                    q = high - 1 - q
                at = (first + k) * 8 * bpp
                if at in backing:
                    r, off = backing[at]
                    if off + 8 * bpp <= len(r.data):
                        pieces.append((r, off, cx + x + 8 * c,
                                       cy + y + 8 * q, hf, vf,
                                       bank if bpp == 4 else 0))
    colours = X.colours(rom, [(int(p['source'], 16), p['first'], p['count'])
                              for p in entry['palette']])
    return Picture('banks/%s/sheet' % entry['name'], bpp,
                   made['across'] * width, made['rows'] * height, colours,
                   pieces)


def pictures(rom, store):
    """Every bank's Picture, its pixels in `store`'s resources."""
    return [p for e in banks.known() for p in [picture(rom, store, e)] if p]


# ------------------------------------------------------------- coverage

def coverage(rom, store, shown):
    """{tile sheet: (covered, non-blank)}: a tile is covered when every pixel
    it draws is on top somewhere in a bank's sheet."""
    seen = {}                   # (resource, bpp) -> which pixels are on top
    for p in shown:
        _on_top(p, seen)
    out = {}
    for sheet in A.SHEETS:
        r, a, b = store.tiles(sheet.tiles)
        size = 8 * sheet.bpp
        count = max(0, (b - a) // size)
        dots = _dots(r, sheet.bpp)
        first = a * 8 // sheet.bpp
        drawn = dots[first:first + 64 * count].reshape(count, 64) != 0
        top = seen.get((r, sheet.bpp), np.zeros(len(dots), bool))
        top = top[first:first + 64 * count].reshape(count, 64)
        used = drawn.any(1)
        out[sheet.name] = (int((used & (top | ~drawn).all(1)).sum()),
                           int(used.sum()))
    return out


def _dots(r, bpp):
    """The colour number of every pixel of a resource."""
    data = np.frombuffer(bytes(r.data), np.uint8)
    return data if bpp == 8 else np.stack((data & 15, data >> 4), 1).ravel()


def _on_top(p, seen):
    """Note in `seen` the pixels of tiles that show in Picture `p`."""
    shown = np.full((p.height + 16, p.width + 16), -1)
    places, start, dots = {}, 0, {}
    square = np.arange(64).reshape(8, 8)
    for r, off, x, y, hf, vf, _ in p.pieces:
        if r not in places:
            dots[r] = _dots(r, p.bpp)
            places[r] = start
            start += len(dots[r])
        if not (-8 < x < p.width and -8 < y < p.height):
            continue
        at = square[::-1 if vf else 1, ::-1 if hf else 1] + off * 8 // p.bpp
        part = shown[y + 8:y + 16, x + 8:x + 16]
        part[:] = np.where(dots[r][at] != 0, places[r] + at, part)
    shown = np.unique(shown[8:8 + p.height, 8:8 + p.width])
    for r, first in places.items():
        mine = shown[(shown >= first) & (shown < first + len(dots[r]))] - first
        seen.setdefault((r, p.bpp), np.zeros(len(dots[r]), bool))[mine] = True


def export_coverage(rom, out):
    """Write OUT/banks/coverage.json."""
    store = X.Store(rom)
    found = coverage(rom, store, pictures(rom, store))
    path = os.path.join(out, *INDEX.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='\n') as f:
        json.dump({'covered': sorted(n for n, (got, of) in found.items()
                                     if got == of),
                   'tiles': found}, f, indent=1)
    return found


# ------------------------------------------------------------- import

def _read(path, p):
    """The indices of an edited sheet, 0 where clear."""
    rows, pal = read_indexed(path)
    if (len(rows), len(rows[0])) != (p.height, p.width):
        raise ValueError('%s is %dx%d, must stay %dx%d'
                         % (p.name, len(rows[0]), len(rows), p.width,
                            p.height))
    for v in sorted({v for row in rows for v in row}):
        clear = not v % 16 if p.bpp == 4 else not v
        if not clear and (v >= len(pal) or not same(pal[v], p.colours[v])):
            raise ValueError('%s: the palette was changed (colour %d); keep '
                             'the exported palette' % (p.name, v))
    if p.bpp == 4:
        return [[v if v % 16 else 0 for v in row] for row in rows]
    return rows


def plan(rom, store, indir, loose):
    """(edits, changed): {tile pixel: colour} of the bank sheets under `indir`
    that were edited, and their names.  `loose` is what the tile sheets and
    tilemapped pictures change already, {(resource, offset, bpp): (rows,
    where)}.  Raises ValueError for what cannot be stored; writes nothing."""
    changes, changed = [], []
    if not os.path.isdir(os.path.join(indir, 'banks')):
        return {}, []
    for p in pictures(rom, store):
        path = os.path.join(indir, *(p.name + '.png').split('/'))
        if not os.path.exists(path):
            continue
        new, was = _read(path, p), p.render()
        if all(bytes(a) == bytes(b) for a, b in zip(was, new)):
            continue
        changed.append(p.name)
        for y in range(p.height):
            for x in range(p.width):
                if new[y][x] == was[y][x]:
                    continue
                if (x, y) not in p.places:
                    raise ValueError('%s, pixel %d,%d: no piece covers it, it '
                                     'cannot be stored' % (p.name, x, y))
                changes.append((p, x, y, p.places[x, y], was[y][x],
                                new[y][x]))
    if not changes:
        return {}, changed

    wanted = {}                     # tile pixel -> (colour, where)
    for (r, off, bpp), (rows, where) in loose.items():
        for j in range(8):
            for i in range(8):
                s = pixel(r, off, bpp, i, j)
                if rows[j][i] != value(s):
                    wanted[s] = rows[j][i], where

    def want(source, v, who):
        first = wanted.setdefault(source, (v, who))
        if first[0] != v:
            raise ValueError('one tile pixel is changed two ways: %s (colour '
                             '%d) and %s (colour %d)'
                             % (first[1], first[0], who, v))

    def where(p, x, y):
        return '%s, pixel %d,%d' % (p.name, x, y)

    def wrong(p, x, y, v):
        return ValueError('%s: colour %d is not of the palette bank of the '
                          'piece there' % (where(p, x, y), v))

    later = []                      # drawn where nothing showed
    for p, x, y, sources, old, v in changes:
        if not v:
            for source, _ in sources:
                want(source, 0, where(p, x, y))
        elif old:
            source = _shown(p, sources, {})[1]
            bank = next(b for s, b in reversed(sources) if s == source)
            if p.bpp == 4 and v >> 4 != bank:
                raise wrong(p, x, y, v)
            want(source, v & 15 if p.bpp == 4 else v, where(p, x, y))
        else:
            later.append((p, x, y, sources, v))
    for p, x, y, sources, v in later:
        fit = [s for s, b in sources if p.bpp == 8 or b == v >> 4]
        if not fit:
            raise wrong(p, x, y, v)
        c = v & 15 if p.bpp == 4 else v
        best = next((s for s in reversed(fit)
                     if s in wanted and wanted[s][0] == c), fit[-1])
        want(best, c, where(p, x, y))
    for p, x, y, sources, _, v in changes:
        got, source = _shown(p, sources, wanted)
        if got != v:
            raise ValueError('overlapping pieces are changed two ways: %s '
                             '(colour %d) and %s (colour %d)'
                             % (wanted[source][1] if source in wanted
                                else 'what lies over it', got,
                                where(p, x, y), v))
    return {s: w[0] for s, w in wanted.items() if w[0] != value(s)}, changed


def affected(rom, store, indir):
    """Names of the pictures that now look different, in `store`, and whose
    file under `indir` does not already show it."""
    before = X.Store(rom)
    touched = {key for key, r in store.cache.items() if r.data != r.original}
    if not touched:
        return []

    def uses(tiles):
        return any(k[0] == t.addr and k[1] == t.codec for t in tiles
                   for k in touched)

    def differs(name, old, new):
        if all(bytes(a) == bytes(b) for a, b in zip(old, new)):
            return False
        path = os.path.join(indir, *(name + '.png').split('/'))
        if not os.path.exists(path):
            return True
        rows = read_indexed(path)[0]
        return len(rows) != len(new) or any(
            bytes(a) != bytes(b) for a, b in zip(rows, new))

    out = []
    for e in banks.known():
        if not any(k[0] == int(t['source'], 16) for t in e['tiles']
                   for k in touched):
            continue
        new = picture(rom, store, e)
        if new and differs(new.name, picture(rom, before, e).render(),
                           new.render()):
            out.append(new.name)
    for s in A.SHEETS:
        if uses([s.tiles]) and differs(s.name, X.render_sheet(before, s),
                                       X.render_sheet(store, s)):
            out.append(s.name)
    for p in X.pictures(rom):
        if uses(p.tiles) and differs(p.name, X.render_picture(before, p),
                                     X.render_picture(store, p)):
            out.append(p.name)
    return out
