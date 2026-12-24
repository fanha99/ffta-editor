#!/usr/bin/env python3
"""Checks for ffta/gfx/ownpal.py: sprites and portraits in colours of their own.

    python tests/ownpal_test.py [--boot]

--boot shows the demo scene's two characters in the game's palettes and in
new ones of their own.
"""
import json
import os
import shutil
import struct
import sys

import testlib as t

sys.path.insert(0, os.path.join(t.ROOT, 'demo'))

import bootjobs
import make
from ffta.core.arcfmt import A7Archive
from ffta.core.build import RomBuilder
from ffta.field.picmap import read_png
from ffta.gamedata import specials, stats
from ffta.core.png import write_png
from ffta.gfx import ownpal, sheetimport, sheets
from ffta.gfx import portraits as P
from ffta.gfx import spritewrite
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed

B = 0x08000000
NEW_SET, FACE = 248, 8
# (width, height) of a unit picture
W, H = spritewrite.PICTURE_W, spritewrite.PICTURE_H
# 20 different colours, none near the shipped unit palette by intent
WILD = [(8 * k, 255 - 12 * k, 128 + 6 * k) for k in range(20)]


def png(path, rows):
    """An indexed PNG of `rows` of (r, g, b) or None."""
    colours = sorted({c for row in rows for c in row if c is not None})
    pal = [(0, 0, 0)] + colours
    write_indexed(path, [[0 if c is None else 1 + colours.index(c)
                          for c in row] for row in rows],
                  pal + [(0, 0, 0)] * (16 - len(pal)), transparent=[0])


def wild_folder(name, count=WILD):
    """Four unit pictures in the colours `count`."""
    folder = os.path.dirname(t.work('ownpal', name, 'x'))
    for k in range(4):
        png(os.path.join(folder, '%d.png' % k),
            [[None if x in (0, W - 1) else count[(x + y + k) % len(count)]
              for x in range(W)] for y in range(H)])
    return folder


def refused(action):
    try:
        action()
    except ValueError:
        return True
    return False


def add_unit(b, **fields):
    record = dict(job=2, start_job=2, sprite=NEW_SET, water_sprite=NEW_SET,
                  portrait=FACE)
    record.update(fields)
    return stats.add_specials(b, [record])[0]


def unit_colours(b, table, slot):
    data = bytes(b.buf[table + 32 * slot - B:][:32])
    return list(struct.unpack('<16H', data))


def static(rom):
    few = [[[(255, 0, 0), None], [(0, 255, 0), (255, 0, 0)]]]
    colours, numbered = ownpal.quantize(few, 15)
    t.check('few colours are kept exactly',
            sorted(colours) == sorted([31, 31 << 5])
            and numbered[0][0][1] == 0
            and numbered[0][0][0] == numbered[0][1][1])
    many = [[[(r * 8, g * 8, 0) for r in range(32)] for g in range(32)]]
    colours, numbered = ownpal.quantize(many, 47)
    t.check('1024 colours come down to 47',
            len(colours) == 47 == max(max(row) for row in numbered[0]))

    # a new sprite set in its own colours, drawn by a new special unit
    b = RomBuilder(rom)
    spritewrite.four_folder(b, NEW_SET, make.DONOR, wild_folder('wild'))
    unit = add_unit(b)
    ownpal.write(b)
    record = b.u32(specials.LITERALS[0]) + unit * specials.REC
    word, enemy = b.u16(record + 8), b.u8(record + 10)
    slot = (word >> 4 & 255) - 1
    t.check('the unit is pointed at an unused own palette, both sides',
            slot in ownpal.UNIT_SLOTS and enemy == slot + 1
            and word & 15 == ownpal.BANKS[0] == word >> 12, (word, enemy))
    first = unit_colours(b, ownpal.UNIT_TABLES[0], slot)
    t.check('the palette is in all three color modes',
            first[0] == 0 and len(set(first[1:])) == 15
            and all(unit_colours(b, x, slot) == first
                    for x in ownpal.UNIT_TABLES), first)

    # the exported palette still means colour numbers
    folder = os.path.dirname(t.work('ownpal', 'plain', 'x'))
    spritewrite.export(rom, 1, folder)
    plain = RomBuilder(rom)
    spritewrite.apply(plain, 1, folder)
    t.check('exported pictures give no new palette and change nothing',
            not plain.own_sets and plain.buf == rom)

    b = RomBuilder(rom)
    spritewrite.clone(b, NEW_SET, 1, wild_folder('clone'))
    t.check('a clone with no picture of its own name keeps the exported palette',
            not b.own_sets)
    name = sorted(n for n in os.listdir(folder) if n.endswith('.png'))[0]
    recoloured = os.path.dirname(t.work('ownpal', 'recoloured', 'x'))
    rows = read_png(os.path.join(folder, name))
    png(os.path.join(recoloured, name),
        [[None if c is None else (200, 40, 220) for c in row] for row in rows])
    b = RomBuilder(rom)
    spritewrite.clone(b, NEW_SET, 1, recoloured)
    t.check('a clone with one recoloured picture has 15 colours at most',
            list(b.own_sets) == [NEW_SET] and 1 < len(b.own_sets[NEW_SET]) <= 15)

    b = RomBuilder(rom)
    spritewrite.four_folder(b, NEW_SET, make.DONOR, wild_folder('nobody'))
    t.check('own colours no special unit draws are refused',
            refused(lambda: ownpal.write(b)))
    b = RomBuilder(rom)
    b.own_sets = {1: [31]}
    t.check('own colours on a set a job draws are refused',
            refused(lambda: ownpal.write(b)))
    shared = os.path.dirname(t.work('ownpal', 'shared', 'x'))
    spritewrite.export(rom, 122, shared)
    name = sorted(n for n in os.listdir(shared) if n.endswith('.png'))[0]
    rows = read_png(os.path.join(shared, name))
    png(os.path.join(shared, name),
        [[None if c is None else (200, 40, 220) for c in row] for row in rows])
    t.check('recolouring a set that shares tiles is refused',
            refused(lambda: spritewrite.apply(RomBuilder(rom), 122, shared)))

    sheet_checks(rom)

    # a portrait in colours of its own
    where, (w, h) = P.pixels(rom, FACE)
    covered = {(x, y) for x, y, _ in where}
    faces = os.path.dirname(t.work('ownpal', 'faces', 'x'))
    path = os.path.join(faces, 'portrait%03d.png' % FACE)
    inks = [(255, 0, 0), (0, 0, 255), (255, 255, 0)]
    write_indexed(path, [[1 + (x // 8 + y // 8) % 3 if (x, y) in covered else 0
                          for x in range(w)] for y in range(h)],
                  [(0, 0, 0)] + inks, transparent=[0])
    b = RomBuilder(rom)
    unit = add_unit(b)
    P.apply(rom, faces, builder=b)
    ownpal.write(b)
    record = b.u32(specials.LITERALS[0]) + unit * specials.REC
    shipped = A7Archive(rom, ownpal.PORTRAIT_ARCHIVES[0][0]).count
    t.check('the unit is pointed at the new portrait palette, both sides',
            b.u8(record + 12) == b.u8(record + 13) == shipped)
    good = []
    for address, literal in ownpal.PORTRAIT_ARCHIVES:
        old = A7Archive(rom, address)
        new = A7Archive(bytes(b.buf), b.u32(literal))
        got = new.colors(shipped)
        good.append(
            new.check() is None and new.count == shipped + 1
            and all(new.colors(i) == old.colors(i) for i in range(shipped))
            and sorted(set(got) - {(0, 0, 0)}) == sorted(ownpal.rgb(ownpal.bgr555(c)) for c in inks))
    t.check('all three archives keep their palettes and hold the new one',
            all(good), good)
    users = [j for j in range(ownpal.JOB_COUNT)
             if rom[ownpal.JOBS - B + j * ownpal.JOB_REC + 13] == FACE]
    t.check('jobs with that portrait take the palette too',
            all(b.u8(ownpal.JOBS + j * ownpal.JOB_REC + 14) == shipped
                for j in users), users)


def sheet_checks(rom):
    """A sheet saved in other colours, as sheetimport reads it."""
    base = os.path.dirname(t.work('ownpal', 'sheets', 'x'))
    shutil.rmtree(base, ignore_errors=True)
    sheets.export(rom, base, [1, 56, 122])

    def recoloured(number, rgb=False):
        folder = os.path.join(base, '%03d' % number)
        path = os.path.join(folder, sheets.SHEET)
        rows, pal = read_indexed(path)
        if rgb:
            write_png(path, len(rows[0]), len(rows), [
                bytes(c for v in row for c in
                      (pal[v] if v else (255, 0, 255))) for row in rows])
        else:
            write_indexed(path, rows, [(b, r, g) for r, g, b in pal],
                          transparent=[0])
        return folder

    b = RomBuilder(rom)
    sheetimport.apply(b, [recoloured(56)])
    ownpal.write(b)
    record = b.u32(specials.LITERALS[0]) + 24 * specials.REC
    slot = (b.u16(record + 8) >> 4 & 255) - 1
    meta_path = os.path.join(base, '056')
    sheets.export(bytes(b.buf), os.path.join(base, 'again'), [56])
    again = read_indexed(os.path.join(base, 'again', '056', sheets.SHEET))[0]
    with open(os.path.join(meta_path, sheets.META)) as f:
        rows, colours = sheets.read(os.path.join(meta_path, sheets.SHEET),
                                    json.load(f))
    t.check('a recoloured sheet gives the unit its palette and new numbers',
            slot in ownpal.UNIT_SLOTS
            and unit_colours(b, ownpal.UNIT_TABLES[0], slot)[1:len(colours) + 1]
            == colours and [list(r) for r in again] == [list(r) for r in rows])
    other = RomBuilder(rom)
    sheetimport.apply(other, [recoloured(56, rgb=True)])
    ownpal.write(other)
    t.check('an RGB save of it gives the same image', other.buf == b.buf)

    def job():
        b = RomBuilder(rom)
        sheetimport.apply(b, [recoloured(1)])
        ownpal.write(b)
    t.check('a recoloured sheet of a set a job draws is refused', refused(job))
    t.check('and of one that shares its tiles', refused(
        lambda: sheetimport.apply(RomBuilder(rom), [recoloured(122)])))


def boot(rom):
    art = os.path.dirname(t.work('ownpal', 'art', 'x'))
    images = {'game': make.build(rom, art).result()}
    for name, portraits in (('sprites', False), ('portraits', True)):
        b = make.build(rom, art)
        for _, _, sprite_set, face, _, _ in make.CAST:
            if portraits:
                colours = make.character_palette(rom, face)[1]
                b.own_portraits[face] = [ownpal.bgr555((c[2], c[0], c[1]))
                                         for c in colours]
            else:
                pal = sp.palette(rom, sp.bases(rom)['palettes'], 0)
                b.own_sets[sprite_set] = [ownpal.bgr555((c[2], c[0], c[1]))
                                          for c in pal[1:]]
        ownpal.write(b)
        images[name] = b.result()
    keys = t.work('ownpal', 'keys')
    with open(keys, 'w', newline='\n') as f:
        f.write('gba-input v1\n')
        for at, mask in ((1500, t.KEY_START), (1900, t.KEY_START),
                         (2200, t.KEY_A)):
            f.write('%d %03x\n%d 3ff\n' % (at, mask, at + 6))
    sav = bootjobs.erased_save('ownpal')
    seen = bootjobs.run('ownpal', images,
                        {n: (n, keys, 3300, sav) for n in images})
    t.check('the sprites show their own colours',
            seen['sprites'] != seen['game'], 'build/test/ownpal/sprites.png')
    t.check('the portraits show their own colours',
            seen['portraits'] != seen['game'],
            'build/test/ownpal/portraits.png')


def main(argv):
    rom = t.rom()
    static(rom)
    if '--boot' in argv:
        boot(rom)
    return t.finish()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
