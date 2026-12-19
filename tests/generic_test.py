#!/usr/bin/env python3
"""Lines of the generic battles (bank 61): read, written, and still found
after the story archive is rebuilt.

    python tests/generic_test.py [--boot]

--boot plays newbattle_test's mission.  With a story line made longer the
battle must look as before; with a line given to its (empty) battle entry it
must show it, and not with bank 61's offsets left stale.
"""
import os
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

from ffta.strings import dialogue
from ffta.strings import dlgarc
from ffta.battle import newbattle
import newbattle_test as nb
from ffta import savefile
import worldmap_data_boot as wm
from ffta.core.build import B, RomBuilder

ENTRY = 171                     # the first battle entry newbattle.py takes
LINE = 'You will not have@nthis town, kupo!@a@c@0'
FRAMES = (17550, 17900)
# the speaker's race is added to the line number, so 1..6 are one line
SPOKEN = range(1, 7)


def lines(image):
    return {(e['bank'], e['index']): (e['flags'], e['payload'])
            for e in dialogue.generic_entries(image)}


def document(rom, records):
    """A dialogue file holding {(archive, bank, index): text}."""
    path = t.work('generic', 'edit.txt')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for (archive, bank, index), text in records.items():
            f.write('[%s %d:%d flags=30 comp=0]\n%s\n\n'
                    % (archive, bank, index, text))
    return path


def longer_story_line(rom):
    e = next(e for e in dialogue.editable(rom)
             if e['archive'] == 'story' and e['bank'] == 1 and '@' in e['text'])
    return (('story', 1, e['index']),
            'Longer than it was, by a good deal. ' + e['text'])


def static(rom):
    shipped = lines(rom)
    texts = [e for e in dialogue.editable(rom) if e['archive'] == 'battle']
    t.check('6120 lines, 255 entries of 24, 1182 with words',
            len(shipped) == 6120
            and sum(not e.get('empty') for e in texts) == 1182
            and len(texts) == 6120)

    key, text = longer_story_line(rom)
    image, rep = dialogue.apply(rom, document(rom, {key: text}))
    base = dlgarc.archive_base(image)
    t.check('the story archive moved and bank 61 with it',
            rep['relocate']
            and dlgarc.generic_banks(image)[0] - base
            != dlgarc.generic_banks(rom)[0] - dlgarc.BASE)
    t.check('every generic line reads the same after a longer story line',
            lines(image) == shipped)

    full = next(e for e in texts if not e.get('empty'))
    edits = {('battle', full['bank'], full['index']):
             'A much longer line than the one that stood here before.@a@c@0',
             ('battle', ENTRY, 1): LINE}
    image, rep = dialogue.apply(rom, document(rom, edits))
    got = {(e['bank'], e['index']): e['text']
           for e in dialogue.editable(image) if e['archive'] == 'battle'}
    t.check('an edited line and a new one read back',
            not rep['refused']
            and all(got[k[1:]] == v for k, v in edits.items()), rep['refused'])
    now = lines(image)
    changed = {k for k in shipped if now[k] != shipped[k]}
    t.check('and no other line changes',
            changed == {k[1:] for k in edits}, sorted(changed)[:5])

    _, rep = dialogue.apply(rom, document(rom, {('story', 61, 0): 'x@0'}))
    t.check('a record that names no message is refused',
            [k for k, _ in rep['refused']] == [('story', 61, 0)])


def boot(rom, look):
    spec = {'battles': nb.SPEC['battles'][:1]}

    def image(records, stale=False):
        b = RomBuilder(rom)
        if records:
            dialogue.apply(rom, document(rom, records), builder=b)
        newbattle.add(b, spec)
        out = bytearray(b.result())
        if stale:                   # the offsets as the old rebuild left them
            at = dlgarc.generic_banks(bytes(out))[0] - 4 * 26 - B
            out[at:at + 4 * 26] = rom[dlgarc.generic_banks(rom)[0] - 4 * 26 - B:
                                      dlgarc.generic_banks(rom)[0] - B]
        return bytes(out)

    story = dict([longer_story_line(rom)])
    spoken = {**story, **{('battle', ENTRY, n): LINE for n in SPOKEN}}
    images = {'plain': image({}), 'moved': image(story),
              'spoken': image(spoken), 'stale': image(spoken, stale=True)}
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('generic', 'boot', 'x')))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    for i in range(6):
        sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + 0x20,
                      nb.ATTACK.to_bytes(2, 'little'))
    for name, data in images.items():
        with open(game.path(name + '.gba'), 'wb') as f:
            f.write(data)

    def shot(name):
        return name, game.frames(name, game.path(name + '.gba'), sav,
                                 nb.keys(), look)

    with ThreadPoolExecutor(min(8, os.cpu_count())) as pool:
        seen = {(n, f): shown for n, shots in pool.map(shot, images)
                for f, shown in shots.items()}
    t.check('a rebuilt archive plays the battle as before',
            all(seen['moved', f] == seen['plain', f] for f in look))
    t.check('the new line shows in the new battle',
            any(seen['spoken', f] != seen['plain', f] for f in look))
    t.check('control: with stale offsets the line is not what shows',
            any(seen['stale', f] != seen['spoken', f] for f in look))


rom = t.rom()
static(rom)
if '--boot' in sys.argv:
    boot(rom, FRAMES)
t.finish()
