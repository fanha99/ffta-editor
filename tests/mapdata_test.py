#!/usr/bin/env python3
"""Map data written as a new slot reads back as it was.

    python tests/mapdata_test.py [--boot]

--boot sends the opening battle to a new slot.  With a re-encoded copy of its
own map it must play frame for frame as shipped; with any one of the five
resources edited it must not.
"""
import os
import shutil
import struct
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import testlib as t
from ffta.field import bglayer
from ffta.field import mapdata
from ffta.field import terrain
from ffta.core.build import B, RomBuilder

rom = t.rom()
SHIPPED = mapdata.COUNT
originals = {i: mapdata.read_map(rom, i) for i in range(1, SHIPPED + 1)}
KEYS = ('tile_base', 'tiles', 'palette', 'layers', 'clip', 'terrain', 'anims')


def read_back(image, map_id):
    """Read a map through the table wherever the image now keeps it."""
    base = struct.unpack_from('<I', image, table_literal - B)[0]
    saved = mapdata.TABLE, mapdata.COUNT, bglayer.TOFF, terrain.TOFF
    mapdata.TABLE, mapdata.COUNT = base, 0xFF
    bglayer.TOFF = terrain.TOFF = base - B
    try:
        return mapdata.read_map(image, map_id)
    finally:
        mapdata.TABLE, mapdata.COUNT, bglayer.TOFF, terrain.TOFF = saved


# one of the 29 words that hold the table's address
from ffta.core import literals
table_literal = literals.table_pointers(rom, mapdata.TABLE, mapdata.REC,
                                        SHIPPED)[0][0][0]

wrong = []
for first in (1, 82):
    ids = range(first, min(first + 81, SHIPPED + 1))
    builder = RomBuilder(rom)
    new = mapdata.add_maps(builder, [originals[i] for i in ids])
    image = builder.result()
    for old, slot in zip(ids, new):
        got = read_back(image, slot)
        wrong += [(old, k) for k in KEYS if got[k] != originals[old][k]]
t.check('all 162 maps read back unchanged from new slots', not wrong, wrong[:5])

with tempfile.TemporaryDirectory() as d:
    differ = []
    for i in (1, 5, 19, 62):            # plain, animations, tile base
        mapdata.write_dir(originals[i], d)
        got = mapdata.read_dir(d)
        differ += [(i, k) for k in got if got[k] != originals[i][k]]
t.check('export then import of a directory changes nothing', not differ, differ)


slots = sorted({k for m in originals.values() for k in m['anims']})
t.check('animations are read from the maps that have them',
        slots and len(originals[5]['anims']) == 3,
        '%d maps, slots %s' % (sum(bool(m['anims'])
                                   for m in originals.values()), slots))


def refused(call):
    try:
        call()
    except ValueError:
        return True
    return False


t.check('too many tiles are refused',
        refused(lambda: mapdata.encode_tiles(bytes(1025 * 32), 0)))
t.check('palette bank 8 is refused',
        refused(lambda: mapdata.encode_arrangement(
            struct.pack('<HH', 0x8001, 2) + bytes(0x3FFC))))
strip = {'dest': mapdata.VRAM + 32, 'size': 128 * 32, 'tiles': bytes(
    [0x11]) * (128 * 32), 'frames': [(8, 0)] * 4}
t.check('a frame past its tiles is refused', refused(
    lambda: mapdata.encode_animation(dict(strip, frames=[(8, 1)] * 4))))
t.check('a frame count of 3 is refused', refused(
    lambda: mapdata.encode_animation(dict(strip, frames=[(8, 0)] * 3))))
empty = RomBuilder(rom)
slot = mapdata.add_maps(empty, [dict(
    originals[1], layers=bytes(0x4000), clip=bytes(0x2000),
    terrain=bytes(0x200), animation=False)])[0]
got = read_back(empty.result(), slot)
t.check('an empty map is accepted',
        not any(got['layers'] + got['clip'] + got['terrain']))

if '--boot' in sys.argv:
    from boot_test import run
    from ffta.core.ppm2png import convert

    def image(data):
        builder = RomBuilder(rom)
        builder.set_map(30, mapdata.add_maps(builder, [data])[0])
        return builder.result()

    opening = originals[1]              # encounter 30 loads map id 1
    tiles = bytes((v ^ 0x11 if v & 15 and v >> 4 else v)
                  for v in opening['tiles'])
    colours = struct.iter_unpack('<H', opening['palette'])
    palette = b''.join(struct.pack('<H', v >> 5 & 0x3FF | (v & 31) << 10)
                       for v, in colours)
    images = {'original': rom, 'own': image(opening),
              'tiles': image(dict(opening, tiles=tiles)),
              'palette': image(dict(opening, palette=palette))}
    raised = bytes(min(v + 4, 31) if v and not i & 1 else v
                   for i, v in enumerate(opening['terrain']))
    images['terrain'] = image(dict(opening, terrain=raised))
    images['clipping'] = image(dict(opening, clip=bytes(0x2000)))
    images['layers'] = image(dict(           # the props layer (0) removed
        opening, layers=bytes(0x2000) + opening['layers'][0x2000:]))
    images['animation'] = image(dict(opening, anims={0: strip}))
    save = t.work('blank.sav')
    with open(save, 'wb') as f:
        f.write(b'\xFF' * 0x10000)
    jobs = []
    for name, data in images.items():
        path = t.work('mapdata', name + '.gba')
        with open(path, 'wb') as f:
            f.write(data)
        jobs += [(name, path, n) for n in (3720, 4800)]

    def shot(job):
        name, path, n = job
        stem = t.work('mapdata', '%s_%d' % (name, n))
        sav = stem + '.sav'             # one each: the game may write to it
        shutil.copy(save, sav)
        r = run(t.RECOMP, path, n, stem + '.ppm', demo=True, sav=sav)
        convert(stem + '.ppm')
        return (name, n), r.get('hash')

    with ThreadPoolExecutor(max(4, os.cpu_count() // 2)) as pool:
        seen = dict(pool.map(shot, jobs))
    for n in (3720, 4800):
        print('frame %d: %s' % (n, {k: seen[k, n] for k in images}))
    frames = (3720, 4800)
    t.check('a re-encoded copy plays as shipped',
            all(seen['own', n] == seen['original', n] and seen['own', n]
                for n in frames))
    for name in list(images)[2:]:
        t.check('an edit to the %s reaches the screen' % name,
                any(seen[name, n] != seen['original', n] for n in frames))
t.finish()
