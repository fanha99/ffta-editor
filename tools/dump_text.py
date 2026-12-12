#!/usr/bin/env python3
"""Dump every known string table, and hunt for dialogue inside the LZ77 blobs."""
import json, os, re, sys
sys.path.insert(0, 'tools')
from text import decode, pointer_table

B = 0x08000000
rom = open(sys.argv[1], 'rb').read()
os.makedirs('assets/text', exist_ok=True)
CLEAN = re.compile(r'^[A-Za-z0-9 \'\-,.!?&/:()]+$')

TABLES = [
    ('ui',            0x085567F0),
    ('units',         0x08526680),
    ('names',         0x085680DC),
    ('missions',      0x0855A64C),
    ('clans',         0x08565F14),
    ('internal_ids',  0x085516D0),
    ('misc_092',      0x08557E98),
    ('symbols',       0x085668B0),
    ('misc_052',      0x08569034),
]
index = []
grand = clean_n = 0
for name, addr in TABLES:
    ptrs = pointer_table(rom, addr)
    strs = [decode(rom, p) for p in ptrs]
    grand += len(strs)
    clean_n += sum(1 for s in strs if CLEAN.match(s))
    json.dump({'table': f'0x{addr:08X}', 'count': len(strs), 'strings': strs},
              open(f'assets/text/{name}.json', 'w'), indent=1)
    index.append({'name': name, 'table': f'0x{addr:08X}', 'count': len(strs)})
    print(f"  {name:14s} {len(strs):4d} -> assets/text/{name}.json")
json.dump(index, open('assets/text/index.json', 'w'), indent=1)
print(f"\n{grand:,} strings, {clean_n:,} fully clean ({100*clean_n/grand:.1f}%)")

# dialogue hunt: does any extracted LZ77 blob look like FFTA text?
print("\n=== scanning the 783 LZ77 blobs for text ===")
import glob
found = []
for path in sorted(glob.glob('assets/blobs/*.bin')):
    data = open(path, 'rb').read()
    if len(data) < 32:
        continue
    # a text blob is dominated by the 0x80 escape
    n80 = data.count(0x80)
    if n80 * 2 > len(data) * 0.5:
        s = decode(data + b'\0', B, limit=60)
        found.append((os.path.basename(path), len(data), n80, s[:50]))
print(f"blobs that look like text: {len(found)}")
for f in found[:10]:
    print(f"   {f[0]}  {f[1]:6d} B  0x80 x{f[2]:5d}   {f[3]!r}")
