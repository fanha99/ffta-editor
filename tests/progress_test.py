#!/usr/bin/env python3
"""savefile.py set: moving a save on in the story.

    python tests/progress_test.py [--boot]

--boot loads the edited save and the plain new-game one: the world map must
differ, and the game must still hold the places and flags when it saves.
Cyril's pub must offer the story mission asked for with --story, and not
before its location is on the map.
"""
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

from ffta import savefile
from ffta.core import files
from ffta.gamedata import stats
import worldmap_data_boot as wm

MISSION = 3
PUB = wm.LOAD + [(7300, wm.A), (7700, wm.A), (8300, wm.DOWN), (8360, wm.A)]
ARGS = ['--place', '2=18', '--place', '3=19', '--place', '8=20', '--here',
        '18', '--date', '1/1', '--flag', '0x5A8=1', '--var', '40=7']


def newest(sav):
    return savefile.newest(sav)[0].data


def edited(path, *args, expect=0):
    out = t.work('progress', 'out.sav')
    code, text = t.tool('ffta.savefile', 'set', path, out, *args)
    if code != expect and not (expect and code):
        raise SystemExit(text)
    if code:
        return code
    with open(out, 'rb') as f:
        return f.read()


def flag(data, n):
    return data[savefile.FLAGS + n // 8] >> (n & 7) & 1


def main():
    rom = t.rom()
    assets = t.exported(rom, 'progress', 'assets')
    data = files.of(assets)
    path = t.new_game_save()
    sav = edited(path, *ARGS)
    d = newest(sav)
    place = savefile.PLACES + savefile.PLACE_REC
    t.check('places, party, date, flag and variable are written',
            d[place + 1] & 1 and d[place + 3] == 18
            and d[savefile.SLOT_NOW] == 18 and d[savefile.DAY] == 1
            and flag(d, 0x5A8) and d[savefile.VARIABLES + 40] == 7)

    d = newest(edited(path, '--done', str(MISSION), '--data', assets))
    rec = next(r for r in stats.rows(rom, 'missions') if r['id'] == MISSION)
    effects = [tuple(rec[k + c] for c in ('_target', '_op', '_amount'))
               for k in ('win1', 'win2')]
    effects = [(a, op, n) for a, op, n in effects if a and op]
    base = newest(open(path, 'rb').read())
    done = flag(d, savefile.MISSION_DONE_FLAG + MISSION)
    applied = all(
        flag(d, a) == (op != 2) if a < 0x600 else
        d[savefile.VARIABLES + a - 0x600] == max(0, min(255, {
            1: base[savefile.VARIABLES + a - 0x600] + n,
            2: base[savefile.VARIABLES + a - 0x600] - n,
            3: n & 255}[op]))
        for a, op, n in effects)
    t.check('a finished mission has its flag and its winning effects',
            done and effects and applied, str(effects))

    order = savefile.story_chain(data, 4)[0]
    d = newest(edited(path, '--story', '4', '--data', assets))
    t.check('--story finishes what comes before the mission, not the mission',
            order == [2, 316, 3]
            and all(flag(d, savefile.MISSION_DONE_FLAG + n) for n in order)
            and not flag(d, savefile.MISSION_DONE_FLAG + 4))

    t.check('two places on one slot are refused', edited(
        path, '--place', '2=18', '--place', '3=18', expect=1) == 1)
    t.check('a flag past the store is refused',
            edited(path, '--flag', '1536=1', expect=1) == 1)

    if '--boot' in sys.argv:
        game = wm.Game(t.RECOMP, t.work('progress', 'x')[:-1])
        with open(path, 'rb') as f:
            stock = f.read()
        a = game.frame('new', t.ROM, stock, wm.LOAD, 8600)
        b = game.frame('moved', t.ROM, sav, wm.LOAD, 8600)
        t.check('the loaded world map shows the change', a != b,
                'build/test/progress/moved.png')
        held = game.peek('held', t.ROM, sav, wm.LOAD, 8600)
        t.check('the game keeps the places and flags', held is not None
                and held[place + 3] == 18 and held[place + 1] & 1
                and flag(held, 0x5A8) and held[savefile.VARIABLES + 40] == 7)

        def pub(name, *args):
            data_ = edited(path, '--story', '4', '--data', assets, *args)
            return name, wm.world_save(data_)

        need = savefile.location_of(data, 4)
        saves = [pub('unplaced'), pub('placed', '--place', '%d=21' % need)]
        with ThreadPoolExecutor(2) as pool:
            seen = dict(pool.map(lambda s: (s[0], game.frame(
                s[0], t.ROM, s[1], PUB, 9000)), saves))
        t.check('the pub changes once the mission has its location',
                seen['placed'] != seen['unplaced'],
                'build/test/progress/placed.png lists Thesis Hunt')
    t.finish()


if __name__ == '__main__':
    main()
