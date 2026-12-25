#!/usr/bin/env python3
"""The one reader of exported data (ffta/core/files.py): a workspace's own
file first, else the ROM's, and the features that read through it.

    python tests/files_test.py
"""
import os
import shutil

import testlib as t
from ffta import savefile, workspace
from ffta.core import files
from ffta.gamedata import worldmenu, worldview
from ffta.scene import built, clan

def put(root, rel, header, *rows):
    path = os.path.join(root, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(''.join('\t'.join(map(str, r)) + '\n'
                        for r in (header, *rows)))


def main():
    ws = os.path.dirname(t.work('files', 'ws', 'x'))
    shutil.rmtree(ws, ignore_errors=True)
    workspace.create(t.ROM, ws)
    read = files.of(ws)
    t.check('a file the workspace lacks is read from the ROM',
            not os.path.exists(os.path.join(ws, 'names'))
            and os.path.isfile(read.find('names/units.tsv'))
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
    jobs = {r['id']: r for r in read.rows('stats/jobs.tsv')}
    other = next(i for i, r in jobs.items() if i != first['job']
                 and r['race'] == jobs[first['job']]['race'])
    put(ws, 'stats/story_recruits.tsv', ('id', 'job'), (first['id'], other))
    os.remove(os.path.join(ws, 'stats', 'missions.tsv'))    # no build takes
    scene = built.of(workspace.Workspace(ws))               # its empty cells
    unit = int(first['unit'])
    t.check('the scene\'s data lays a partial sheet over the original',
            clan.story_job(scene, unit) == int(other)
            and len(clan.tables(read).jobs) > 100)
    name = savefile.names_of(read)
    t.check('names of jobs and items come from names/',
            name('jobs', 2) == 'Soldier' and name('items', 1) == 'Shortsword',
            str((name('jobs', 2), name('items', 1))))
    t.finish()


if __name__ == '__main__':
    main()
