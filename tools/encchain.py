#!/usr/bin/env python3
"""How the game names an encounter.  usage: encchain.py <rom>

docs/progress.md row 13c was blocked on this: a 443rd encounter record can
exist and be read, but nothing was known to *name* one.  The chain, start to
finish, all five steps checked against the cartridge:

    r1 = u16[something + 0xA4]                   an index
    r0 = 0x08563A70 + r1 * 12                    a record in the table below
    func_0800A040(r0):
        i = func_08036350(u8[0x02001F69])         an index from story progress
        func_08009C18(r0, i):
            if u16[r0+4] != 0:
                id = u16[0x085644FC + i*12 + 2]   <- and 0x085644FC is
                ov = u16[r0+4]                       record 225 of the
            else:                                    very same table
                id = u16[r0+2]
                ov = 0
            func_08009C04(id, ov):
                u16[0x02002170] = id              the encounter id
                u16[0x02002172] = ov              an override

Two getters read the result, and the difference matters: `func_0800A018`
returns 0x02002170 flat, while `func_0800A024` returns 0x02002172 when it is
nonzero and falls back to 0x02002170.  So on the second path the id written
to the default slot is *not* the battle that happens - the override is.

That 0x02002170 holds an encounter id is not taken on trust, since the whole
row rests on it: of `func_0800A018`'s 19 call sites, 16 do the same five
instructions to the result - (id*4 + id) << 3, which is id * 0x28, the
encounter record stride - and then index 0x0854CD54.  Sixteen of sixteen
reach the encounter table and none reaches anything else.

The table: 0x08563A70, 257 records of 12 bytes
----------------------------------------------
docs/formats.md called this `g_table_08563A70` (ScriptEntry, 12 B) and "not
yet looked at".

    +0  u8   a world-map location, 1..30, 0 = none (tools/worldmap.py)
    +1  u8   the identifier a script's op_53 names
    +2  u16  an encounter id
    +4  u16  a second encounter id, 0 when there is none
    +6  u16  an index, or two bytes
    +8  u16  0, 4, 8 or 12
    +10 u16  always 0

Records 225..255 are the block the code reaches through 0x085644FC, and they
are not 31 arbitrary rows.  Their +2 and +4 fields together hold **61 ids
covering 174..234, each exactly once, with no gap and no duplicate** - the
kind of coincidence that does not happen.  Record 225 carries only +2; the
other 30 carry a consecutive pair.

The two halves are not the same kind of thing, and the encounter data says so
without being asked:

    +2  all 31 name a one-unit encounter, and it is the *same* unit every
        time - job 2, which is Soldier, at level 1
    +4  all 30 name a real roster: 26 of five units, 4 of six, all level 0

So +2 is a placeholder and +4 is the battle, which is exactly what the two
code paths do with them.

A wrong turn worth keeping
--------------------------
The first reading of this table took byte +1 for a constant, because it is
0xA8 for all 31 records of the block the literal points at.  It is not: the
literal 0x085644FC lands at record **225** of a longer table, and +1 varies
across the rest of it.  Reading a table from the address the code happens to
hold is reading it from the middle; `tools/literals.py` already warns about
exactly this, for exactly this reason.

Scripts take a shorter road.  `op_53 ident` (handler 0x08123898) searches the
same records from 255 down to 1 for **byte +1 == ident** - that byte is the
record's identifier, not an index within its block - and calls
func_08009C04(u16[+2], 0).  `build.select_encounter` edits +2 by the same
search, and the `slot*` images in make_mod.py boot a 443rd encounter that way.

Still open: what `u16[something + 0xA4]` is a field of, and what
`func_08036350` does to the progress byte at 0x02001F69, which is the other
road into this table.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

B = 0x08000000
TABLE = 0x08563A70
REC = 12
COUNT = 257
BLOCK = 225           # the record the literal 0x085644FC lands on
BLOCK_END = 256
LITERAL = 0x085644FC
ID_RAM = 0x02002170
OVERRIDE_RAM = 0x02002172


def record(rom, i):
    o = TABLE - B + i * REC
    r = rom[o:o + REC]
    return {'index': i, 'addr': TABLE + i * REC, 'f0': r[0], 'f1': r[1],
            'enc': struct.unpack_from('<H', r, 2)[0],
            'enc2': struct.unpack_from('<H', r, 4)[0],
            'f6': struct.unpack_from('<H', r, 6)[0],
            'kind': struct.unpack_from('<H', r, 8)[0],
            'f10': struct.unpack_from('<H', r, 10)[0]}


def records(rom):
    return [record(rom, i) for i in range(COUNT)]


def block(rom):
    """The 31 records the code reaches through 0x085644FC."""
    return [record(rom, i) for i in range(BLOCK, BLOCK_END)]


def tiling(blk):
    """The block's two id fields, and whether they tile a range exactly."""
    ids = [r['enc'] for r in blk] + [r['enc2'] for r in blk if r['enc2']]
    lo, hi = min(ids), max(ids)
    full = set(range(lo, hi + 1))
    return {'ids': len(ids), 'distinct': len(set(ids)), 'lo': lo, 'hi': hi,
            'span': len(full), 'missing': sorted(full - set(ids)),
            'duplicated': sorted(v for v in set(ids) if ids.count(v) > 1)}


def unit_counts(blk, encounters):
    """Unit counts behind each half, and the job of the +2 unit."""
    by = {e['index']: e for e in encounters if 'index' in e}

    def counts(ids):
        return sorted(len(by[i]['units']) for i in ids
                      if i in by and 'units' in by[i])
    first = [r['enc'] for r in blk]
    second = [r['enc2'] for r in blk if r['enc2']]
    jobs = {by[i]['units'][0]['job_id'] for i in first
            if i in by and by[i].get('units')}
    levels = {by[i]['units'][0]['level'] for i in first
              if i in by and by[i].get('units')}
    return {'first': counts(first), 'second': counts(second),
            'first_jobs': sorted(jobs), 'first_levels': sorted(levels)}


def main(argv):
    rom = open(argv[1], 'rb').read()
    recs = records(rom)
    blk = block(rom)
    print('table 0x%08X: %d records of %d bytes' % (TABLE, COUNT, REC))
    print('the code\'s literal 0x%08X is record %d of it, not a table base'
          % (LITERAL, (LITERAL - TABLE) // REC))
    t = tiling(blk)
    print('\nrecords %d..%d, their two id fields:' % (BLOCK, BLOCK_END - 1))
    print('  %d ids, %d distinct, range %d..%d (%d values)'
          % (t['ids'], t['distinct'], t['lo'], t['hi'], t['span']))
    print('  missing from the range: %s' % (t['missing'] or 'none'))
    print('  duplicated: %s' % (t['duplicated'] or 'none'))

    enc_path = 'assets/encounters/encounters.json'
    if os.path.exists(enc_path):
        u = unit_counts(blk, json.load(open(enc_path)))
        print('\nwhat the two halves point at:')
        print('  +2: %d encounters, unit counts %s, jobs %s, levels %s'
              % (len(u['first']), sorted(set(u['first'])), u['first_jobs'],
                 u['first_levels']))
        print('  +4: %d encounters, unit counts %s'
              % (len(u['second']), sorted(set(u['second']))))
    else:
        print('\n(run extract_all first for the unit-count check)')

    kinds = {}
    for r in recs:
        kinds[r['kind']] = kinds.get(r['kind'], 0) + 1
    print('\n+8 over the whole table: %s'
          % ', '.join('%d x%d' % kv for kv in sorted(kinds.items())))
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv))
