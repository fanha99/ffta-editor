#!/usr/bin/env python3
"""Render a map's tile graphics using its own palette.

tiles_offset -> FFTA codec (type 0x20/0x22), 4bpp 8x8 tiles
palette_offset -> BIOS LZ77, BGR555
"""
import os, struct, sys
from ffta.core.ffta_lzss import decompress
from ffta.core.lz77 import lz77
from ffta.core.png import write_png

ROM = open(sys.argv[1], 'rb').read()
BASE, TABLE, REC = 0x08000000, 0x08569104, 0x58
TOFF = TABLE - BASE
OUT = 'assets/tiles'
os.makedirs(OUT, exist_ok=True)

def bgr555(v):
    return ((v & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3)

pal_ok = pal_fail = 0
rendered = []
for i in (0, 2, 6, 20, 60, 120):
    o = TOFF + i * REC
    rel, pal_rel = struct.unpack_from('<I', ROM, o)[0], struct.unpack_from('<I', ROM, o + 0x0C)[0]
    typ = ROM[TOFF + rel]
    tiles, _ = decompress(ROM, TOFF + rel + (8 if typ == 0x22 else 4))

    try:
        pdata, pconsumed = lz77(ROM, TOFF + pal_rel)
        pal_ok += 1
    except Exception as e:
        pal_fail += 1
        print(f"  map[{i}] palette not LZ77 at 0x{TABLE+pal_rel:08X}: {e}")
        continue
    colors = [bgr555(v) for v, in struct.iter_unpack('<H', pdata)]
    npal = len(colors) // 16

    ntiles = len(tiles) // 32
    cols = 32
    rows_t = (ntiles + cols - 1) // cols
    W, H = cols * 8, rows_t * 8
    canvas = [[0] * (W * 3) for _ in range(H)]
    for t in range(ntiles):
        tx, ty = (t % cols) * 8, (t // cols) * 8
        for py in range(8):
            for px in range(0, 8, 2):
                b = tiles[t * 32 + py * 4 + px // 2]
                for k, idx in enumerate((b & 0xF, b >> 4)):
                    c = colors[idx] if idx < len(colors) else (255, 0, 255)
                    off = (tx + px + k) * 3
                    canvas[ty + py][off:off+3] = c
    name = f"{OUT}/map{i:03d}_tiles.png"
    write_png(name, W, H, canvas)
    rendered.append((i, ntiles, npal, len(pdata), W, H, name))

print(f"palettes decoded as BIOS LZ77: ok={pal_ok} fail={pal_fail}\n")
for i, ntiles, npal, psz, W, H, name in rendered:
    print(f"  map[{i:3d}]  {ntiles:5d} tiles @4bpp   palette {psz:4d} B = {npal} x 16 colors"
          f"   -> {W}x{H}  {name}")
