#!/usr/bin/env python3
"""Each battle map drawn whole, as indexed PNGs with transparency.

    python -m ffta.field.render_maps <rom> [outdir]      # default assets/maps

outdir/NNN/ground.png and props.png are the two layers, picture.png the props
over the ground.  A pixel's index is bank * 16 + colour of the map's palette;
colour 0 of every bank is clear.  Animated tiles show their first frame.
BG entries and drawing order: docs/formats/maps.md.
"""
import os
import sys

import numpy as np

from ffta.field import mapdata
from ffta.gfx import screens_gba
from ffta.pic import draw, gba

SIZE = 512                          # the map picture, pixels
CLEAR = [bank * 16 for bank in range(16)]


def tile_memory(data):
    """uint8 (1024, 8, 8): the tile VRAM of a map, its animations not copied
    there yet."""
    memory = np.zeros((1024, 8, 8), np.uint8)       # what an entry can name
    base = data['tile_base']
    block = gba.tiles(data['tiles'], 4)[:max(0, len(memory) - base)]
    memory[base:base + len(block)] = block
    return memory


def animations(data):
    """[(first VRAM tile, tiles, pixels, [(duration, offset)])] of a map's
    animations, in the order they are copied."""
    return [((a['dest'] & 0xFFFF) // 32, a['size'] // 32,
             gba.tiles(a['tiles'], 4), a['frames'])
            for _, a in sorted(data['anims'].items())]


def copied(memory, anims, shown):
    """A copy of `memory` with frame shown[n] of animation n copied over it."""
    memory = memory.copy()
    for (first, count, pixels, frames), n in zip(anims, shown):
        block = pixels[frames[n][1]:frames[n][1] + count]
        block = block[:max(0, len(memory) - first)]
        memory[first:first + len(block)] = block
    return memory


def layer_rows(data, layer):
    """One layer as SIZE rows of palette indices."""
    anims = animations(data)
    memory = copied(tile_memory(data), anims, [0] * len(anims))
    entries = np.frombuffer(data['layers'], '<u2', 4096, layer * 8192)
    numbers = draw.text_map(memory, entries, 64).numbers
    draw.cells_of(numbers)[entries.reshape(64, 64) == 0] = 0    # shows nothing
    return [bytearray(row) for row in numbers]


def export(rom, outdir):
    for number in range(1, mapdata.COUNT + 1):
        data = mapdata.read_map(rom, number)
        colours = screens_gba.palette(data['palette'])
        colours += [(0, 0, 0)] * (256 - len(colours))
        props, ground = layer_rows(data, 0), layer_rows(data, 1)
        over = [bytes(p or g for p, g in zip(a, b))
                for a, b in zip(props, ground)]
        folder = os.path.join(outdir, '%03d' % number)
        for name, rows in (('ground', ground), ('props', props),
                           ('picture', over)):
            screens_gba.write_indexed(os.path.join(folder, name + '.png'), rows,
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
