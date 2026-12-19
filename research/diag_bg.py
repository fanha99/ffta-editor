#!/usr/bin/env python3
"""Where do the out-of-range BG entries come from?"""
import struct, sys
from collections import Counter
from ffta.core.lz77 import lz77
from ffta.core.ffta_lzss import decompress
from ffta.field.bglayer import layer_buffer, TOFF, REC, COUNT, TABLE

rom = open(sys.argv[1], 'rb').read()
per_map = Counter()
excess = Counter()
by_region = Counter()
pal_excess = Counter()
tot = 0
for i in range(COUNT):
    o = TOFF + i * REC
    trel, prel = struct.unpack_from('<I', rom, o)[0], struct.unpack_from('<I', rom, o+0x0C)[0]
    typ = rom[TOFF + trel]
    nt = len(decompress(rom, TOFF + trel + (8 if typ == 0x22 else 4))[0]) // 32
    npal = (len(lz77(rom, TOFF + prel)[0]) if rom[TOFF+prel] == 0x10
            else struct.unpack_from('<I', rom, TOFF+prel)[0] >> 8) // 32
    buf = layer_buffer(rom, i)
    ent = struct.unpack_from('<8192H', buf, 0)
    bad = 0
    for k, e in enumerate(ent):
        if not e:
            continue
        tot += 1
        t = e & 0x3FF
        if t >= nt:
            bad += 1
            excess[t - nt] += 1
            by_region['layer1' if k >= 4096 else 'layer0'] += 1
        if (e >> 12) >= npal:
            pal_excess[e >> 12] += 1
    if bad:
        per_map[i] = (bad, nt)

print(f"maps with any out-of-range tile index: {len(per_map)}/{COUNT}")
worst = sorted(per_map.items(), key=lambda kv: -kv[1][0])[:8]
print("worst maps (bad entries, tileset size):", [(m, b, n) for m, (b, n) in worst])
print(f"\nout-of-range amount above tileset size (index - ntiles), top 12:")
print("  ", excess.most_common(12))
print(f"  max overshoot: {max(excess)}")
print(f"\nwhich half of the buffer: {dict(by_region)}")
print(f"\npalette indices used when out of range: {sorted(pal_excess.items())[:12]}")
