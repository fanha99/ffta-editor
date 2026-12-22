#!/usr/bin/env python3
"""Export world-map, title, opening, menu and ending pictures as indexed PNGs.

  python -m ffta.gfx.screens_export ROM [OUTDIR]         default assets/screens

Every PNG under OUTDIR can be edited and written back with screens_import.py.
OUTDIR/preview/ holds composites that are for looking at only.
"""
import json, os, struct, sys
from ffta.gfx import screens_assets as A
from ffta.gfx.screens_codec import BASE, Resource
from ffta.gfx.screens_gba import palette, render_map, tile, to_bgr, write_indexed

BACK = (255, 0, 255)


class Store:
    """Resources shared between pictures, decoded once."""

    def __init__(self, rom):
        self.rom, self.cache = rom, {}

    def get(self, addr, codec, size=None):
        key = (addr, codec, size)
        if key not in self.cache:
            self.cache[key] = Resource(self.rom, addr, codec, size)
        return self.cache[key]

    def tiles(self, t):
        """(resource, start, end) of a Tiles slice."""
        r = self.get(t.addr, t.codec, t.size)
        end = len(r.data) if t.length is None else t.start + t.length
        return r, t.start, end


def colours(rom, spec):
    pal = [(0, 0, 0)] * 256
    for addr, first, n in spec:
        o = addr - BASE
        pal[first:first + n] = palette(rom[o:o + 2 * n])
    pal[0] = BACK
    return pal


def map_entries(store, m):
    size = 2 * m.count if m.codec == 'raw' else None
    r = store.get(m.addr, m.codec, size)
    return r, list(struct.unpack_from('<%dH' % m.count, r.data))


def tile_space(store, pic):
    """The bytes the map's tile numbers index, as it sits in VRAM."""
    size = 8 * pic.bpp
    buf = bytearray(1024 * size)
    for t in pic.tiles:
        r, a, b = store.tiles(t)
        buf[t.at * size:t.at * size + b - a] = r.data[a:b]
    return buf[:1024 * size]


def render_picture(store, pic):
    _, entries = map_entries(store, pic.map)
    return render_map(entries, pic.map.width, tile_space(store, pic), pic.bpp)


def sheet_cells(sheet, ntiles):
    """(bw, bh, bank) of each sprite, in tile order, covering ntiles."""
    if isinstance(sheet.block, list):
        cells = list(sheet.block)
    else:
        bw, bh = sheet.block
        banks = sheet.banks
        cells = [(bw, bh, banks if isinstance(banks, int)
                  else banks[min(i, len(banks) - 1)])
                 for i in range(ntiles // (bw * bh))]
    done = sum(w * h for w, h, _ in cells)
    last = cells[-1][2] if cells else 0
    cells += [(1, 1, last)] * (ntiles - done)
    return cells


def sheet_layout(sheet, ntiles):
    """(x, y, bank) of every tile, and the sheet's size in tiles.  Each
    sprite's tiles run left to right, then down (1D OBJ mapping)."""
    pos, x, y, tall, wide = [], 0, 0, 0, 0
    for bw, bh, bank in sheet_cells(sheet, ntiles):
        if x + bw > sheet.cols:
            x, y, tall = 0, y + tall, 0
        pos += [(x + i, y + j, bank) for j in range(bh) for i in range(bw)]
        x += bw
        tall, wide = max(tall, bh), max(wide, x)
    return pos[:ntiles], wide, y + tall


def render_sheet(store, sheet):
    r, a, b = store.tiles(sheet.tiles)
    size = 8 * sheet.bpp
    ntiles = (b - a) // size
    pos, w, h = sheet_layout(sheet, ntiles)
    img = [bytearray(w * 8) for _ in range(h * 8)]
    for n, (x, y, bank) in enumerate(pos):
        if sheet.bpp == 8:
            bank = 0
        for j, row in enumerate(tile(r.data[a:b], n, sheet.bpp)):
            img[y * 8 + j][x * 8:x * 8 + 8] = bytes(p + 16 * bank if p else 0 for p in row)
    return img


def pictures(rom):
    return A.PICTURES + A.ending(rom)


def blend(top, under, eva=13, evb=8):
    return tuple(c << 3 | c >> 2 for c in
                 (min(31, ((a >> 3) * eva + (b >> 3) * evb) >> 4)
                  for a, b in zip(top, under)))


def worldmap_preview(store, rom, patches):
    """RGB rows of the whole map as the screen blends it (BLDALPHA 13/8)."""
    by = {p.name: p for p in A.PICTURES}
    bg = render_picture(store, by['worldmap/background'])
    land_res, land = map_entries(store, by['worldmap/island'].map)
    if patches:
        for name, x, y in (('worldmap/patch_slot9', 24, 8),
                           ('worldmap/patch_slot28', 4, 18)):
            m = by[name].map
            _, e = map_entries(store, m)
            for j in range(m.count // m.width):
                for i in range(m.width):
                    land[(y + j) * 32 + x + i] = e[j * m.width + i]
    top = render_map(land, 32, tile_space(store, by['worldmap/island']), 4)
    pal = colours(rom, A.WM_BG)
    pal[0] = palette(rom[A.WM_BG[0][0] - BASE:][:2])[0]
    rows = []
    for y in range(352):
        row = bytearray()
        for x in range(256):
            u, t = bg[y][x], top[y][x]
            row += bytes(blend(pal[t], pal[u]) if t else pal[u])
        rows.append(row)
    return rows


def export(rom, out):
    store = Store(rom)
    index = []
    for p in pictures(rom):
        img = render_picture(store, p)
        write_indexed('%s/%s.png' % (out, p.name), img, colours(rom, p.pal), [0])
        index.append({'name': p.name, 'kind': 'picture', 'bpp': p.bpp,
                      'size': [len(img[0]), len(img)], 'note': p.note,
                      'tilemap': '0x%08X' % p.map.addr,
                      'tiles': ['0x%08X %s' % (t.addr, t.codec) for t in p.tiles],
                      'palette': ['0x%08X' % a for a, _, _ in p.pal]})
    for s in A.SHEETS:
        img = render_sheet(store, s)
        write_indexed('%s/%s.png' % (out, s.name), img, colours(rom, s.pal), [0])
        index.append({'name': s.name, 'kind': 'sheet', 'bpp': s.bpp,
                      'size': [len(img[0]), len(img)], 'note': s.note,
                      'tiles': ['0x%08X %s' % (s.tiles.addr, s.tiles.codec)],
                      'palette': ['0x%08X' % a for a, _, _ in s.pal]})
    for name, patches in (('worldmap', False), ('worldmap_all_slots', True)):
        rows = worldmap_preview(store, rom, patches)
        os.makedirs(out + '/preview', exist_ok=True)
        pixels = [[tuple(row[i:i + 3]) for i in range(0, len(row), 3)]
                  for row in rows]
        found = sorted({c for row in pixels for c in row})
        number = {c: i for i, c in enumerate(found)}
        write_indexed('%s/preview/%s.png' % (out, name),
                      [bytes(number[c] for c in row) for row in pixels], found)
    with open(out + '/index.json', 'w') as f:
        json.dump(index, f, indent=1)
    return index


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    idx = export(open(sys.argv[1], 'rb').read(),
                 sys.argv[2] if len(sys.argv) > 2 else 'assets/screens')
    print('%d PNGs (%d pictures, %d sheets) and 2 previews'
          % (len(idx), sum(e['kind'] == 'picture' for e in idx),
             sum(e['kind'] == 'sheet' for e in idx)))
