#!/usr/bin/env python3
"""Character portraits: the archive at 0x083E105C, rendered to PNG.

How this was found, in the order it happened, is in docs/formats.md under
"Character portraits". In short: func_080CB8B4(dest, index) is

    func_080071A8(0x083E105C, index)   ->  entry pointer
    func_0800543C(dest, entry)         ->  decompress

so the archive is an offset archive (tools/arcfmt.py) whose 103 entries are
bare streams of the func_0800543C codec - no ResourceHeader, just the
big-endian length the codec reads for itself. Every one of the 103 decodes,
and every decoded length is a multiple of 64, which is one 8bpp tile.

The pixels are 8bpp GBA tiles, four tiles to a row, so 32 px wide and as tall
as the entry is long. Nothing in the ROM states the width; it is what makes
the image come out, and at any other width the portrait is sliced.

Palette indices run 0x61..0x90 across all 103 entries - 48 colours - and a
character's palette index comes from the same record as its portrait index:

    0x085273D8, 14-byte records, +0x0B portrait, +0x0C and +0x0D palette
    (func_080CB808 and func_080CB7C0)

Colour is NOT settled. The palettes are 'A7' entries, picked from one of three
archives by a config byte (func_080CB8D4), and func_08005318 hands each entry
to func_080051C4 along with a pointer just past the archive, so they share a
codebook sitting there. That codec is not written. Reading an entry as 48 bare
BGR555 colours is right often enough to be tempting - portraits 0, 67, 70 and
89 come out clean - but on others the hair is right and the face is not, so
the read is wrong in a way that is easy to miss. Hence two files per portrait:

    portraitNNN.png      greyscale, from the indices themselves - always right
    portraitNNN_rgb.png  the bare-colour read - only for the 48 portraits a
                         character record names, and NOT verified

Writing func_080051C4 is what would make _rgb.png trustworthy.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arcfmt import BASE, A7Archive, OffsetArchive
from ffta_lzss import decompress
from png import write_png

PORTRAITS = 0x083E105C
CHARS = 0x085273D8
CHAR_REC = 14
PAL_ARCHIVES = {1: 0x083D965C, 2: 0x083DD360, 0: 0x083D5A1C}
PAL_BASE = 0x61          # palette index of colour 0
TILE_COLS = 4            # 32 px wide
OUT = 'assets/portraits'


def portrait_tiles(rom, arc, i):
    """One entry: (tile bytes, tile count). 8bpp, 64 bytes a tile."""
    data, packed = decompress(rom, arc.entry_offset(i))
    return data, len(data) // 64, packed


def render(tiles, ntiles, palette, cols=TILE_COLS, bg=(248, 248, 248)):
    rows = (ntiles + cols - 1) // cols
    w, h = cols * 8, rows * 8
    canvas = [[0] * (w * 3) for _ in range(h)]
    for y in range(h):
        row = canvas[y]
        for x in range(w):
            row[x * 3:x * 3 + 3] = bg
    for t in range(ntiles):
        tx, ty = (t % cols) * 8, (t // cols) * 8
        for py in range(8):
            row = canvas[ty + py]
            for px in range(8):
                v = tiles[t * 64 + py * 8 + px]
                if not v:
                    continue                      # index 0 is transparent
                if palette:
                    k = v - PAL_BASE
                    c = palette[k] if 0 <= k < len(palette) else (255, 0, 255)
                else:
                    g = max(0, min(255, (v - PAL_BASE) * 5))
                    c = (g, g, g)
                row[(tx + px) * 3:(tx + px) * 3 + 3] = c
    return w, h, canvas


def character_records(rom):
    """Characters that name a portrait, from the table func_080CB808 reads."""
    o = CHARS - BASE
    out = []
    for i in range(512):
        r = rom[o + i * CHAR_REC:o + i * CHAR_REC + CHAR_REC]
        if len(r) < CHAR_REC:
            break
        portrait, pal_a, pal_b = r[0x0B], r[0x0C], r[0x0D]
        ok = (portrait < 103 and pal_a < 165 and pal_b < 165
              and abs(pal_a - pal_b) < 40)
        out.append({'character': i, 'portrait': portrait,
                    'palette_a': pal_a, 'palette_b': pal_b} if ok else None)
    # The table is not the first thing at CHARS and it runs into filler at the
    # end, so take its longest unbroken run of plausible records.
    best = cur = []
    for r in out + [None]:
        if r is None:
            if len(cur) > len(best):
                best = cur
            cur = []
        else:
            cur.append(r)
    return best


def main():
    rom = open(sys.argv[1], 'rb').read()
    out_dir = sys.argv[2] if len(sys.argv) > 2 else OUT
    os.makedirs(out_dir, exist_ok=True)

    arc = OffsetArchive(rom, PORTRAITS)
    bad = arc.check()
    print('portrait archive @ 0x%08X: type %d, %d entries%s'
          % (PORTRAITS, arc.type, arc.count,
             '' if bad is None else '  REJECTED: ' + bad))
    if bad:
        return 1

    pals = {k: A7Archive(rom, a) for k, a in PAL_ARCHIVES.items()}
    for k, a in sorted(pals.items()):
        print('  palette archive %d @ 0x%08X: %d entries%s'
              % (k, a.addr, a.count, '' if a.check() is None else '  REJECTED'))
    plain = sum(1 for i in range(pals[1].count) if pals[1].colors(i))
    print('  palettes stored plainly: %d of %d (the rest need func_080051C4)'
          % (plain, pals[1].count))

    chars = character_records(rom)
    by_portrait = {}
    for c in chars:
        by_portrait.setdefault(c['portrait'], c)
    print('  character records: %d, naming %d distinct portraits'
          % (len(chars), len(by_portrait)))

    index = []
    decoded = coloured = empty = 0
    for i in range(arc.count):
        tiles, ntiles, packed = portrait_tiles(rom, arc, i)
        nz = [b for b in tiles if b]
        if not nz:
            empty += 1
        decoded += 1
        rec = by_portrait.get(i)
        pal = None
        pal_src = None
        if rec:
            pal = pals[1].colors(rec['palette_a'])
            if pal:
                pal_src = {'archive': '0x%08X' % pals[1].addr,
                           'entry': rec['palette_a'], 'storage': 'plain'}
            else:
                pal_src = {'archive': '0x%08X' % pals[1].addr,
                           'entry': rec['palette_a'], 'storage': 'coded'}
        name = 'portrait%03d.png' % i
        w, h, canvas = render(tiles, ntiles, None)
        write_png(os.path.join(out_dir, name), w, h, canvas)
        rgb_name = None
        if pal:
            coloured += 1
            rgb_name = 'portrait%03d_rgb.png' % i
            w2, h2, c2 = render(tiles, ntiles, pal)
            write_png(os.path.join(out_dir, rgb_name), w2, h2, c2)
        index.append({
            'index': i,
            'file': name,
            'addr': '0x%08X' % arc.entry_addr(i),
            'packed': packed,
            'size': len(tiles),
            'tiles': ntiles,
            'width': w,
            'height': h,
            'index_range': [min(nz), max(nz)] if nz else None,
            'colours': len(set(nz)) if nz else 0,
            'palette': pal_src,
            'rgb_file': rgb_name,
            'colour_verified': False,
        })

    json.dump(index, open(os.path.join(out_dir, 'index.json'), 'w'), indent=1)
    json.dump(chars, open(os.path.join(out_dir, 'characters.json'), 'w'), indent=1)

    sizes = [e['size'] for e in index]
    mult = sum(1 for s in sizes if s % 64 == 0)
    ranges = [e['index_range'] for e in index if e['index_range']]
    print()
    print('decoded %d of %d entries, %d of them empty' % (decoded, arc.count, empty))
    print('  decompressed total: %d B   sizes that are whole 8bpp tiles: %d/%d'
          % (sum(sizes), mult, len(sizes)))
    print('  palette index range over all portraits: 0x%02X..0x%02X'
          % (min(r[0] for r in ranges), max(r[1] for r in ranges)))
    print('  written to %s: %d greyscale PNG, %d unverified colour PNG'
          % (out_dir, decoded, coloured))
    print('  colour is a bare read of the palette entry; func_080051C4 is not')
    print('  written, so some _rgb.png have wrong colours in part')
    return 0


if __name__ == '__main__':
    sys.exit(main())
