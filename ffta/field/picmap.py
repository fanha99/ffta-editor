#!/usr/bin/env python3
"""Pictures of ground and of things standing on it -> a map directory.

    python -m ffta.field.picmap <rom> GROUND.png DIR X0 Y0 X1 Y1
                           [--heights FILE] [--prop THING.png X Y H]...

The pictures are 512x512 (RGB, RGBA or indexed; transparent pixels stay empty)
and are drawn exactly as given.  X0..X1, Y0..Y1 are the terrain tiles units may
stand on, at height 2.  --heights replaces them by a file of 16 rows (y) of 16
numbers (x): a height 1..31, or 0 for no tile.

Tile (x, y) at height h is the 32x16 diamond centred on pixel
(256 + 16*(x-y), 244 + 8*(x+y) - 8*(h-2)); draw the ground to that grid.

--prop draws THING over the ground, as an object H height units tall standing
on tile (X, Y): a unit lower than its top, on that tile or behind it, is hidden
by it.  One picture for each object.

Limits: 1023 different 8x8 tiles and 8 palettes of 15 colours, over all the
pictures together.  Colours are coarsened until they fit.
"""
import json
import os
import struct
import sys
import zlib


from ffta.field import mapdata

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


def quantise(pictures):
    """(64 colours of each 8x8 cell of each picture, the colour sets of the
    palettes that hold them)."""
    for shift in range(3, 8):               # BGR555, then coarser
        def colour(p):
            if p is None:
                return None
            r, g, b = (v >> shift << (shift - 3) for v in p)
            return r | g << 5 | b << 10
        cells = [[colour(rows[y + j][x + i]) for j in range(8)
                  for i in range(8)]
                 for rows in pictures
                 for y in range(0, len(rows), 8)
                 for x in range(0, len(rows[0]), 8)]
        banks = _pack(cells)
        if banks:
            return cells, banks
    raise ValueError('too many colours for 8 palettes of 15')


def palette_bytes(lists):
    """8 palettes of 16 from up to 8 lists of 15 colours."""
    palette = [c for b in lists + [[]] * (8 - len(lists))
               for c in [0] + b + [0] * (15 - len(b))]
    return struct.pack('<%dH' % len(palette), *palette)


def convert(*pictures):
    """(tiles, palette, words of each picture) for 512x512 pictures."""
    if any(len(r) != SIZE or len(r[0]) != SIZE for r in pictures):
        raise ValueError('a picture must be %dx%d' % (SIZE, SIZE))
    cells, banks = quantise(pictures)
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
    n = SIZE // 8 * (SIZE // 8)
    return (b''.join(tiles), palette_bytes(lists),
            *[words[i:i + n] for i in range(0, len(words), n)])


def flat(area):
    """The height grid of tiles x0..x1, y0..y1 of `area`, at height 2."""
    x0, y0, x1, y1 = area
    if not (0 <= x0 <= x1 <= 15 and 0 <= y0 <= y1 <= 15):
        raise ValueError('tiles run 0..15')
    return [[HEIGHT if x0 <= x <= x1 and y0 <= y <= y1 else 0
             for x in range(16)] for y in range(16)]


def standing(heights):
    """(clipping plane 1, terrain) for a 16x16 grid of heights."""
    if len(heights) != 16 or any(len(r) != 16 for r in heights) \
            or any(not 0 <= h <= 31 for r in heights for h in r):
        raise ValueError('heights are 16 rows of 16 numbers 0..31')
    clip, grid = [0] * 2048, bytearray(512)
    # back to front, so the nearer tile keeps a cell two tiles share
    for ty, tx in sorted(((y, x) for y in range(16) for x in range(16)),
                         key=sum):
        h = heights[ty][tx]
        if not h:
            continue
        grid[2 * (ty * 16 + tx)] = h
        cx = (256 + 16 * (tx - ty) - 16) // 16
        cy = (244 + 8 * (tx + ty) - 8 * (h - HEIGHT) - 4) // 8
        for x in (cx, cx + 1):
            if 0 <= cy < 64:
                clip[cy * 32 + x] = tx | h << 5 | ty << 10
    return clip, bytes(grid)


def things(props, heights):
    """(picture, clipping plane 0) of [(rows, x, y, height)]."""
    picture = [[None] * SIZE for _ in range(SIZE)]
    clip = [0] * 2048
    for rows, tx, ty, tall in sorted(props, key=lambda p: p[1] + p[2]):
        if not (0 <= tx <= 15 and 0 <= ty <= 15):
            raise ValueError('tiles run 0..15')
        top = (heights[ty][tx] or HEIGHT) + tall
        if tall < 0 or top > 31:
            raise ValueError('a thing on (%d, %d) may not reach past height '
                             '31' % (tx, ty))
        if len(rows) != SIZE or len(rows[0]) != SIZE:
            raise ValueError('a picture must be %dx%d' % (SIZE, SIZE))
        for y, line in enumerate(rows):
            for x, p in enumerate(line):
                if p is not None:
                    picture[y][x] = p
                    clip[y // 8 * 32 + x // 16] = tx | top << 5 | ty << 10
    return picture, clip


def map_data(rows, area, heights=None, props=()):
    """What mapdata.add_maps and write_dir take."""
    heights = flat(area) if heights is None else heights
    ground, grid = standing(heights)
    over, hides = things(props, heights)
    tiles, palette, layer0, layer1 = convert(over, rows)
    layers = struct.pack('<8192H', *layer0, *layer1)
    return {'template': TEMPLATE, 'tile_base': 0, 'tiles': tiles,
            'palette': palette, 'layers': layers,
            'clip': struct.pack('<4096H', *hides, *ground),
            'terrain': grid, 'animation': False}


def main(argv):
    words, heights, props = [], None, []
    args = iter(argv)
    try:
        for a in args:
            if a == '--heights':
                with open(next(args), encoding='utf-8-sig') as f:
                    heights = [[int(v) for v in line.split()]
                               for line in f if line.strip()]
            elif a == '--prop':
                path = next(args)
                props.append((read_png(path), int(next(args)),
                              int(next(args)), int(next(args))))
            else:
                words.append(a)
        if len(words) != 7:
            print(__doc__)
            return 2
        data = map_data(read_png(words[1]), tuple(map(int, words[3:])),
                        heights, props)
    except (ValueError, StopIteration) as e:
        raise SystemExit(str(e) or 'an option lacks its values')
    mapdata.write_dir(data, words[2])
    print('%d tiles -> %s' % (len(data['tiles']) // 32, words[2]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
