#!/usr/bin/env python3
"""Find every string-pointer table in the ROM.

A table is a run of 4-byte-aligned, monotonically increasing ROM pointers whose
targets decode as clean FFTA text.
"""
import array, re, struct, sys
sys.path.insert(0, 'tools')
from text import decode

B = 0x08000000
rom = open(sys.argv[1], 'rb').read()
words = array.array('I')
words.frombytes(rom[:len(rom) // 4 * 4])
if sys.byteorder == 'big':
    words.byteswap()

CLEAN = re.compile(r'^[A-Za-z0-9 \'\-,.!?&/:()]+$')
MINRUN = 16

# stage 1: runs of increasing in-ROM pointers
cands = []
i = 0
n = len(words)
while i < n:
    v = words[i]
    if not (B <= v < B + len(rom)):
        i += 1
        continue
    j = i + 1
    prev = v
    while j < n:
        w = words[j]
        if not (B <= w < B + len(rom)) or w < prev or w - prev > 4096:
            break
        prev = w
        j += 1
    if j - i >= MINRUN:
        cands.append((i * 4 + B, j - i))
        i = j
    else:
        i += 1

print(f"stage 1: {len(cands)} candidate pointer runs of >= {MINRUN} entries")

# stage 2: do the targets decode as text?
hits = []
for addr, count in cands:
    sample = [words[(addr - B) // 4 + k] for k in range(min(count, 24))]
    good = 0
    for p in sample:
        try:
            s = decode(rom, p, limit=200)
        except Exception:
            continue
        if s and len(s) >= 2 and CLEAN.match(s):
            good += 1
    if good >= max(4, len(sample) * 3 // 4):
        hits.append((addr, count, good / len(sample)))

print(f"stage 2: {len(hits)} tables whose targets decode as text\n")
tot = 0
for addr, count, frac in sorted(hits, key=lambda h: -h[1]):
    tot += count
    first = decode(rom, words[(addr - B) // 4], limit=60)
    second = decode(rom, words[(addr - B) // 4 + 1], limit=60)
    print(f"  0x{addr:08X}  {count:5d} strings  {frac*100:3.0f}% clean   "
          f"{first[:28]!r} / {second[:28]!r}")
print(f"\ntotal strings reachable: {tot:,}")
