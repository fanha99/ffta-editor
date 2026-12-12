#!/usr/bin/env python3
"""Decode every FFTA battle map tilemap out of the 0x08569104 archive."""
import struct, sys
from collections import Counter
sys.path.insert(0, 'tools')
from ffta_lzss import decompress

ROM = open(sys.argv[1], 'rb').read()
BASE, TABLE, REC = 0x08000000, 0x08569104, 0x58
TOFF = TABLE - BASE
COUNT = 162

ok = fail = 0
sizes = Counter()
errs = Counter()
rows = []
for i in range(COUNT):
    o = TOFF + i * REC
    rel = struct.unpack_from('<I', ROM, o)[0]            # tiles_offset
    pal = struct.unpack_from('<I', ROM, o + 0x0C)[0]     # palette_offset
    raw = struct.unpack_from('<I', ROM, TOFF + rel)[0]
    typ, outer = raw & 0xFF, raw >> 8
    # type 0x20 -> stream at header+4 ; 0x22 -> header+8, dest offset in low half
    start = TOFF + rel + (8 if typ == 0x22 else 4)
    dest = (outer & 0xFFFF) if typ == 0x22 else 0
    try:
        data, consumed = decompress(ROM, start)
        ok += 1
        sizes[len(data)] += 1
        rows.append((i, typ, dest, consumed, len(data), rel, pal))
    except Exception as e:
        fail += 1
        errs[str(e)[:48]] += 1

print(f"maps decoded: {ok}/{COUNT}   failed: {fail}")
if errs:
    print("  errors:", dict(errs))
print(f"\noutput size histogram: {dict(sizes)}")
print("  (a 64x64 u16 layer = 8,192 B; two layers = 16,384 B)")

print("\n=== first 10 maps ===")
for i, typ, dest, consumed, n, rel, pal in rows[:10]:
    print(f"  map[{i:3d}] type 0x{typ:02X} dest 0x{dest:04X}  "
          f"{consumed:6d} -> {n:6d} B (x{n/consumed:4.1f})  "
          f"tiles@0x{TABLE+rel:08X} pal@0x{TABLE+pal:08X}")

# prove the tilemap is really a 64x64 grid: non-fill bounding box per map
print("\n=== geometry check (bounding box of non-fill tiles, layer 0) ===")
for i, typ, dest, consumed, n, rel, pal in rows[:8]:
    data, _ = decompress(ROM, TOFF + rel + (8 if typ == 0x22 else 4))
    if n < 8192:
        print(f"  map[{i:3d}] too small ({n} B) - not a full grid"); continue
    layer = struct.unpack_from('<4096H', data, 0)
    fill = Counter(layer).most_common(1)[0][0]
    xs = [j & 63 for j, v in enumerate(layer) if v != fill]
    ys = [j >> 6 for j, v in enumerate(layer) if v != fill]
    if xs:
        print(f"  map[{i:3d}] fill=0x{fill:04X}  x {min(xs):2d}..{max(xs):2d}"
              f"  y {min(ys):2d}..{max(ys):2d}   used {len(xs):4d}/4096 tiles")
