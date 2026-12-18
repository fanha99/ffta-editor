#!/usr/bin/env python3
"""D11 (world map, title, opening, menu, ending graphics): export, import,
refusals and boot tests.

    python tests/screens_test.py [--boot]
"""
import filecmp
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t
from screens_gba import read_indexed, write_indexed

R = t.ROM


def folder(name):
    d = t.work('screens', name, 'x')[:-2]
    shutil.rmtree(d, ignore_errors=True)
    return d


def pngs(d):
    return sorted(os.path.relpath(os.path.join(a, f), d)
                  for a, _, fs in os.walk(d) for f in fs if f.endswith('.png'))


def differing(a, b):
    return [p.replace(os.sep, '/')[:-4] for p in pngs(a)
            if not p.startswith('preview')
            and not filecmp.cmp(os.path.join(a, p), os.path.join(b, p), False)]


def imported(indir, name, *flags):
    out = t.work('screens', name + '.gba')
    if os.path.exists(out):
        os.remove(out)
    code, log = t.tool('screens_import.py', R, indir, out, *flags)
    return (out if os.path.exists(out) else None), log


def one_png(name, change):
    """A folder holding one exported PNG with `change(rows)` applied."""
    d = folder('edit_' + name.replace('/', '_'))
    rows, pal = read_indexed(os.path.join(BASE, name + '.png'))
    rows = [list(r) for r in rows]
    rows = change(rows) or rows
    write_indexed(os.path.join(d, name + '.png'), rows, pal, [0])
    return d, rows


def recolour(rows):
    """Every drawn pixel becomes colour 1 of its bank (same for every copy of
    a tile, so shared tiles stay consistent)."""
    return [[p // 16 * 16 + 1 if p else 0 for p in r] for r in rows]


rom = t.rom()
BASE = folder('base')
code, log = t.tool('screens_export.py', R, BASE)
t.check('56 pictures and sheets export', code == 0 and '56 PNGs' in log,
        log[-400:])

null, log = imported(BASE, 'null')
t.check('unedited export imports byte-identically',
        null and open(null, 'rb').read() == rom, log[-400:])

force, log = imported(BASE, 'force', '--force')
again = folder('force')
if force:
    t.tool('screens_export.py', force, again)
t.check('every compressed block stored again (some moved) looks the same',
        force and 'moved' in log and not differing(BASE, again), log[-600:])

edits = {}
for name in ('worldmap/island', 'title/picture'):
    d, want = one_png(name, recolour)
    image, log = imported(d, name.replace('/', '_'))
    edits[name] = image
    out = folder('back_' + name.replace('/', '_'))
    got = None
    if image:
        t.tool('screens_export.py', image, out)
        got = [list(r) for r in read_indexed(os.path.join(out,
                                                          name + '.png'))[0]]
    t.check('edited %s reads back as drawn' % name, got == want, log[-400:])


def refused(label, name, change):
    image, log = imported(one_png(name, change)[0], 'refused')
    t.check('refuses ' + label, image is None and 'Traceback' not in log
            and 'screens_import:' in log, log[-400:])


def wrong_bank(rows):
    for r in rows:
        for x, p in enumerate(r):
            if p:
                r[x] = (p + 16) % 256
                return


refused('a changed size', 'worldmap/island', lambda rows: rows[:-8])
refused('a colour from another bank', 'worldmap/island', wrong_bank)

if '--boot' in sys.argv:
    import worldmap_data_boot as w
    world = t.work('screens', 'world.sav')
    with open(t.new_game_save(), 'rb') as f:
        sav = w.world_save(f.read())
    with open(world, 'wb') as f:
        f.write(sav)
    # (checkpoint, keys after the load sequence, frames): boot logos, opening,
    # world map, party screen
    points = [('logo', [], 300), ('intro', [], 1800), ('title', [], 3600),
              ('world', [], 7600),
              ('party', [(7600, t.KEY_START), (7800, t.KEY_A)], 8400)]

    def shoot(point):
        name, keys, frames = point
        images = {'%s_orig' % name: R, '%s_force' % name: force}
        for key, image in edits.items():
            images['%s_%s' % (name, key.split('/')[0])] = image
        return name, t.screens(images, keys, frames, world)

    with ThreadPoolExecutor(max_workers=2) as pool:
        shots = dict(pool.map(shoot, points))
    for name, _, _ in points:
        s = shots[name]
        t.check('boot: %s is unchanged after recompression and relocation'
                % name,
                s[name + '_force'][0] == s[name + '_orig'][0])
    for key, name in (('worldmap', 'world'), ('title', None)):
        seen = [p for p, s in shots.items()
                if s['%s_%s' % (p, key)][0] != s[p + '_orig'][0]]
        t.check('boot: the %s edit shows on screen (%s)'
                % (key, ', '.join(seen) or 'nowhere'),
                name in seen if name else bool(seen))

t.finish()
