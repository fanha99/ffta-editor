#!/usr/bin/env python3
"""Each battle map drawn whole, as indexed PNGs with transparency.

    python -m ffta.field.render_maps <rom> [outdir]      # default assets/maps

outdir/NNN/ground.png and props.png are the two layers, picture.png the props
over the ground.  A pixel's index is bank * 16 + colour of the map's palette;
colour 0 of every bank is clear.  Animated tiles show their first frame.
BG entries and drawing order: docs/formats/maps.md.
"""
import os
import struct
import sys

from ffta.field import mapdata
from ffta.gfx import screens_gba as gba

SIZE = 512                          # the map picture, pixels
CLEAR = [bank * 16 for bank in range(16)]


def layer_rows(data, layer):
    """One layer as SIZE rows of palette indices."""
    tiles, base = data['tiles'], data['tile_base']
    moving = {}                     # VRAM tile -> (tiles, offset) of frame 0
    for _, anim in sorted(data['anims'].items()):
        first = (anim['dest'] & 0xFFFF) // 32
        for k in range(anim['size'] // 32):
            moving[first + k] = anim['tiles'], 32 * (anim['frames'][0][1] + k)
    entries = struct.unpack_from('<4096H', data['layers'], layer * 8192)
    rows = [bytearray(SIZE) for _ in range(SIZE)]
    for cell, e in enumerate(entries):
        if not e:
            continue
        raw = e & 0x3FF
        if raw in moving:
            source, at = moving[raw]
        elif 0 <= raw - base < len(tiles) // 32:
            source, at = tiles, 32 * (raw - base)
        else:
            continue
        flip_x, flip_y, bank = e >> 10 & 1, e >> 11 & 1, e >> 12
        left, top = cell % 64 * 8, cell // 64 * 8
        for y in range(8):
            row = rows[top + y]
            sy = 7 - y if flip_y else y
            for x in range(8):
                sx = 7 - x if flip_x else x
                v = source[at + sy * 4 + sx // 2] >> (sx & 1) * 4 & 15
                if v:
                    row[left + x] = bank * 16 + v
    return rows


def export(rom, outdir):
    for number in range(1, mapdata.COUNT + 1):
        data = mapdata.read_map(rom, number)
        colours = gba.palette(data['palette'])
        colours += [(0, 0, 0)] * (256 - len(colours))
        props, ground = layer_rows(data, 0), layer_rows(data, 1)
        over = [bytes(p or g for p, g in zip(a, b))
                for a, b in zip(props, ground)]
        folder = os.path.join(outdir, '%03d' % number)
        for name, rows in (('ground', ground), ('props', props),
                           ('picture', over)):
            gba.write_indexed(os.path.join(folder, name + '.png'), rows,
                              colours[:256], transparent=CLEAR)
    return mapdata.COUNT


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    outdir = argv[1] if len(argv) > 1 else 'assets/maps'
    print('%d maps -> %s' % (export(rom, outdir), outdir))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
