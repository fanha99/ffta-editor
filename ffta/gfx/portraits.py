#!/usr/bin/env python3
"""Character portraits, rendered to PNG.

Archives, frame lists and palettes: docs/formats/graphics.md ("Character
portraits").

Two files per portrait:

    portraitNNN.png      greyscale, straight from the indices
    portraitNNN_rgb.png  in colour

To edit them:

    python -m ffta.gfx.portraits export ROM DIR      indexed PNGs
    python -m ffta.gfx.portraits import ROM DIR OUT  a modded copy of the ROM

An exported PNG's pixel value is the colour number: 0 transparent, 1..47 the
portrait's own palette, 48 a colour outside it (portrait 91 only).  Keep the palette to edit pixels only; a PNG with other
colours gets a palette of its own (ffta/gfx/ownpal.py).
"""
import json
import os
import sys

from ffta.core.arcfmt import BASE, A7Archive, OffsetArchive
from ffta.core.ffta_lzss import decompress
from ffta.core.png import write_png
from ffta.gfx import ownpal
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.pic.bgr import same

PORTRAITS = 0x083E105C
FRAMES = 0x08417F88
CHARS = 0x085273D8
CHAR_REC = 14
CHAR_FIRST, CHAR_LAST = 2, 0x5E
JOBS = 0x08521A14
JOB_REC = 0x34
JOB_COUNT = 0x74
# by the COLOR MODE option (func_080CB8D4); 0 is the default
PAL_ARCHIVES = {0: 0x083D5A1C, 1: 0x083D965C, 2: 0x083DD360}
PAL_BASE = 0x60          # where the game loads entry 0 of the 48, never drawn
STRAY = (255, 0, 255)    # pixel 0x90, past the 48 entries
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
                            if 0 <= v - PAL_BASE < len(palette) else STRAY
                    else:
                        g = max(0, min(255, (v - PAL_BASE) * 5))
                        c = (g, g, g)
                    row[(tx + px) * 3:(tx + px) * 3 + 3] = c
    return w, h, canvas


def character_records(rom):
    """The special units, 2..0x5E, from the table func_080CB808 reads."""
    out = []
    for i in range(CHAR_FIRST, CHAR_LAST + 1):
        o = CHARS - BASE + i * CHAR_REC
        out.append({'character': i, 'portrait': rom[o + 0x0B],
                    'palette_a': rom[o + 0x0C], 'palette_b': rom[o + 0x0D]})
    return out


def job_records(rom, at=None, count=None):
    """Jobs, from the table at 0x08521A14: 116 records of 0x34 bytes.

    The special-unit table names 48 portraits; the other 55 are the generic
    job ones, and this is where they and their palettes are. +0x0D is the
    portrait, +0x0E and +0x0F the two palette entries, laid out exactly as
    +0x0B..+0x0D of a special unit. Between the two tables all 103 portraits
    are named and none is named twice over.
    """
    o = (at or JOBS) - BASE
    out = []
    for i in range(count or JOB_COUNT):
        r = rom[o + i * JOB_REC:o + (i + 1) * JOB_REC]
        out.append({'job': i, 'sprite': r[7] | r[8] << 8,
                    'sprite_palette': r[0x0B],
                    'portrait': r[0x0D],
                    'palette_a': r[0x0E], 'palette_b': r[0x0F]})
    return out


def _palette_entries(rom):
    """{portrait: palette entry}, as named by a special unit, else a job."""
    by = {}
    for rec in character_records(rom) + job_records(rom):
        by.setdefault(rec['portrait'], rec['palette_a'])
    return by


def palettes(rom, mode=0):
    """{portrait: its 48 entries}."""
    by = _palette_entries(rom)
    arc = A7Archive(rom, PAL_ARCHIVES[mode])
    return {i: arc.colors(entry) for i, entry in by.items()}


def png_palette(entries):
    """The palette of an exported PNG: a pixel's number is its entry."""
    return [(255, 0, 255)] + list(entries[1:]) + [STRAY]


def _old_palettes(rom):
    """{portrait: palette} as exported before: mode 1, one entry too low."""
    return {i: [(255, 0, 255)] + list(c)
            for i, c in palettes(rom, 1).items()}


def upgrade(rom, folder):
    """Give PNGs exported with the old, wrong palette the right one.  Their
    pixel numbers meant the same tiles, so edits stay."""
    old, new = _old_palettes(rom), palettes(rom)
    for i in new:
        path = os.path.join(folder, 'portrait%03d.png' % i)
        if not os.path.exists(path):
            continue
        right = png_palette(new[i])
        rows = ownpal.exported(path, right)
        if rows is None:
            rows = ownpal.exported(path, old[i])
            if rows is not None:
                write_indexed(path, rows, right, transparent=[0])


def pixels(rom, i):
    """[(x, y, tile byte offset)] for every pixel, plus the canvas (w, h).

    The sprites of a shipped portrait do not overlap and use every tile, so
    this maps the picture to the tiles and back without loss.
    """
    sprites = frame(rom, OffsetArchive(rom, FRAMES).entry_offset(i))
    x0 = min(s['x'] for s in sprites)
    y0 = min(s['y'] for s in sprites)
    out = []
    for s in sprites:
        tw = s['w'] // 8
        for k in range(tw * (s['h'] // 8)):
            for p in range(64):
                out.append((s['x'] - x0 + k % tw * 8 + p % 8,
                            s['y'] - y0 + k // tw * 8 + p // 8,
                            s['tile'] * 32 + k * 64 + p))
    size = (max(x for x, _, _ in out) + 1, max(y for _, y, _ in out) + 1)
    return out, size


def numbers(rom, i, at=None):
    """The rows of colour numbers of portrait i of the archive at `at`."""
    tiles = portrait_tiles(rom, OffsetArchive(rom, at or PORTRAITS), i)[0]
    where, (w, h) = pixels(rom, i)
    rows = [[0] * w for _ in range(h)]
    for x, y, o in where:
        if tiles[o]:
            rows[y][x] = tiles[o] - PAL_BASE
    return rows


def picture(rom, i):
    """(rows of colour numbers, palette) of portrait i."""
    return numbers(rom, i), png_palette(
        A7Archive(rom, PAL_ARCHIVES[0]).colors(_palette_entries(rom)[i]))


def tiles_from_picture(rom, i, rows, pal):
    """Tile bytes for an edited picture; refuses what cannot be written."""
    tiles = bytearray(portrait_tiles(rom, OffsetArchive(rom, PORTRAITS), i)[0])
    where, (w, h) = pixels(rom, i)
    if len(rows) != h or any(len(r) != w for r in rows):
        raise ValueError('portrait %d is %dx%d' % (i, w, h))
    colours = png_palette(palettes(rom)[i])
    covered = set()
    for x, y, o in where:
        v = rows[y][x]
        if v >= len(colours):
            raise ValueError('portrait %d: colour number %d, the palette ends '
                             'at %d' % (i, v, len(colours) - 1))
        if v and (v >= len(pal) or not same(pal[v], colours[v])):
            raise ValueError('portrait %d: the palette was changed or reordered '
                             '(colour %d); only pixels can be written' % (i, v))
        tiles[o] = v + PAL_BASE if v else 0
        covered.add((x, y))
    if any(rows[y][x] for y in range(h) for x in range(w)
           if (x, y) not in covered):
        raise ValueError('portrait %d: paint outside its sprites would be lost'
                         % i)
    return bytes(tiles)


def export(rom, out_dir):
    for i in range(OffsetArchive(rom, PORTRAITS).count):
        rows, pal = picture(rom, i)
        write_indexed(os.path.join(out_dir, 'portrait%03d.png' % i), rows, pal,
                      transparent=[0])


def apply(rom, indir, builder=None):
    """(ROM image, changed portraits) from the PNGs found in `indir`."""
    from ffta.core.build import RomBuilder
    arc = OffsetArchive(rom, PORTRAITS)
    edits, named, old = {}, palettes(rom), _old_palettes(rom)
    b = builder or RomBuilder(rom)
    for i in range(arc.count):
        path = os.path.join(indir, 'portrait%03d.png' % i)
        if not os.path.exists(path):
            continue
        right = png_palette(named[i])
        rows = ownpal.exported(path, right)
        if rows is not None:
            pal = read_indexed(path)[1]
        else:                               # an export from before?
            rows, pal = ownpal.exported(path, old[i]), right
        if rows is None:                    # colours of its own
            where, canvas = pixels(rom, i)
            covered = {(x, y) for x, y, _ in where}
            rows = ownpal.portrait(b, i, path, canvas, covered)
            tiles = bytearray(portrait_tiles(rom, arc, i)[0])
            for x, y, o in where:
                tiles[o] = rows[y][x] + PAL_BASE if rows[y][x] else 0
            edits[i] = bytes(tiles)
        else:
            tiles = tiles_from_picture(rom, i, rows, pal)
            if tiles != portrait_tiles(rom, arc, i)[0]:
                edits[i] = tiles
    if edits:
        b.rebuild_portraits(edits)
    if builder is None:
        ownpal.write(b)
    return b.result(), sorted(edits)


def main():
    if sys.argv[1] == 'export':
        export(open(sys.argv[2], 'rb').read(), sys.argv[3])
        return 0
    if sys.argv[1] == 'import':
        source, indir, out = sys.argv[2:5]
        if os.path.exists(out) and os.path.samefile(source, out):
            raise SystemExit('refusing to write over the source ROM')
        image, changed = apply(open(source, 'rb').read(), indir)
        with open(out, 'wb') as f:
            f.write(image)
        print('%d portrait(s) changed: %s' % (len(changed), changed))
        return 0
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
