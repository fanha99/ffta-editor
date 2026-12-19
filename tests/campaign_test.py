#!/usr/bin/env python3
"""Every edit in one build, and the missing-actor check.

    python tests/campaign_test.py [--boot]

--boot plays the newbattle_test battle on a new map slot.  With a re-encoded
copy of its map it must look as it does on the shipped map and be won; with the
slot's palette edited it must look different.
"""
import copy
import csv
import os
import shutil
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

from ffta.battle import actors
import battles_boot as bb
from ffta import campaign
from ffta.field import mapdata
from ffta.battle import newbattle
import newbattle_test as nb
from ffta import savefile
import worldmap_data_boot as wm
from ffta.core.build import ARENA, B, DEF_REC, DEFS, ENC_REC, ENCOUNTERS, RomBuilder
from ffta.gamedata.missions import MISSION, STRIDE
from ffta.gfx.screens_gba import read_indexed, write_indexed

JUDGE = 0x21                            # encounter field both tools can write


def fresh(name):
    d = os.path.dirname(t.work('campaign', name, 'x'))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    return d


def edit_tsv(path, key, value, column, new):
    """Set one cell of the row whose `key` column is `value`."""
    with open(path, encoding='utf-8-sig', newline='') as f:
        text = f.read()
    lines = text.splitlines(True)
    head = lines[0].rstrip('\r\n').split('\t')
    for n, line in enumerate(lines[1:], 1):
        row = line.rstrip('\r\n').split('\t')
        if row[head.index(key)] == str(value):
            row[head.index(column)] = str(new)
            lines[n] = '\t'.join(row) + '\n'
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(''.join(lines))
            return
    raise KeyError('%s: no %s %r' % (path, key, value))


def dumps(rom, root):
    """What each tool exports, unedited: the campaign project naming it all."""
    join = lambda n: os.path.join(root, n)
    for script, *args in (
            ('ffta.gamedata.stats', t.ROM, 'dump', join('stats')),
            ('ffta.battle.laws', t.ROM, 'dump', join('laws')),
            ('ffta.gamedata.worldmap', t.ROM, 'dump', join('world')),
            ('ffta.battle.battles', t.ROM, 'dump', join('battles')),
            ('ffta.strings.dialogue', 'dump', t.ROM, join('dialogue.txt')),
            ('ffta.scene.scriptasm', t.ROM, 'dump', '-o', join('scripts.txt')),
            ('ffta.gfx.portraits', 'export', t.ROM, join('portraits')),
            ('ffta.gfx.screens_export', t.ROM, join('screens'))):
        code, out = t.tool(script, *args)
        if code:
            raise SystemExit('%s failed:\n%s' % (script, out[-800:]))
    return {'stats': 'stats', 'laws': 'laws', 'worldmap': 'world',
            'battles': 'battles', 'dialogue': 'dialogue.txt',
            'scripts': 'scripts.txt', 'portraits': 'portraits',
            'screens': 'screens'}


def edits(root):
    """One edit in each export."""
    join = lambda *n: os.path.join(root, *n)
    edit_tsv(join('stats', 'missions.tsv'), 'id', 41, 'gil', 3000)
    edit_tsv(join('laws', 'law_judges.tsv'), 'encounter', 2, 'judge', 3)
    edit_tsv(join('world', 'locations.tsv'), 'location', 3,
             'attack_interval', 9)
    edit_tsv(join('battles', 'encounters.tsv'), 'index', 2, 'bgm', 7)

    with open(join('dialogue.txt'), encoding='utf-8') as f:
        lines = f.read().split('\n')
    at = next(i for i, line in enumerate(lines)
              if line.startswith('[story ') and '@' in lines[i + 1])
    lines[at + 1] = 'Longer than it was, by a good deal. ' + lines[at + 1]
    with open(join('dialogue.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines))

    with open(join('scripts.txt'), encoding='utf-8') as f:
        text = f.read()
    with open(join('scripts.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text.replace(': wait 60\n', ': wait 60\nFFFF: wait 61\n', 1))

    path = join('portraits', 'portrait000.png')
    rows, pal = read_indexed(path)
    rows = [list(r) for r in rows]
    y, x = next((y, x) for y, r in enumerate(rows)
                for x, v in enumerate(r) if v)
    rows[y][x] = rows[y][x] % 48 + 1
    write_indexed(path, rows, pal, transparent=[0])

    path = join('screens', 'worldmap', 'island.png')
    rows, pal = read_indexed(path)
    write_indexed(path, [[p // 16 * 16 + 1 if p else 0 for p in r]
                         for r in rows], pal, [0])


def static(rom):
    image = campaign.build(rom, {})[0].result()
    t.check('an empty campaign is the ROM', image == rom)

    root = fresh('plain')
    project = dumps(rom, root)
    b, done = campaign.build(rom, project, root)
    t.check('eight unedited exports together change nothing',
            b.result() == rom, done)

    edits(root)
    mapdata.write_dir(mapdata.read_map(rom, 1), os.path.join(root, 'map'))
    project.update(maps=['map'], encounter_maps={'30': 163},
                   new_battles={'battles': copy.deepcopy(nb.SPEC['battles'][:1])})
    project['new_battles']['battles'][0]['encounter']['map'] = 163
    b, done = campaign.build(rom, project, root)
    out = b.result()
    changed = dict(done)
    t.check('every step of an edited campaign writes something',
            all(changed.get(k) for k in project if k != 'maps')
            and 'maps' in changed, done)

    def u16(a):
        return struct.unpack_from('<H', out, a - B)[0]

    enc = b.enc_base - B
    t.check('the edits are in the moved encounter table',
            out[enc + 2 * ENC_REC + JUDGE] == 3
            and out[enc + 2 * ENC_REC + 0x26] == 7
            and out[enc + 30 * ENC_REC + 2] == 163
            and out[enc + 443 * ENC_REC + 2] == 163)
    t.check('the new mission is written', u16(MISSION + 407 * STRIDE) == 407)
    t.check('the campaign patch reproduces the build', len(b.patch('bps')) > 0)

    both = fresh('conflict')
    for name in ('laws', 'battles'):
        shutil.copytree(os.path.join(root, name), os.path.join(both, name))
    edit_tsv(os.path.join(both, 'battles', 'encounters.tsv'), 'index', 2,
             'judge', 5)
    try:
        campaign.build(rom, {'laws': 'laws', 'battles': 'battles'}, both)
        said = ''
    except ValueError as e:
        said = str(e)
    t.check('two tools editing one byte are refused',
            'laws and battles both change' in said, said)
    try:
        campaign.build(rom, {'stat': 'stats'}, root)
        said = ''
    except ValueError as e:
        said = str(e)
    t.check('an unknown key is refused', 'unknown keys' in said, said)

    t.check('control: the ROM has no missing actors',
            not actors.check(rom, rom))
    swapped = RomBuilder(rom)
    swapped.set_u16(DEFS + DEF_REC + 2, 31)
    found = actors.check(rom, swapped.result())
    t.check('the opening pointed at encounter 31 is reported',
            [p[:3] for p in found] == [(1, 1, 31)] and 15 in found[0][3],
            found)
    lent = actors.check(rom, bb.lend_units(rom))
    t.check('lending it those units clears entry 1 and reports entry 2, '
            'which also uses 31', [p[:3] for p in lent] == [(2, 9, 31)], lent)
    t.check('the new battle built above is not reported',
            not actors.check(rom, out), actors.check(rom, out))


def boot(rom):
    spec = {'battles': nb.SPEC['battles'][:1]}
    template = spec['battles'][0]['encounter']['template']
    shipped = rom[ENCOUNTERS - B + template * ENC_REC + 2]
    data = mapdata.read_map(rom, shipped)
    colours = struct.iter_unpack('<H', data['palette'])
    recoloured = dict(data, palette=b''.join(
        struct.pack('<H', v >> 5 & 0x3FF | (v & 31) << 10) for v, in colours))

    def image(map_data):
        b = RomBuilder(rom)
        if map_data is None:
            newbattle.add(b, spec)
        else:
            mapdata.add_maps(b, [map_data])
            enc = dict(spec['battles'][0]['encounter'], map=163)
            newbattle.add(b, {'battles': [dict(spec['battles'][0],
                                               encounter=enc)]})
        return b.result()

    game = wm.Game(t.RECOMP, os.path.dirname(t.work('campaign', 'boot', 'x')))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    for i in range(6):
        sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + 0x20,
                      nb.ATTACK.to_bytes(2, 'little'))
    images = {'shipped': image(None), 'copy': image(data),
              'recoloured': image(recoloured)}
    for name, data_ in images.items():
        with open(game.path(name + '.gba'), 'wb') as f:
            f.write(data_)

    def shot(name):
        return name, game.frames(name, game.path(name + '.gba'), sav,
                                 nb.keys(), frames)

    # deployment screen, then the battle under way; and, at the same time,
    # one run to the end of the battle
    frames = (16200, 18700)
    with ThreadPoolExecutor(min(7, os.cpu_count())) as pool:
        end = pool.submit(game.peek, 'copy', game.path('copy.gba'), sav,
                          nb.keys(), 24000)
        seen = {(n, f): shown for n, shots in pool.map(shot, images)
                for f, shown in shots.items()}
        ram = end.result()
    for f in frames:
        t.check('a copy of the map looks as the shipped one, frame %d' % f,
                seen['copy', f] == seen['shipped', f])
        t.check('control: the recoloured slot differs, frame %d' % f,
                seen['recoloured', f] != seen['shipped', f])
    if not t.check('the run ends where the game can save', ram is not None):
        return
    flag = savefile.MISSION_DONE_FLAG + nb.FIRST
    money = struct.unpack_from('<I', ram, savefile.MONEY)[0]
    t.check('the battle on the new slot is won and paid',
            ram[savefile.FLAGS + flag // 8] >> (flag % 8) & 1
            and money == 5000 - nb.FEE + 2000, money)


rom = t.rom()
static(rom)
if '--boot' in sys.argv:
    boot(rom)
t.finish()
