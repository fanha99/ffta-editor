#!/usr/bin/env python3
"""The recruit and clan tables of stats.py: dumped, edited, applied.

    python tests/clan_test.py [--boot]

--boot sets the shop discount of every clan level to 50% and looks at the shop
in Cyril.  Recruit pools and clan skill gifts are not booted.
"""
import csv
import os
import shutil
import sys

import testlib as t

from ffta.gamedata import stats
import worldmap_data_boot as wm
from ffta.core.build import B, RomBuilder

rom = t.rom()
TABLES = ('recruits', 'clan_levels', 'clan_gifts')


def folder():
    d = os.path.dirname(t.work('clan', 'dump', 'x'))
    shutil.rmtree(d, ignore_errors=True)
    stats.dump(rom, d)
    for name in os.listdir(d):
        if name[:-4] not in TABLES:
            os.remove(os.path.join(d, name))
    return d


def change(d, table, ident, **values):
    path = os.path.join(d, table + '.tsv')
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    for row in rows:
        if ident is None or int(row['id']) == ident:
            row.update(values)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter='\t',
                           lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def applied(d):
    b = RomBuilder(rom)
    stats.apply(b, d)
    return b.result()


def refused(table, ident, **values):
    d = folder()
    change(d, table, ident, **values)
    try:
        applied(d)
    except SystemExit:
        return True
    return False


def static():
    t.check('unedited dumps apply byte-identically', applied(folder()) == rom)

    # row 3 starts the pool of 11: weights 4, 4, ... adding up to 50
    d = folder()
    change(d, 'recruits', 3, weight=24)
    change(d, 'clan_levels', 1, discount=30)
    change(d, 'clan_gifts', 0, item=1, count=5, need_magic=7)
    image = applied(d)
    rows = {n: stats.rows(image, n) for n in TABLES}
    t.check('edited cells read back',
            rows['recruits'][3]['weight'] == 24
            and rows['clan_levels'][1]['discount'] == 30
            and (rows['clan_gifts'][0]['item'], rows['clan_gifts'][0]['count'],
                 rows['clan_gifts'][0]['need_magic']) == (1, 5, 7))
    a = stats.RECRUIT - B
    left = [image[a + 12 * i + 8] for i in range(3, 15)]
    was = [rom[a + 12 * i + 8] for i in range(3, 15)]
    t.check('the running totals and the no-one weight follow',
            left == [was[0]] + [v - 20 for v in was[1:]]
            and image[a + 12 * 14] == left[-1], left)
    allowed = {a + 12 * i + 8 for i in range(3, 15)} | {a + 12 * 3,
                                                        a + 12 * 14}
    allowed |= {stats.CLAN_LEVEL - B + 10 + 8}
    allowed |= {stats.CLAN_GIFT - B + k for k in range(1, 12)}
    stray = [o for o in t.diff_offsets(rom, image) if o not in allowed]
    t.check('nothing else changes', not stray, [hex(o) for o in stray[:5]])

    t.check('a pool over 100 is refused', refused('recruits', 3, weight=60))
    t.check('editing a pool end is refused', refused('recruits', 14, weight=1))
    t.check('changing a type is refused', refused('recruits', 3, type=0))
    t.check('a skill level past 99 is refused',
            refused('clan_gifts', 0, need_track=100))


def boot():
    d = folder()
    change(d, 'clan_levels', None, discount=50)
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('clan', 'boot', 'x')))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    # into Cyril, its second menu entry, then "buy"
    keys = list(wm.LOAD) + [(7300, wm.A), (7700, wm.DOWN), (7800, wm.A),
                            (8400, wm.A)]
    seen = {}
    for name, image in (('original', rom), ('discount', applied(d))):
        with open(game.path(name + '.gba'), 'wb') as f:
            f.write(image)
        seen[name] = game.frame(name, game.path(name + '.gba'), sav, keys,
                                9200)
    t.check('the shop discount reaches the screen',
            seen['original'] != seen['discount'])


static()
if '--boot' in sys.argv:
    boot()
t.finish()
