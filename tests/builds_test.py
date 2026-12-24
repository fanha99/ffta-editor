#!/usr/bin/env python3
"""Kinds of edit built as campaign.py builds them, seen in the game.

    python tests/builds_test.py [--boot]

--boot adds the newbattle_test battle to every image and takes one frame of it,
with and without each edit: the deployment screen, or for an AI rule the screen
after the Goblin's turn.  A dispatch's pay is read from the game's RAM.  PNGs
are under build/test/builds/run/.
"""
import copy
import os
import shutil
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t
from ffta import campaign
from ffta.core.build import B, ENC_REC, ENCOUNTERS
from ffta.field import mapdata, tmx
from ffta.gfx import sheets, sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed
import newbattle_test as nb
from ffta import savefile
import worldmap_data_boot as wm

GOBLIN_SET = 88
FRAME = 15100               # nobody placed yet, the Goblin on the screen
AFTER = 20100               # Waiting: the Goblin has had a turn
ATTACKS, OTHER, NEVER = 21, 2, 14       # AI rules
DISPATCH, PAY = 123, 1000               # a dispatch counted down in days
SPEC = {'battles': nb.SPEC['battles'][:1]}
TEMPLATE = SPEC['battles'][0]['encounter']['template']

rom = t.rom()
W = t.work('builds', 'x')[:-2]
shutil.rmtree(W, ignore_errors=True)
os.makedirs(W)


def build(**project):
    project.setdefault('new_battles', SPEC)
    if project['new_battles'] is None:
        del project['new_battles']
    return campaign.build(rom, project, W)[0].result()


base = build()
images = {'base': base}         # seen on the deployment screen
waiting = {}                    # seen after the Goblin's first turn
returned = {}                   # read from RAM after a dispatch is back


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


def ai():
    """The rule of Goblin Punch and most attacks judged like the rule that
    never wants the move; as a control, another rule."""
    plain = os.path.join(W, 'ai')
    code, out = t.tool('ffta.battle.ai', 'dump', t.ROM, plain)
    if not t.check('the AI sheets are written', code == 0, out[-400:]):
        return
    t.check('unedited AI sheets change nothing', build(ai=plain) == base)
    for name, rule in (('ai-never', ATTACKS), ('ai-other', OTHER)):
        folder = os.path.join(W, name)
        shutil.copytree(plain, folder)
        path = os.path.join(folder, 'ai_rules.tsv')
        with open(path, encoding='utf-8') as f:
            rows = [r.split('\t') for r in f.read().split('\n')]
        next(r for r in rows if r[0] == str(rule))[1] = str(NEVER)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(map('\t'.join, rows)))
        waiting[name] = build(ai=folder)
        t.check('rule %d judged like %d is written' % (rule, NEVER),
                waiting[name] != base)


def dispatch():
    """The money a dispatch mission pays, in missions.tsv."""
    folder = os.path.join(W, 'stats')
    code, out = t.tool('ffta.gamedata.stats', t.ROM, 'dump', folder)
    if not t.check('the game data sheets are written', code == 0, out[-400:]):
        return
    t.check('unedited game data sheets change nothing',
            build(stats=folder, new_battles=None) == rom)
    path = os.path.join(folder, 'missions.tsv')
    with open(path, encoding='utf-8-sig') as f:
        rows = [r.split('\t') for r in f.read().split('\n')]
    cell = next(r for r in rows if r[0] == str(DISPATCH))
    column = rows[0].index('gil')
    was = int(cell[column])
    cell[column] = str(was + PAY)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(map('\t'.join, rows)))
    returned['gil'] = build(stats=folder, new_battles=None)
    t.check('the dispatch pay is written', returned['gil'] != rom)


def held(sav):
    """`sav` with Montblanc away on the dispatch, a day left to it."""
    unit = savefile.UNIT + savefile.UNIT_STRIDE
    record = ((DISPATCH | 1 << 10).to_bytes(3, 'little')
              + bytes([0xFF, 0, 0, 1, 0]))
    for offset, value in (
            (0x21C8, record + bytes(8)),            # the list's one node
            (0x25C8, (0x020021C8).to_bytes(4, 'little') + bytes(8)),
            (0x28C8, (0x020025C8).to_bytes(4, 'little')),
            (unit + 0x16, DISPATCH.to_bytes(2, 'little')),
            (unit + 0x28, bytes([4]))):
        sav = wm.poke(sav, offset, value)
    return sav


def boot():
    game = wm.Game(t.RECOMP, os.path.join(W, 'run'))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())

    tough = sav                 # nobody falls while Waiting
    for i in range(6):
        for off in (0x18, 0x1A, 0x22, 0x26):    # HP, its maximum, defences
            tough = wm.poke(tough, savefile.UNIT + i * savefile.UNIT_STRIDE
                            + off, (999).to_bytes(2, 'little'))
    waiting['ai-base'] = base
    jobs = [(n, d, sav, nb.keys(), FRAME) for n, d in images.items()]
    jobs += [(n, d, tough, nb.survive_keys(), AFTER)
             for n, d in waiting.items()]

    def shot(job):
        name, image, save, keys, frame = job
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        data = game.frames(name, path, save, keys, [frame])[frame]
        return name, data[-240 * 160 * 3:]

    away = held(sav)
    travel = wm.TRAVEL_KEYS[:-4] + [(f, wm.A) for f in range(8700, 10500, 200)]

    def money(job):
        name, image = job
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        ram = game.peek(name, path, away, travel, 10800)
        return name, ram and struct.unpack_from('<I', ram, savefile.MONEY)[0]

    with ThreadPoolExecutor(3) as pool:
        later = pool.map(money, dict(original=rom, **returned).items())
        seen = dict(pool.map(shot, jobs))
        paid = dict(later)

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
    found = changed('ai-never', 'ai-base')
    t.check('a rule never wanted: the Goblin walks off and the HP stays whole',
            len(found) > 500
            and any(48 <= x < 120 and 120 <= y < 130 for x, y in found),
            len(found))
    t.check('control: another rule leaves the turn as it was',
            not changed('ai-other', 'ai-base'))
    t.check('the dispatch returns and pays what missions.tsv says',
            None not in paid.values()
            and paid['gil'] - paid['original'] == PAY, paid)


sheet()
tiled()
deploy()
ai()
dispatch()
if '--boot' in sys.argv:
    boot()
t.finish()
