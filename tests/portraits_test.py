#!/usr/bin/env python3
"""Portraits: PNG export and import, and the archive moved and grown.

    python tests/portraits_test.py [--boot]

The boot test plays the opening with battles_boot's button script.
"""
import contextlib
import io
import os
import random
import sys

from PIL import Image

import testlib as t

import battles_boot as bb
import bootjobs
from ffta.gfx import portraits as P
from ffta.core.arcfmt import OffsetArchive
from ffta.core.build import B, PORTRAITS, PORTRAITS_END, RomBuilder
from ffta.gfx.screens_gba import read_indexed, write_indexed


def tiles_of(rom, addr=PORTRAITS):
    arc = OffsetArchive(rom, addr)
    return [P.portrait_tiles(rom, arc, i)[0] for i in range(arc.count)]


def noisy(rom):
    """Every portrait with its opaque pixels scrambled: it compresses worse."""
    rnd = random.Random(1)
    return {i: bytes(rnd.randrange(0x61, 0x91) if v else 0 for v in tiles)
            for i, tiles in enumerate(tiles_of(rom))}


def moved_image(rom, edits):
    """The archive relocated and the original wiped."""
    b = RomBuilder(rom)
    addr = b.rebuild_portraits(edits, wipe=True)
    return b.result(), addr


def mirrored(rom):
    """Every exported PNG flipped, within its sprites, to be imported again."""
    folder = os.path.dirname(t.work('portraits', 'mirrored', 'x'))
    P.export(rom, folder)
    for i in range(OffsetArchive(rom, PORTRAITS).count):
        path = os.path.join(folder, 'portrait%03d.png' % i)
        rows, pal = read_indexed(path)
        where, (w, _) = P.pixels(rom, i)
        covered = {(x, y) for x, y, _ in where}
        out = [list(r) for r in rows]
        for x, y in covered:
            if (w - 1 - x, y) in covered:
                out[y][x] = rows[y][w - 1 - x]
        write_indexed(path, out, pal, transparent=[0])
    return folder


def pictures(rom):
    """The plain command: a grey and a coloured picture of each portrait."""
    folder = os.path.dirname(t.work('portraits', 'pictures', 'x'))
    argv, sys.argv = sys.argv, ['portraits', t.ROM, folder]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            P.main()
    finally:
        sys.argv = argv
    image = Image.open(os.path.join(folder, 'portrait002.png'))
    return (os.path.isfile(os.path.join(folder, 'portrait002_rgb.png'))
            and list(image.convert('RGB').getdata()) == [
                (min(255, 5 * v),) * 3 if v else P.PAPER
                for row in P.numbers(rom, 2) for v in row])


def refused(rom, i, rows, pal):
    try:
        P.tiles_from_picture(rom, i, rows, pal)
    except ValueError:
        return True
    return False


def static(rom):
    t.check('the plain command writes the pictures', pictures(rom))
    want = tiles_of(rom)
    for label, edits in (('unchanged', {}), ('scrambled', noisy(rom))):
        image, addr = moved_image(rom, edits)
        t.check('moved portraits read back, %s' % label,
                tiles_of(image, addr)
                == [edits.get(i, w) for i, w in enumerate(want)])
    new = OffsetArchive(image, addr)
    t.check('the scrambled archive is larger than the original',
            new.entry_offset(new.count - 1) - (addr - B)
            > PORTRAITS_END - PORTRAITS)

    folder = os.path.dirname(t.work('portraits', 'png', 'x'))
    P.export(rom, folder)
    image, changed = P.apply(rom, folder)
    t.check('exported PNGs import to the same ROM',
            image == rom and not changed, changed[:5])

    rows, pal = P.picture(rom, 0)
    y, x = next((y, x) for y, r in enumerate(rows)
                for x, v in enumerate(r) if v)
    rows[y][x] = rows[y][x] % 47 + 1
    write_indexed(os.path.join(folder, 'portrait000.png'), rows, pal,
                  transparent=[0])
    image, changed = P.apply(rom, folder)
    addr = int.from_bytes(image[0x0CB828:0x0CB82C], 'little')
    got = tiles_of(image, addr)
    t.check('one edited pixel changes one pixel of one portrait',
            changed == [0] and got[1:] == want[1:]
            and sum(a != b for a, b in zip(got[0], want[0])) == 1)

    old = os.path.dirname(t.work('portraits', 'old', 'x'))
    path = os.path.join(old, 'portrait000.png')
    rows, right = P.picture(rom, 0)
    write_indexed(path, rows, [(255, 0, 255)] + P.palettes(rom, 1)[0],
                  transparent=[0])
    image, changed = P.apply(rom, old)
    t.check('a PNG with the old palette imports unchanged',
            image == rom and not changed, changed)
    P.upgrade(rom, old)
    t.check('and is given the right one', read_indexed(path) == (rows, right))

    rows, pal = P.picture(rom, 0)
    t.check('a colour number past the palette is refused',
            refused(rom, 0, [[49] * len(rows[0])] * len(rows), pal))
    t.check('a changed palette is refused',
            refused(rom, 0, rows, [(1, 2, 3)] * len(pal)))
    t.check('a picture of another size is refused',
            refused(rom, 0, rows[1:], pal))


def boot(rom):
    wiped = bytearray(rom)
    wiped[PORTRAITS - B:PORTRAITS_END - B] = \
        b'\xFF' * (PORTRAITS_END - PORTRAITS)
    images = {
        'original': rom,
        'moved': moved_image(rom, {})[0],
        'noisy': moved_image(rom, noisy(rom))[0],
        'mirrored': P.apply(rom, mirrored(rom))[0],
        'wiped': bytes(wiped),
    }
    blank = bootjobs.erased_save('portraits')
    os.makedirs(bb.OUT, exist_ok=True)
    jobs = {}
    # 9000: the dialogue box; 16000: the battle's status box
    for frames, names in ((9000, images), (16000, ('original', 'moved',
                                                   'noisy'))):
        keys = bb.keys_file(frames)
        for n in names:
            jobs['%s_%d' % (n, frames)] = (n, keys, frames, blank)
    h = bootjobs.run('portraits', images, jobs)

    o = h['original_9000']
    t.check('moved portraits draw as shipped', h['moved_9000'] == o)
    t.check('scrambled, larger portraits show', h['noisy_9000'] != o)
    t.check('a portrait edited as PNG shows', h['mirrored_9000'] != o)
    t.check('control: wiping without repointing differs', h['wiped_9000'] != o)
    o = h['original_16000']
    t.check('moved portraits draw as shipped in battle',
            h['moved_16000'] == o)
    t.check('scrambled portraits show in battle', h['noisy_16000'] != o)


rom = t.rom()
static(rom)
if '--boot' in sys.argv:
    boot(rom)
t.finish()
