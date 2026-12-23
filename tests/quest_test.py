#!/usr/bin/env python3
"""The test quest (demo/quest.py): every write tool in one build.

    python tests/quest_test.py [--boot]

--boot plays both halves (a few minutes): accept "Bip va Na" in Cyril's pub,
watch the scene, win the battle, then hand the item to "Tra Kep Toc" and travel
until it reports back.  The save gives the clan attack 999.  Casting the knife's
spell is not part of it.
"""
import os
import struct
import sys

import testlib as t

sys.path.insert(0, os.path.join(t.ROOT, 'demo'))

from ffta.sound import audio
from ffta.strings import dlgarc
import newbattle_test as nb
import quest
from ffta import savefile
from ffta.gamedata import stats
import worldmap_data_boot as wm
from ffta.core.build import B
from ffta.core.patch import apply_ips

A = wm.A


def static(rom):
    b = quest.build(rom, t.work('quest', 'x')[:-2])
    out = b.result()
    check(rom, out)
    ips = b.patch('ips')
    t.check('the IPS patch gives the same image', apply_ips(rom, ips) == out,
            len(ips))
    return out


def check(rom, out):
    """What a quest image holds, however it was built."""

    def row(image, table, i):
        return stats.rows(image, table)[i]

    t.check('recruit weight, clan discount and clan gift are written',
            (row(out, 'recruits', 1)['weight'],
             row(out, 'clan_levels', 1)['discount'],
             row(out, 'clan_gifts', 0)['count']) == (55, 5, 2))
    t.check('the knife teaches the new spell to Jugglers',
            (row(out, 'items', quest.KNIFE)['grant'],
             out[quest.GRANTS - B + quest.GRANT * quest.GRANT_STRIDE:][:4])
            == (quest.GRANT, bytes([1, 0, quest.JUGGLER, quest.ENTRY])))
    m = row(out, 'missions', quest.B_DONE)
    t.check('the second mission takes the item and pays the knife',
            (m['need_item1'], m['reward_item1'], m['cond1_flag'])
            == (quest.MISSION_ITEM, quest.KNIFE, quest.DONE_FLAG))
    t.check('the empty song slot has a song',
            not audio.songs(rom)[quest.SONG]['header']
            and audio.songs(out)[quest.SONG]['header'])
    at = struct.unpack_from('<I', out, dlgarc.BASE_LITERAL - B)[0]
    t.check('the moved generic-battle directory is still 4-aligned',
            dlgarc.bank_offsets(out, at)[dlgarc.GENERIC] % 4 == 0)


def boot(out, folder='quest'):
    path = t.work(folder, 'quest.gba')
    with open(path, 'wb') as f:
        f.write(out)
    game = wm.Game(t.RECOMP, t.work(folder, 'x')[:-2])
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    for i in range(6):
        unit = savefile.UNIT + i * savefile.UNIT_STRIDE
        sav = wm.poke(sav, unit + 0x20, nb.ATTACK.to_bytes(2, 'little'))
        # speed: who moves first is otherwise a matter of the dice
        sav = wm.poke(sav, unit + savefile.UNIT_FIELDS['speed'][0],
                      (999).to_bytes(2, 'little'))

    def done(d, mission):
        flag = savefile.MISSION_DONE_FLAG + mission
        return d[savefile.FLAGS + flag // 8] >> (flag % 8) & 1

    def money(d):
        return struct.unpack_from('<I', d, savefile.MONEY)[0]

    def owned(d, item):
        return any(struct.unpack_from('<H', d, savefile.ITEMS + 4 * i)[0]
                   == item and d[savefile.ITEMS + 4 * i + 2]
                   for i in range(361))

    # the new-battle run, with a longer scene and a unit picked
    base = nb.keys()
    keys = [k for k in base if k[0] < 14300]
    keys += [(f, A) for f in range(14300, 15801, 300)]
    keys += [(16450, wm.LEFT)] + [(f, A) for f in (16200, 16700, 17200, 17700)]
    # without the press at 18000: the first turn's menu is open by then
    keys += [(f + 1400, k) for f, k in base
             if 16900 <= f < nb.FIGHT and f != 18000]
    keys += [(f + 2400, k) for f, k in base if f >= nb.FIGHT]
    keys += [(f, A) for f in range(26200, 30201, 400)]
    first = nb.won(game, 'first', path, sav, keys, 30800, nb.FIGHT + 2400,
                   lambda d: done(d, quest.A))
    if not t.check('the first half ends where the game can save', first):
        return
    t.check('"Bip va Na" is won from the pub', done(first, quest.A))
    t.check('it pays the mission item and no gil',
            money(first) == 5000 - nb.FEE)

    keys = list(wm.LOAD) + [(6900, wm.B_), (7400, wm.DOWN), (7600, A)]
    keys += [(f, A) for f in range(8400, 14801, 800)]       # accept, send
    keys += [(15600, wm.DOWN), (15800, wm.DOWN), (16000, A), (16900, wm.B_)]
    keys += [(f, wm.DOWN) for f in range(17500, 17660, 20)] + [(17900, A)]
    keys += [(f, A) for f in range(18800, 22000, 300)]      # a day passes
    second = game.peek('second', path, wm.poke(sav, 0, first), keys, 22400)
    if not t.check('the second half ends where the game can save', second):
        return
    t.check('"Tra Kep Toc" reports back', done(second, quest.B_DONE))
    t.check('it pays 1000 gil and the knife',
            money(second) == money(first) - nb.FEE + 1000
            and owned(second, quest.KNIFE) and not owned(first, quest.KNIFE),
            (money(second), money(first)))


if __name__ == '__main__':
    image = static(t.rom())
    if '--boot' in sys.argv:
        boot(image)
    t.finish()
