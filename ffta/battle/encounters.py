#!/usr/bin/env python3
"""FFTA encounter records, unit placement, and the encounter -> map link.

Layouts and how the map is chosen: docs/formats/battles.md.

read_encounters() asserts that the gap between consecutive unit pointers is
exactly count * 0x30, which is what pins the record boundary.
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
# every accessor was repointed; `ffta/core/literals.py` is what checks that, and a
# wipe control is what proves it on the hardware.
BASE_LITERAL = 0x080C851C


def table_base(rom):
    return struct.unpack_from('<I', rom, BASE_LITERAL - B)[0]


def _u16(rom, a):
    return struct.unpack_from('<H', rom, a - B)[0]


def _ptr(rom, a):
    v = struct.unpack_from('<I', rom, a - B)[0]
    return v if 0x08000000 <= v < 0x09000000 else 0


JOBS, JOB_REC, JOB_COUNT = 0x08521A14, 0x34, 116


def read_unit(buf):
    return {
        'job_id': buf[0x01],
        'level': buf[0x03],
        'x': buf[0x05],
        'y': buf[0x06],
        'facing': buf[0x07],
        'equipment': list(struct.unpack_from('<5H', buf, 0x08)),
        'abilities': buf[0x14:0x28].hex(),
        'kind': buf[0x00],
    }


# (pointer offset, key); list k has its length at +0x0C + k.
LISTS = ((0x10, 'deploy'), (0x14, 'enemy_spots'),
         (0x18, 'deploy_p2'), (0x1C, 'judge_spot'))


def coord_list(rom, addr, count):
    """`count` coordinates from addr, as [x, y] pairs."""
    return [[rom[a - B], rom[a - B + 1]]
            for a in range(addr, addr + 2 * count, 2)]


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
    base = table_base(rom) if base is None else base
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
        for k, (f, key) in enumerate(LISTS):
            p = _ptr(rom, o + f)
            if p:
                rec[key] = coord_list(rom, p, rom[o - B + 0x0C + k])
        if pU and 0 < cnt <= 64:
            units = []
            for k in range(cnt):
                u = read_unit(rom[pU - B + k * UNIT: pU - B + (k + 1) * UNIT])
                if names and u['job_id'] < JOB_COUNT:
                    u['job'] = names[_u16(rom, JOBS + u['job_id'] * JOB_REC)]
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
