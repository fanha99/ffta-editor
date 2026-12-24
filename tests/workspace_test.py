#!/usr/bin/env python3
"""A workspace: extract, edit files by hand, build, read the ROM back.

    python tests/workspace_test.py [--boot]

--boot replaces the palette of the opening battle's map, which must show.
"""
import os
import shutil
import stat
import subprocess
import sys

import testlib as t
from ffta.gfx import spritewrite
from ffta import workspace
from ffta.battle.encounters import read_encounters
from ffta.core.build import RomBuilder
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.field import mapdata
from ffta.gamedata import names

rom = t.rom()
W = t.work('workspace', 'mod', 'x')[:-2]
if os.path.exists(W):
    # this suite's own output; git leaves its objects read-only
    shutil.rmtree(W, onexc=lambda call, path, e: (os.chmod(path, stat.S_IWRITE),
                                                  call(path)))
code, out = t.tool('ffta.workspace', 'create', t.ROM, W)
t.check('create', code == 0, out[-600:])


def at(rel):
    return os.path.join(W, *rel.split('/'))


def lines(rel):
    with open(at(rel), encoding='utf-8') as f:
        return f.read().split('\n')


def save(rel, text):
    with open(at(rel), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(text))


def cell(rel, row, column, value):
    text = lines(rel)
    cells = text[row].split('\t')
    cells[text[0].split('\t').index(column)] = str(value)
    text[row] = '\t'.join(cells)
    save(rel, text)


def run(command, *args):
    return t.tool('ffta.workspace', command, W, *args)


def built():
    with open(at('build/mod.gba'), 'rb') as f:
        return f.read()


code, out = run('status')
t.check('a new workspace has no changes', 'no changes' in out, out[:400])
repo = shutil.which('git')
if repo:
    subprocess.run([repo, 'init', '-q', W], check=True)
    subprocess.run([repo, '-C', W, 'add', '-A'], check=True)
    tracked = subprocess.run([repo, '-C', W, 'ls-files'], check=True,
                             capture_output=True, text=True).stdout.split()
    code, out = run('status')
    t.check('under git: assets tracked, the program\'s folders not, no change',
            'mod.json' in tracked and 'no changes' in out
            and not any(n.startswith(('.ffta/', 'build/')) for n in tracked),
            out[:400])
code, out = run('build')
t.check('an unedited workspace builds the ROM itself',
        code == 0 and built() == rom, out[-600:])

# one edit of each kind
b0 = RomBuilder(rom)
level = b0.get_units(30)[0][3]
units = lines('units/units.tsv')
mine = [i for i, s in enumerate(units) if s.startswith('30\t')]
cell('units/units.tsv', mine[0], 'level', level + 7)
added = units[mine[-1]].split('\t')
added[1] = str(len(mine))
text = lines('units/units.tsv')
text.insert(mine[-1] + 1, '\t'.join(added))
save('units/units.tsv', text)

job = lines('stats/jobs.tsv')
column = job[0].split('\t')[2]
cell('stats/jobs.tsv', 3, column,
     (int(job[3].split('\t')[2], 0) + 1) % 5)

menu = lines('names/ui.tsv')
odd = next(i for i, s in enumerate(menu) if s.endswith('Aim{EE} Armor'))
menu[odd] += 's'            # the {EE} of a shipped name has to go back
save('names/ui.tsv', menu)
people = lines('names/people.tsv')
people[1 + 310] = '310\tHanako'        # the first of the Viera names
save('names/people.tsv', people)

story = lines('dialogue.txt')
head = next(i for i, s in enumerate(story) if s.startswith('[story '))
story[head + 1] = story[head + 1].replace('@0', ' Hello.@0', 1)
save('dialogue.txt', story)

grid = lines('maps/005/terrain.tsv')
first = grid[0].split('\t')
height, flags = first[0].split('/')
first[0] = '%d/%s' % (int(height) ^ 1, flags)
grid[0] = '\t'.join(first)
save('maps/005/terrain.tsv', grid)
os.remove(at('maps/005/clip0.tsv'))          # missing means unchanged
shutil.copytree(at('maps/005'), at('maps/new1'))
shutil.copy(at('maps/006/clip0.tsv'), at('maps/new1/clip0.tsv'))

t.check('a sprite set is exported as one sheet, no picture by itself',
        sorted(os.listdir(at('sprites/000')))
        == ['frames.tsv', 'sheet.png', 'sprite.json'])
# a single picture put there is still written
single = t.work('workspace', 'single', 'x')[:-2]
spritewrite.export(rom, 0, single)
picture = next(n for n in sorted(os.listdir(single)) if n.endswith('.png'))
rows, pal = read_indexed(os.path.join(single, picture))
rows = [list(r) for r in rows]
rows[0][0] = (rows[0][0] + 1) % 16
write_indexed(at('sprites/000/' + picture), rows, pal, transparent=[0])

shutil.copy(at('music/00.mid'), at('music/02.mid'))
shutil.copy(at('portraits/portrait000.png'), at('portraits/stray.png'))
os.remove(at('portraits/portrait001.png'))

code, out = run('status')
t.check('status sorts edits, unknown and missing files',
        all(s in out for s in ('modified (', 'units/units.tsv', 'unknown (1)',
                               'portraits/stray.png', 'missing (2)',
                               'maps/005/clip0.tsv', 'added (')), out)
code, out = run('diff', 'stats/jobs.tsv')
t.check('diff shows the edited row', '+' in out and '-' in out, out[:400])
code, out = run('build')
t.check('the edited workspace builds', code == 0, out[-1500:])
t.check('the unknown file is warned about', 'stray.png is ignored' in out)
if code == 0:
    image = built()
    now, old = read_encounters(image), read_encounters(rom)
    units30 = now[29]['units']
    t.check('a unit is edited and another added',
            units30[0]['level'] == level + 7 and len(units30) == len(mine) + 1
            and now[30]['units'] == old[30]['units'])
    i = int(menu[odd].split('\t')[0])
    t.check('a name with a glyph written as {EE} is edited',
            names.read(image, 'ui')[i] == names.read(rom, 'ui')[i] + 's')
    new, old_names = names.read(image, 'people'), names.read(rom, 'people')
    t.check('one recruit name is changed, the other 724 are not',
            len(new) == 725 and new[310] == 'Hanako'
            and new[:310] + new[311:] == old_names[:310] + old_names[311:])
    was = mapdata.read_map(rom, 5)
    got = mapdata.read_map(image, 5)
    t.check('map 5 is replaced in its own record',
            got['terrain'] != was['terrain'] and got['clip'] == was['clip']
            and got['layers'] == was['layers'])
    t.check('the steps cover every kind of edit', all(
        k in out for k in ('units', 'stats', 'dialogue', 'edited_maps', 'maps',
                           'sprite_edits', 'music')), out)

# a later status() reads a file again only if its size or time moved
seen = workspace.Workspace(os.path.dirname(at('mod.json')))
rel = 'stats/items.tsv'
with open(at(rel), 'rb') as f:
    data = f.read()
hour_ago = (os.stat(at(rel)).st_mtime_ns - 3600 * 10 ** 9,) * 2
os.utime(at(rel), ns=hour_ago)
found = [rel in seen.status()['modified']]
with open(at(rel), 'wb') as f:          # the same size
    f.write(data[:-2] + bytes([data[-2] ^ 1]) + data[-1:])
found.append(rel in seen.status()['modified'])
with open(at(rel), 'wb') as f:
    f.write(data)
found.append(rel in seen.status()['modified'])
t.check('a change of the same size is seen, and its undoing',
        found == [False, True, False], found)

code, out = run('restore', 'maps/005/clip0.tsv')
t.check('restore brings a file back',
        code == 0 and os.path.exists(at('maps/005/clip0.tsv')), out)

# a workspace made before people.tsv was extracted
kept = lines('names/people.tsv')
for path in (at('names/people.tsv'), at('.ffta/original/names/people.tsv')):
    os.remove(path)
open(at('.ffta/original.done'), 'w').close()    # as an older export left it
found = seen.status()
t.check('a workspace without people.tsv is given it, unedited',
        os.path.isfile(at('names/people.tsv'))
        and not any('names/people.tsv' in v for v in found.values()), found)
save('names/people.tsv', kept)

# invalid data: every bad file is named, and the last build is left alone
before = built()
cell('units/units.tsv', mine[0], 'facing', 9)
cell('stats/jobs.tsv', 3, column, 'many')
code, out = run('build')
t.check('two bad files are both reported',
        code != 0 and 'facing is 0..3' in out and 'jobs.tsv line' in out
        and built() == before, out)

if '--boot' in sys.argv:
    from boot_test import run as boot
    for rel in ('units/units.tsv', 'stats/jobs.tsv'):
        run('restore', rel)
    colours = lines('maps/001/palette.txt')
    swapped = []
    for s in colours:
        swapped.append(' '.join(
            '%04x' % (v >> 5 & 0x3FF | (v & 31) << 10)
            for v in (int(c, 16) for c in s.split())))
    save('maps/001/palette.txt', swapped)
    code, out = run('build')
    t.check('the recoloured map builds', code == 0, out[-800:])
    blank = t.work('blank.sav')
    with open(blank, 'wb') as f:
        f.write(b'\xFF' * 0x10000)
    seen = {}
    for name, path in (('original', t.ROM), ('mod', at('build/mod.gba'))):
        stem = t.work('workspace', name)
        shutil.copy(blank, stem + '.sav')
        seen[name] = boot(t.RECOMP, path, 4800, stem + '.ppm', demo=True,
                          sav=stem + '.sav').get('hash')
    t.check('the replaced map reaches the screen',
            seen['mod'] and seen['mod'] != seen['original'], seen)
t.finish()
