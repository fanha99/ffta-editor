#!/usr/bin/env python3
"""Write unit sprites: edit the pixels of a set, or make a new one.

    python tools/spritewrite.py <rom> export SET DIR
    python tools/spritewrite.py <rom> import SET DIR OUT.gba

`export` writes one indexed PNG for every different picture of a sprite set;
`import` puts edited pixels back where the tiles are.  A picture keeps its size
and layout.  A tile that other frames or sets also use changes for them too.

`new_set()` (used by demo/make.py) builds a set in one of the empty slots from
four pictures of one's own.  Formats: docs/formats/graphics.md.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sprites as sp
from screens_gba import read_indexed, write_indexed

B = 0x08000000
EMPTY_SETS = (112, 117, 186)
PICTURE_W, PICTURE_H = 16, 32           # 8 tiles: no more than the game's own
FRONT, BACK, FRONT2, BACK2 = range(4)


def pictures(rom, number):
    """{(tile address, oam address): [(x, y, w, h, tile)]} of one set."""
    b = sp.bases(rom)
    out = {}
    for anim in sp.sprite_sets(rom, b)[number]['actions']:
        if anim is None:
            continue
        for f, (tiles, oam) in enumerate(sp.frames_of(rom, b, anim)):
            if rom[anim - B + 4 + 0x14 * f + 9] not in (sp.BLANK, sp.EVENT):
                out[tiles, oam] = sp.frame_sprites(rom, oam)
    return out


def _places(sprites):
    """(x, y, tile byte offset, high nibble) for every pixel of a frame."""
    x0 = min(s[0] for s in sprites)
    y0 = min(s[1] for s in sprites)
    for sx, sy, w, h, tile in sprites:
        for k in range(w // 8 * (h // 8)):
            for py in range(8):
                for px in range(8):
                    yield (sx - x0 + k % (w // 8) * 8 + px,
                           sy - y0 + k // (w // 8) * 8 + py,
                           (tile + k) * 32 + py * 4 + px // 2, px & 1)


def _name(tiles, oam):
    return '%08X_%08X.png' % (tiles, oam)


def export(rom, number, folder):
    os.makedirs(folder, exist_ok=True)
    pal = sp.palette(rom, sp.bases(rom)['palettes'], 0)
    found = pictures(rom, number)
    for (tiles, oam), sprites in found.items():
        at = list(_places(sprites))
        rows = [[0] * (max(p[0] for p in at) + 1)
                for _ in range(max(p[1] for p in at) + 1)]
        for x, y, off, high in at:
            v = rom[tiles - B + off]
            rows[y][x] = v >> 4 if high else v & 15
        write_indexed(os.path.join(folder, _name(tiles, oam)), rows, pal,
                      transparent=[0])
    return len(found)


def apply(builder, number, folder):
    """Write the PNGs of `folder` back.  Returns how many pictures changed."""
    rom, edits, changed = builder.src, {}, 0
    for (tiles, oam), sprites in pictures(rom, number).items():
        path = os.path.join(folder, _name(tiles, oam))
        if not os.path.exists(path):
            continue
        rows = read_indexed(path)[0]
        differs = False
        for x, y, off, high in _places(sprites):
            v = rom[tiles - B + off]
            was = v >> 4 if high else v & 15
            if y >= len(rows) or x >= len(rows[y]) or not 0 <= rows[y][x] < 16:
                raise ValueError('%s: keep the size and colours 0..15' % path)
            if rows[y][x] != was:
                key = (tiles + off, high)
                if edits.get(key, rows[y][x]) != rows[y][x]:
                    raise ValueError('%s: a shared tile is edited two ways'
                                     % path)
                edits[key] = rows[y][x]
                differs = True
        changed += differs
    for (addr, high), v in sorted(edits.items()):
        old = builder.u8(addr)
        builder.set_u8(addr, old & 0x0F | v << 4 if high else old & 0xF0 | v)
    return changed


def tiles_of(rows):
    """A 16x32 picture of values 0..15 as 8 4bpp tiles."""
    if len(rows) != PICTURE_H or any(len(r) != PICTURE_W for r in rows):
        raise ValueError('a picture is %dx%d' % (PICTURE_W, PICTURE_H))
    if any(not 0 <= v < 16 for r in rows for v in r):
        raise ValueError('colours are 0..15')
    return bytes(rows[ty + y][tx + x] | rows[ty + y][tx + x + 1] << 4
                 for ty in range(0, PICTURE_H, 8)
                 for tx in range(0, PICTURE_W, 8)
                 for y in range(8) for x in range(0, 8, 2))


def new_set(builder, number, donor, four):
    """Make empty set `number` draw `four` pictures with `donor`'s animations.

    `four` is [front, back, front again, back again]; the second pair is the
    other half of the standing and walking cycle.  Even actions are taken to be
    the front view, odd ones the back; the game mirrors them for the other two
    directions.
    """
    if number not in EMPTY_SETS:
        raise ValueError('set %d is in use; free ones: %s'
                         % (number, ', '.join(map(str, EMPTY_SETS))))
    rom = builder.src
    b = sp.bases(rom)
    donor_set = sp.sprite_sets(rom, b)[donor]
    tiles = [builder.alloc(tiles_of(rows)) - b['tiles'] for rows in four]
    # one 16x32 object, its foot at the unit's position
    oam = builder.alloc(struct.pack(
        '<HHHH', 1, (-32 & 0xFF) | 2 << 14, (-8 & 0x1FF) | 2 << 14, 0)
    ) - b['oam']
    table = bytearray(rom[donor_set['addr'] - B:]
                      [:12 * len(donor_set['actions'])])
    for a, anim in enumerate(donor_set['actions']):
        if anim is None:
            continue
        count = sp.u16(rom, anim)
        block = bytearray(rom[anim - B:anim - B + 4 + 0x14 * count])
        for f in range(count):
            rec = 4 + 0x14 * f
            if block[rec + 9] in (sp.BLANK, sp.EVENT):
                continue
            view = a % 2 + (2 if f % 4 in (1, 2) and count > 1 else 0)
            struct.pack_into('<II', block, rec, tiles[view], oam)
        struct.pack_into('<I', table, 12 * a, builder.alloc(bytes(block)))
    index = builder.u32(sp.SPRITE_INDEX_PTR)
    table += b'\xFF' * 12                          # where sprites.py stops
    builder.set_u32(index + 4 * number, builder.alloc(bytes(table)))


def main(argv):
    if len(argv) < 4 or argv[1] not in ('export', 'import') \
            or len(argv) != (4 if argv[1] == 'export' else 5):
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    if argv[1] == 'export':
        print('%d pictures -> %s' % (export(rom, int(argv[2]), argv[3]),
                                     argv[3]))
        return 0
    from build import RomBuilder
    if os.path.exists(argv[4]) and os.path.samefile(argv[4], argv[0]):
        raise SystemExit('refusing to write over the source ROM')
    builder = RomBuilder(rom)
    n = apply(builder, int(argv[2]), argv[3])
    with open(argv[4], 'wb') as f:
        f.write(builder.result())
    print('%d picture(s) changed -> %s' % (n, argv[4]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
