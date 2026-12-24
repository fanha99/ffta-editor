#!/usr/bin/env python3
"""A workspace: export files, edit them by hand, build, read the ROM back.

    python tests/workspace_test.py [--boot]

--boot edits a title picture, a line, a portrait and the map's colours of a
new workspace and runs the image: each must show.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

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
made = sorted(os.path.relpath(os.path.join(top, n), W).replace(os.sep, '/')
              for top, _, names_ in os.walk(W) for n in names_)
t.check('create writes no file of the game', code == 0 and made == [
    '.ffta/rom.txt', '.gitattributes', '.gitignore', 'mod.json'], out[-600:])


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



# ---- the list of files (.ffta/files.jsonl): an unchanged file is not read ----
LISTED = at('.ffta/files.jsonl')

# status() in a new process, and the files of the workspace it opened
COUNT = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
from ffta import workspace
root, opened = os.path.abspath(sys.argv[2]), []
own = {os.path.join(root, *n.split('/')) for n in
       ('mod.json', '.ffta/files.jsonl', '.ffta/rom.txt')}
def hook(event, args):
    if event in ('open', 'os.scandir') and isinstance(args[0], str):
        path = os.path.abspath(args[0])
        if path in own or path.endswith('.tmp') or not path.startswith(root):
            return
        if event == 'open':
            opened.append(path)
ws = workspace.Workspace(root)
sys.addaudithook(hook)
status = ws.status()
print(json.dumps([status, len(opened)]))
"""


def fresh():
    """(status, files of the workspace opened) of a new process."""
    done = subprocess.run([sys.executable, '-c', COUNT, t.ROOT, W],
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def by_bytes():
    """status() the slow way: every byte of every file."""
    ws = workspace.Workspace(W)
    now = workspace._files(W)
    now.pop('mod.json', None)
    out = {k: [] for k in ('modified', 'added', 'unknown', 'readonly')}
    for name in sorted(now):
        was = ws.files.was_data(name)
        if was is None:
            out['added' if ws._may_add(name) else 'unknown'].append(name)
        elif get(name) != was:
            out['readonly' if workspace.read_only(name)
                else 'modified'].append(name)
    return out


def get(name):
    with open(at(name), 'rb') as f:
        return f.read()


def put(name, data):
    with open(at(name), 'wb') as f:
        f.write(data)


def flip(data):
    """Other bytes of the same size."""
    return data[:-2] + bytes([data[-2] ^ 1]) + data[-1:]


def found():
    return workspace.Workspace(W).status()


def clean(status):
    return not any(status.values())


def lay(*names_):
    """`export` of these files and folders."""
    done = [run('export', name) for name in names_]
    return not any(code for code, _ in done), done


PARTS = ('stats', 'names', 'units', 'dialogue.txt', 'scripts.txt', 'maps/001',
         'maps/005', 'maps/006', 'sprites/000', 'music', 'portraits')
ok, done = lay(*PARTS)
put('stats/items.tsv', b'mine')
again = run('export', 'stats')
t.check('export puts files of the game there and leaves those already there',
        ok and os.path.isfile(at('maps/005/clip0.tsv'))
        and os.path.isfile(at('music/00.mid')) and again[0] == 0
        and get('stats/items.tsv') == b'mine', done)
code, out = run('export', 'stats/none.tsv')
t.check('a name the game has not is refused', code != 0 and 'no file' in out,
        out)
code, out = run('restore', 'stats')
t.check('restore takes the folder away again', code == 0
        and not os.path.exists(at('stats')), out)
lay('stats')

status, opened = fresh()
time.sleep(2.1)                 # until then a file is too young to be recorded
fresh()
t.check('exported files are not edits, and once looked at are not read again',
        clean(status) and opened > 100 and fresh() == [status, 0],
        str((status, opened)))

one, two = 'stats/items.tsv', 'stats/jobs.tsv'
first, second = get(one), get(two)
put(one, flip(first))
t.check('an edit of the same size made right after a look is found',
        fresh()[0]['modified'] == [one])
put(two, flip(second))
t.check('and one made right after a status()',
        found()['modified'] == [one, two])
put(one, flip(flip(first)))
put(two, second)
t.check('an edit undone is no longer listed', clean(found()))
put(two, flip(second))
found()
with open(LISTED, encoding='ascii') as f:
    line = next(x for x in f if x.startswith('["%s"' % two))
t.check('a file just written is not recorded as settled',
        os.stat(at(two)).st_mtime_ns != (json.loads(line) + [None] * 2)[4], line)
put(two, second)

# times moved, the bytes did not (as after a git checkout)
for name in (one, two):
    os.utime(at(name), ns=(os.stat(at(name)).st_mtime_ns - 7200 * 10 ** 9,) * 2)
status, opened = fresh()
again = fresh()
t.check('new times without new bytes are read once, then recorded',
        clean(status) and 0 < opened < 20
        and again[1] == 0 and clean(again[0]), str((status, opened, again)))

gone = 'stats/abilities.tsv'
kept = get(gone)
os.remove(at(gone))
put('portraits/stray.png', b'x')
put('new_battles.json', b'[]')
status = found()
t.check('added and unknown files are told, one that is not there is no edit',
        status == by_bytes() and not status['modified']
        and status['added'] == ['new_battles.json']
        and status['unknown'] == ['portraits/stray.png'], status)
os.remove(at('portraits/stray.png'))
os.remove(at('new_battles.json'))
code, out = run('export', gone)
t.check('exported again it is as it was',
        code == 0 and get(gone) == kept and clean(found()), out)

# edits of many kinds: the list, no list and the bytes say the same
edits = {name: get(name) for name in (
    one, two, 'dialogue.txt', 'maps/005/terrain.tsv',
    'sprites/000/sheet.png', 'music/00.mid', 'scripts.txt')}
locked = next(n for n in sorted(workspace._files(W))
              if workspace.read_only(n))
edits[locked] = get(locked)
for i, (name, data) in enumerate(sorted(edits.items())):
    put(name, flip(data) if i % 2 else data + b'\n')
os.remove(at('portraits/portrait001.png'))
shutil.copy(at('portraits/portrait000.png'), at('portraits/stray.png'))
with_list = found()
os.remove(LISTED)
without = found()
t.check('status is the same with the list, without it and by the bytes',
        with_list == without == by_bytes() and with_list['readonly'] == [locked]
        and len(with_list['modified']) == len(edits) - 1,
        str((with_list, without)))

with open(LISTED, 'rb') as f:
    whole = f.read()


def with_damaged(data):
    with open(LISTED, 'wb') as f:
        f.write(data)
    status = found()
    with open(LISTED, 'rb') as f:
        return status == with_list and f.read() != data


rows = whole.split(b'\n')
t.check('a damaged, cut or empty list is made again', all(
    with_damaged(data) for data in (
        b'', b'not a list\n', whole[:len(whole) // 2],
        b'\n'.join(rows[:5] + rows[6:]),
        whole.replace(b'true]', b'false]', 1))))
head = json.loads(rows[0])
for key, value in (('export', '1'), ('format', 0), ('rom', '0')):
    other = dict(head, **{key: value})
    t.check('a list of another %s is made again' % key, with_damaged(
        b'\n'.join([json.dumps(other).encode()] + rows[1:])))

os.remove(LISTED)
workspace.Workspace(W, keep_list=False).status()
t.check('keep_list=False writes no list', not os.path.exists(LISTED))
found()
put(one, first)                     # something to record
os.utime(at(one), ns=(os.stat(at(one)).st_mtime_ns - 3600 * 10 ** 9,) * 2)
with open(LISTED, 'rb') as f:
    whole = f.read()
for path in (LISTED, at('.ffta')):
    os.chmod(path, stat.S_IREAD | (stat.S_IEXEC if os.path.isdir(path) else 0))
try:
    status = found()
    with open(LISTED, 'rb') as f:
        same = f.read() == whole
    t.check('a list that cannot be written: status still answers',
            status == by_bytes() and same
            and not any(n.endswith('.tmp') for n in os.listdir(at('.ffta'))),
            status)
finally:
    os.chmod(at('.ffta'), stat.S_IRWXU)
    os.chmod(LISTED, stat.S_IREAD | stat.S_IWRITE)

for name, data in edits.items():
    put(name, data)
os.remove(at('portraits/stray.png'))
lay('portraits/portrait001.png')
t.check('all put back', clean(found()) and clean(by_bytes()))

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
                               'portraits/stray.png', 'added ('))
        and 'clip0.tsv (' not in out and 'missing' not in out, out)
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
edited = [seen.edited(rel)]
with open(at(rel), 'wb') as f:          # the same size
    f.write(data[:-2] + bytes([data[-2] ^ 1]) + data[-1:])
edited.append(seen.edited(rel))
found.append(rel in seen.status()['modified'])
with open(at(rel), 'wb') as f:
    f.write(data)
edited.append(seen.edited(rel))
found.append(rel in seen.status()['modified'])
t.check('a change of the same size is seen, and its undoing',
        found == edited == [False, True, False], (found, edited))
found = seen.status()
t.check('edited() and edited_in() tell the same files as status()',
        [r for r in sorted(workspace._files(W)) if seen.edited(r)]
        == sorted(sum(found.values(), ['mod.json']))
        and [r for r in found['modified'] if r.startswith('stats/')]
        == ['stats/' + n for n in seen.edited_in('stats')], found)

code, out = run('restore', 'maps/006')
t.check('restore of a folder takes it away', code == 0
        and not os.path.exists(at('maps/006')), out)

# a workspace of an older version: every file of the game, and .ffta/original
OLD = t.work('workspace', 'old')
shutil.rmtree(OLD, ignore_errors=True)
game = workspace.Workspace(W).files.shipped
plain, sheet = 'names/people.tsv', 'stats/items.tsv'
for part in (plain, sheet, 'maps/005', 'sprites/003', 'laws'):
    for folder in (OLD, os.path.join(OLD, '.ffta', 'original')):
        game.write(part, folder)


def old(rel, data=None):
    path = os.path.join(OLD, *rel.split('/'))
    if data is None:
        with open(path, 'rb') as f:
            return f.read()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


# as its version exported it: not what the ROM gives now, nor an edit
for top in ('', '.ffta/original/'):
    old(top + plain, b'id\ttext\n')
old('.ffta/original.done', b'29')
old(sheet, flip(old(sheet)))
old('maps/new1/map.json', b'{}')
old('notes/mine.doc', b'kept')
old('mod.json', json.dumps({'format': 1, 'campaign': {'sprites': [
    {'set': 248, 'donor': 3, 'dir': 'sprites/003'}]}}).encode())
want = {'modified': [sheet], 'added': ['maps/new1/map.json'],
        'unknown': ['notes/mine.doc'], 'readonly': []}


def held():
    return sorted(os.path.join(top, n) for top, _, names_ in os.walk(OLD)
                  for n in names_)


before = held()
found = workspace.Workspace(OLD, t.ROM, keep_list=False).status()
t.check('an older workspace is read without being touched',
        found == want and held() == before, found)
try:
    workspace.Workspace(OLD, at('mod.json')).status()
    said = ''
except SystemExit as e:
    said = str(e)
t.check('without its ROM nothing is taken out of it',
        'not the ROM' in said and held() == before, said)
found = workspace.Workspace(OLD, t.ROM).status()
left = {n for n in workspace._files(OLD)}
t.check('converted, it holds the edits and what is not the game\'s',
        found == want and left == {
            'mod.json', sheet, 'maps/new1/map.json', 'notes/mine.doc'}
        | {'sprites/003/' + n for n in game.listdir('sprites/003')}
        and not os.path.exists(os.path.join(OLD, '.ffta', 'original'))
        and not os.path.exists(os.path.join(OLD, 'laws')), (found, left))

# invalid data: every bad file is named, and the last build is left alone
before = built()
cell('units/units.tsv', mine[0], 'facing', 9)
cell('stats/jobs.tsv', 3, column, 'many')
code, out = run('build')
t.check('two bad files are both reported',
        code != 0 and 'facing is 0..3' in out and 'jobs.tsv line' in out
        and built() == before, out)

if '--boot' in sys.argv:
    from ffta.core.ppm2png import convert

    # a workspace as the editor makes one now: only the files it edits are
    # there.  Every edit shows in the title screen or the opening's first line
    W = t.work('workspace', 'boot', 'x')[:-2]
    shutil.rmtree(W, ignore_errors=True)
    workspace.create(t.ROM, W)
    ws = workspace.Workspace(W)
    for rel in ('dialogue.txt', 'maps/001/palette.txt',
                'portraits/portrait099.png', 'screens/title/picture.png'):
        ws.export(rel)

    save('maps/001/palette.txt', [' '.join(
        '%04x' % (v >> 5 & 0x3FF | (v & 31) << 10)
        for v in (int(c, 16) for c in s.split()))
        for s in lines('maps/001/palette.txt')])
    text = '\n'.join(lines('dialogue.txt'))
    said = "We're just gonna@nlose."
    t.check('the opening line is in the dialogue export', said in text)
    save('dialogue.txt', text.replace(said, 'BOOTED FROM THE@nworkspace.').split('\n'))
    rows, pal = read_indexed(at('portraits/portrait099.png'))
    write_indexed(at('portraits/portrait099.png'),
                  [[49 - v if 0 < v < 49 else v for v in r] for r in rows], pal,
                  transparent=[0])
    rows, pal = read_indexed(at('screens/title/picture.png'))
    rows = [list(r) for r in rows]
    for r in rows[len(rows) // 2:len(rows) // 2 + 32]:
        r[:] = [rows[0][0]] * len(r)
    write_indexed(at('screens/title/picture.png'), rows, pal)
    code, out = run('build')
    t.check('the workspace of four edits builds', code == 0
            and all(k in out for k in ('dialogue', 'edited_maps', 'portraits',
                                       'screens')), out[-1500:])

    blank = t.work('blank.sav')
    with open(blank, 'wb') as f:
        f.write(b'\xFF' * 0x10000)

    def shots(name, path):
        """{frame: pixel rows} of one run with the demo input."""
        stem = t.work('workspace', name)
        shutil.copy(blank, stem + '.sav')
        subprocess.run([*t.command(t.RECOMP), 'frames', path, '--demo',
                        '--sav', stem + '.sav', '--frames', '2400',
                        '--dump-at', '600', '--out', stem + '.ppm'],
                       check=True, capture_output=True, timeout=600)
        found = {}
        for frame, ppm in ((600, stem + '_600.ppm'), (2400, stem + '.ppm')):
            convert(ppm)
            with open(ppm, 'rb') as f:
                data = f.read()[-240 * 160 * 3:]
            found[frame] = [data[i:i + 720] for i in range(0, len(data), 720)]
        return found

    with ThreadPoolExecutor(2) as pool:
        was, now = pool.map(shots, ('original', 'mod'),
                            (t.ROM, at('build/mod.gba')))

    def same(frame, left, top, right, bottom):
        return all(was[frame][y][3 * left:3 * right]
                   == now[frame][y][3 * left:3 * right]
                   for y in range(top, bottom))

    t.check('the title picture shows', not same(600, 0, 0, 240, 160))
    t.check('the line shows', not same(2400, 50, 18, 180, 62))
    t.check('the portrait shows', not same(2400, 196, 4, 236, 60))
    t.check('the map\'s colours show', not same(2400, 0, 80, 240, 160))
    t.check('control: the bubble beside the line is as it was',
            same(2400, 182, 20, 190, 60))
t.finish()
