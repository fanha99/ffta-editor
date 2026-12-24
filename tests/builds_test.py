#!/usr/bin/env python3
"""Kinds of edit built as campaign.py builds them, seen in the game.

    python tests/builds_test.py [--boot]

--boot adds the newbattle_test battle to every image and takes one frame of its
deployment screen, with and without each edit.  PNGs are under
build/test/builds/run/.
"""
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t
from ffta import campaign
from ffta.gfx import sheets, sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed
import newbattle_test as nb
import worldmap_data_boot as wm

GOBLIN_SET = 88
FRAME = 15100               # nobody placed yet, the Goblin on the screen
SPEC = {'battles': nb.SPEC['battles'][:1]}

rom = t.rom()
W = t.work('builds', 'x')[:-2]
shutil.rmtree(W, ignore_errors=True)
os.makedirs(W)


def build(**project):
    project.setdefault('new_battles', SPEC)
    return campaign.build(rom, project, W)[0].result()


base = build()
images = {'base': base}


def sheet():
    """The Goblin's sprite sheet in other colours of its own palette."""
    folder = os.path.join(W, 'sheet')
    os.makedirs(folder)
    b = sp.bases(rom)
    sheets.export_set(rom, GOBLIN_SET, folder, b, sheets.palettes(rom, b))
    t.check('an unedited sprite sheet changes nothing',
            build(sheets=[folder]) == base)
    path = os.path.join(folder, sheets.SHEET)
    rows, pal = read_indexed(path)
    write_indexed(path, [[1 + (v + 6) % 15 if v else 0 for v in r]
                         for r in rows], pal, transparent=[0])
    images['sheet'] = build(sheets=[folder])
    t.check('the recoloured sheet is written', images['sheet'] != base)


def boot():
    game = wm.Game(t.RECOMP, os.path.join(W, 'run'))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())

    def shot(name):
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(images[name])
        data = game.frames(name, path, sav, nb.keys(), [FRAME])[FRAME]
        return name, data[-240 * 160 * 3:]

    with ThreadPoolExecutor(3) as pool:
        seen = dict(pool.map(shot, images))

    def changed(name, against='base'):
        """(x, y) of every pixel that differs."""
        a, b = seen[name], seen[against]
        return [(i % 240, i // 240) for i in range(240 * 160)
                if a[3 * i:3 * i + 3] != b[3 * i:3 * i + 3]]

    found = changed('sheet')
    t.check('the recoloured unit shows where it stands and nowhere else',
            found and all(88 <= x < 124 and 44 <= y < 88 for x, y in found),
            '%d pixels, %s..%s' % (len(found), min(found, default=None),
                                   max(found, default=None)))


sheet()
if '--boot' in sys.argv:
    boot()
t.finish()
