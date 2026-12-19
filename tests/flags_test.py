#!/usr/bin/env python3
"""D5 (story flags and variables): cross-reference checks and a boot test.

    python tests/flags_test.py [--boot]
"""
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

OUT = t.work('flags', 'x')[:-2]
code, out = t.tool('ffta.scene.flags', t.ROM, OUT)
t.check('flags.py runs', code == 0, out[-600:])
t.check('every accessor call site is resolved or has a rule',
        ' 0 unresolved without a rule' in out, out[-600:])
t.check('the trigger VM decodes with no bad opcode',
        'bad opcodes 0' in out, out[-600:])

with open(os.path.join(OUT, 'flags.tsv'), encoding='utf-8') as f:
    rows = {r.split('\t')[0]: r for r in f.read().splitlines()[1:]}
t.check('flag 0x5A8 is read by the town menu (0803CDAC)',
        '0803CDAC' in rows.get('0x5A8', ''), rows.get('0x5A8'))
with open(os.path.join(OUT, 'free.txt'), encoding='utf-8') as f:
    free = f.read().split('== vars')[0]
used = {int(n, 16) for n in rows}
clash = []
for lo, hi in re.findall(r'(0x[0-9A-F]{3})(?:\.\.(0x[0-9A-F]{3}))?',
                         re.search(r'^unused \(.*?: (.*)$', free, re.M)[1]):
    clash += [n for n in range(int(lo, 16), int(hi or lo, 16) + 1)
              if n in used]
t.check('no flag listed as unused has a reference', not clash, clash[:8])

if '--boot' in sys.argv:
    # Flag n is bit n&7 of save byte 0x1F70 + n//8.  Flag 0x5A8 gates the card
    # keeper, so set it that way and give Cyril one: the menu must change only
    # when both are done.
    import worldmap_data_boot as w
    import worldmap_data_cases as cases

    rom = t.ROM
    game = w.Game(t.RECOMP, t.work('flags', 'boot', 'x')[:-2])
    off = w.world_save(game.new_save(rom))
    n = 0x5A8
    at = 0x1F70 + n // 8
    on = w.poke(off, at, [w.savefile.newest(off)[0].data[at] | 1 << (n & 7)])
    keeper = w.apply_edit(rom, game.out, 'keeper', {
        'facilities': 'location\tcard keeper\n2\t1\n'})
    runs = {'rom_off': (rom, off), 'keeper_off': (keeper, off),
            'rom_on': (rom, on), 'keeper_on': (keeper, on)}
    with ThreadPoolExecutor(max_workers=4) as pool:
        shots = dict(zip(runs, pool.map(
            lambda k: game.frame(k, runs[k][0], runs[k][1],
                                 cases.CYRIL_MENU, 7300), runs)))
    t.check('boot: without the flag the card keeper stays hidden',
            shots['keeper_off'] == shots['rom_off'])
    t.check('boot: with flag 0x5A8 set in the save it appears',
            shots['keeper_on'] != shots['rom_on'])

t.finish()
