#!/usr/bin/env python3
"""What actually sits at fftadecomp's asset segments, and where real LZ77 streams live."""
import json, sys
from collections import Counter
sys.path.insert(0, 'tools')
from lz77 import lz77  # noqa  -- reuse decoder

rom = open(sys.argv[1], 'rb').read()
segs = json.load(open(sys.argv[2]))['segments']
BASE = 0x08000000

print("=== first 16 bytes at each asset segment (first 10) ===")
n = 0
for s in segs:
    if s['name'] not in ('asset_compressed', 'asset_gfx'):
        continue
    off = int(s['rom_start'], 16) - BASE
    print(f"  {s['rom_start']} {s['name']:16s} size {s['size']:7d}  {rom[off:off+16].hex(' ')}")
    n += 1
    if n >= 10:
        break

print("\n=== header-byte histogram at asset segment starts ===")
h = Counter(rom[int(s['rom_start'], 16) - BASE]
            for s in segs if s['name'] in ('asset_compressed', 'asset_gfx'))
print("  ", h.most_common(10))

print("\n=== full-ROM scan for valid BIOS LZ77 streams (4-byte aligned) ===")
hits = []
for off in range(0, len(rom) - 8, 4):
    if rom[off] != 0x10:
        continue
    size = rom[off+1] | rom[off+2] << 8 | rom[off+3] << 16
    if not (64 <= size <= 0x20000):
        continue
    try:
        data, consumed = lz77(rom, off)
    except Exception:
        continue
    if consumed > 16 and len(data) == size:
        hits.append((off, consumed, size))
print(f"  valid LZ77 streams found: {len(hits)}")
if hits:
    tot_packed = sum(c for _, c, _ in hits)
    tot_out = sum(s for _, _, s in hits)
    print(f"  packed total {tot_packed:,} B -> decompressed {tot_out:,} B  (x{tot_out/tot_packed:.2f})")
    print(f"  address range: 0x{hits[0][0]+BASE:08X} .. 0x{hits[-1][0]+BASE:08X}")
    print("  first 8:")
    for off, consumed, size in hits[:8]:
        print(f"    0x{off+BASE:08X}  {consumed:6d} -> {size:7d} B  = {size/32:7.1f} tiles@4bpp")
    # where do they cluster, per 1 MiB
    buckets = Counter((off >> 20) for off, _, _ in hits)
    print("  per-MiB distribution:", sorted(buckets.items()))
