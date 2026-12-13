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

A portrait is a group of sprites, not a rectangle
-------------------------------------------------
The tiles are 8bpp, but they are not one grid. A second archive, at
**0x08417F88**, has 103 entries too, one per portrait, and each is a list of
GBA object attributes:

    u16 count, then count * 6 bytes = attr0, attr1, attr2

the same three halfwords the hardware reads out of OAM. attr0 gives Y, the
shape and the colour depth; attr1 gives X and the size; attr2 gives the first
tile. Shape and size together give the sprite's pixel size, and that is where
a portrait's real dimensions come from - 32x64, 48x64, 56x80, 64x64, 64x88 -
rather than from anything we measure. func_080CB968 reads it:

    func_080071A8(0x08417F88, index)

Tiles within one sprite run in 1D mapping order: row-major across its width,
64 bytes a tile, and attr2 counts in 32-byte units, so an 8bpp tile advances
it by two.

This is the second answer here. The first assumed one rectangle per portrait
and measured its width from pixel continuity across tile-row seams. That gets
58 of the obvious cases right and is wrong in two ways at once: portrait 97
resolves at no width at all, and the tiles past the first 32 are not a second
expression, as was guessed, but the rest of the body, drawn by further
sprites at their own coordinates. Both fall out of the frame list. The
measuring code is gone; the ROM states it, so we read it.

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

The 55 portraits no special unit names are the generic job ones, and the job
table has them: 0x08521A14, 116 records of 0x34 bytes, portrait at +0x0D and
its two palette entries at +0x0E and +0x0F - the same three fields a special
unit carries at +0x0B..+0x0D. Between the two tables every one of the 103 is
named, and none twice. That address came from the community editor's source
in other/, as the unit sprite addresses did; see tools/sprites.py.

Two files per portrait:

    portraitNNN.png      greyscale, straight from the indices
    portraitNNN_rgb.png  in colour - all 103 of them
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arcfmt import BASE, A7Archive, OffsetArchive
from ffta_lzss import decompress
from png import write_png

PORTRAITS = 0x083E105C
FRAMES = 0x08417F88
CHARS = 0x085273D8
CHAR_REC = 14
JOBS = 0x08521A14
JOB_REC = 0x34
JOB_COUNT = 0x74
PAL_ARCHIVES = {1: 0x083D965C, 2: 0x083DD360, 0: 0x083D5A1C}
PAL_BASE = 0x61          # palette index of colour 0
OUT = 'assets/portraits'

# GBA object dimensions, [shape][size], in pixels. Shape 3 does not exist.
OBJ_SIZE = {
    0: [(8, 8), (16, 16), (32, 32), (64, 64)],
    1: [(16, 8), (32, 8), (32, 16), (64, 32)],
    2: [(8, 16), (8, 32), (16, 32), (32, 64)],
}


def frame(rom, off):
    """The sprite list at `off`: [{x, y, w, h, tile, bpp8, palbank}, ...].

    Raises if a sprite is one the hardware would not accept, which is what
    keeps this from reading an arbitrary run of bytes as a frame.
    """
    n = rom[off] | rom[off + 1] << 8
    if n < 1 or n > 64:
        raise ValueError('frame at 0x%08X claims %d sprites' % (off + BASE, n))
    out = []
    for k in range(n):
        p = off + 2 + k * 6
        a0 = rom[p] | rom[p + 1] << 8
        a1 = rom[p + 2] | rom[p + 3] << 8
        a2 = rom[p + 4] | rom[p + 5] << 8
        shape, size = a0 >> 14, a1 >> 14
        if shape == 3:
            raise ValueError('sprite %d of the frame at 0x%08X has shape 3'
                             % (k, off + BASE))
        w, h = OBJ_SIZE[shape][size]
        y, x = a0 & 0xFF, a1 & 0x1FF
        # Both wrap, and a portrait's sprites sit around an anchor, so the
        # coordinates come out negative as often as not.
        if y >= 128:
            y -= 256
        if x >= 256:
            x -= 512
        out.append({'x': x, 'y': y, 'w': w, 'h': h,
                    'tile': a2 & 0x3FF, 'bpp8': bool(a0 & 0x2000),
                    'palbank': a2 >> 12})
    return out


def portrait_tiles(rom, arc, i):
    """One entry: (tile bytes, tile count, packed length). 8bpp, 64 B a tile."""
    data, packed = decompress(rom, arc.entry_offset(i))
    return data, len(data) // 64, packed


def render(tiles, sprites, palette, bg=(248, 248, 248)):
    """(w, h, rows) - the sprites drawn where the frame puts them.

    The canvas is cropped to the sprites' own bounding box, so the origin is
    the top left of the drawing rather than the anchor the game places it by.
    """
    x0 = min(s['x'] for s in sprites)
    y0 = min(s['y'] for s in sprites)
    w = max(s['x'] + s['w'] for s in sprites) - x0
    h = max(s['y'] + s['h'] for s in sprites) - y0
    canvas = [[0] * (w * 3) for _ in range(h)]
    for row in canvas:
        for x in range(w):
            row[x * 3:x * 3 + 3] = bg
    for s in sprites:
        tw = s['w'] // 8
        stride = 64 if s['bpp8'] else 32
        for k in range(tw * (s['h'] // 8)):
            base = s['tile'] * 32 + k * stride
            tx, ty = s['x'] - x0 + (k % tw) * 8, s['y'] - y0 + (k // tw) * 8
            for py in range(8):
                row = canvas[ty + py]
                for px in range(8):
                    o = base + py * 8 + px
                    v = tiles[o] if o < len(tiles) else 0
                    if not v:
                        continue                  # index 0 is transparent
                    if palette:
                        c = palette[v - PAL_BASE] \
                            if 0 <= v - PAL_BASE < len(palette) else (255, 0, 255)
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


def job_records(rom):
    """Jobs, from the table at 0x08521A14: 116 records of 0x34 bytes.

    The special-unit table names 48 portraits; the other 55 are the generic
    job ones, and this is where they and their palettes are. +0x0D is the
    portrait, +0x0E and +0x0F the two palette entries, laid out exactly as
    +0x0B..+0x0D of a special unit. Between the two tables all 103 portraits
    are named and none is named twice over.
    """
    o = JOBS - BASE
    out = []
    for i in range(JOB_COUNT):
        r = rom[o + i * JOB_REC:o + (i + 1) * JOB_REC]
        out.append({'job': i, 'sprite': r[7] | r[8] << 8,
                    'sprite_palette': r[0x0B],
                    'portrait': r[0x0D],
                    'palette_a': r[0x0E], 'palette_b': r[0x0F]})
    return out


def main():
    rom = open(sys.argv[1], 'rb').read()
    out_dir = sys.argv[2] if len(sys.argv) > 2 else OUT
    os.makedirs(out_dir, exist_ok=True)

    arc = OffsetArchive(rom, PORTRAITS)
    frames = OffsetArchive(rom, FRAMES)
    for label, a in (('portrait', arc), ('frame', frames)):
        bad = a.check()
        print('%s archive @ 0x%08X: type %d, %d entries%s'
              % (label, a.addr, a.type, a.count,
                 '' if bad is None else '  REJECTED: ' + bad))
        if bad:
            return 1
    if frames.count != arc.count:
        print('  the two archives disagree on how many portraits there are')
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
    named_by_unit = len(by_portrait)
    jobs = job_records(rom)
    for j in jobs:
        by_portrait.setdefault(j['portrait'], j)
    print('  special-unit records: %d, naming %d distinct portraits'
          % (len(chars), named_by_unit))
    print('  job records: %d, and between them %d of %d portraits are named'
          % (len(jobs), len(by_portrait), arc.count))

    index = []
    decoded = coloured = empty = 0
    sizes_seen = {}
    short = []
    for i in range(arc.count):
        tiles, ntiles, packed = portrait_tiles(rom, arc, i)
        sprites = frame(rom, frames.entry_offset(i))
        # Every sprite must be 8bpp out of palette bank 0; these entries are
        # not shared with the 4bpp object graphics.
        for s in sprites:
            if not s['bpp8'] or s['palbank']:
                raise ValueError('portrait %d has a 4bpp or banked sprite' % i)
        need = max((s['tile'] * 32 + (s['w'] // 8) * (s['h'] // 8) * 64)
                   for s in sprites)
        if need > len(tiles):
            short.append(i)
        nz = [b for b in tiles if b]
        if not nz:
            empty += 1
        decoded += 1
        rec = by_portrait.get(i)
        pal = pal_src = None
        if rec:
            pal = pals[1].colors(rec['palette_a'])
            pal_src = {'archive': '0x%08X' % pals[1].addr,
                       'entry': rec['palette_a'],
                       'named_by': 'job %d' % rec['job'] if 'job' in rec
                                   else 'special unit %d' % rec['character']}
        name = 'portrait%03d.png' % i
        w, h, canvas = render(tiles, sprites, None)
        write_png(os.path.join(out_dir, name), w, h, canvas)
        rgb_name = None
        if pal:
            coloured += 1
            rgb_name = 'portrait%03d_rgb.png' % i
            w2, h2, c2 = render(tiles, sprites, pal)
            write_png(os.path.join(out_dir, rgb_name), w2, h2, c2)
        sizes_seen['%dx%d' % (w, h)] = sizes_seen.get('%dx%d' % (w, h), 0) + 1
        index.append({
            'index': i,
            'file': name,
            'addr': '0x%08X' % arc.entry_addr(i),
            'frame_addr': '0x%08X' % frames.entry_addr(i),
            'packed': packed,
            'size': len(tiles),
            'tiles': ntiles,
            'sprites': [{k: s[k] for k in ('x', 'y', 'w', 'h', 'tile')}
                        for s in sprites],
            'width': w,
            'height': h,
            'index_range': [min(nz), max(nz)] if nz else None,
            'colours': len(set(nz)) if nz else 0,
            'palette': pal_src,
            'rgb_file': rgb_name,
        })

    json.dump(index, open(os.path.join(out_dir, 'index.json'), 'w'), indent=1)
    json.dump(chars, open(os.path.join(out_dir, 'characters.json'), 'w'), indent=1)
    json.dump(jobs, open(os.path.join(out_dir, 'jobs.json'), 'w'), indent=1)

    sizes = [e['size'] for e in index]
    mult = sum(1 for s in sizes if s % 64 == 0)
    ranges = [e['index_range'] for e in index if e['index_range']]
    nspr = sum(len(e['sprites']) for e in index)
    print()
    print('decoded %d of %d entries, %d of them empty' % (decoded, arc.count, empty))
    print('  decompressed total: %d B   sizes that are whole 8bpp tiles: %d/%d'
          % (sum(sizes), mult, len(sizes)))
    print('  palette index range over all portraits: 0x%02X..0x%02X'
          % (min(r[0] for r in ranges), max(r[1] for r in ranges)))
    print('  %d sprites over %d frames, %.1f a portrait'
          % (nspr, arc.count, nspr / arc.count))
    print('  sizes: %s' % ', '.join(
        '%s x%d' % (k, v) for k, v in sorted(sizes_seen.items(),
                                             key=lambda t: -t[1])))
    print('  written to %s: %d greyscale PNG, %d in colour'
          % (out_dir, decoded, coloured))
    if short:
        print('  frames asking for tiles the entry does not have (%d): %s'
              % (len(short), ', '.join(str(i) for i in short)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
