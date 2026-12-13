#!/usr/bin/env python3
"""Render each battle map's BG tilemap with its real palettes.

BG entry: bits 0-9 tile index, bit 10 hflip, bit 11 vflip, bits 12-15 palette.

**Layer 1 is the ground, layer 0 the props, so layer 1 is drawn first.**  The
map's base art - house, snow, border - is layer 1, while layer 0 carries the
trees, the snowman, the snow mounds, the fences and the scarecrow.  Drawing
them the other way round lets layer 1's opaque ground cover almost every prop;
only the ones that happen to sit where layer 1 is empty survive, which is what
an earlier version of this file did.

**Colour index 0 is transparent in every palette, on both layers**, as it is
on the hardware.  Treating it as opaque on the lower layer paints a magenta
fringe along the map border, because palette 3's colour 0 really is
(248, 0, 248) in the ROM.

Tiles past the end of the tileset are animation tiles we do not load yet;
they are drawn MAGENTA so they stay visible rather than silently wrong.  A
5-bit channel scales to at most 248, so a real palette colour can never be
exactly (255, 0, 255) - the marker is distinguishable, if only just.
"""
import json, os, struct, sys
sys.path.insert(0, 'tools')
from lz77 import lz77
from ffta_lzss import decompress
from png import write_png
from bglayer import layer_buffer, TOFF, REC, COUNT, TABLE

rom = open(sys.argv[1], 'rb').read()
os.makedirs('assets/maps', exist_ok=True)
MAGENTA = (255, 0, 255)


def tile_pixels(tiles, t):
    """64 palette indices for tile t, row-major."""
    px = []
    o = t * 32
    for y in range(8):
        for x in range(0, 8, 2):
            b = tiles[o + y * 4 + x // 2]
            px.append(b & 0xF)
            px.append(b >> 4)
    return px


summary = []
for i in range(COUNT):
    o = TOFF + i * REC
    trel, prel = struct.unpack_from('<I', rom, o)[0], struct.unpack_from('<I', rom, o + 0x0C)[0]
    raw = struct.unpack_from('<I', rom, TOFF + trel)[0]
    typ, outer = raw & 0xFF, raw >> 8
    # type 0x22 loads the tileset at a non-zero VRAM offset, so BG tile
    # indices are shifted by dest/32 tiles
    tile_base = (outer & 0xFFFF) // 32 if typ == 0x22 else 0
    tiles, _ = decompress(rom, TOFF + trel + (8 if typ == 0x22 else 4))

    # animation tiles are DMA'd raw to VRAM 0x06000020 = charblock tile 1,
    # so BG indices 1..n_anim address them, below the map tileset's base
    a_off, a_src = struct.unpack_from('<2I', rom, o + 0x14)
    if a_off:
        n_anim = struct.unpack_from('<H', rom, TOFF + a_off)[0] // 32
        anim = rom[TOFF + a_src: TOFF + a_src + n_anim * 32]
    else:
        n_anim, anim = 0, b''
    pal = (lz77(rom, TOFF + prel)[0] if rom[TOFF + prel] == 0x10
           else rom[TOFF + prel + 4: TOFF + prel + 4 + (struct.unpack_from('<I', rom, TOFF + prel)[0] >> 8)])
    colors = [(((v) & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3)
              for v, in struct.iter_unpack('<H', pal)]
    nt = len(tiles) // 32
    cache = {}

    buf = layer_buffer(rom, i)
    ent = struct.unpack_from('<8192H', buf, 0)

    # bounding box over both layers
    occ = [k % 4096 for k, e in enumerate(ent) if e]
    if not occ:
        continue
    x0 = min(k % 64 for k in occ); x1 = max(k % 64 for k in occ)
    y0 = min(k // 64 for k in occ); y1 = max(k // 64 for k in occ)
    W, H = (x1 - x0 + 1) * 8, (y1 - y0 + 1) * 8
    canvas = [[0] * (W * 3) for _ in range(H)]

    for layer in (1, 0):        # ground first, props over it
        for k in range(4096):
            e = ent[layer * 4096 + k]
            if not e:
                continue
            gx, gy = k % 64, k // 64
            if not (x0 <= gx <= x1 and y0 <= gy <= y1):
                continue
            raw_t = e & 0x3FF
            t = raw_t - tile_base
            hf, vf, pi = (e >> 10) & 1, (e >> 11) & 1, e >> 12
            if 1 <= raw_t <= n_anim and t < 0:
                key = ('a', raw_t)
                if key not in cache:
                    cache[key] = tile_pixels(anim, raw_t - 1)
                px = cache[key]
            elif t < 0 or t >= nt:
                px = None
            else:
                if t not in cache:
                    cache[t] = tile_pixels(tiles, t)
                px = cache[t]
            bx, by = (gx - x0) * 8, (gy - y0) * 8
            for yy in range(8):
                sy = 7 - yy if vf else yy
                row = canvas[by + yy]
                for xx in range(8):
                    sx = 7 - xx if hf else xx
                    if px is None:
                        c = MAGENTA
                    else:
                        v = px[sy * 8 + sx]
                        if v == 0:
                            continue
                        ci = pi * 16 + v
                        c = colors[ci] if ci < len(colors) else MAGENTA
                    row[(bx + xx) * 3:(bx + xx) * 3 + 3] = c

    write_png(f'assets/maps/map{i:03d}.png', W, H, canvas)
    summary.append({'map': i, 'w': W, 'h': H, 'grid': [x0, y0, x1, y1],
                    'tiles': nt, 'tile_base': tile_base,
                    'tile_type': f'0x{typ:02X}', 'anim_tiles': n_anim})

json.dump(summary, open('assets/maps/index.json', 'w'), indent=1)
print(f"rendered {len(summary)} maps -> assets/maps/")
print(f"sizes: min {min(s['w']*s['h'] for s in summary)} px, "
      f"max {max(s['w']*s['h'] for s in summary)} px")
