#!/usr/bin/env python3
"""The one reader of exported data (ffta/core/files.py): a workspace's own
file first, else .ffta/original, and the features that read through it.

    python tests/files_test.py
"""
import os
import shutil

import testlib as t
from ffta import export_assets, savefile
from ffta.core import files
from ffta.gamedata import worldmenu, worldview
from ffta.scene import assetdata, clan

STEPS = ('data tables', 'names', 'learn lists', 'laws', 'world map',
         'battle tables', 'screens', 'piece banks', 'engine data',
         'editor data', 'clan rules')


def put(root, rel, header, *rows):
    path = os.path.join(root, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(''.join('\t'.join(map(str, r)) + '\n'
                        for r in (header, *rows)))


def main():
    rom = t.rom()
    ws = os.path.dirname(t.work('files', 'ws', 'x'))
    shutil.rmtree(ws, ignore_errors=True)
    original = os.path.join(ws, *files.ORIGINAL)
    for step in STEPS:
        export_assets.export(rom, original, only=step)
    read = files.of(ws)
    t.check('a file the root lacks is read from .ffta/original',
            read.find('names/units.tsv') == os.path.join(
                original, 'names', 'units.tsv')
            and len(worldview.World(ws).banks) > 1)

    state = {'set': 0, 'day': 1}
    before = worldmenu.law_rows(worldview.World(ws), state)
    law = next(r for r in read.rows('laws/law_sets.tsv', ('set',))
               if r['set'] == '0')['day1']
    put(ws, 'names/units.tsv', ('id', 'text'),
        (worldmenu.NAME_BASE + int(law), 'Edited law'))
    after = worldmenu.law_rows(worldview.World(ws), state)
    t.check('the Law window shows an edited law name',
            before[0][1] != 'Edited law' and after[0][1] == 'Edited law',
            str((before[0], after[0])))

    put(ws, 'stats/missions.tsv', ('id', 'win1_target', 'win1_op',
                                   'win1_amount', 'cond1_flag'),
        (3, '0x5A8', 1, 1, ''))
    data = bytearray(savefile.SLOT_SIZE[0])
    savefile.finish_mission(data, read, 3)
    t.check('a save edit takes a mission as the workspace has it',
            data[savefile.FLAGS + 0x5A8 // 8] >> (0x5A8 % 8) & 1
            and savefile.mission(read, 3)['encounter_entry'] > 0)

    first = read.rows('stats/story_recruits.tsv')[0]
    put(ws, 'stats/story_recruits.tsv', ('id', 'job'), (first['id'], 2))
    scene = assetdata.AssetData(ws)
    unit = int(first['unit'])
    t.check('the scene\'s data lays a partial sheet over the original',
            clan.story_job(scene, unit) == 2 and len(
                scene._rows('id', 'stats', 'jobs.tsv')) > 100)
    name = savefile.names_of(read)
    t.check('names of jobs and items come from names/',
            name('jobs', 2) == 'Soldier' and name('items', 1) == 'Shortsword',
            str((name('jobs', 2), name('items', 1))))
    t.finish()


if __name__ == '__main__':
    main()
