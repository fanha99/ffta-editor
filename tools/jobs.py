#!/usr/bin/env python3
"""FFTA jobs: the table at 0x08521A14, every field, and checks on the reading.

    python tools/jobs.py <rom> [outdir]      # read-only; writes assets/jobs/

116 records of 0x34 bytes (0..115).  Earlier readers said 115: record 115 is a
fourth Judge variant.  The table ends where the unlock-requirement table starts
(0x085231A4), func_080C94D0 loops to 116 and func_080C9078 reaches 0x73.

    +0x00 u16  name (index into the 'units' strings)
    +0x02 u16  variant number 1..4 on jobs 112..115, else 0 (no reader found)
    +0x04 u8   race; picks the learn list in 0x0851BA84
    +0x05 u8   redirect: 0 none, 0xFF "use the unit's other job"
    +0x06 u8   1 or 2 (2 on monsters, totemas, objects)
    +0x07 u16  sprite set
    +0x09 u16  second sprite set, 0xFFFF none
    +0x0B u8   sprite palette: low nibble player, high enemy
    +0x0C u8   zero in every record
    +0x0D u8   portrait
    +0x0E u8x2 portrait palettes
    +0x10 u8   command set (4-byte records at 0x08527244; u16 'ui' string)
    +0x11 u8   innate element, 0 none
    +0x12 u32  8 x 3-bit element resistances from bit 3
    +0x16 u8   low 7 bits: status resistance %; bit 7: blocks a list of effects
    +0x17 u8x3 base HP, MP, speed
    +0x1A 4x12 base weapon attack, weapon defence, magic power, resistance
    +0x20 u8x7 growth in tenths: HP, MP, speed, atk, def, power, resistance
    +0x27 u8   copy of +0x26 (no reader found)
    +0x28 u8x3 move, jump, evade
    +0x2B u8   movement: low and high nibble
    +0x2C u8   ability (learn-list index) a new unit is given mastered
    +0x2D u8   equipment set: index of a u32 item-type mask at 0x0851D0F4
               (code overrides it: hair ornaments are for race 4 only, and so
               are items 0x11F, 0x137 and 0x13C - func_080CB5A8)
    +0x2E u8x2 first and last learn-list index the job uses
    +0x30 u8   unlock requirement: index of {job,count}x2 at 0x085231A4
    +0x31 u8   flags: 1 monster, 2 immobile, 4 schoolchild (snowball fight)
    +0x32 u8   AI percent of the plain attack (cf. ability +0x1A)
    +0x33 u8   attack power when no weapon is equipped

Layouts were read off fftadecomp (unlicensed: facts only, no code taken), chiefly
the field getter func_080C8570 (its callers name the fields), unit creation
func_080C9644, level-up func_080C9B8C and unlocking func_080C8A24.
"""
import json
import os
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from encounters import read_encounters
from text import decode, pointer_table

B = 0x08000000
JOB, STRIDE, COUNT = 0x08521A14, 0x34, 116
REQ, REQ_COUNT = 0x085231A4, 20
EQUIP_MASK, EQUIP_COUNT = 0x0851D0F4, 36
COMMAND, COMMAND_COUNT = 0x08527244, 74
ITEM, ITEM_STRIDE = 0x0851D180, 0x20
UI_NAMES, UNIT_NAMES = 0x085567F0, 0x08526680
OUT = 'assets/jobs'

ELEMENTS = ['fire', 'wind', 'earth', 'water', 'ice', 'lightning', 'holy',
            'dark']
# 0 and 1 follow from the flans and undead; 2 and 3 are not read off any code.
RESIST = {0: 'weak', 1: 'normal', 2: 'half?', 3: 'null or absorb?'}
ITEM_TYPES = [
    None, 'sword', 'blade', 'saber', 'knightsword', 'greatsword', 'broadsword',
    'knife', 'rapier', 'katana', 'staff', 'rod', 'mace', 'bow', 'greatbow',
    'spear', 'instrument', 'knuckles', 'soul', 'gun', 'shield', 'helmet',
    'hair ornament', 'hat', 'armour', 'clothing', 'robe', 'boots', 'gloves',
    'accessory']
RACES = {1: 'human', 2: 'bangaa', 3: 'nu mou', 4: 'viera', 5: 'moogle'}
PLAYABLE = range(2, 44)


def read_jobs(rom, names=None, ui=None):
    names = names or [decode(rom, p) for p in pointer_table(rom, UNIT_NAMES)]
    ui = ui or [decode(rom, p) for p in pointer_table(rom, UI_NAMES)]
    reqs = read_requirements(rom)
    out = []
    for i in range(COUNT):
        r = rom[JOB - B + i * STRIDE:][:STRIDE]
        h = lambda o: r[o] | r[o + 1] << 8
        elem = struct.unpack_from('<I', r, 0x12)[0]
        stats = int.from_bytes(r[0x1A:0x20], 'little')
        cmd = r[0x10]
        cmd_str = None
        if 0 < cmd < COMMAND_COUNT:
            s = struct.unpack_from('<H', rom, COMMAND - B + 4 * cmd)[0]
            cmd_str = ui[s] if s < len(ui) else None
        mask = struct.unpack_from('<I', rom, EQUIP_MASK - B + 4 * r[0x2D])[0]
        out.append({
            'job': i, 'name_id': h(0), 'name': names[h(0)], 'variant': h(2),
            'race': r[4], 'race_name': RACES.get(r[4]), 'redirect': r[5],
            'body_class': r[6], 'sprite': h(7), 'sprite2': h(9),
            'sprite_palette': [r[0x0B] & 15, r[0x0B] >> 4],
            'portrait': r[0x0D], 'portrait_palettes': [r[0x0E], r[0x0F]],
            'command_set': cmd, 'command_name': cmd_str,
            'innate_element': r[0x11],
            'resist': {n: elem >> (3 + 3 * k) & 7
                       for k, n in enumerate(ELEMENTS)},
            'status_resist': r[0x16] & 0x7F,
            'effect_immune': r[0x16] >> 7,
            'base': {'hp': r[0x17], 'mp': r[0x18], 'speed': r[0x19],
                     'attack': stats & 0xFFF, 'defence': stats >> 12 & 0xFFF,
                     'power': stats >> 24 & 0xFFF,
                     'resistance': stats >> 36 & 0xFFF},
            'growth_tenths': dict(zip(
                ['hp', 'mp', 'speed', 'attack', 'defence', 'power',
                 'resistance'], r[0x20:0x27])),
            'byte_27': r[0x27],
            'move': r[0x28], 'jump': r[0x29], 'evade': r[0x2A],
            'movement': [r[0x2B] & 15, r[0x2B] >> 4],
            'starting_ability': r[0x2C],
            'equip_set': r[0x2D],
            'equip_types': [ITEM_TYPES[t] for t in range(1, 30)
                            if mask >> (t - 1) & 1],
            'abilities': [r[0x2E], r[0x2F]],
            'requirement': r[0x30],
            'requires': [{'job': j, 'mastered': n}
                         for j, n in reqs[r[0x30]] if j],
            'flags': r[0x31], 'ai_percent': r[0x32],
            'unarmed_attack': r[0x33],
            'raw': r.hex(),
        })
    return out


def read_requirements(rom):
    o = REQ - B
    return [[(rom[o + 4 * i], rom[o + 4 * i + 1]),
             (rom[o + 4 * i + 2], rom[o + 4 * i + 3])]
            for i in range(REQ_COUNT)]


# --------------------------------------------------------------------------
# Checks.  The expectations are game facts typed in by hand, not read from the
# ROM, so a wrong offset has something to disagree with.

# job id -> command set name, Human 2..12, Bangaa 13..19, Nu Mou 20..23
KNOWN_COMMANDS = {
    2: 'Battle Tech', 3: 'Chivalry', 4: 'Fighter Tech', 5: 'Steal',
    7: 'White Magic', 8: 'Black Magic', 10: 'Blue Magic', 11: 'Aim',
    12: 'Hunt', 13: 'Battle Tech', 14: 'Dragon Tech', 15: 'Defend',
    17: 'Monk Tech', 18: 'Prayer', 19: 'Sacred Tech', 20: 'White Magic',
    21: 'Black Magic', 22: 'Time Magic', 25: 'Control', 26: 'Morph',
    30: 'Red Magic', 31: 'White Magic', 32: 'Summon Magic', 33: 'Aim',
    35: 'Sharpshoot', 38: 'Gunmanship', 39: 'Steal', 42: 'Black Magic',
    43: 'Time Magic'}
# job id -> the weapon types it is known to use
KNOWN_WEAPONS = {
    2: {'sword', 'greatsword'}, 3: {'knightsword', 'greatsword'},
    4: {'blade'}, 5: {'knife'}, 6: {'katana'}, 7: {'staff'}, 8: {'rod'},
    10: {'saber'}, 11: {'bow'}, 12: {'greatbow'}, 14: {'sword', 'spear'},
    16: {'blade'}, 17: {'knuckles'}, 18: {'staff'}, 28: {'rapier'},
    33: {'bow'}, 35: {'greatbow'}, 38: {'gun'}, 39: {'knife'}}
# Animist (36) is left out: the ROM says instrument, the author of this list
# recalled knuckles and had nothing to settle it with.
# job -> {(required job, count)}
KNOWN_REQUIRES = {
    3: {(2, 2)}, 4: {(2, 2)}, 12: {(11, 2)}, 14: {(13, 2)}, 15: {(13, 2)},
    29: {(28, 1), (31, 1)}, 30: {(28, 1)}, 35: {(33, 2)}}
# item name -> element index (1-based), for the element order
KNOWN_ITEM_ELEMENT = {
    'Flametongue': 1, 'Air Blade': 2, 'Terre Rod': 3, 'Aqua Saber': 4,
    'Icebrand': 5, 'Sleet Rod': 5, 'Thunder Rod': 6, 'Firewheel Rod': 1}


def check(label, got, want):
    ok = got == want
    print('  [%s] %-58s %s' % ('ok' if ok else 'FAIL', label,
                               got if ok else '%s, wanted %s' % (got, want)))
    return ok


def equip_fit(rom, jobs, encounters, shift):
    """Generic encounter units holding items their job's mask allows."""
    fit = total = 0
    misses = Counter()
    for e in encounters:
        for u in e.get('units', []):
            j = u['job_id'] + shift
            if u['kind'] != 1 or j not in PLAYABLE:
                continue
            for item in u['equipment']:
                if not item:
                    continue
                t = rom[ITEM - B + ITEM_STRIDE * item + 8]
                if not 1 <= t <= 29:
                    continue
                total += 1
                # func_080CB5A8: hair ornaments go by race, not by the mask
                if (jobs[j]['race'] == 4 if t == 0x16
                        else ITEM_TYPES[t] in jobs[j]['equip_types']):
                    fit += 1
                else:
                    misses[ITEM_TYPES[t]] += 1
    return fit, total, misses


def run_checks(rom, jobs, names):
    r = []
    print('checks')
    r.append(check('table ends where the requirement table starts',
                   JOB + COUNT * STRIDE, REQ))

    n = sum(jobs[j]['command_name'] == v for j, v in KNOWN_COMMANDS.items())
    c = sum(jobs[j + 1]['command_name'] == v for j, v in KNOWN_COMMANDS.items()
            if j + 1 < COUNT)
    r.append(check('command set names match known jobs', n,
                   len(KNOWN_COMMANDS)))
    print('       control, read one record later: %d' % c)

    def weapons(shift):
        return sum(v <= set(jobs[j + shift]['equip_types'])
                   for j, v in KNOWN_WEAPONS.items())
    r.append(check('known weapon types are in the equip mask', weapons(0),
                   len(KNOWN_WEAPONS)))
    print('       control, read one record later: %d' % weapons(1))

    def requires(shift):
        return sum({(q['job'], q['mastered'])
                    for q in jobs[j + shift]['requires']} == v
                   for j, v in KNOWN_REQUIRES.items())
    r.append(check('known unlock requirements', requires(0),
                   len(KNOWN_REQUIRES)))
    print('       control, read one record later: %d' % requires(1))
    qs = [(j, q['job']) for j in PLAYABLE for q in jobs[j]['requires']]
    r.append(check('requirements name a job of the same race',
                   sum(jobs[a]['race'] == jobs[b]['race'] for a, b in qs),
                   len(qs)))

    tiled = 0
    for race in RACES:
        seen = []
        for j in PLAYABLE:
            if jobs[j]['race'] == race:
                a, b = jobs[j]['abilities']
                seen += range(a, b + 1)
        tiled += sorted(seen) == list(range(1, max(seen) + 1))
    r.append(check('ability ranges tile each race list, no gap or overlap',
                   tiled, len(RACES)))

    enc = read_encounters(rom)
    fit, total, misses = equip_fit(rom, jobs, enc, 0)
    r.append(check('encounter gear misses that are not shields',
                   sum(v for k, v in misses.items() if k != 'shield'), 0))
    print('       allowed %d of %d; %d misses, all shields (the Shieldbearer '
          'support ability)' % (fit, total, total - fit))
    for shift in (1, -1):
        f, t, _ = equip_fit(rom, jobs, enc, shift)
        print('       control, job id %+d: %d of %d' % (shift, f, t))

    found = {}
    for i in range(1, 376):
        o = ITEM - B + i * ITEM_STRIDE
        nm = names[rom[o] | rom[o + 1] << 8]
        if nm in KNOWN_ITEM_ELEMENT:
            found[nm] = rom[o + 9]
    r.append(check('element order agrees with named weapons',
                   sum(found.get(k) == v for k, v in
                       KNOWN_ITEM_ELEMENT.items()), len(KNOWN_ITEM_ELEMENT)))

    own = [j for j in jobs if j['innate_element']]

    def guarded(shift):
        return sum(j['resist'][ELEMENTS[(j['innate_element'] - 1 + shift) % 8]]
                   >= 2 for j in own)
    r.append(check('innate element is one the job resists', guarded(0),
                   len(own)))
    print('       control, next element: %d' % guarded(1))

    live = [j for j in jobs if j['race']]
    r.append(check('+0x27 equals magic resistance growth',
                   sum(j['byte_27'] == j['growth_tenths']['resistance']
                       for j in live), len(live)))

    play = [jobs[j] for j in PLAYABLE]
    r.append(check('White Monk hits hardest bare-handed',
                   max(play, key=lambda j: j['unarmed_attack'])['name'],
                   'White Monk'))
    r.append(check('Assassin is the fastest playable job',
                   max(play, key=lambda j: j['base']['speed'])['name'],
                   'Assassin'))
    return all(r)


def main():
    rom = open(sys.argv[1], 'rb').read()
    out_dir = sys.argv[2] if len(sys.argv) > 2 else OUT
    names = [decode(rom, p) for p in pointer_table(rom, UNIT_NAMES)]
    jobs = read_jobs(rom, names)
    ok = run_checks(rom, jobs, names)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'jobs.json')
    json.dump({'table': '0x%08X' % JOB, 'stride': STRIDE, 'resist': RESIST,
               'requirements': read_requirements(rom), 'jobs': jobs},
              open(path, 'w'), indent=1)
    print('%d job records -> %s' % (len(jobs), path))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
