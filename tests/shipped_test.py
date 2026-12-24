#!/usr/bin/env python3
"""The ROM in place of .ffta/original (ffta/shipped.py): every file is the one
an export writes, a part is made only when asked for, and a workspace's own
files lie over it.

    python tests/shipped_test.py
"""
import hashlib
import os
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor

import testlib as t
from ffta import export_assets, shipped, workspace
from ffta.core import files

# the slowest first, so that the last to run are short
STEPS = sorted((s for s in export_assets.STEPS if s != 'map pictures'),
               key=lambda s: s not in ('sprite sheets', 'play data'))


def digests(found):
    return {rel: hashlib.sha1(data).hexdigest()
            for rel, data in found.items()}


def exported(step):
    with tempfile.TemporaryDirectory() as temp:
        export_assets.export(t.rom(), temp, only=step)
        return digests(shipped._taken(temp))


def walked(game, rel):
    """{name: bytes} of the files under a folder, found by listdir."""
    out = {}
    for name in game.listdir(rel):
        below = rel + '/' + name
        data = game.read(below)
        out.update(walked(game, below) if data is None else {below: data})
    return out


def served(tops):
    game = shipped.Shipped(t.rom())
    out = {}
    for rel in tops:
        data = game.read(rel)
        out.update(walked(game, rel) if data is None else {rel: data})
    return digests(out)


def same_as_export(game):
    # both have files of 'play data', which takes long: made once for the two
    slow = ['spells', 'scene']
    tops = [r for r in game.listdir() if r not in ('sprites', *slow)]
    sets = ['sprites/' + n for n in game.listdir('sprites')]
    tasks = [sets[k::3] for k in range(3)] + [[r] for r in tops]
    with ProcessPoolExecutor(max_workers=6) as pool:
        got = [pool.submit(served, slow)]
        wanted = [pool.submit(exported, s) for s in STEPS]
        got += [pool.submit(served, r) for r in tasks]
        want, clash = {}, []
        for found in wanted:
            for rel, digest in found.result().items():
                if want.setdefault(rel, digest) != digest:
                    clash.append(rel)
        have = {}
        for found in got:
            have.update(found.result())
    t.check('no two steps of an export write a file differently', not clash,
            str(clash[:5]))
    wrong = sorted(r for r in want.keys() | have.keys()
                   if want.get(r) != have.get(r))
    t.check('each of the %d files is the one an export writes' % len(want),
            len(want) > 4000 and not wrong,
            '%d: %s' % (len(wrong), [(r, r in want, r in have)
                                     for r in wrong[:5]]))


def lazy():
    game = shipped.Shipped(t.rom())
    game.listdir(), game.listdir('maps'), game.listdir('scene')
    made = list(game._parts)
    game.read('maps/005/terrain.tsv')
    t.check('listing makes nothing, a map file makes that map only',
            not made and list(game._parts) == [('maps', 5)],
            str((made, list(game._parts))))
    none = [r for r in ('maps/000/map.json', 'maps/163/map.json', 'maps/5',
                        'maps/new/map.json', 'stats/none.tsv', 'none.txt',
                        'maps', 'sprites/999/sheet.png', 'learn.tsv/x')
            if game.read(r) is not None]
    t.check('a name an export does not have is None', not none, str(none))
    broken = shipped.Shipped(t.rom()[:0x1000])
    try:
        broken.read('portraits/portrait000.png')
        why = 'nothing was raised'
    except ValueError as e:
        why = str(e)
    t.check('an image that cannot be read says which part',
            'portraits' in why, why)
    path = game.path('maps/005/tiles.png')
    with open(path, 'rb') as f:
        on_disk = f.read()
    t.check('path() puts the files of the folder on disk',
            on_disk == game.read('maps/005/tiles.png')
            and set(os.listdir(os.path.dirname(path)))
            == set(game.listdir('maps/005'))
            and not os.path.exists(game.path('maps/005/none.png')))


def under_a_workspace():
    folder = os.path.dirname(t.work('shipped', 'ws', 'x'))
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(os.path.join(folder, 'stats'))
    os.makedirs(os.path.join(folder, 'maps', 'newA'))
    with open(os.path.join(folder, 'mod.json'), 'w') as f:
        f.write('{"format": %d}' % workspace.FORMAT)
    with open(os.path.join(folder, 'stats', 'jobs.tsv'), 'w',
              newline='\n') as f:
        f.write('id\tmove\n2\t9\n')
    found = workspace.Workspace(folder, t.ROM).files
    rows = {r['id']: r for r in found.rows('stats/jobs.tsv')}
    was = {r['id']: r for r in files.parse(found.was_data('stats/jobs.tsv'))}
    t.check('one edited cell lies over the ROM\'s sheet',
            rows['2'] == {**was['2'], 'move': '9'} and was['2']['move'] != '9'
            and rows['3'] == was['3'] and len(rows) == len(was) > 100)
    t.check('own file and ROM\'s file are told apart',
            found.data('stats/jobs.tsv') == b'id\tmove\n2\t9\n'
            and found.find('stats/jobs.tsv').startswith(folder)
            and found.data('stats/items.tsv')
            == found.was_data('stats/items.tsv') != None
            and files._bytes(found.find('stats/items.tsv'))
            == found.data('stats/items.tsv')
            and found.data('stats/none.tsv') is None
            and found.rows('stats/none.tsv') == [])
    names = found.listdir('maps')
    t.check('added maps are listed with the ROM\'s',
            'newA' in names and '162' in names and len(names) == 163)
    os.makedirs(os.path.join(folder, 'maps', '001'))
    with open(os.path.join(folder, 'maps', '001', 'terrain.tsv'), 'w') as f:
        f.write('mine')
    with found.whole('maps/001') as whole:
        got = {n: files._bytes(os.path.join(whole, n))
               for n in os.listdir(whole)}
    want = {n: found.was_data('maps/001/' + n)
            for n in found.shipped.listdir('maps/001')}
    t.check('a folder with one edited file is completed from the ROM',
            got == {**want, 'terrain.tsv': b'mine'} and len(want) > 5
            and os.listdir(os.path.join(folder, 'maps', '001'))
            == ['terrain.tsv'], str(sorted(got)))
    left = [n for n in os.listdir(folder)
            if n not in ('mod.json', 'stats', 'maps')]
    t.check('reading writes nothing in the workspace', not left, str(left))


def main():
    lazy()
    under_a_workspace()
    same_as_export(shipped.Shipped(t.rom()))
    t.finish()


if __name__ == '__main__':
    main()
