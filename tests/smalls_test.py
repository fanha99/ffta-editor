#!/usr/bin/env python3
"""Terrain flags, clipping data, movement nibbles, unnamed sprite sets and the
audio key tables: the readings in docs/formats, checked against the ROM.

    python tests/smalls_test.py
"""
import collections
import struct

import testlib as t
from ffta.field import bglayer
from ffta.gfx import sprites
from ffta.field.terrain import grid_of

rom = t.rom()
B = 0x08000000


def u32(a):
    return struct.unpack_from('<I', rom, a - B)[0]


grids = [grid_of(rom, i) for i in range(162)]
flags = sorted({g[k * 2 + 1] for g in grids for k in range(256)})
t.check('terrain flags are bits 1, 2, 4, 8', flags == [0, 1, 2, 3, 4, 8, 9],
        flags)

cells = match = 0
for i, g in enumerate(grids):
    for v, in struct.iter_unpack('<H', bytes(bglayer.clip_buffer(rom, i))):
        x, h, y = v & 31, v >> 5 & 31, v >> 10 & 31
        if v:
            cells += 1
            match += x < 16 and y < 16 and g[(y * 16 + x) * 2] == h
t.check('clipping entries name a terrain tile at its own height (over 93%)',
        cells > 100000 and match / cells > 0.93, '%d of %d' % (match, cells))

moves = collections.Counter(
    (rom[0x521A14 + j * 0x34 + 0x2B] & 15, rom[0x521A14 + j * 0x34 + 0x2B] >> 4)
    for j in range(116))
t.check('job movement is (type 0..3, terrain mode 0..5)',
        set(moves) == {(0, 0), (1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (2, 2),
                       (3, 4)}, dict(moves))

b = sprites.bases(rom)
sets = sprites.sprite_sets(rom, b)
who = sprites.users(rom)
unused = [i for i in range(len(sets)) if i not in who]
t.check('sprite sets nothing names: 112, 117, 185, 186, 187',
        unused == [112, 117, 185, 186, 187], unused)
weapons = sorted(s for s, u in who.items() if u['items'])
t.check('item +0x0E names sets inside 124..184',
        len(weapons) == 61 and weapons[0] == 124 and weapons[-1] == 184,
        (len(weapons), weapons[:1], weapons[-1:]))
bad = []
for i, s in enumerate(sets):
    for anim in filter(None, s['actions']):
        for f, (_, oam) in enumerate(sprites.frames_of(rom, b, anim)):
            command = rom[anim - B + 4 + 0x14 * f + 9]
            if command not in (sprites.BLANK, sprites.EVENT):
                try:
                    sprites.frame_sprites(rom, oam)
                except (ValueError, IndexError):
                    bad.append((i, command))
t.check('every frame that shows a picture has a readable OAM list',
        not bad, bad[:5])

# Keysplit voices (type 0x40) of the group at 0x0814A004.
tables = set()
for a in range(0x08149000, 0x0814A600, 4):
    if rom[a - B] == 0x40 and u32(a + 4) == 0x0814A004:
        tables.add(u32(a + 8))
t.check('the keysplit tables lie in 0x0814B768..0x0814BA74',
        len(tables) == 8 and min(tables) == 0x0814B75C
        and max(tables) < 0x0814BA74, sorted(map(hex, tables)))

t.finish()
