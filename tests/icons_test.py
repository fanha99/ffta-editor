#!/usr/bin/env python3
"""Item and UI icon export: structure checks and a pixel match on screen.

    python tests/icons_test.py [--boot]
"""
import os
import sys

import testlib as t
from ffta.gfx import icons
from ffta.gfx.screens_gba import read_indexed

OUT = t.work('icons', 'x')[:-2]
rom = t.rom()
items, set2 = icons.export(rom, OUT)
t.check('522 item icons and 38 in set 2', (len(items), len(set2)) == (522, 38),
        (len(items), len(set2)))
with open(os.path.join(OUT, 'index.tsv'), encoding='utf-8') as f:
    names = {r.split('\t')[0]: r.rstrip('\n').split('\t')[2] for r in f}
want = {'1': 'Shortsword', '288': 'Cuirass', '375': 'Phoenix Down',
        '376': 'Magic Trophy'}
t.check('names line up with item ids',
        all(names[k] == v for k, v in want.items()),
        {k: names[k] for k in want})

if '--boot' in sys.argv:
    # New game: Start, Party, then Start again opens the item list.
    keys = [(7600, t.KEY_START), (7800, t.KEY_A), (8200, t.KEY_START)]
    ppm = t.screens({'icons_list': t.ROM}, keys, 8400,
                    t.new_game_save())['icons_list'][1]
    screen = ppm.split(b'\n', 3)[3]

    def on_screen(i):
        rows, pal = read_indexed(os.path.join(OUT, 'items', '%03d.png' % i))
        # compared as the GBA's 5-bit channels: cores widen them differently
        dots = [(x, y, [v >> 3 for v in pal[rows[y][x]][:3]]) for y in range(16)
                for x in range(16) if rows[y][x]]
        for oy in range(160 - 15):
            for ox in range(240 - 15):
                for x, y, c in dots:
                    at = 3 * ((oy + y) * 240 + ox + x)
                    if [v >> 3 for v in screen[at:at + 3]] != c:
                        break
                else:
                    return (ox, oy)
        return None

    for i in (288, 303, 304, 323):
        t.check('boot: icon %d (%s) is on the item list, pixel for pixel'
                % (i, names[str(i)]), on_screen(i))
    t.check('boot: an icon the clan does not own is not',
            on_screen(100) is None, on_screen(100))

t.finish()
