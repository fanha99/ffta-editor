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

The pixels are 8bpp GBA tiles. Nothing in the ROM states how wide a portrait
is, and it is not the same for all of them: most are 4 tiles across, 32 px,
but a few are 8. Getting that wrong is quiet - portrait 58 at 4 tiles came out
as a face with blank bands through it, which reads as a palette fault rather
than a layout one.

So the width is measured, by `detect_width`. Halve an image's width and every
row of it is split in two, so the row below a given row stops being its
continuation, and the break lands exactly on the boundary between tile rows.
Scoring how often a pixel equals the pixel below it, across those boundaries
against inside a tile, separates 4 from 8 by a factor of two or more and needs
neither a palette nor any idea what the picture is.

An entry also holds more than the portrait. The picture is the first 32 tiles
at 4 across (32x64) or the first 64 at 8 across (64x64); what follows is a
loose set of face tiles, presumably the patches for a second expression, with
no layout of their own that we have found. They go to a separate file rather
than being tacked under the portrait, which is what made portrait 58 look
banded before. The width is scored on the portrait region alone for the same
reason - the tail dragged the measurement around.

Palette indices run 0x61..0x90 across all 103 entries - 48 colours - and a
character's palette index comes from the same record as its portrait index:

    0x085273D8, 14-byte records, +0x0B portrait, +0x0C and +0x0D palette
    (func_080CB808 and func_080CB7C0)

The palettes are 'A7' entries, picked from one of three archives by a config
byte (func_080CB8D4), and each is 48 BGR555 colours behind func_080051C4's
codec - see tools/arcfmt.py. All 165 entries of all three archives decode, and
every one yields exactly the 96 bytes the codebook asks for.

Reading an entry as bare colours instead, which is tempting because it works
on some, is wrong on 139 of the 165: that read agrees with the real one only
where the entry happens to be all literals.

Two files per portrait:

    portraitNNN.png      greyscale, straight from the indices
    portraitNNN_rgb.png  in colour, for the 48 portraits a character record
                         names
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


PORTRAIT_TILES = {4: 32, 8: 64}


def detect_width(tiles, ntiles, candidates=(4, 8)):
    """(width in tiles, {width: score}). See the module docstring."""
    scores = {}
    for cols in candidates:
        n = min(ntiles, PORTRAIT_TILES[cols])
        rows = (n + cols - 1) // cols
        w, h = cols * 8, rows * 8
        px = bytearray(w * h)
        for t in range(n):
            tx, ty = (t % cols) * 8, (t // cols) * 8
            for py in range(8):
                px[(ty + py) * w + tx:(ty + py) * w + tx + 8] = \
                    tiles[t * 64 + py * 8:t * 64 + py * 8 + 8]
        seam = seam_n = inner = inner_n = 0
        for y in range(h - 1):
            r, r2 = y * w, (y + 1) * w
            for x in range(w):
                eq = px[r + x] == px[r2 + x]
                if y % 8 == 7:
                    seam_n += 1
                    seam += eq
                else:
                    inner_n += 1
                    inner += eq
        if seam_n and inner:
            scores[cols] = (seam / seam_n) / (inner / inner_n)
    if not scores:
        return candidates[0], scores
    return max(scores, key=scores.get), scores


def interior_blank(tiles, ntiles, cols):
    """(blank tiles with drawing on both sides of them, blank tiles).

    A portrait's empty tiles belong at its margins. Empty tiles with drawing
    both above and below, or both left and right, mean the rows have been
    spliced wrongly: portrait 58 laid out 4 across has 14 such holes out of
    25 empty tiles, and laid out 8 across it has 1.
    """
    rows = (ntiles + cols - 1) // cols
    blank = [[True] * cols for _ in range(rows)]
    for t in range(ntiles):
        blank[t // cols][t % cols] = not any(tiles[t * 64:t * 64 + 64])
    hole = tot = 0
    for y in range(rows):
        for x in range(cols):
            if not blank[y][x]:
                continue
            tot += 1
            if ((any(not blank[y][k] for k in range(x))
                 and any(not blank[y][k] for k in range(x + 1, cols)))
                    or (any(not blank[k][x] for k in range(y))
                        and any(not blank[k][x] for k in range(y + 1, rows)))):
                hole += 1
    return hole, tot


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
    mode, bits, plen, _ = pals[1].codebook()
    good = 0
    for i in range(pals[1].count):
        try:
            good += len(pals[1].decode(i)) == plen
        except Exception:
            pass
    print('  palette codebook: mode %d, %d bits, %d bytes an entry'
          % (mode, bits, plen))
    print('  palette entries that decode to exactly that: %d of %d'
          % (good, pals[1].count))

    chars = character_records(rom)
    by_portrait = {}
    for c in chars:
        by_portrait.setdefault(c['portrait'], c)
    print('  character records: %d, naming %d distinct portraits'
          % (len(chars), len(by_portrait)))

    index = []
    decoded = coloured = empty = 0
    widths = {}
    shaky = []
    for i in range(arc.count):
        tiles, ntiles, packed = portrait_tiles(rom, arc, i)
        cols, scores = detect_width(tiles, ntiles)
        widths[cols] = widths.get(cols, 0) + 1
        top = scores.get(cols, 0)
        rest = max([v for c, v in scores.items() if c != cols] or [0])
        npix = min(ntiles, PORTRAIT_TILES[cols])
        extra = ntiles - npix
        hole, nblank = interior_blank(tiles[:npix * 64], npix, cols)
        # A layout that is right scores near 1. Report the number rather than
        # a verdict, and name the ones that fall short: portrait 97 does not
        # resolve at 4 or at 8, and only the eye caught that.
        if top < 0.8:
            shaky.append(i)
        nz = [b for b in tiles if b]
        if not nz:
            empty += 1
        decoded += 1
        rec = by_portrait.get(i)
        pal = None
        pal_src = None
        if rec:
            pal = pals[1].colors(rec['palette_a'])
            pal_src = {'archive': '0x%08X' % pals[1].addr,
                       'entry': rec['palette_a']}
        head = tiles[:npix * 64]
        name = 'portrait%03d.png' % i
        w, h, canvas = render(head, npix, None, cols=cols)
        write_png(os.path.join(out_dir, name), w, h, canvas)
        rgb_name = None
        if pal:
            coloured += 1
            rgb_name = 'portrait%03d_rgb.png' % i
            w2, h2, c2 = render(head, npix, pal, cols=cols)
            write_png(os.path.join(out_dir, rgb_name), w2, h2, c2)
        extra_name = None
        if extra:
            extra_name = 'portrait%03d_extra.png' % i
            w3, h3, c3 = render(tiles[npix * 64:], extra, pal, cols=cols)
            write_png(os.path.join(out_dir, extra_name), w3, h3, c3)
        index.append({
            'index': i,
            'file': name,
            'addr': '0x%08X' % arc.entry_addr(i),
            'packed': packed,
            'size': len(tiles),
            'tiles': ntiles,
            'portrait_tiles': npix,
            'extra_tiles': extra,
            'extra_file': extra_name,
            'tile_cols': cols,
            'layout_score': round(top, 3),
            'layout_score_alt': round(rest, 3),
            'interior_blank': [hole, nblank],
            'width': w,
            'height': h,
            'index_range': [min(nz), max(nz)] if nz else None,
            'colours': len(set(nz)) if nz else 0,
            'palette': pal_src,
            'rgb_file': rgb_name,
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
    print('  tile widths chosen: %s'
          % ', '.join('%d across: %d' % (c, n) for c, n in sorted(widths.items())))
    print('  written to %s: %d greyscale PNG, %d in colour'
          % (out_dir, decoded, coloured))
    if shaky:
        print('  layout scores below 0.8, so not settled (%d): %s'
              % (len(shaky), ', '.join(str(i) for i in shaky)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
