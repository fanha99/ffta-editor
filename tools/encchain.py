#!/usr/bin/env python3
"""How the game names an encounter: the 12-byte records at 0x08563A70 and the
block of them reached through 0x085644FC.

    python tools/encchain.py <rom>

Record layout and the chain: docs/formats/battles.md ("Battle records").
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
