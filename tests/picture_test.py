#!/usr/bin/env python3
"""Unit sprite writing, picture-to-map and the demo built on them.

    python tests/picture_test.py [--boot]

--boot runs the demo from the title screen into its scene, and twice more with
one piece of art changed: the screen must change with it.
"""
import os
import shutil
import struct
import sys

import testlib as t

sys.path.insert(0, os.path.join(t.ROOT, 'demo'))

import art
import bootjobs
import make
import picmap
import spritewrite
import sprites as sp
from build import B, RomBuilder
from screens_gba import read_indexed, write_indexed

SET = 38                                    # a moogle
ART = 'picture/art'


def refused(f, *args):
    try:
        f(*args)
    except ValueError:
        return True
    return False


def sprites(rom):
    folder = t.work('picture', 'set', 'x')[:-1]
    shutil.rmtree(folder, ignore_errors=True)
    n = spritewrite.export(rom, SET, folder)
    b = RomBuilder(rom)
    t.check('a set exported and imported unchanged',
            n > 0 and spritewrite.apply(b, SET, folder) == 0
            and b.result() == rom, '%d pictures' % n)

    name = sorted(os.listdir(folder))[0]
    path = os.path.join(folder, name)
    rows, pal = read_indexed(path)[:2]
    y, x = next((y, x) for y, r in enumerate(rows)
                for x, v in enumerate(r) if v)
    rows[y][x] = rows[y][x] % 15 + 1
    write_indexed(path, rows, pal, transparent=[0])
    b = RomBuilder(rom)
    changed = spritewrite.apply(b, SET, folder)
    out = b.result()
    again = t.work('picture', 'again', 'x')[:-1]
    spritewrite.export(out, SET, again)
    t.check('one pixel edited is one byte and reads back',
            changed >= 1 and len(t.diff_offsets(rom, out)) == 1
            and read_indexed(os.path.join(again, name))[0] == rows)

    four = art.sprites(art.BIP)
    b = RomBuilder(rom)
    t.check('a set in use is refused',
            refused(spritewrite.new_set, b, SET, SET, four))
    t.check('a picture of the wrong size is refused',
            refused(spritewrite.tiles_of, [[0] * 8] * 8))
    spritewrite.new_set(b, 112, SET, four)
    out = b.result()
    base = sp.bases(out)
    new = sp.sprite_sets(out, base)[112]
    seen = set()
    for anim in new['actions']:
        if anim is not None:
            for tiles, oam in sp.frames_of(out, base, anim):
                seen.add(out[tiles - B:tiles - B + 256])
    donor = sp.sprite_sets(rom, sp.bases(rom))[SET]
    t.check('a new set has the donor\'s actions and our four pictures',
            [a is None for a in new['actions']]
            == [a is None for a in donor['actions']]
            and {spritewrite.tiles_of(r) for r in four} <= seen,
            '%d actions' % len(new['actions']))


def rebuild(tiles, palette, words):
    """The 512x512 picture of a ground layer, as BGR555 or None."""
    colours = struct.unpack('<%dH' % (len(palette) // 2), palette)
    rows = [[None] * 512 for _ in range(512)]
    for n, word in enumerate(words):
        if not word:
            continue
        tile = tiles[32 * (word & 0x3FF):32 * (word & 0x3FF) + 32]
        for y in range(8):
            for x in range(8):
                px, py = 7 - x if word & 0x400 else x, \
                    7 - y if word & 0x800 else y
                v = tile[py * 4 + px // 2] >> 4 * (px & 1) & 15
                if v:
                    rows[n // 64 * 8 + y][n % 64 * 8 + x] = \
                        colours[16 * (word >> 12) + v]
    return rows


def pictures():
    path = t.work('picture', 'garden.png')
    write_indexed(path, art.garden(), [(0, 0, 0)] + art.GARDEN[1:],
                  transparent=[0])
    rows = picmap.read_png(path)
    tiles, palette, words = picmap.convert(rows)
    want = [[None if p is None else
             p[0] >> 3 | p[1] >> 3 << 5 | p[2] >> 3 << 10 for p in r]
            for r in rows]
    t.check('the map tiles draw the picture exactly',
            rebuild(tiles, palette, words) == want,
            '%d tiles' % (len(tiles) // 32))
    noise = [[((x * 7 + y * y) % 251, (x * y + 3 * x) % 241, (y * 13) % 239)
              for x in range(512)] for y in range(512)]
    t.check('a picture needing too many tiles is refused',
            refused(picmap.convert, noise))
    t.check('a picture of the wrong size is refused',
            refused(picmap.convert, [r[:256] for r in rows[:256]]))


def demo(rom):
    folder = t.work(ART, 'x')[:-1]
    shutil.rmtree(folder, ignore_errors=True)
    b = make.build(rom, folder)
    t.check('the demo builds', b.result() != rom, b.summary())
    t.check('the demo leaves the given art alone',
            make.build(rom, folder).result() == b.result())
    return folder, b.result()


def repaint(folder, copy, names, change):
    """A copy of the art folder with some PNGs' colour numbers changed."""
    out = t.work('picture', copy, 'x')[:-1]
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(folder, out)
    for name in names:
        path = os.path.join(out, name)
        rows, pal = read_indexed(path)[:2]
        write_indexed(path, [[change(v) for v in r] for r in rows], pal,
                      transparent=[0])
    return out


def boot(rom, folder, image):
    images = {'demo': image}
    for copy, name, change in (
            ('nobip', ['bip%d.png' % k for k in range(4)], lambda v: 0),
            ('path', ['map.png'], lambda v: 1 if v in (2, 3) else v)):
        images[copy] = make.build(rom,
                                  repaint(folder, copy, name, change)).result()
    keys = t.work('picture', 'keys')
    with open(keys, 'w', newline='\n') as f:
        f.write('gba-input v1\n')
        for at, mask in ((1500, t.KEY_START), (1900, t.KEY_START),
                         (2200, t.KEY_A)):
            f.write('%d %03x\n%d 3ff\n' % (at, mask, at + 6))
    sav = bootjobs.erased_save('picture')
    seen = bootjobs.run('picture', images,
                        {n: (n, keys, 3300, sav) for n in images})
    t.check('the sprite on screen is the one in the art folder',
            seen['nobip'] != seen['demo'], 'build/test/picture/demo.png')
    t.check('the ground on screen is the picture', seen['path'] != seen['demo'])


def main():
    rom = t.rom()
    sprites(rom)
    pictures()
    folder, image = demo(rom)
    if '--boot' in sys.argv:
        boot(rom, folder, image)
    t.finish()


if __name__ == '__main__':
    main()
