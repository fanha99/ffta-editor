#!/usr/bin/env python3
"""Write unit sprites: edit the pixels of a set, or make a new one.

    python tools/spritewrite.py <rom> export SET DIR
    python tools/spritewrite.py <rom> import SET DIR OUT.gba
    python tools/spritewrite.py <rom> clone SET DONOR DIR OUT.gba

`export` writes one indexed PNG for every different picture of a sprite set;
`import` puts edited pixels back where the tiles are.  A picture keeps its size
and layout.  A tile that other frames or sets also use changes for them too.

`clone` fills an empty set with a copy of DONOR redrawn from DIR, the edited
`export DONOR DIR`: every pose, sizes as the donor's.  Empty sets are 112, 117,
186 and then 248..255, the new ones taken in that order.
`new_set()` (used by demo/make.py) builds a set from four pictures only.  Formats: docs/formats/graphics.md.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sprites as sp
from screens_gba import read_indexed, write_indexed

INDEX_TABLE = 0x08390E44

B = 0x08000000
EMPTY_SETS = (112, 117, 186)
SHIPPED, MAX_SETS = 248, 256            # one screen keeps a set in a byte
# the other two per-set u16 tables: VRAM tiles, and the small picture
SIZE_TABLE, SIZE_PTRS = 0x08391224, (0x08021060,)
ICON_TABLE, ICON_PTRS = 0x08393F0C, (0x08087BD4, 0x08087C54, 0x08087D8C)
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


def _edits(rom, found, folder):
    """({(address, high nibble): colour}, pictures changed) for `folder`."""
    edits, changed = {}, 0
    for (tiles, oam), sprites in found.items():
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
    return edits, changed


def _nibble(byte, high, v):
    return byte & 0x0F | v << 4 if high else byte & 0xF0 | v


def apply(builder, number, folder):
    """Write the PNGs of `folder` back.  Returns how many pictures changed."""
    edits, changed = _edits(builder.src, pictures(builder.src, number), folder)
    for (addr, high), v in sorted(edits.items()):
        builder.set_u8(addr, _nibble(builder.u8(addr), high, v))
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


def _extend(builder):
    """Move the three per-set tables to free space, MAX_SETS long (once)."""
    if builder.u32(sp.SPRITE_INDEX_PTR) != INDEX_TABLE:
        return
    spare = MAX_SETS - SHIPPED
    for table, literals, data in (
            (INDEX_TABLE, (sp.SPRITE_INDEX_PTR,),
             bytes(builder.buf[INDEX_TABLE - B:][:4 * SHIPPED])
             + bytes(4 * spare)),
            (SIZE_TABLE, SIZE_PTRS,
             bytes(builder.buf[SIZE_TABLE - B:][:2 * SHIPPED])
             + struct.pack('<H', 16) * spare),
            # read past its end by the game already: keep what it sees
            (ICON_TABLE, ICON_PTRS,
             bytes(builder.buf[ICON_TABLE - B:][:2 * MAX_SETS]))):
        address = builder.alloc(data)
        for literal in literals:
            builder.repoint(literal, address, expect=table)


def _install(builder, number, donor, place):
    """Give empty set `number` a copy of `donor`'s actions and frame records;
    place(action, frame, count, record) returns the frame's (tiles, oam)."""
    rom = builder.src
    count = len(sp.sprite_sets(builder.buf, sp.bases(builder.buf)))
    free = EMPTY_SETS + ((count,) if count < MAX_SETS else ())
    if number not in free:
        raise ValueError('set %d is not free; free now: %s'
                         % (number, ', '.join(map(str, free))))
    b = sp.bases(rom)
    donor_set = sp.sprite_sets(rom, b)[donor]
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
            struct.pack_into('<II', block, rec,
                             *place(a, f, count, anim + rec))
        struct.pack_into('<I', table, 12 * a, builder.alloc(bytes(block)))
    table += b'\xFF' * 12                          # where sprites.py stops
    address = builder.alloc(bytes(table))
    _extend(builder)
    builder.set_u32(builder.u32(sp.SPRITE_INDEX_PTR) + 4 * number, address)
    for literal in SIZE_PTRS[0], ICON_PTRS[0]:     # as big as the donor
        t = builder.u32(literal)
        builder.set_u16(t + 2 * number, builder.u16(t + 2 * donor))


def new_set(builder, number, donor, four):
    """Make empty set `number` draw `four` pictures with `donor`'s animations.

    `four` is [front, back, front again, back again]; the second pair is the
    other half of the standing and walking cycle.  Even actions are taken to be
    the front view, odd ones the back; the game mirrors them for the other two
    directions.  A unit in this set also attacks and falls in these pictures;
    clone() keeps the donor's poses.
    """
    b = sp.bases(builder.src)
    tiles = [builder.alloc(tiles_of(rows)) - b['tiles'] for rows in four]
    # one 16x32 object, its foot at the unit's position
    oam = builder.alloc(struct.pack(
        '<HHHH', 1, (-32 & 0xFF) | 2 << 14, (-8 & 0x1FF) | 2 << 14, 0)
    ) - b['oam']

    def place(a, f, count, record):
        view = a % 2 + (2 if f % 4 in (1, 2) and count > 1 else 0)
        return tiles[view], oam

    _install(builder, number, donor, place)


def clone(builder, number, donor, folder=None):
    """Make empty set `number` a copy of `donor` with tiles of its own, drawn
    from the PNGs that export() of `donor` wrote into `folder` and you edited.
    Every pose keeps its size; `donor` is unchanged.  Returns how many pictures
    differ from the donor's."""
    rom = builder.src
    found = pictures(rom, donor)
    size = {}
    for (tiles, _), sprites in found.items():
        end = max(t + w * h // 64 for _, _, w, h, t in sprites) * 32
        size[tiles] = max(end, size.get(tiles, 0))
    data = {a: bytearray(rom[a - B:a - B + n]) for a, n in size.items()}
    edits, changed = _edits(rom, found, folder) if folder else ({}, 0)
    for (addr, high), v in edits.items():
        for tiles, block in data.items():
            if 0 <= addr - tiles < len(block):
                block[addr - tiles] = _nibble(block[addr - tiles], high, v)
    b = sp.bases(rom)
    moved = {a: builder.alloc(bytes(d)) - b['tiles'] for a, d in data.items()}

    def place(a, f, count, record):
        tiles = b['tiles'] + sp.u32(rom, record)
        return moved[tiles], sp.u32(rom, record + 4)

    _install(builder, number, donor, place)
    return changed


def main(argv):
    lengths = {'export': 4, 'import': 5, 'clone': 6}
    if len(argv) < 2 or len(argv) != lengths.get(argv[1]):
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    if argv[1] == 'export':
        print('%d pictures -> %s' % (export(rom, int(argv[2]), argv[3]),
                                     argv[3]))
        return 0
    from build import RomBuilder
    out = argv[-1]
    if os.path.exists(out) and os.path.samefile(out, argv[0]):
        raise SystemExit('refusing to write over the source ROM')
    builder = RomBuilder(rom)
    try:
        if argv[1] == 'import':
            n = apply(builder, int(argv[2]), argv[3])
        else:
            n = clone(builder, int(argv[2]), int(argv[3]), argv[4])
    except ValueError as e:
        raise SystemExit(str(e))
    with open(out, 'wb') as f:
        f.write(builder.result())
    print('%d picture(s) changed -> %s' % (n, out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
