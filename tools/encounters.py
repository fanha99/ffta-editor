#!/usr/bin/env python3
"""FFTA encounter / unit-placement tables, and the encounter -> map link.

442 encounter records of 0x28 bytes at ROM 0x0854CD54.  This is fftadecomp's
`g_table_0854CD54`, and both the base and the stride are proven from code:
src/08092784.c declares `extern u8 g_table_0854CD54[][40]`, and the script
opcode handler at 0x08122D20 indexes it with `idx*40` off a literal 0x0854CD54.

Indices are 1-based.  Record 0 overlaps unrelated coordinate data; the first
real encounter is index 1 at 0x0854CD7C.  The game's own index comes from
func_0800A018() -> g_state_020020D0.index.

Encounter record:
    +0x00  u16   unit count
    +0x02  u8    map id, 1..162 (0 would mean "no map"; never 0 here)
    +0x04  u32   pointer to `count` unit records
    +0x10  u32   pointer to a coordinate list, or 0
    +0x1C  u32   pointer to a second coordinate list, or 0

Coordinate lists are packed back to back in 0x0854BBxx, so a list's length is
implied by the next pointer in address order - the same trick the map and text
archives use.

Unit record, 0x30 bytes:
    +0x01  u8    job / unit id, indexes assets/text/units.json directly
    +0x03  u8    level, 0..99
    +0x05  u8    x        +0x06  u8    y
    +0x07  u8    facing, 0..3
    +0x0A/+0x0C/+0x0E/+0x10/+0x12   five equipment slots, each followed at
                                    +1 by a 0/1 present flag
    +0x14..+0x25                    18 bytes of ability bitmask

Encounter record fields identified so far:
    +0x02  u8    default map id, 1-based (see below)
    +0x26  u8    default BGM track

The BGM field came from script opcode 0x4B (handler 0x08123694): when its
operand is 0xFF the handler reads this field from g_table_0854CD54 for the
current scene and passes it to func_081416DC/func_08121D80 - the same two
setters a literal operand reaches, which is what identifies the two values as
the same kind of thing.  The field holds only 11 distinct values across the 442
records, in 0..41, with 202 zeros.  Data Crystal's wiki documents neither the
field nor the 0xFF default.

How the map id is proven
------------------------
Statistics could not settle this field - see "What we got wrong" in the
README.  The answer came from code.  Script opcode 0x0C (table 0x083A7EE4,
handler 0x08122D20, 2 bytes: [0x0C, map]) does:

    if instruction[1] == 0:
        state[7] = g_table_0854CD54[func_0800A018()][0x02]   # this field
    else:
        state[7] = instruction[1]                            # literal override
    battle_mode = 0x0A

and the battle-setup state machine at src/080241B4.c:82, in mode 0x0A, does:

    func_0801A100(func_080C95A8(7), 0);        # func_080C95A8(7) == state[7]

while func_0801A100 (src/0801A100.c) converts 1-based to 0-based:

    if (index == 0) index = 0xFF;   /* no map */
    else            index--;
    data_02007F10.index = index;    /* indexes data_08569104[], the map archive */

So the record supplies a default map, a cutscene script may override it with a
literal, and the chain into the map archive is closed.  There are exactly two
writers of state slot 7 in the whole ROM, both in this one handler.

Layout self-check
-----------------
read_encounters() asserts that the gap between consecutive unit pointers is
exactly count * 0x30.  That holds for all 441 consecutive pairs with no
exceptions, which is what pins the record boundary: an earlier framing of this
table was 0x38 off and still passed weaker checks.
"""
import json
import os
import struct
import sys

B = 0x08000000
TABLE = 0x0854CD54
REC = 0x28
FIRST = 1
COUNT = 442
UNIT = 0x30

# One of the 31 pointers to this table, picked because func_080C84F4 around it
# is four instructions long and plainly a getter.  Following it means a ROM
# whose table has been relocated reads correctly - the same rule the archives
# use.  It is only *one* of 31, so it proves the table is found, not that
# every accessor was repointed; `tools/literals.py` is what checks that, and a
# wipe control is what proves it on the hardware.
BASE_LITERAL = 0x080C851C


def table_base(rom):
    return struct.unpack_from('<I', rom, BASE_LITERAL - B)[0]


def _u16(rom, a):
    return struct.unpack_from('<H', rom, a - B)[0]


def _ptr(rom, a):
    v = struct.unpack_from('<I', rom, a - B)[0]
    return v if 0x08000000 <= v < 0x09000000 else 0


def read_unit(buf):
    return {
        'job_id': buf[0x01],
        'level': buf[0x03],
        'x': buf[0x05],
        'y': buf[0x06],
        'facing': buf[0x07],
        'equipment': [buf[0x0A], buf[0x0C], buf[0x0E], buf[0x10], buf[0x12]],
        'equipped': [buf[0x0B], buf[0x0D], buf[0x0F], buf[0x11], buf[0x13]],
        'abilities': buf[0x14:0x26].hex(),
        'kind': buf[0x00],
    }


def coord_list(rom, addr, end):
    """Coordinates from addr up to end (exclusive), as [x, y] pairs."""
    out = []
    for a in range(addr, end, 2):
        x, y = rom[a - B], rom[a - B + 1]
        if x > 15 or y > 15:
            break
        out.append([x, y])
    return out


def check_layout(rom, base=None, count=COUNT):
    """The gap between consecutive unit pointers must be count * 0x30."""
    base = table_base(rom) if base is None else base
    bad = []
    for i in range(FIRST, count):
        cnt = _u16(rom, base + i * REC)
        gap = _ptr(rom, base + (i + 1) * REC + 4) - _ptr(rom, base + i * REC + 4)
        if gap != cnt * UNIT:
            bad.append(i)
    return bad


def read_encounters(rom, names=None, base=None, count=COUNT):
    # Coordinate-list lengths are implied by the next pointer in address order.
    base = table_base(rom) if base is None else base
    marks = set()
    for i in range(FIRST, count + 1):
        o = base + i * REC
        for f in (0x10, 0x1C):
            p = _ptr(rom, o + f)
            if p:
                marks.add(p)
    marks = sorted(marks)
    nxt = {p: marks[k + 1] for k, p in enumerate(marks[:-1])}
    nxt[marks[-1]] = marks[-1] + 2

    out = []
    for i in range(FIRST, count + 1):
        o = base + i * REC
        cnt = _u16(rom, o)
        pU = _ptr(rom, o + 0x04)
        rec = {
            'index': i,
            'unit_count': cnt,
            'map': rom[o - B + 0x02],
            'units_addr': '0x%08X' % pU if pU else None,
        }
        for f, key in ((0x10, 'coords_a'), (0x1C, 'coords_b')):
            p = _ptr(rom, o + f)
            if p:
                rec[key] = coord_list(rom, p, nxt[p])
        if pU and 0 < cnt <= 64:
            units = []
            for k in range(cnt):
                u = read_unit(rom[pU - B + k * UNIT: pU - B + (k + 1) * UNIT])
                if names and u['job_id'] < len(names):
                    u['job'] = names[u['job_id']]
                units.append(u)
            rec['units'] = units
        out.append(rec)
    return out


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    bad = check_layout(rom)
    print('layout self-check: %d/%d consecutive unit-pointer gaps == count*0x30'
          % (COUNT - FIRST - len(bad), COUNT - FIRST))
    if bad:
        print('  MISMATCHED at records:', bad[:20])
    names = None
    if os.path.exists('assets/text/units.json'):
        names = json.load(open('assets/text/units.json'))['strings']
    encs = read_encounters(rom, names)
    os.makedirs('assets/encounters', exist_ok=True)
    json.dump(encs, open('assets/encounters/encounters.json', 'w'), indent=1)
    withu = [e for e in encs if 'units' in e]
    total = sum(len(e['units']) for e in withu)
    maps = sorted({e['map'] for e in encs})
    print('encounters: %d   with a unit list: %d' % (len(encs), len(withu)))
    print('units: %d' % total)
    print('maps referenced: %d distinct, range %d..%d'
          % (len(maps), maps[0], maps[-1]))
    print('-> assets/encounters/encounters.json')
    e = withu[0]
    print('\nencounter %d: %d units on map %d'
          % (e['index'], e['unit_count'], e['map']))
    for u in e['units'][:5]:
        print('   %-16r lv%3d at (%d,%d) facing %d'
              % (u.get('job', u['job_id']), u['level'], u['x'], u['y'], u['facing']))
