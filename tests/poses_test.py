#!/usr/bin/env python3
"""The missing attack pose warning (ffta/battle/poses.py): silent on the game
as shipped, loud on an edit that pairs an ability with a sprite lacking its
pose.

    python tests/poses_test.py
"""
import json
import os
import struct
import sys
import time

import testlib as t
from ffta.battle import poses
from ffta.core.build import B
from ffta.gamedata import abilities, index, jobs

ARCHER, SPRITE, FIRST_ENTRY, ABILITY = 33, 31, 54, 172
NO_POSE, HAS_POSE, LIMIT = 106, 24, 1.0

rom = t.rom()


def animation(image, ability, value):
    at = index.address(image, 'abilities') - B \
        + ability * poses.ABILITY_REC + poses.ABILITY_ANIMATION
    struct.pack_into('<H', image, at, value)


def archer(found):
    return [p for p in found if p[2:4] == ('job', ARCHER)]


job = jobs.read_jobs(rom)[ARCHER]
t.check('the job under test is as described',
        job['sprite'] == SPRITE and job['abilities'][0] == FIRST_ENTRY)

same = bytearray(rom)
same[-1] ^= 1
start = time.time()
t.check('an edit that pairs nothing new gives no warning',
        poses.check(rom, bytes(same)) == [])
spent = time.time() - start
t.check('the check takes under %.0f s (%.2f s)' % (LIMIT, spent),
        spent < LIMIT)

built = bytearray(rom)
animation(built, ABILITY, NO_POSE)
found = archer(poses.check(rom, bytes(built)))
t.check('an animation whose pose set %d lacks will hang the Archer' % SPRITE,
        [(p[1], p[5], p[6]) for p in found] == [('all', SPRITE, ABILITY)])

built = bytearray(rom)
animation(built, ABILITY, HAS_POSE)
t.check('an animation whose pose the set has gives none',
        poses.check(rom, bytes(built)) == [])

ui = [jobs.decode(rom, p) for p in jobs.pointer_table(rom, jobs.UI_NAMES)]
records = abilities.read_abilities(rom, ui)
borrowed = next(i for i in range(1, len(records))
                if records[i]['animation'] == NO_POSE)
built = bytearray(rom)
at = struct.unpack_from('<I', rom, abilities.RACE_LISTS - B + 4 * job['race'])[0]
struct.pack_into('<H', built, at - B + 8 * FIRST_ENTRY + 4, borrowed)
found = archer(poses.check(rom, bytes(built)))
t.check('a learn list edit alone is found',
        [(p[1], p[6]) for p in found] == [('all', borrowed)])

try:
    import capstone
except ImportError:
    capstone = None
if capstone:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'research'))
    import pose_check
    with open(poses.TABLE, encoding='utf-8') as f:
        t.check('poses.json is what pose_check.py table computes',
                json.load(f) == pose_check.table(rom))

t.finish()
