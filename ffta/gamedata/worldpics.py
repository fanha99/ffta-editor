"""The world map's pictures of words: place names and month names.

Both are OBJ tiles in an 'A7' block, not text:

    world/banners/NN.png   name shown under location NN, 40..72 x 16
    world/months/N.png     month N on the date panel, 48 x 16

Indexed PNG, colours 0..15 of one row of the world map's OBJ palette (0 is
clear; the palette is not written back).  Used by ffta/gamedata/worldmap.py.
docs/formats/graphics.md ("World map words").
"""
import os
import struct

from ffta.gfx.screens_codec import Resource, Writer
from ffta.gfx.screens_gba import (palette, put_tile, read_indexed, tile,
                                  write_indexed)

B = 0x08000000
N = 30                                      # locations
BANNERS = 0x083AB42C                        # a7: one entry a tile column
BANNER_WIDTH = 0x08391DE4                   # u8 per location, tiles - 5
BANNER_AT = 0x08391E02                      # u16 per location, 2 * first entry
BANNER_PIECES = 0x08391A48                  # u32 per width: piece list
BANNER_SIZES = 5                            # widths 5..9 tiles
MONTHS = 0x083ACD68                         # a7: 6 entries a month
MONTH_PIECES = 0x083919B0
MONTH_COUNT, MONTH_ENTRIES = 5, 6
MONTH_AT = 0x0839195A                       # u8 per month, 2 * first entry
OBJ_PALETTE = 0x089554B8
BANNER_ROW, MONTH_ROW = 0, 4
ENTRY = 64                                  # bytes an entry: two tiles
# (wide, high) in tiles by OAM shape and size
CELLS = (((1, 1), (2, 2), (4, 4), (8, 8)), ((2, 1), (4, 1), (4, 2), (8, 4)),
         ((1, 2), (1, 4), (2, 4), (4, 8)))


def _pieces(rom, addr):
    """[(tile from the first, x, y, wide, high)] of a piece list."""
    o = addr - B
    found = [struct.unpack_from('<3H', rom, o + 2 + 6 * k)
             for k in range(struct.unpack_from('<H', rom, o)[0])]
    first = min(a2 & 1023 for _, _, a2 in found)
    return [((a2 & 1023) - first, a1 & 511, a0 & 255,
             *CELLS[a0 >> 14][a1 >> 14]) for a0, a1, a2 in found]


def banner_pieces(rom, tiles_wide):
    at = struct.unpack_from('<I', rom,
                            BANNER_PIECES - B + 4 * (tiles_wide - 5))[0]
    return _pieces(rom, at)


def _places(pieces):
    """(tile number, x, y) of every tile a piece list draws."""
    for first, x, y, wide, high in pieces:
        for n in range(wide * high):
            yield first + n, x + n % wide * 8, y + n // wide * 8


def draw(data, pieces, width):
    rows = [bytearray(width) for _ in range(16)]
    for number, x, y in _places(pieces):
        for j, line in enumerate(tile(data, number, 4)):
            rows[y + j][x:x + 8] = bytes(line)
    return rows


def cut(rows, pieces):
    """The tile bytes of a picture drawn by `pieces`: the reverse of draw."""
    data = bytearray(len(rows[0]) * 16 // 2)
    for number, x, y in _places(pieces):
        put_tile(data, number, 4,
                 [list(rows[y + j][x:x + 8]) for j in range(8)])
    return bytes(data)


def banner_data(rom, block):
    """[tile bytes] of the 30 banners of the ROM."""
    out = []
    for loc in range(N):
        first = struct.unpack_from('<H', rom, BANNER_AT - B + 2 * loc)[0] // 2
        count = rom[BANNER_WIDTH - B + loc] + 5
        out.append(b''.join(block.entries[first:first + count]))
    return out


def month_data(rom, block):
    out = []
    for m in range(MONTH_COUNT):
        first = rom[MONTH_AT - B + m] // 2
        out.append(b''.join(block.entries[first:first + MONTH_ENTRIES]))
    return out


def _colours(rom, row):
    o = OBJ_PALETTE - B + 32 * row
    colours = palette(rom[o:o + 32])
    colours[0] = (255, 0, 255)
    return colours


def export(rom, out):
    """Write out/banners/ and out/months/."""
    for name in ('banners', 'months'):
        os.makedirs(os.path.join(out, name), exist_ok=True)
    block = Resource(rom, BANNERS, 'a7')
    for loc, data in enumerate(banner_data(rom, block), 1):
        wide = len(data) // ENTRY
        write_indexed(os.path.join(out, 'banners', '%02d.png' % loc),
                      draw(data, banner_pieces(rom, wide), 8 * wide),
                      _colours(rom, BANNER_ROW), [0])
    block = Resource(rom, MONTHS, 'a7')
    pieces = _pieces(rom, MONTH_PIECES)
    for m, data in enumerate(month_data(rom, block), 1):
        write_indexed(os.path.join(out, 'months', '%d.png' % m),
                      draw(data, pieces, 48), _colours(rom, MONTH_ROW), [0])


def read_picture(path, widths):
    rows, _ = read_indexed(path)
    if len(rows) != 16 or len(rows[0]) not in widths:
        raise ValueError('%s is %dx%d; it must be 16 high and %s wide'
                         % (path, len(rows[0]), len(rows),
                            ' or '.join(map(str, widths))))
    if any(p > 15 for row in rows for p in row):
        raise ValueError('%s uses a colour past 15' % path)
    return rows


def apply(builder, indir):
    """Write the pictures of indir that differ from the source ROM; returns
    [(table, key, column, value)] like worldmap.apply_tables."""
    rom = builder.src
    writer = Writer(rom, builder)
    changed = []

    block = Resource(rom, BANNERS, 'a7')
    old = banner_data(rom, block)
    new = list(old)
    widths = [8 * (5 + k) for k in range(BANNER_SIZES)]
    for loc in range(1, N + 1):
        path = os.path.join(indir, 'banners', '%02d.png' % loc)
        if not os.path.exists(path):
            continue
        rows = read_picture(path, widths)
        wide = len(rows[0]) // 8
        data = cut(rows, banner_pieces(rom, wide))
        # a shipped picture no piece covers in full keeps its bytes
        if len(data) != len(old[loc - 1]) or data != old[loc - 1]:
            new[loc - 1] = data
            changed.append(('banners', (str(loc),), 'png', path))
    if changed:
        data = b''.join(new)
        count = len(data) // ENTRY
        # the block is stored entry by entry: entry i keeps its packed form
        # where its bytes are what entry i held
        block.entries = (block.entries + [bytes(ENTRY)] * count)[:count]
        block.data = bytearray(data)
        block.original = None
        block.store(writer)
        at = 0
        for loc, picture in enumerate(new):
            wide = len(picture) // ENTRY
            builder.write(BANNER_WIDTH + loc, bytes([wide - 5]))
            builder.write(BANNER_AT + 2 * loc, struct.pack('<H', 2 * at))
            at += wide

    block = Resource(rom, MONTHS, 'a7')
    old = month_data(rom, block)
    pieces = _pieces(rom, MONTH_PIECES)
    data = bytearray(block.data)
    for m in range(1, MONTH_COUNT + 1):
        path = os.path.join(indir, 'months', '%d.png' % m)
        if not os.path.exists(path):
            continue
        cells = cut(read_picture(path, [48]), pieces)
        if cells != old[m - 1]:
            first = rom[MONTH_AT - B + m - 1] // 2 * ENTRY
            data[first:first + len(cells)] = cells
            changed.append(('months', (str(m),), 'png', path))
    block.data = data
    block.store(writer)
    return changed
