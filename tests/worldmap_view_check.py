#!/usr/bin/env python3
"""The Python world map screen: drawn from exported files alone, and an edit
of one of them shows where it should.  No emulator needed; the comparison with
mGBA is research/worldmap_compare.py.

    python tests/worldmap_view_check.py <rom> [workdir]
"""
import shutil
import sys

import testlib as t
from ffta import export_assets
from ffta.gamedata import worldview as v
from ffta.gfx.screens_gba import read_indexed, write_indexed


def changed(a, b):
    return {(x, y) for y in range(v.H) for x in range(v.W) if a[y][x] != b[y][x]}


def main(argv):
    rom = t.rom() if not argv else open(argv[0], 'rb').read()
    work = argv[1] if len(argv) > 1 else t.work('d3', 'view', 'x')[:-2]
    shutil.rmtree(work, ignore_errors=True)
    for step in ('world map', 'screens', 'piece banks'):
        export_assets.export(rom, work, only=step)
    state = v.new_state()
    before = v.World(work).draw(state)
    t.check('a new game draws', len(before) == v.H and len(before[0]) == v.W
            and len({c for row in before for c in row}) > 50)
    for rel, area in (('world/banners/02.png', (100, 102, 140, 118)),
                      ('world/months/1.png', (156, 145, 204, 161)),
                      ('world/digits.png', (224, 144, 240, 160))):
        path = work + '/' + rel
        rows, pal = read_indexed(path)
        kept = open(path, 'rb').read()
        rows = [bytearray(3 if p == 1 else p for p in r) for r in rows]
        write_indexed(path, rows, pal[:16], [0])
        got = changed(before, v.World(work).draw(state))
        x0, y0, x1, y1 = area
        t.check('an edited %s shows in its place only' % rel,
                got and all(x0 <= x < x1 and y0 <= y < y1 for x, y in got))
        with open(path, 'wb') as f:
            f.write(kept)
    other = dict(state, day=20, funds=123456)
    got = changed(before, v.World(work).draw(other))
    t.check('day and funds change the two panels only',
            got and all(y >= 136 for _, y in got))
    t.finish()


if __name__ == '__main__':
    main(sys.argv[1:])
