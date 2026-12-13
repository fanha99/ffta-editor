#!/usr/bin/env python3
"""FFTA special units (named characters): the table at 0x085273D8, with checks.

    python tools/specials.py <rom> [outdir]   # read-only; writes assets/specials/

14-byte records.  The index is what a unit carries at +0x04 and what an
encounter unit record holds at +0x00.  0 is "no unit", 1 is "generic", and
2..0x5E are the 93 records.  Records 0 and 1 overlap the data before the
table: only their byte 0 is read, and it must stay zero.  A zero record and
two bytes of padding follow 0x5E, so the table cannot grow where it sits.

    +0x00 u8   name: index into the 107 name pointers at 0x085516D0
               (0 = a random name, 2 = the name the player typed)
    +0x01 u8   the character's own job record (unit +0x05)
    +0x02 u8   current job when the creator names none (unit +0x07)
    +0x03 u8   second command set's job when the creator names none (unit +0x08)
    +0x04 u16  sprite set
    +0x06 u16  sprite set used in water
    +0x08 u16  bits 0-3   palette bank, not flagged 0x8000 (player side)
               bits 4-11  own palette for it, 1-based, 0 = none
               bits 12-15 palette bank, flagged 0x8000 (enemy side)
    +0x0A u8   own palette for the enemy side, 1-based, 0 = none
    +0x0B u8   portrait
    +0x0C u8   portrait palette, player side (also dialogue speakers)
    +0x0D u8   portrait palette, enemy side

Where it comes from: func_080C9644 (unit creation) reads +0..+3, the getters
0x080CB65C..0x080CB968 and func_08071704 read +4..+0x0D, func_08125A5C reads
+0x0B/+0x0C.  Those names are fftadecomp's (unlicensed: facts only, no code
taken).  The community editor in other/ names +0, +4, +8 and +0x0B..+0x0D.

The recruitment side (func_080D241C) is read too, as far as it names special
units: pools of 12-byte records at 0x08529764, and five characters written
into the code with the flags that guard them.
"""
import collections
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import encounters
from jobs import read_jobs
from literals import pointers_to
from text import decode

B = 0x08000000
OUT = 'assets/specials'
# func_080CB714's literal; following it finds the table after a relocation
BASE_LITERAL = 0x080CB74C
TABLE, REC = 0x085273D8, 0x0E
FIRST, END = 2, 0x5F            # records are FIRST..END-1
MAX_INDEX = 0x7F                # script actor ids 0x80+ mean something else
# every code literal that holds the table's address
LITERALS = [0x08071768, 0x08087D20, 0x080C9724, 0x080C9AF4, 0x080CB6B8,
            0x080CB74C, 0x080CB788, 0x080CB7BC, 0x080CB7E8, 0x080CB82C,
            0x080CB890, 0x080CB94C, 0x080CEB08, 0x08125CF4]
NAMES, NAME_COUNT = 0x085516D0, 107
PORTRAIT_COUNT, PORTRAIT_PALETTES = 103, 165
SPRITE_SETS = 248
CUSTOM_PALETTES = (0x0841B060 - 0x0841A560) // 32
RECRUITS, RECRUIT_REC, RECRUIT_COUNT = 0x08529764, 12, 160

# (name, offset, struct format).  Covers all 14 bytes, like items.FIELDS.
FIELDS = [
    ('name_id', 0x00, '<B'), ('job', 0x01, '<B'), ('start_job', 0x02, '<B'),
    ('second_job', 0x03, '<B'), ('sprite', 0x04, '<H'),
    ('water_sprite', 0x06, '<H'), ('palette_word', 0x08, '<H'),
    ('enemy_custom_palette', 0x0A, '<B'), ('portrait', 0x0B, '<B'),
    ('portrait_palette', 0x0C, '<B'), ('portrait_palette_enemy', 0x0D, '<B'),
]
# (name, offset, first bit, width): the three things packed in palette_word
BITFIELDS = [('palette_bank', 0x08, 0, 4), ('custom_palette', 0x08, 4, 8),
             ('enemy_palette_bank', 0x08, 12, 4)]

# indices the code tests by number; a record added after 0x5E gets none of it
HARDCODED = {
    2: 'Marche: name is the one typed in; per-unit category 11',
    4: 'recruit flag 0x25A', 8: 'tested at 0x08009D80 (mission failure flag)',
    9: 'recruit flag 0x259; no job list', 10: 'recruit flag 0x258; no job list',
    12: 'recruit flag 0x25B; unlocks job 35 (Sniper)',
    0x14: 'judge: fixed stats', 0x15: 'judge: fixed stats',
    0x16: 'judge: fixed stats', 0x17: 'judge: fixed stats',
    0x4D: 'script placement sets object flag 4',
    0x4E: 'script placement sets object flag 4',
    0x4F: 'script placement sets object flag 4',
    0x50: 'script placement sets object flag 4',
    0x52: 'battle setup clears unit +0xF8',
    0x5E: 'recruit flag 0x25C; no job list',
}

# the recruit branches written as code: (pool, address of 'movs r0,#index',
# address of 'movs r0,#job', flag set while in the clan, second flag, the one
# mission that ignores the second flag)
STORY_RECRUITS = [
    (150, 0x080D2512, 0x080D2532, 0x258, 0x26A, 0x180),
    (152, 0x080D2596, 0x080D25B8, 0x259, 0x26B, 0x181),
    (154, 0x080D262C, 0x080D264E, 0x25A, 0x26C, 0x182),
    (156, 0x080D26B4, 0x080D26D6, 0x25B, 0x26D, None),
    (158, 0x080D2748, 0x080D276A, 0x25C, 0x26E, 0x183),
]
# generic units with a fixed name: recruit type code -> address of the
# 'movs r0,#name'
NAMED_GENERICS = {0x8A: 0x080D2874, 0x8C: 0x080D287C, 0x8E: 0x080D2884,
                  0x90: 0x080D288C, 0x92: 0x080D2894, 0x94: 0x080D289C}

# Game facts typed in by hand, so a wrong offset has something to disagree with
KNOWN_NAMES = {2: 'Marche', 3: 'Mewt', 4: 'Ritz', 5: 'Remedi', 6: 'Cid',
               8: 'Montblanc', 9: 'Babus', 10: 'Ezel', 11: 'Nono',
               12: 'Shara', 13: 'Llednar'}
KNOWN_START_JOB = {2: 'Soldier', 4: 'Fencer', 8: 'Black Mage', 12: 'Archer'}


def table_base(rom):
    return struct.unpack_from('<I', rom, BASE_LITERAL - B)[0]


def unpack(raw):
    r = {n: struct.unpack_from(f, raw, o)[0] for n, o, f in FIELDS}
    for n, o, bit, width in BITFIELDS:
        r[n] = struct.unpack_from('<H', raw, o)[0] >> bit & ((1 << width) - 1)
    return r


def pack(r):
    out = bytearray(REC)
    for n, o, f in FIELDS:
        struct.pack_into(f, out, o, r[n])
    return bytes(out)


def read_specials(rom, base=None):
    """{index: record} for FIRST..END-1."""
    base = table_base(rom) if base is None else base
    return {i: unpack(rom[base - B + i * REC:][:REC])
            for i in range(FIRST, END)}


def read_names(rom):
    return [decode(rom, struct.unpack_from('<I', rom, NAMES - B + 4 * i)[0])
            for i in range(NAME_COUNT)]


def read_recruits(rom):
    out = []
    for i in range(RECRUIT_COUNT):
        r = rom[RECRUITS - B + i * RECRUIT_REC:][:RECRUIT_REC]
        out.append({'index': i, 'weight': r[0], 'level_offset': r[1] - 3,
                    'type': r[2], 'job': r[3],
                    'abilities': list(struct.unpack_from('<2H', r, 4)),
                    'byte_8': r[8], 'raw': r.hex()})
    return out


def movs(rom, addr):
    """The immediate of the Thumb 'movs r0,#imm' at addr, or None."""
    h = struct.unpack_from('<H', rom, addr - B)[0]
    return h & 0xFF if h >> 8 == 0x20 else None


# --------------------------------------------------------------------------
# Checks.  Each is (label, how many passed, out of, the failures).

def check(label, pairs):
    pairs = list(pairs)
    bad = [k for k, ok in pairs if not ok]
    return label, len(pairs) - len(bad), len(pairs), bad


def table_checks(rom, base, jobs, names, enc):
    recs = read_specials(rom, base)
    job = lambda i: jobs[i] if i < len(jobs) else None
    named = lambda r: (names[r['name_id']] if r['name_id'] < NAME_COUNT
                       else None)
    out = []
    out.append(check('known characters sit at their indices', (
        (i, named(recs[i]) == n) for i, n in KNOWN_NAMES.items())))
    out.append(check('known characters start in their jobs', (
        (i, bool(job(recs[i]['start_job']))
         and job(recs[i]['start_job'])['name'] == n)
        for i, n in KNOWN_START_JOB.items())))
    out.append(check('name and job ids are inside their tables', (
        (i, r['name_id'] < NAME_COUNT and r['job'] < len(jobs)
         and r['start_job'] < len(jobs) and r['second_job'] < len(jobs))
        for i, r in recs.items())))
    out.append(check('second job is of the same race as the own job', (
        (i, bool(job(r['second_job']) and job(r['job']))
         and job(r['second_job'])['race'] == job(r['job'])['race'])
        for i, r in recs.items() if r['second_job'])))
    out.append(check('a redirecting own job (0xFF) starts in its race', (
        (i, bool(job(r['start_job']))
         and job(r['start_job'])['race'] == job(r['job'])['race'])
        for i, r in recs.items()
        if job(r['job']) and job(r['job'])['redirect'] == 0xFF
        and r['start_job'] > 1)))
    out.append(check('sprite sets exist', (
        (i, r['sprite'] < SPRITE_SETS and r['water_sprite'] < SPRITE_SETS)
        for i, r in recs.items())))
    # 188 is the generic human one; 231..238 are unique ones no job names
    out.append(check('water sprite is 188, 231..238 or the sprite itself', (
        (i, r['water_sprite'] in (188, r['sprite'])
         or 231 <= r['water_sprite'] <= 238) for i, r in recs.items())))
    out.append(check('own palettes only in banks 3 and up, and exist', (
        (i, all((c > 0) == (bank >= 3) and c <= CUSTOM_PALETTES
                for bank, c in (
                    (r['palette_bank'], r['custom_palette']),
                    (r['enemy_palette_bank'], r['enemy_custom_palette']))))
        for i, r in recs.items())))
    out.append(check('portraits and their palettes exist', (
        (i, r['portrait'] < PORTRAIT_COUNT
         and r['portrait_palette'] < PORTRAIT_PALETTES
         and r['portrait_palette_enemy'] < PORTRAIT_PALETTES)
        for i, r in recs.items())))
    covered = ({r['portrait'] for r in recs.values()}
               | {j['portrait'] for j in jobs})
    out.append(check('specials and jobs together name every portrait', (
        (p, p in covered) for p in range(PORTRAIT_COUNT))))

    placed = [u for e in enc for u in e.get('units', []) if u['kind'] != 1]
    out.append(check('encounter units name an existing record', (
        (u['kind'], FIRST <= u['kind'] < END) for u in placed)))
    # the encounter names its own job; it mostly agrees on race, not always
    same = sum(
        1 for u in placed if u['kind'] in recs
        and job(recs[u['kind']]['start_job']) and job(u['job_id'])
        and job(recs[u['kind']]['start_job'])['race']
        == job(u['job_id'])['race'])
    out.append(('start job matches the race of the encounter job, 90%+',
                int(same * 10 >= len(placed) * 9), 1,
                [] if same * 10 >= len(placed) * 9 else [same]))
    return out


def code_checks(rom, jobs, names, recruits):
    base = table_base(rom)
    out = []
    hits, _ = pointers_to(rom, base, base + REC * END)
    out.append(check('the 14 literals hold the base, none points inside', [
        ('base', sorted(a for a, v, _ in hits if v == base) == LITERALS),
        ('inside', all(v == base for _, v, _ in hits))]))
    out.append(check('records 0 and 1 begin with zero (random name)', (
        (i, rom[base - B + i * REC] == 0) for i in (0, 1))))
    recs = read_specials(rom)
    story = []
    for pool, a_index, a_job, *_ in STORY_RECRUITS:
        i, j = movs(rom, a_index), movs(rom, a_job)
        story.append((pool, i in recs and j is not None and j < len(jobs)
                      and recruits[pool]['weight'] == 100
                      and recruits[pool + 1]['type'] == 0
                      and jobs[recs[i]['job']]['race'] == jobs[j]['race']))
    out.append(check('coded recruits: record race matches the coded job',
                     story))
    out.append(check('named generic recruits have a record and a name', (
        (t, movs(rom, a) is not None and movs(rom, a) < NAME_COUNT
         and any(r['type'] == t and r['weight'] for r in recruits))
        for t, a in NAMED_GENERICS.items())))
    return out


def show(results):
    for label, ok, of, bad in results:
        print('  [%s] %-55s %d/%d%s' % (
            'ok' if ok == of and of else 'FAIL', label, ok, of,
            '  failing: %s' % ['%X' % x if isinstance(x, int) else x
                               for x in bad[:8]] if bad else ''))


def main(argv):
    with open(argv[0], 'rb') as f:
        rom = f.read()
    out_dir = argv[1] if len(argv) > 1 else OUT
    base = table_base(rom)
    jobs = read_jobs(rom)
    names = read_names(rom)
    enc = encounters.read_encounters(rom)
    recruits = read_recruits(rom)
    failed = []

    print('table at 0x%08X, records %d..%d' % (base, FIRST, END - 1))
    print('checks on the real table')
    real = table_checks(rom, base, jobs, names, enc)
    real += code_checks(rom, jobs, names, recruits)
    real.append(check('FIELDS round-trips every record', (
        (i, pack(r) == rom[base - B + i * REC:][:REC])
        for i, r in read_specials(rom).items())))
    show(real)
    failed += [c[0] for c in real if c[1] != c[2] or not c[2]]

    print('controls: the same checks on a shifted table (should fail)')
    for title, shift in (('one record later', REC), ('one byte later', 1),
                         ('one byte earlier', -1)):
        res = table_checks(rom, base + shift, jobs, names, enc)
        nbad = sum(c[1] != c[2] for c in res)
        print('  %-18s %d of %d checks fail' % (title, nbad, len(res)))
        show(res)
        if nbad < 3:
            failed.append('control "%s" was not caught' % title)

    placed = collections.defaultdict(list)
    for e in enc:
        for u in e.get('units', []):
            if u['kind'] != 1:
                placed[u['kind']].append(e['index'])
    job_name = lambda i: jobs[i]['name'] if i > 1 else None
    specials = []
    for i, r in read_specials(rom).items():
        specials.append(dict(
            index=i, address='0x%08X' % (base + i * REC),
            name=names[r['name_id']] if r['name_id'] else None,
            start_job_name=job_name(r['start_job']),
            second_job_name=job_name(r['second_job']),
            hardcoded=HARDCODED.get(i), encounters=sorted(set(placed[i])),
            raw=rom[base - B + i * REC:][:REC].hex(), **r))
    story = [{'pool': p, 'special': movs(rom, a),
              'name': names[read_specials(rom)[movs(rom, a)]['name_id']],
              'job': movs(rom, j), 'job_name': jobs[movs(rom, j)]['name'],
              'in_clan_flag': f1, 'second_flag': f2,
              'mission_ignoring_second_flag': m}
             for p, a, j, f1, f2, m in STORY_RECRUITS]
    generics = [{'type': t, 'name': names[movs(rom, a)],
                 'records': [dict(r, job_name=jobs[r['job']]['name'])
                             for r in recruits
                             if r['type'] == t and r['weight']]}
                for t, a in NAMED_GENERICS.items()]

    os.makedirs(out_dir, exist_ok=True)
    for name, data in (('specials', specials),
                       ('recruits', {'story': story, 'named': generics,
                                     'pools': recruits})):
        with open(os.path.join(out_dir, name + '.json'), 'w',
                  encoding='utf-8') as f:
            json.dump(data, f, indent=1)
    print('\n%d special units, %d recruit records -> %s/{specials,recruits}.json'
          % (len(specials), len(recruits), out_dir))
    for label in failed:
        print('FAILED: ' + label)
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
