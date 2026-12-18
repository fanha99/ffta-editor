#!/usr/bin/env python3
"""Spell animations: read, round trip, recolour, refuse, and see it in battle.

    python tests/spells_test.py [--boot]

--boot plays newbattle_test's battle up to the first item, with the Potion
given Fire's animation, once as shipped and once with Fire's colours turned.
"""
import csv
import os
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

import newbattle
import newbattle_test as nb
import spells
import worldmap_data_boot as wm
from build import B, RomBuilder

FIRE, POTION_ABILITY = 24, 251
FIRE_PALETTES = [0x088E9C0C, 0x088E9C14]


def folder(rom, name, edit):
    """A dump of `rom` with edit(rows) applied to palettes.tsv."""
    d = os.path.dirname(t.work('spells', name, 'x'))
    spells.dump(rom, d)
    path = os.path.join(d, 'palettes.tsv')
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    edit(rows)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[-1]), delimiter='\t')
        w.writeheader()
        w.writerows(rows)
    return d


def turn_fire(rows):
    for row in rows:
        row['hue'] = '180' if str(FIRE) in row['animations'].split() else ''


def static(rom):
    sequences = spells.read_sequences(rom)
    blocks = {p for ps in sequences.values() for p in ps}
    t.check('294 palette loads of 205 colour blocks',
            (len(sequences), len(blocks))
            == (spells.SEQUENCES, spells.PALETTES))
    animations = spells.read_animations(rom)
    palettes = spells.routine_palettes(rom)
    t.check('Fire, Fira and Firaga share a routine and its two blocks',
            len({animations[i - 1]['code'] for i in (24, 25, 26)}) == 1
            and palettes[animations[FIRE - 1]['code']] == FIRE_PALETTES)
    t.check('colours survive RRGGBB',
            all(spells.parse_colour(spells.colour(v)) == v
                for v in range(0x8000)))

    b = RomBuilder(rom)
    t.check('an unedited dump changes nothing',
            spells.apply(b, folder(rom, 'same', lambda rows: None)) == 0
            and b.result()[:len(rom)] == rom)

    b = RomBuilder(rom)
    n = spells.apply(b, folder(rom, 'turned', turn_fire))
    changed = t.diff_offsets(rom, b.result()[:len(rom)])
    inside = set()
    for p in FIRE_PALETTES:
        rows, cols = rom[p - B], rom[p - B + 1]
        inside |= set(range(p - B + 2, p - B + 2 + 2 * rows * cols))
    t.check('turning Fire changes its colours and nothing else',
            n > 0 and changed and set(changed) <= inside)

    def refused(label, edit):
        d = folder(rom, 'bad', edit)
        try:
            spells.apply(RomBuilder(rom), d)
        except SystemExit:
            return t.check('refused: ' + label, True)
        return t.check('refused: ' + label, False)

    refused('a colour that is not RRGGBB',
            lambda rows: rows[0].update(c0='red'))
    refused('an address that is no palette',
            lambda rows: rows[0].update(palette='0x08000000'))
    refused('a row the block does not have',
            lambda rows: rows[0].update(row='99'))
    refused('a colour past the end of the row',
            lambda rows: rows[0].update(c15='FFFFFF'))


def keys():
    """newbattle_test's buttons to the first turn, then Action, Item, Potion
    on the actor."""
    a, down = wm.A, wm.DOWN
    out = [k for k in nb.keys() if k[0] < 18600]
    out += [(18700, down), (18800, a), (18950, down), (19000, down)]
    out += [(f, a) for f in (19080, 19300, 19550, 19800, 19880)]
    return out


def boot(rom):
    spec = {'battles': nb.SPEC['battles'][:1]}
    base = bytearray(newbattle.build(rom, spec)[0].result())
    struct.pack_into('<H', base,
                     0x0855187C - B + 0x1C * POTION_ABILITY + 0x14, FIRE)
    b = RomBuilder(rom)
    spells.apply(b, folder(rom, 'boot', turn_fire))
    turned = bytearray(base)
    colours = b.result()
    for o in t.diff_offsets(rom, colours[:len(rom)]):
        turned[o] = colours[o]

    game = wm.Game(t.RECOMP, os.path.dirname(t.work('spells', 'run', 'x')))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    before, during = 19940, 20200

    def play(item):
        name, image = item
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        return name, game.frames(name, path, sav, keys(), [before, during])

    with ThreadPoolExecutor(2) as pool:
        shot = dict(pool.map(play, (('fire', bytes(base)),
                                    ('turned', bytes(turned)))))
    t.check('both runs are the same before the spell',
            shot['fire'][before] == shot['turned'][before])
    t.check('the burst is drawn in the new colours',
            shot['fire'][during] != shot['turned'][during])


if __name__ == '__main__':
    rom = t.rom()
    static(rom)
    if '--boot' in sys.argv:
        boot(rom)
    t.finish()
