#!/usr/bin/env python3
"""Decode the three per-map streams: the tile arrangement at +0x04, the
clipping data at +0x08, and the terrain grid at +0x10 (16x16 gameplay cells).

Stream dispatch, from func_0801F1A8:
  src[0] == 0x10  -> BIOS LZ77 straight into the destination
  src[0] == 0x01  -> indirect: 24-bit record id in src[1..3]; follow that
                     record's +4 offset and restart (0xFFFFFF = fill instead)
  src[0] == 0x11  -> same indirection, then LZ77 from src+4 into a scratch
  otherwise       -> raw bytes at src+4
"""
import struct, sys
from collections import Counter
sys.path.insert(0, 'tools')
from lz77 import lz77

ROM = open(sys.argv[1], 'rb').read()
BASE, TABLE, REC, COUNT = 0x08000000, 0x08569104, 0x58, 162
TOFF = TABLE - BASE
FIELD = {'arrangement': 0x04, 'clipping': 0x08, 'terrain': 0x10}

def rec_u32(i, off):
    return struct.unpack_from('<I', ROM, TOFF + i * REC + off)[0]

def resolve(rel, depth=0):
    """Follow indirection; return (type, payload_bytes or None, final_rel)."""
    if depth > 8:
        raise ValueError("indirection loop")
    o = TOFF + rel
    t = ROM[o]
    if t == 0x10:
        data, _ = lz77(ROM, o)
        return t, data, rel
    if t in (0x01, 0x11):
        ident = ROM[o+1] | ROM[o+2] << 8 | ROM[o+3] << 16
        if ident != 0xFFFFFF:
            nxt = struct.unpack_from('<I', ROM, TOFF + ident * REC + 0x04)[0]
            return resolve(nxt, depth + 1)
        if t == 0x11:
            data, _ = lz77(ROM, o + 4)
            return t, data, rel
        return t, None, rel          # fill
    return t, None, rel              # raw / unknown

for field, off in FIELD.items():
    types = Counter()
    sizes = Counter()
    errs = Counter()
    for i in range(COUNT):
        rel = rec_u32(i, off)
        if rel == 0:
            types['(zero)'] += 1
            continue
        try:
            t, data, _ = resolve(rel)
            types[f'0x{t:02X}'] += 1
            if data is not None:
                sizes[len(data)] += 1
        except Exception as e:
            errs[str(e)[:40]] += 1
    print(f"{field}:  types {dict(types)}")
    print(f"           decoded sizes {dict(sorted(sizes.items()))}")
    if errs:
        print(f"           errors {dict(errs)}")
    print()
