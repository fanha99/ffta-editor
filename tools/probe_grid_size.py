#!/usr/bin/env python3
"""How big is the grid really?  Measure the scatter stream's reach."""
import struct, sys
from collections import Counter
sys.path.insert(0, 'tools')
from lz77 import lz77

BASE, TABLE, REC, COUNT = 0x08000000, 0x08569104, 0x58, 162
TOFF = TABLE - BASE
rom = open(sys.argv[1], 'rb').read()

reach = Counter()
offsets_seen = Counter()
chunks = Counter()
for i in range(COUNT):
    rel = struct.unpack_from('<I', rom, TOFF + i * REC + 0x10)[0]
    o = TOFF + rel
    if rom[o] != 0x11:
        continue
    stream, _ = lz77(rom, o + 4)
    p = 0
    hi = 0
    n = 0
    while True:
        offset = stream[p] | stream[p+1] << 8
        count = stream[p+2] | stream[p+3] << 8
        p += 4 + (count // 2) * 2
        hi = max(hi, offset + count)
        n += 1
        offsets_seen[offset] += 1
        if p + 2 > len(stream) or not (stream[p] | stream[p+1]):
            break
    reach[hi] += 1
    chunks[n] += 1

print("max byte reached by the scatter, per map:")
for k, v in sorted(reach.items()):
    print(f"   {k:6d} bytes  ({k//2:4d} cells)   x{v}")
print(f"\nchunks per map: {dict(sorted(chunks.items()))}")
print(f"\nmost common chunk start offsets: {offsets_seen.most_common(12)}")
deltas = sorted(offsets_seen)
print(f"distinct offsets: {len(deltas)}  min {deltas[0]}  max {deltas[-1]}")
gaps = Counter(b - a for a, b in zip(deltas, deltas[1:]))
print(f"gaps between consecutive distinct offsets: {gaps.most_common(8)}")
