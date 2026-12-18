#!/usr/bin/env python3
"""A picture of flat ground -> a map directory for mapdata.py.

    python tools/picmap.py <rom> PICTURE.png DIR X0 Y0 X1 Y1

PICTURE is 512x512 (RGB, RGBA or indexed; transparent pixels stay empty) and is
drawn as the ground layer exactly as given.  X0..X1, Y0..Y1 are the terrain
tiles units may stand on, all at one height.  Tile (x, y) is the 32x16 diamond
centred on pixel (256 + 16*(x-y), 244 + 8*(x+y)); draw the picture to that grid.

Limits: 1023 different 8x8 tiles and 8 palettes of 15 colours.  Colours are
coarsened until they fit.  Everything is on the ground layer, so nothing in the
picture hides a unit.
"""
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import mapdata

SIZE = 512
HEIGHT = 2              # the flat height the projection above is for
TEMPLATE = 1            # supplies the sky gradient


def read_png(path):
    """Rows of (r, g, b) or None where transparent. 8 bits, not interlaced."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('%s is not a PNG' % path)
    at, idat, plte, trns, head = 8, b'', b'', b'', None
    while at < len(data):
        n, kind = struct.unpack_from('>I4s', data, at)
        body = data[at + 8:at + 8 + n]
        if kind == b'IHDR':
            head = struct.unpack('>IIBBBBB', body)
        elif kind == b'PLTE':
            plte = body
        elif kind == b'tRNS':
            trns = body
        elif kind == b'IDAT':
            idat += body
        at += 12 + n
    w, h, depth, colour, _, _, interlace = head
    if depth != 8 or interlace or colour not in (2, 3, 6):
        raise ValueError('%s: save it as 8-bit RGB, RGBA or indexed, not '
                         'interlaced' % path)
    bpp = {2: 3, 3: 1, 6: 4}[colour]
    raw, stride = zlib.decompress(idat), w * bpp
    prev, rows = bytearray(stride), []
    for y in range(h):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if kind == 1:
                line[i] = line[i] + a & 255
            elif kind == 2:
                line[i] = line[i] + b & 255
            elif kind == 3:
                line[i] = line[i] + (a + b) // 2 & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = line[i] + (a if pa <= pb and pa <= pc
                                     else b if pb <= pc else c) & 255
        prev = line
        if colour == 3:
            rows.append([None if v < len(trns) and not trns[v]
                         else tuple(plte[3 * v:3 * v + 3]) for v in line])
        else:
            rows.append([None if bpp == 4 and line[i + 3] < 128
                         else tuple(line[i:i + 3])
                         for i in range(0, stride, bpp)])
    return rows


def _pack(tiles):
    """Give every tile a palette that holds its colours.  None if 8 are few."""
    banks = []
    order = sorted({frozenset(c for c in t if c is not None) for t in tiles},
                   key=len, reverse=True)
    for colours in order:
        if len(colours) > 15:
            return None
        best = min((b for b in banks if len(b | colours) <= 15),
                   key=lambda b: len(colours - b), default=None)
        if best is None:
            banks.append(set(colours))
        else:
            best |= colours
    return banks if len(banks) <= 8 else None


def convert(rows):
    """(tiles, palette, layer1 words) for a 512x512 picture."""
    if len(rows) != SIZE or len(rows[0]) != SIZE:
        raise ValueError('the picture must be %dx%d' % (SIZE, SIZE))
    for shift in range(3, 8):               # BGR555, then coarser
        def colour(p):
            if p is None:
                return None
            r, g, b = (v >> shift << (shift - 3) for v in p)
            return r | g << 5 | b << 10
        cells = [[colour(rows[y + j][x + i]) for j in range(8)
                  for i in range(8)]
                 for y in range(0, SIZE, 8) for x in range(0, SIZE, 8)]
        banks = _pack(cells)
        if banks:
            break
    else:
        raise ValueError('too many colours for 8 palettes of 15')
    lists = [sorted(b) for b in banks]
    tiles, seen, words = [bytes(32)], {bytes(32): 0}, []
    for cell in cells:
        if all(c is None for c in cell):
            words.append(0)
            continue
        used = {c for c in cell if c is not None}
        bank = next(i for i, b in enumerate(banks) if used <= b)
        px = [0 if c is None else lists[bank].index(c) + 1 for c in cell]
        for flip in range(4):               # bit 0 across, bit 1 down
            turned = [px[(7 - y if flip & 2 else y) * 8
                         + (7 - x if flip & 1 else x)]
                      for y in range(8) for x in range(8)]
            tile = bytes(turned[i] | turned[i + 1] << 4
                         for i in range(0, 64, 2))
            if tile in seen:
                break
        else:
            flip, tile = 0, bytes(px[i] | px[i + 1] << 4
                                  for i in range(0, 64, 2))
            seen[tile] = len(tiles)
            tiles.append(tile)
        words.append(seen[tile] | flip << 10 | bank << 12)
    if len(tiles) > 1024:
        raise ValueError('%d different tiles; 1023 is the limit' % len(tiles))
    palette = [c for b in lists + [[]] * (8 - len(lists))
               for c in [0] + b + [0] * (15 - len(b))]
    return b''.join(tiles), struct.pack('<%dH' % len(palette), *palette), words


def standing(area):
    """(clipping, terrain) for units on the tiles of `area` = x0, y0, x1, y1."""
    x0, y0, x1, y1 = area
    if not (0 <= x0 <= x1 <= 15 and 0 <= y0 <= y1 <= 15):
        raise ValueError('tiles run 0..15')
    clip, grid = [0] * 4096, bytearray(512)
    for ty in range(y0, y1 + 1):
        for tx in range(x0, x1 + 1):
            grid[2 * (ty * 16 + tx)] = HEIGHT
            cx = (256 + 16 * (tx - ty) - 16) // 16
            cy = (244 + 8 * (tx + ty) - 4) // 8
            for x in (cx, cx + 1):
                clip[2048 + cy * 32 + x] = tx | HEIGHT << 5 | ty << 10
    return struct.pack('<4096H', *clip), bytes(grid)


def map_data(rows, area):
    """What mapdata.add_maps and write_dir take."""
    tiles, palette, words = convert(rows)
    clip, grid = standing(area)
    layers = bytes(0x2000) + struct.pack('<4096H', *words)
    return {'template': TEMPLATE, 'tile_base': 0, 'tiles': tiles,
            'palette': palette, 'layers': layers, 'clip': clip,
            'terrain': grid, 'animation': False}


def main(argv):
    if len(argv) != 7:
        print(__doc__)
        return 2
    data = map_data(read_png(argv[1]), tuple(map(int, argv[3:])))
    mapdata.write_dir(data, argv[2])
    print('%d tiles -> %s' % (len(data['tiles']) // 32, argv[2]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
