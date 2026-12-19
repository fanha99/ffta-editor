#!/usr/bin/env python3
"""The message banks outside the dialogue archives (textbanks.py): read,
written in place, moved when a line grows.

    python tests/banks_test.py [--boot]

--boot opens Cyril's shop.  A longer greeting must show; the bank moved and
its old bytes wiped must look as shipped.
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

from ffta.strings import dialogue
from ffta.strings import textbanks
from ffta.strings import textcodec as tc
import worldmap_data_boot as wm
from ffta.core.build import B, RomBuilder

GREETING = ('table', 4, 0)
LONGER = 'Welcome back, kupo!@nWhat will it be@nthis fine day?@w@c@0'


def banked(image):
    return {(e['archive'], e['bank'], e['index']): e
            for e in dialogue.editable(image)
            if e['archive'] in dialogue.BANKED}


def document(records):
    """A dialogue file holding {(archive, bank, index): text}."""
    path = t.work('banks', 'edit.txt')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for (archive, bank, index), text in records.items():
            f.write('[%s %d:%d flags=30 comp=0]\n%s\n\n'
                    % (archive, bank, index, text))
    return path


def texts(found):
    return {k: e['text'] for k, e in found.items()}


def static(rom):
    every = textbanks.entries(rom)
    shipped = banked(rom)
    t.check('2888 entries in 27 banks, 2634 of them editable',
            (len(every), len(textbanks.banks(rom)), len(shipped))
            == (2888, 27, 2634),
            str((len(every), len(textbanks.banks(rom)), len(shipped))))
    t.check('every format-0 entry is read',
            sum(not e['fmt'] for e in every) == len(shipped))
    t.check('text back to bytes is exact',
            all(tc.loads(e['text']) == e['payload'][:len(tc.loads(e['text']))]
                for e in shipped.values()))
    choices = [e for e in shipped.values() if '@S(' in e['text']]
    t.check('a choice box keeps both answers',
            len(choices) == 38 and all(e['text'].count('@|') == 2
                                       for e in choices), str(len(choices)))
    same = True
    for _, _, base, _ in textbanks.banks(rom):
        block = textbanks.rebuild(rom, base, {})
        same = same and block == rom[base - B:base - B + len(block)]
    t.check('an unedited bank packs back byte for byte', same)

    image, rep = dialogue.apply(rom, document(texts(shipped)))
    t.check('the whole dump applied unedited changes nothing',
            image == rom and not rep['refused'], str(rep['refused'][:3]))

    image, rep = dialogue.apply(rom, document({GREETING: LONGER}))
    t.check('a longer line moves its bank and no other',
            list(rep['banks']) == [('table', 4)] and not rep['refused'])
    now = banked(image)
    t.check('the line reads back and every other one is unchanged',
            texts(now) == {**texts(shipped), GREETING: LONGER})

    shared = next((a, n, base, sites)
                  for a, n, base, sites in textbanks.banks(rom) if n == 23)
    b = RomBuilder(rom)
    at = textbanks.relocate(b, 'table', 23, {})
    out = b.result()
    t.check('both table slots of a shared bank follow it',
            all(out[s - B:s - B + 4] == at.to_bytes(4, 'little')
                for s in shared[3]) and len(shared[3]) == 2)

    _, rep = dialogue.apply(rom, document({GREETING: LONGER}),
                            relocate='never')
    t.check('with relocation off the longer line is refused',
            [k for k, _ in rep['refused']] == [GREETING])


def boot(rom):
    moved = RomBuilder(rom)
    old = next(x for x in textbanks.banks(rom) if x[:2] == GREETING[:2])[2]
    size = len(textbanks.rebuild(rom, old, {}))
    textbanks.relocate(moved, 'table', 4, {})
    moved.write(old, b'\xFF' * size)
    longer, _ = dialogue.apply(rom, document({GREETING: LONGER}))

    game = wm.Game(t.RECOMP, os.path.dirname(t.work('banks', 'boot', 'x')))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    keys = list(wm.LOAD) + [(7300, wm.A), (7700, wm.DOWN), (7800, wm.A)]
    images = {'original': rom, 'moved': moved.result(), 'longer': longer}

    def shot(item):
        name, image = item
        with open(game.path(name + '.gba'), 'wb') as f:
            f.write(image)
        return name, game.frame(name, game.path(name + '.gba'), sav, keys,
                                8200)

    with ThreadPoolExecutor(len(images)) as pool:
        seen = dict(pool.map(shot, images.items()))
    t.check('the moved bank is read, its old bytes gone',
            seen['moved'] == seen['original'])
    t.check('the longer greeting shows in the shop',
            seen['longer'] != seen['original'])


rom = t.rom()
static(rom)
if '--boot' in sys.argv:
    boot(rom)
t.finish()
