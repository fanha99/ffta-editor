#!/usr/bin/env python3
"""Decode FFTA's 16x16 gameplay terrain grid for every battle map.

Chain, read out of the ROM's own loader:
  MapRecord.unknown_10 -> stream
    type 0x10  : BIOS LZ77 straight into the 512-byte grid
    type 0x01  : 24-bit record id at +1; follow THAT record's +0x10 and restart
                 (0xFFFFFF = clear the grid instead)
    type 0x11  : same indirection, then BIOS LZ77 from +4 into a scratch buffer
    otherwise  : 0x80 words (512 bytes) of raw grid at +4
  the scratch buffer is then scattered into the grid by func_0801F098:
    repeat { u16 offset; u16 count; count/2 x u16 } until the next offset is 0
  grid = 16 x 16 cells of { u8 value (height); u8 unknown_01 }
"""
import struct, sys
from collections import Counter
sys.path.insert(0, 'tools')
from lz77 import lz77

BASE, TABLE, REC, COUNT = 0x08000000, 0x08569104, 0x58, 162
TOFF = TABLE - BASE
GRID = 512          # 16 * 16 * 2


def scatter(stream):
    """func_0801F098 with lookup == NULL."""
    grid = bytearray(GRID)
    p = 0
    while True:
        offset = stream[p] | stream[p+1] << 8
        count = stream[p+2] | stream[p+3] << 8
        p += 4
        for k in range(count // 2):
            d = offset + k * 2
            if d + 2 <= GRID:
                grid[d:d+2] = stream[p:p+2]
            p += 2
        if p + 2 > len(stream) or not (stream[p] | stream[p+1]):
            break
    return bytes(grid)


def grid_of(rom, index, depth=0):
    if depth > 8:
        raise ValueError("indirection loop")
    rel = struct.unpack_from('<I', rom, TOFF + index * REC + 0x10)[0]
    o = TOFF + rel
    t = rom[o]
    if t == 0x10:
        data, _ = lz77(rom, o)
        return (data + bytes(GRID))[:GRID]
    if t in (0x01, 0x11):
        ident = rom[o+1] | rom[o+2] << 8 | rom[o+3] << 16
        base = bytes(GRID) if ident == 0xFFFFFF else grid_of(rom, ident, depth + 1)
        if t == 0x01:
            return base
        scratch, _ = lz77(rom, o + 4)
        patch = scatter(scratch)
        # the scatter writes over the inherited grid
        return bytes(b if p == 0 else p for b, p in zip(base, patch)) if ident != 0xFFFFFF else patch
    return rom[o+4:o+4+GRID]


def main():
    rom = open(sys.argv[1], 'rb').read()
    ok = 0
    heights = Counter()
    extents = []
    for i in range(COUNT):
        try:
            g = grid_of(rom, i)
        except Exception as e:
            print(f"  map[{i}] FAILED: {e}")
            continue
        ok += 1
        cells = [(g[k*2], g[k*2+1]) for k in range(256)]
        used = [(k % 16, k // 16, v) for k, (v, _) in enumerate(cells) if v]
        for _, _, v in used:
            heights[v] += 1
        if used:
            xs = [x for x, _, _ in used]; ys = [y for _, y, _ in used]
            extents.append((i, len(used), min(xs), max(xs), min(ys), max(ys),
                            min(v for _, _, v in used), max(v for _, _, v in used)))
    print(f"terrain grids decoded: {ok}/{COUNT}\n")
    print(f"height-value histogram (nonzero cells): "
          f"{dict(sorted(heights.items())[:14])}{' ...' if len(heights) > 14 else ''}")
    print(f"distinct height values: {len(heights)}   max: {max(heights)}\n")
    print("=== per-map occupancy (first 12) ===")
    print("   map  cells  x-range  y-range  height")
    for i, n, x0, x1, y0, y1, h0, h1 in extents[:12]:
        print(f"  {i:4d}  {n:4d}/256  {x0:2d}..{x1:2d}    {y0:2d}..{y1:2d}    {h0:2d}..{h1:2d}")

    print("\n=== map[2] height map (., 1-9 = height; blank = empty) ===")
    g = grid_of(rom, 2)
    for y in range(16):
        row = ''
        for x in range(16):
            v = g[(y * 16 + x) * 2]
            row += ' ' if v == 0 else (str(v) if v < 10 else chr(ord('a') + v - 10))
        print('   ' + row)


if __name__ == '__main__':
    main()
