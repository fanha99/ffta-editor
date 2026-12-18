#!/usr/bin/env python3
"""Export FFTA's item icons (and the small second icon set) as PNG.

    python tools/icons.py <rom> [outdir]        # default assets/icons

Read only.  Writes items/<id>.png (16x16, colour 0 transparent), items.png and
set2.png (16 per row), and index.tsv.

Item icons: 'A7' archive at 0x083C83FC, entry = item id, 128 bytes = 16x16
4bpp as four 8x8 tiles (func_080CB980).  Palette: high nibble of
0x083C7FE8 + 2*id (func_080CB99C) picks one of three 16-colour banks at
0x0841A100, which the game loads as BG palettes 13..15.

Set 2: archive 0x083D3D64 (38 entries, func_080CB9B0), nibble table
0x083D3D18, which holds the BG palette number itself (13..15), so it draws
from the same banks.  What the icons are used for was not traced.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from arcfmt import A7Archive
from laws import strings
from screens_gba import palette, tile, write_indexed

B = 0x08000000
ICONS, NIBBLES = 0x083C83FC, 0x083C7FE8
SET2, SET2_NIBBLES = 0x083D3D64, 0x083D3D18
PALETTES, BANKS = 0x0841A100, 3
UNIT_NAMES, NAME_OFFSET = 0x08526680, 123


def banks(rom):
    at = PALETTES - B
    return palette(rom[at:at + 32 * BANKS])


def nibble(rom, table, i):
    return rom[table - B + 2 * i] >> 4


def icon_rows(data, bank):
    """16 rows of 16 palette indices, offset into the given bank."""
    t = [tile(data, n, 4) for n in range(4)]
    rows = [t[0][y] + t[1][y] for y in range(8)]
    rows += [t[2][y] + t[3][y] for y in range(8)]
    return [[16 * bank + p if p else 0 for p in row] for row in rows]


def sheet(icons, cols=16):
    out = []
    for start in range(0, len(icons), cols):
        line = icons[start:start + cols]
        line += [[[0] * 16] * 16] * (cols - len(line))
        out += [sum((icon[y] for icon in line), []) for y in range(16)]
    return out


def load(rom, archive, nibbles, first=0):
    """`first` is the BG palette number the nibble table counts bank 0 as."""
    a = A7Archive(rom, archive)
    out = []
    for i in range(a.count):
        data = a.decode(i)
        if len(data) != 128:
            raise SystemExit('entry %d of %08X is %d bytes' % (i, archive,
                                                               len(data)))
        bank = nibble(rom, nibbles, i)
        bank -= first if bank >= first else 0    # entry 37 of set 2 is 0
        if not 0 <= bank < BANKS:
            raise SystemExit('entry %d of %08X wants bank %d' % (i, archive,
                                                                 bank))
        out.append((bank, icon_rows(data, bank)))
    return out


def export(rom, outdir):
    pal = banks(rom)
    items = load(rom, ICONS, NIBBLES)
    name = strings(rom, UNIT_NAMES)
    os.makedirs(os.path.join(outdir, 'items'), exist_ok=True)
    for i, (_, rows) in enumerate(items):
        write_indexed(os.path.join(outdir, 'items', '%03d.png' % i), rows, pal,
                      transparent=[0])
    write_indexed(os.path.join(outdir, 'items.png'),
                  sheet([r for _, r in items]), pal, transparent=[0])
    set2 = load(rom, SET2, SET2_NIBBLES, first=13)
    write_indexed(os.path.join(outdir, 'set2.png'),
                  sheet([r for _, r in set2]), pal, transparent=[0])
    with open(os.path.join(outdir, 'index.tsv'), 'w', encoding='utf-8',
              newline='\n') as f:
        f.write('id\tbank\tname\n')
        for i, (bank, _) in enumerate(items):
            n = i + NAME_OFFSET
            # past 501 the strings at id+123 belong to other things
            label = name[n] if 0 < i <= 501 and n < len(name) else ''
            f.write('%d\t%d\t%s\n' % (i, bank, label))
    return items, set2


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    outdir = argv[1] if len(argv) > 1 else 'assets/icons'
    items, set2 = export(rom, outdir)
    print('%d item icons, %d in set 2 -> %s' % (len(items), len(set2), outdir))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
