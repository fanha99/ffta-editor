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
from ffta.pic import cut, gba
from ffta.pic.bgr import same
from ffta.pic.model import Piece, Tiles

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
    cells: [((left, top, width, height), pieces)], the pieces (resource, byte
    offset, x, y, hflip, vflip, palette bank) of the 8x8 tiles, the bottom one
    first.  What of a piece reaches past its cell is not written."""

    def __init__(self, name, bpp, width, height, colours, cells):
        self.name, self.bpp = name, bpp
        self.width, self.height = width, height
        self.colours, self.cells = colours, cells
        self.pieces = [q for _, found in cells for q in found]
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

    def lying(self, changed=None):
        """The cut.Places of the cells where the bool array `changed` is set,
        of all cells without it."""
        out = cut.Places({}, {}, self.bpp)
        for (left, top, width, height), pieces in self.cells:
            if changed is not None \
                    and not changed[top:top + height, left:left + width].any():
                continue
            found = self._cell((left, top, width, height), pieces)
            out.under.update(((x + left, y + top), under)
                             for (x, y), under in found.under.items())
            out.values.update(found.values)
        return out

    def _cell(self, box, pieces):
        """cut.places of one cell, the tiles of its pieces put side by side."""
        bpp, size = self.bpp, 8 * self.bpp
        blocks = {}                 # (resource, offset) -> tile number here
        laid = []
        for r, off, x, y, hf, vf, bank in reversed(pieces):     # front first
            n = blocks.setdefault((r, off), len(blocks))
            laid.append(Piece(x, y, 8, 8, n * (bpp // 4), bank, hf, vf, bpp))
        data = b''.join(bytes(r.data[off:off + size]) for r, off in blocks)
        found = list(blocks)

        def key(i):
            r, off = found[i // 64]
            return pixel(r, off, bpp, i % 8, i % 64 // 8)

        return cut.places(Tiles(gba.tiles(data, bpp), bpp, self.name), laid,
                          box, key)

    @property
    def places(self):
        """{(x, y): [(pixel, palette bank), ...]} bottom first."""
        if self._places is None:
            self._places = self.lying().under
        return self._places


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
    cells, bpp = [], 4
    for n in made['shown']:
        pieces = []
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
        cells.append(((column * width, row * height, width, height), pieces))
    colours = X.colours(rom, [(int(p['source'], 16), p['first'], p['count'])
                              for p in entry['palette']])
    return Picture('banks/%s/sheet' % entry['name'], bpp,
                   made['across'] * width, made['rows'] * height, colours,
                   cells)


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


def _array(rows):
    """uint8 (h, w) of rows of colour numbers."""
    return np.frombuffer(b''.join(map(bytes, rows)),
                         np.uint8).reshape(len(rows), -1)


def plan(rom, store, indir, loose):
    """(edits, changed): {tile pixel: colour} of the bank sheets under `indir`
    that were edited, and their names.  `loose` is what the tile sheets and
    tilemapped pictures change already, {(resource, offset, bpp): (rows,
    where)}.  Raises ValueError for what cannot be stored; writes nothing."""
    edited, changed = [], []        # (name, Places, was, now), names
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
        was, new = _array(was), _array(new)
        edited.append((p.name, p.lying(was != new), was, new))
    if not edited:
        return {}, changed

    already = {}                    # tile pixel -> (colour, where)
    for (r, off, bpp), (rows, where) in loose.items():
        for j in range(8):
            for i in range(8):
                s = pixel(r, off, bpp, i, j)
                if rows[j][i] != value(s):
                    already[s] = rows[j][i], where
    return cut.changes(edited, already), changed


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
