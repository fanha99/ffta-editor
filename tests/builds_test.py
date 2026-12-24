#!/usr/bin/env python3
"""Kinds of edit built as campaign.py builds them, seen in the game.

    python tests/builds_test.py [--boot]

--boot adds the newbattle_test battle to every image and takes one frame of its
deployment screen, with and without each edit.  PNGs are under
build/test/builds/run/.
"""
import copy
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t
from ffta import campaign
from ffta.core.build import B, ENC_REC, ENCOUNTERS
from ffta.field import mapdata, tmx
from ffta.gfx import sheets, sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed
import newbattle_test as nb
import worldmap_data_boot as wm

GOBLIN_SET = 88
FRAME = 15100               # nobody placed yet, the Goblin on the screen
SPEC = {'battles': nb.SPEC['battles'][:1]}
TEMPLATE = SPEC['battles'][0]['encounter']['template']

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


def tiled():
    """The battle's map through Tiled and back, then with a block of its
    ground layer filled with one tile."""
    folder = os.path.join(W, 'tiled')
    number = rom[ENCOUNTERS - B + TEMPLATE * ENC_REC + 2]
    mapdata.write_dir(mapdata.read_map(rom, number),
                      os.path.join(folder, 'map'))
    tmx.export(os.path.join(folder, 'map'), folder)
    path = os.path.join(folder, 'map.tmx')

    def through(name):
        out = os.path.join(folder, name)
        tmx.import_(path, out)
        return build(edited_maps={str(number): out})

    images['tmx-same'] = through('same')

    with open(path, encoding='utf-8') as f:
        text = f.read()
    start = text.index('<data encoding="csv">', text.index('name="ground"'))
    start = text.index('\n', start) + 1
    end = text.rindex('\n', start, text.index('</data>', start))
    rows = [r.rstrip(',').split(',') for r in text[start:end].split('\n')]
    tile = rows[42][42]                 # around the deployment tile
    for row in rows[40:48]:
        row[36:48] = [tile] * 12
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text[:start] + ',\n'.join(map(','.join, rows)) + text[end:])
    images['tmx-edit'] = through('edit')
    t.check('the edit made in the .tmx is written',
            images['tmx-edit'] != images['tmx-same'])


def deploy():
    """The start tiles of the template encounter, two of them moved, in a
    battle that states none of its own."""
    folder = os.path.join(W, 'battles')
    code, out = t.tool('ffta.battle.battles', t.ROM, 'dump', folder)
    if not t.check('the battle sheets are written', code == 0, out[-400:]):
        return
    plain = copy.deepcopy(SPEC)
    del plain['battles'][0]['encounter']['deploy']
    images['deploy-same'] = build(battles=folder, new_battles=plain)
    t.check('unedited battle sheets change nothing',
            images['deploy-same'] == build(new_battles=plain))
    path = os.path.join(folder, 'encounters.tsv')
    with open(path, encoding='utf-8-sig') as f:
        rows = [r.split('\t') for r in f.read().split('\n')]
    cell = next(r for r in rows if r[0] == str(TEMPLATE))
    column = rows[0].index('deploy')
    tiles = cell[column].split()
    cell[column] = ' '.join(['9,8', '9,9'] + tiles[2:])
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(map('\t'.join, rows)))
    images['deploy-edit'] = build(battles=folder, new_battles=plain)
    t.check('the moved start tiles are written',
            images['deploy-edit'] != images['deploy-same'])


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
    t.check('a map through Tiled and back looks the same',
            not changed('tmx-same'))
    found = changed('tmx-edit')
    t.check('tiles changed in the .tmx show',
            len(found) > 500 and all(y < 110 for _, y in found),
            len(found))
    found = changed('deploy-edit', 'deploy-same')
    t.check('moved start tiles show on the deployment screen',
            len(found) > 500, len(found))


sheet()
tiled()
deploy()
if '--boot' in sys.argv:
    boot()
t.finish()
