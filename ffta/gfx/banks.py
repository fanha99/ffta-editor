#!/usr/bin/env python3
"""The screens' piece banks (docs/formats/graphics.md), one folder a bank:

    python -m ffta.gfx.banks OUTDIR

sheet.png holds the pictures of the bank that show something, in order, eight
to a row, in cells of one size with the bank's anchor at the same place;
bank.json the anchor, the cell size and, for every picture, its cell ([column,
row], null if it shows nothing) and its pieces.  Which tiles and colours go
with a bank is in banks_*.json beside this file.
"""
import glob
import json
import os
import struct
import sys

from ffta.core.build import B
from ffta.core.rompath import take_rom
from ffta.gfx import screens_export as X
from ffta.gfx.screens_gba import tile, write_indexed

HERE = os.path.dirname(os.path.abspath(__file__))
OBJ_VRAM = 0x06010000
ACROSS = 8
# (cells wide, cells high) by OAM shape and size
OBJ_CELLS = (((1, 1), (2, 2), (4, 4), (8, 8)), ((2, 1), (4, 1), (4, 2), (8, 4)),
             ((1, 2), (1, 4), (2, 4), (4, 8)))


def known():
    """The entries of every banks_*.json."""
    out = []
    for path in sorted(glob.glob(os.path.join(HERE, 'banks_*.json'))):
        with open(path) as f:
            out += json.load(f)
    return out


def pictures(rom, address):
    """[[(tile, x, y, wide, high, hflip, vflip, palette bank, bpp), ...]] for
    every picture of a bank, empty ones too: scripts name them by index."""
    base = address - B
    out = []
    for i in range(struct.unpack_from('<I', rom, base)[0] // 4):
        at = base + struct.unpack_from('<I', rom, base + 4 * i)[0]
        objects = []
        for k in range(struct.unpack_from('<H', rom, at)[0]):
            a0, a1, a2 = struct.unpack_from('<3H', rom, at + 2 + 6 * k)
            wide, high = OBJ_CELLS[a0 >> 14][a1 >> 14]
            x = (a1 & 511) - (512 if a1 & 256 else 0)
            y = (a0 & 255) - (256 if a0 & 128 else 0)
            deep = bool(a0 & 0x2000)
            objects.append((a2 & 1023, x, y, wide, high, a1 >> 12 & 1,
                            a1 >> 13 & 1, 0 if deep else a2 >> 12,
                            8 if deep else 4))
        out.append(objects)
    return out


def vram(store, entry):
    """OBJ VRAM with the entry's tiles in it."""
    out = bytearray(0x8000)
    for t in entry['tiles']:
        size = t['length'] if t['codec'] == 'raw' else None
        data = store.get(int(t['source'], 16), t['codec'], size).data
        data = data[:t['length']]
        at = int(t['vram'], 16) - OBJ_VRAM
        out[at:at + len(data)] = data
    return out[:0x8000]


def draw(data, objects, add):
    """{(x, y): palette index} of one picture, the first piece on top."""
    out = {}
    for number, x, y, wide, high, hf, vf, bank, bpp in reversed(objects):
        step = bpp // 4             # an 8bpp tile takes two numbers
        first = (number + add) // step
        for n in range(wide * high):
            column, row = n % wide, n // wide
            if hf:
                column = wide - 1 - column
            if vf:
                row = high - 1 - row
            rows = tile(data, first + n, bpp)
            for j in range(8):
                for i in range(8):
                    v = rows[7 - j if vf else j][7 - i if hf else i]
                    if v:
                        out[x + 8 * column + i, y + 8 * row + j] = v + 16 * bank
    return out


def export_bank(rom, store, entry, folder):
    """Write one bank; the number of pictures with something in them."""
    data = vram(store, entry)
    colours = X.colours(rom, [(int(p['source'], 16), p['first'], p['count'])
                              for p in entry['palette']])
    found = pictures(rom, int(entry['bank'], 16))
    drawn = [draw(data, objects, entry.get('tile_add', 0))
             for objects in found]
    points = [p for pixels in drawn for p in pixels]
    if not points:
        return 0
    left, top = min(x for x, _ in points), min(y for _, y in points)
    width = max(x for x, _ in points) - left + 1
    height = max(y for _, y in points) - top + 1
    shown = [i for i, pixels in enumerate(drawn) if pixels]
    across = min(ACROSS, len(shown))
    rows = (len(shown) + across - 1) // across
    sheet = [bytearray(across * width) for _ in range(rows * height)]
    cells = [None] * len(drawn)
    for n, i in enumerate(shown):
        column, row = cells[i] = [n % across, n // across]
        for (x, y), v in drawn[i].items():
            sheet[row * height + y - top][column * width + x - left] = v
    write_indexed(os.path.join(folder, 'sheet.png'), sheet, colours,
                  transparent=list(range(0, 256, 16)))
    keys = ('tile', 'x', 'y', 'wide', 'high', 'hflip', 'vflip', 'bank', 'bpp')
    with open(os.path.join(folder, 'bank.json'), 'w', newline='\n') as f:
        json.dump(dict(entry, cell=[width, height], anchor=[-left, -top],
                       across=across, cells=cells,
                       pictures=[[dict(zip(keys, o)) for o in objects]
                                 for objects in found]),
                  f, separators=(',', ':'))
    return len(shown)


def export(rom, out):
    """{name: pictures} of every known bank, under OUTDIR/<name>."""
    store = X.Store(rom)
    return {e['name']: export_bank(rom, store, e,
                                   os.path.join(out, *e['name'].split('/')))
            for e in known()}


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    done = export(rom, argv[0])
    print('%d banks, %d pictures -> %s' % (len(done), sum(done.values()),
                                           argv[0]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
