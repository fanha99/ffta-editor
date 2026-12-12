#!/usr/bin/env python3
"""FFTA encounter / unit-placement tables.

441 encounter records of 0x28 bytes at ROM 0x0854CD8C.  (fftadecomp calls this
g_table_0854CD54 and types it `ScriptRecord`; the records only line up with a
pointer at +0x1C from 0x0854CD8C, so either the symbol is 0x38 early or the
table carries a header.)

Encounter record:
    +0x00  u32   pointer to a list of (u8 x, u8 y) coordinates, or 0
    +0x0C  u32   pointer to a second coordinate list, or 0
    +0x18  u16   unit count            - proven: the gap between consecutive
                                         unit pointers is exactly count * 0x30
    +0x1A  u16   1..162, purpose unproven (see the note below)
    +0x1C  u32   pointer to `count` unit records

Unit record, 0x30 bytes:
    +0x01  u8    job / unit id, indexes assets/text/units.json directly
    +0x03  u8    level, 0..99
    +0x05  u8    x        +0x06  u8    y
    +0x07  u8    facing, 0..3
    +0x0A/+0x0C/+0x0E/+0x10/+0x12   five equipment slots, each followed at
                                    +1 by a 0/1 present flag
    +0x14..+0x25                    18 bytes of ability bitmask

**Not proven:** +0x1A ranges over 1..162, exactly the number of battle maps,
which is suggestive - but validating spawn coordinates against map +0x1A-1
beats a chance baseline by only +3.6 points (89.5% vs 85.9%), because maps
occupy ~60% of the grid and spawns cluster centrally. Treat the map link as an
open question, not a fact.
"""
import json
import os
import struct
import sys

B = 0x08000000
TABLE = 0x0854CD8C
REC = 0x28
COUNT = 441
UNIT = 0x30


def _ptr(rom, off):
    v = struct.unpack_from('<I', rom, off)[0]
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


def coord_list(rom, addr, n):
    o = addr - B
    out = []
    for k in range(n):
        x, y = rom[o + k * 2], rom[o + k * 2 + 1]
        if x > 15 or y > 15:
            break
        out.append([x, y])
    return out


def read_encounters(rom, names=None):
    out = []
    for i in range(COUNT):
        o = TABLE - B + i * REC
        pU = _ptr(rom, o + 0x1C)
        cnt = struct.unpack_from('<H', rom, o + 0x18)[0]
        rec = {
            'index': i,
            'unit_count': cnt,
            'field_1A': struct.unpack_from('<H', rom, o + 0x1A)[0],
            'units_addr': f'0x{pU:08X}' if pU else None,
        }
        pA, pB = _ptr(rom, o), _ptr(rom, o + 0x0C)
        if pA:
            rec['coords_a'] = coord_list(rom, pA, 32)
        if pB:
            rec['coords_b'] = coord_list(rom, pB, 32)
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
    names = None
    if os.path.exists('assets/text/units.json'):
        names = json.load(open('assets/text/units.json'))['strings']
    encs = read_encounters(rom, names)
    os.makedirs('assets/encounters', exist_ok=True)
    json.dump(encs, open('assets/encounters/encounters.json', 'w'), indent=1)
    withu = [e for e in encs if 'units' in e]
    total = sum(len(e['units']) for e in withu)
    print(f"encounters: {len(encs)}   with a unit list: {len(withu)}")
    print(f"units: {total:,}")
    print(f"-> assets/encounters/encounters.json")
    e = withu[0]
    print(f"\nencounter {e['index']}: {e['unit_count']} units")
    for u in e['units'][:5]:
        print(f"   {u.get('job', u['job_id'])!r:16s} lv{u['level']:3d} "
              f"at ({u['x']},{u['y']}) facing {u['facing']}")
