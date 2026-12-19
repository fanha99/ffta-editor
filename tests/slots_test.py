#!/usr/bin/env python3
"""A spare battle entry slot, reached by a script and by a held mission.

    python tests/slots_test.py [--boot]

The script path plays the opening with battles_boot's button script.  The
mission path loads a save made to hold mission 14 and walks the party to its
location.
"""
import os
import sys

import testlib as t

import battles_boot as bb
import bootjobs
from ffta import savefile
import worldmap_data_boot as wm
from ffta.core.build import B, DEFS, DEF_REC, ENC_REC, ENCOUNTERS, RomBuilder

MISSIONS, MISSION_REC = 0x0855AE4C, 0x46
SPARE, LAST_SPARE = 171, 200
# mission 14: kind 5 (scripted story), entry 14, at location 27
MISSION, PLACE = 14, 27
OTHER = 22                      # another story entry, to put in the spare
# where the save keeps the location records, held missions and their list
PLACES, ITEMS, NODES, HEAD = 0x2CC0, 0x21C8, 0x25C8, 0x28C8


def entry(rom, i):
    o = DEFS - B + i * DEF_REC
    return rom[o:o + DEF_REC]


def slot_image(rom, lend, blank_opening, fill=True):
    """Entry SPARE gets the opening's entry; `lend` moves it to encounter 31."""
    b = RomBuilder(rom)
    new = bytearray(entry(rom, 1))
    if lend:
        for field, size in ((0x00, 2), (0x04, 4)):      # unit_count, units
            src = ENCOUNTERS + 30 * ENC_REC + field - B
            b.write(ENCOUNTERS + 31 * ENC_REC + field, rom[src:src + size])
        new[2:4] = (31).to_bytes(2, 'little')
    if fill:
        b.write(DEFS + SPARE * DEF_REC, bytes(new))
    if blank_opening:
        b.write(DEFS + DEF_REC, bytes(DEF_REC))
    return b.result()


def mission_image(rom, slot, like=None):
    """Mission 14 names `slot`; entry `like` is copied there, at PLACE."""
    b = RomBuilder(rom)
    b.set_u8(MISSIONS + MISSION * MISSION_REC + 0x45, slot)
    if like is not None:
        new = bytearray(entry(rom, like))
        new[0] = PLACE
        b.write(DEFS + slot * DEF_REC, bytes(new))
    return b.result()


def holding(sav):
    """The world map save with PLACE one path down and MISSION held."""
    sav = wm.world_save(sav)
    for loc, slot, placed in ((3, 0, 0), (PLACE, 19, 1)):
        record = PLACES + 12 * (loc - 1)
        sav = wm.poke(sav, record + 1, [placed])
        sav = wm.poke(sav, record + 3, [slot])
    word = lambda v: v.to_bytes(4, 'little')
    # record: id, status 0, no time limit (0xFF); one list node; the head
    sav = wm.poke(sav, ITEMS, MISSION.to_bytes(2, 'little') + bytes([0, 0xFF]))
    sav = wm.poke(sav, NODES, word(0x02000000 + ITEMS) + bytes(8))
    return wm.poke(sav, HEAD, word(0x02000000 + NODES))


def static(rom):
    spares = range(SPARE, LAST_SPARE + 1)
    t.check('entries %d..%d are empty in the ROM' % (SPARE, LAST_SPARE),
            not any(any(entry(rom, i)) for i in spares))
    named = {rom[MISSIONS - B + i * MISSION_REC + 0x45] for i in range(512)}
    t.check('no mission names one of them', not named & set(spares))
    t.check('mission %d is as this test expects' % MISSION,
            rom[MISSIONS - B + MISSION * MISSION_REC + 2] & 7 == 5
            and rom[MISSIONS - B + MISSION * MISSION_REC + 0x45] == MISSION
            and entry(rom, MISSION)[0] == PLACE)


def boot(rom):
    images = {
        'original': rom,
        'lent31': bb.lend_units(rom),
        'slot31': slot_image(rom, lend=True, blank_opening=False),
        'slotsame': slot_image(rom, lend=False, blank_opening=True),
        'noentry': slot_image(rom, lend=False, blank_opening=True, fill=False),
        'm_slot': mission_image(rom, SPARE, like=MISSION),
        'm_last': mission_image(rom, LAST_SPARE, like=MISSION),
        'm_other': mission_image(rom, SPARE, like=OTHER),
        'm_empty': mission_image(rom, SPARE),
    }
    blank = bootjobs.erased_save('slots')
    with open(t.new_game_save(), 'rb') as f:
        held = holding(f.read())
    held_path = t.work('slots', 'held.sav')
    with open(held_path, 'wb') as f:
        f.write(held)
    walk = t.work('slots', 'walk.keys')
    wm.keys_file(walk, wm.TRAVEL_KEYS)

    os.makedirs(bb.OUT, exist_ok=True)
    jobs = {}
    for frames, names in ((7000, ('original', 'lent31', 'slot31', 'slotsame',
                                  'noentry')),
                          (16000, ('original', 'lent31', 'slot31',
                                   'slotsame'))):
        keys = bb.keys_file(frames)
        for n in names:
            jobs['%s_%d' % (n, frames)] = (n, keys, frames, blank)
    for n in ('original', 'm_slot', 'm_last', 'm_other', 'm_empty'):
        for frames in (8600, 9200):
            jobs['walk_%s_%d' % (n, frames)] = (n, walk, frames, held_path)
    h = bootjobs.run('slots', images, jobs)

    for f in (7000, 16000):
        o, lent = h['original_%d' % f], h['lent31_%d' % f]
        t.check('encounter 31 changes frame %d' % f, o != lent)
        t.check('slot %d naming 31 plays as entry 1 naming 31, %d' % (SPARE, f),
                h['slot31_%d' % f] == lent)
        t.check('slot %d alone plays the opening, %d' % (SPARE, f),
                h['slotsame_%d' % f] == o)
    t.check('control: entry 1 blanked with no spare differs',
            h['noentry_7000'] != h['original_7000'])
    for f in (8600, 9200):
        o = h['walk_original_%d' % f]
        for n, slot in (('m_slot', SPARE), ('m_last', LAST_SPARE)):
            t.check('a mission naming slot %d plays its battle, %d' % (slot, f),
                    h['walk_%s_%d' % (n, f)] == o)
        t.check('control: another entry in the slot differs, %d' % f,
                h['walk_m_other_%d' % f] != o)
        t.check('control: an empty slot differs, %d' % f,
                h['walk_m_empty_%d' % f] != o)


rom = t.rom()
static(rom)
if '--boot' in sys.argv:
    boot(rom)
t.finish()
