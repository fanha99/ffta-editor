#!/usr/bin/env python3
"""Export every battle map: terrain grid, tileset PNG, palettes, plus a
full inventory of the ROM's BIOS-LZ77 blobs."""
import json, os, struct, sys
from collections import Counter
sys.path.insert(0, 'tools')
from ffta_lzss import decompress
from lz77 import lz77
from png import write_png
from terrain import grid_of

BASE, TABLE, REC, COUNT = 0x08000000, 0x08569104, 0x58, 162
TOFF = TABLE - BASE
rom = open(sys.argv[1], 'rb').read()
for d in ('assets/terrain', 'assets/tiles', 'assets/palettes', 'assets/blobs'):
    os.makedirs(d, exist_ok=True)

bgr = lambda v: (((v) & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3)


def load_palette(rom, off):
    """0x10 = BIOS LZ77; 0x00 = stored, 24-bit length then raw bytes."""
    if rom[off] == 0x10:
        return lz77(rom, off)[0]
    size = struct.unpack_from('<I', rom, off)[0] >> 8
    return rom[off + 4:off + 4 + size]

flags = Counter()
manifest = []
for i in range(COUNT):
    o = TOFF + i * REC
    f = struct.unpack_from('<8I', rom, o)
    tiles_rel, pal_rel = f[0], f[3]

    g = grid_of(rom, i)
    cells = [{'x': k % 16, 'y': k // 16, 'height': g[k*2], 'flags': g[k*2+1]}
             for k in range(256) if g[k*2]]
    for c in cells:
        flags[c['flags']] += 1
    json.dump({'map': i, 'width': 16, 'height': 16, 'cells': cells},
              open(f'assets/terrain/map{i:03d}.json', 'w'), indent=1)

    typ = rom[TOFF + tiles_rel]
    tiles, _ = decompress(rom, TOFF + tiles_rel + (8 if typ == 0x22 else 4))
    pal = load_palette(rom, TOFF + pal_rel)
    colors = [bgr(v) for v, in struct.iter_unpack('<H', pal)]
    json.dump({'map': i, 'palettes': len(colors) // 16,
               'colors': [list(c) for c in colors]},
              open(f'assets/palettes/map{i:03d}.json', 'w'))

    nt, cols = len(tiles) // 32, 32
    W, H = cols * 8, ((nt + cols - 1) // cols) * 8
    canvas = [[0] * (W * 3) for _ in range(H)]
    for t in range(nt):
        tx, ty = (t % cols) * 8, (t // cols) * 8
        for py in range(8):
            for px in range(0, 8, 2):
                b = tiles[t*32 + py*4 + px//2]
                for k, idx in enumerate((b & 0xF, b >> 4)):
                    c = colors[idx] if idx < len(colors) else (255, 0, 255)
                    canvas[ty+py][(tx+px+k)*3:(tx+px+k)*3+3] = c
    write_png(f'assets/tiles/map{i:03d}_tiles.png', W, H, canvas)

    manifest.append({'map': i, 'cells_used': len(cells),
                     'tiles': nt, 'tile_type': f'0x{typ:02X}',
                     'tiles_addr': f'0x{TABLE+tiles_rel:08X}',
                     'palettes': len(colors)//16,
                     'palette_addr': f'0x{TABLE+pal_rel:08X}'})

print(f"exported {len(manifest)} maps")
print(f"  terrain JSON  -> assets/terrain/")
print(f"  tileset PNG   -> assets/tiles/")
print(f"  palettes JSON -> assets/palettes/")
print(f"\ncell second-byte (flags) histogram: {dict(sorted(flags.items())[:16])}")
print(f"  distinct values: {len(flags)}")

# inventory every BIOS LZ77 blob in the ROM
blobs = []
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
        blobs.append({'addr': f'0x{off+BASE:08X}', 'packed': consumed, 'size': size})
        open(f'assets/blobs/{off+BASE:08X}.bin', 'wb').write(data)
json.dump(blobs, open('assets/blobs/index.json', 'w'), indent=1)
json.dump(manifest, open('assets/manifest.json', 'w'), indent=1)
print(f"\nLZ77 blobs extracted: {len(blobs)} -> assets/blobs/")
print(f"manifest -> assets/manifest.json")
