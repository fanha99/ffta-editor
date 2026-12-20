#!/usr/bin/env python3
"""A map folder to a Tiled map and back.

    python tests/tmx_test.py
"""
import os
import re
import shutil
import struct
import tempfile

import testlib as t
from ffta.field import mapdata
from ffta.field import tmx

rom = t.rom()


def files(folder):
    out = {}
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), 'rb') as f:
            out[name] = f.read()
    return out


def cells(path, layer):
    with open(path) as f:
        text = f.read()
    block = re.search(r'name="%s".*?<data encoding="csv">\n(.*?)\n</data>'
                      % layer, text, re.S).group(1)
    return text, block, [int(v) for v in block.replace('\n', '').split(',')]


def put(path, layer, changes):
    text, block, gids = cells(path, layer)
    for k, gid in changes.items():
        gids[k] = gid
    with open(path, 'w') as f:
        f.write(text.replace(block, ','.join(map(str, gids))))


def refused(call, word):
    try:
        call()
    except ValueError as e:
        return word in str(e)
    return False


with tempfile.TemporaryDirectory() as d:
    j = lambda *a: os.path.join(d, *a)
    differ = []
    for i in (1, 5, 19, 62):            # plain, animations, tile base
        mapdata.write_dir(mapdata.read_map(rom, i), j('m%d' % i))
        tmx.export(j('m%d' % i), j('t%d' % i))
        before = files(j('m%d' % i))
        added = tmx.import_(j('t%d' % i, 'map.tmx'), j('m%d' % i))
        if any(added) or files(j('m%d' % i)) != before:
            differ.append(i)
    t.check('export then import leaves every file as it was', not differ, differ)

    one = j('t1', 'map.tmx')
    _, _, ground = cells(one, 'ground')
    used = next(k for k, g in enumerate(ground) if g)
    blank = next(k for k, g in enumerate(ground) if not g)
    put(one, 'ground', {blank: ground[used] ^ tmx.FLIP_X})
    tmx.import_(one, j('new'))
    was, now = (mapdata.read_dir(j(n)) for n in ('m1', 'new'))
    a, b = tmx.render(was), tmx.render(now)
    moved = [k for k in range(4096) if a[1][k] != b[1][k]]
    t.check('a stamped and flipped tile shows where it was put',
            moved == [blank] and b[1][blank] == tmx._turn(a[1][used], 1, 0)
            and a[0] == b[0] and now['tiles'] == was['tiles'])
    t.check('the folder copied keeps heights, hiding and animations',
            all(now[k] == was[k] for k in ('terrain', 'clip', 'anims')))

    # paste a block of map 19 into map 1: its tileset comes along
    with open(one) as f:
        text = f.read()
    other = ('<tileset firstgid="8193" name="ffta_019" tilewidth="8" '
             'tileheight="8" tilecount="8192" columns="32">'
             '<image source="../t19/tileset.png"/></tileset>\n <layer id="1"')
    with open(one, 'w') as f:
        f.write(text.replace('<layer id="1"', other, 1))
    _, _, theirs = cells(j('t19', 'map.tmx'), 'ground')
    block = [y * 64 + x for y in range(28, 34) for x in range(28, 34)]
    put(one, 'ground', {k: theirs[k] + 8192 if theirs[k] else 0
                        for k in block})
    added, recoloured = tmx.import_(one, j('mix'))
    mix = tmx.render(mapdata.read_dir(j('mix')))
    source = tmx.render(mapdata.read_dir(j('m19')))
    off = [k for k in block if mix[1][k] != source[1][k]]
    shape = all([p is None for p in mix[1][k]]
                == [p is None for p in source[1][k]] for k in block)
    t.check('tiles of another map keep their shape, and their colours where a '
            'palette holds them', added > 0 and shape and len(off) < len(block)
            and bool(off) == bool(recoloured),
            '%d tiles added, %d recoloured, %d of %d cells off'
            % (added, recoloured, len(off), len(block)))
    t.check('nothing outside the block changed', all(
        mix[n][k] == a[n][k] for n in (0, 1) for k in range(4096)
        if k != blank and (n == 0 or k not in block)))
    first = files(j('mix'))
    t.check('a second import adds nothing',
            tmx.import_(one, j('mix'))[0] == 0 and files(j('mix')) == first)
    mapdata.resources(mapdata.read_dir(j('mix')))
    t.check('the result encodes as map resources', True)

    tmx.export(j('m1'), j('h'))
    two = j('h', 'map.tmx')
    with open(two) as f:
        original = f.read()
    clip = mapdata.read_dir(j('m1'))['clip']
    found = re.search(r'<object id="\d+" name="([0-7],[0-7],\d+)" x="(\d+)" '
                      r'y="(\d+)" width="(\d+)" height="(\d+)">', original)
    name, (left, top) = found.group(1), (int(found.group(k)) for k in (2, 3))
    x, y, h = map(int, name.split(','))

    def changed(folder, old, new):
        """The clipping words after one edit of the exported map."""
        with open(two, 'w') as f:
            f.write(original.replace(old, new, 1))
        tmx.import_(two, j(folder))
        return mapdata.read_dir(j(folder))['clip']

    def moved_to(dx, dy, label=name):
        return found.group(0).replace(
            'name="%s" x="%d" y="%d"' % (name, left, top),
            'name="%s" x="%d" y="%d"' % (label, left + dx, top + dy))

    def words(buf):
        return [w for w, in struct.iter_unpack('<H', buf)]

    # one tile along x is 16 right and 8 down
    for label, dx, dy, named, want in (
            ('a rectangle moved by a tile names the tile it is on', 16, 8,
             name, (x + 1, y, h)),
            ('a name changed by hand is kept when moved', 16, 8, '2,3,4',
             (2, 3, 4))):
        got = words(changed('h_%d' % want[0], found.group(0),
                            moved_to(dx, dy, named)))
        cell = (top + dy) // 8 * 32 + (left + dx) // 16
        plane = 0 if found.start() > original.find('name="hide_props"') else 1
        t.check(label, tmx._named(got[plane * 2048 + cell]) == want,
                tmx._named(got[plane * 2048 + cell]))
    with open(two, 'w') as f:
        f.write(original.replace(found.group(0), moved_to(16, 0), 1))
    t.check('a move by half a tile is refused', refused(
        lambda: tmx.import_(two, j('h_no')), 'whole number')
        and not os.path.exists(j('h_no')))
    bare = re.sub(r' <objectgroup.*?</objectgroup>\n', '', original, flags=re.S)
    with open(two, 'w') as f:
        f.write(bare)
    tmx.import_(two, j('h_bare'))
    t.check('without the hiding layers the folder keeps its own',
            mapdata.read_dir(j('h_bare'))['clip'] == clip)

    floor = mapdata.read_dir(j('m1'))['terrain']
    cell = re.compile(r'name="([^"]*)"( x="\d+" y="\d+">\s*<properties>\s*'
                      r'<property name="cell" value="5,5"/>)')
    was = cell.search(original).group(1)
    with open(two, 'w') as f:
        f.write(cell.sub(r'name="9/2"\2', original))
    shutil.copytree(j('m1'), j('t9'))
    tsv = j('t9', 'terrain.tsv')                # cell 0,0 changed since export
    with open(tsv) as f:
        rows = f.read().split('\n')
    rows[0] = '\t'.join(['17/0'] + rows[0].split('\t')[1:])
    with open(tsv, 'w', newline='\n') as f:
        f.write('\n'.join(rows))
    tmx.import_(two, j('t9'))
    grid = mapdata.read_dir(j('t9'))['terrain']
    at = (5 * 16 + 5) * 2
    t.check('a diamond renamed in Tiled sets its cell, others keep the folder',
            was != '9/2' and grid[at:at + 2] == bytes((9, 2))
            and grid[:2] == bytes((17, 0))
            and grid[2:at] == floor[2:at] and grid[at + 2:] == floor[at + 2:])
    with open(two, 'w') as f:
        f.write(cell.sub(r'name="40"\2', original))
    t.check('a height the game cannot hold is refused', refused(
        lambda: tmx.import_(two, j('t_no')), 'height')
        and not os.path.exists(j('t_no')))

    shutil.copytree(j('m1'), j('bad'))
    before = files(j('bad'))
    put(one, 'ground', {blank: ground[used] | 0x20000000})
    t.check('a rotated tile is refused and nothing is written',
            refused(lambda: tmx.import_(one, j('bad')), 'rotated')
            and files(j('bad')) == before)
t.finish()
