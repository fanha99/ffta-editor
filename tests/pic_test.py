#!/usr/bin/env python3
"""The picture library (ffta/pic) against the code that draws each kind now:
every picture must have the same colour numbers in both.

    python tests/pic_test.py
"""
import ast
import glob
import os
import struct
import subprocess
import sys

import testlib as t

import numpy as np

from ffta.field import mapdata, render_maps
from ffta.gfx import banks, portraits, screens_export, sheets
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import rgb as old_rgb
from ffta.pic import draw, gba
from ffta.pic.model import Frame

wrong_source = []
drawn_count = [0]


def imports():
    outside = []
    for path in glob.glob(os.path.join(t.ROOT, 'ffta', 'pic', '*.py')):
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = ['.' * node.level + (node.module or '')]
            else:
                continue
            outside += [(os.path.basename(path), n) for n in names
                        if n.split('.')[0] == 'PySide6' or n.startswith('..')
                        or n.split('.')[0] == 'ffta'
                        and not n.startswith('ffta.pic')]
    t.check('ffta/pic imports no other part of ffta, and no Qt', not outside,
            str(outside))
    p = subprocess.run(
        [sys.executable, '-c', 'import sys; sys.modules["numpy"] = None; '
         'import ffta.pic, ffta.pic.png'],
        capture_output=True, text=True, cwd=t.ROOT)
    t.check('ffta.pic and ffta.pic.png import without numpy',
            p.returncode == 0, p.stderr[-200:])


def forms(rom):
    data = rom[0x390000:0x390000 + 64 * 100]
    t.check('untiles(tiles(x)) is x at 4 and 8 bpp, a part tile dropped',
            all(gba.untiles(gba.tiles(data + b'\1' * 31, bpp), bpp) == data
                for bpp in (4, 8)))
    t.check('rgb is as screens_gba has it, and word() takes it back',
            all(gba.rgb(v) == old_rgb(v) and gba.word(gba.rgb(v)) == v
                for v in range(0x8000)))
    try:
        gba.piece(0xC000, 0, 0)
        refused = False
    except ValueError:
        refused = True
    t.check('shape 3 is refused', refused)


def noted(drawn, pixels):
    """`drawn`, after checking that its source reads back as its numbers."""
    drawn_count[0] += 1
    numbers, source = drawn.numbers, drawn.source
    shown = source >= 0
    low = pixels.reshape(-1)[source[shown]]
    mask = 15 if pixels.size and pixels.max() < 16 else 255
    if not ((shown == (numbers != 0)).all()
            and (numbers[shown] & mask == low).all()):
        wrong_source.append(drawn_count[0])
    return drawn


def points(drawn):
    """{(x, y): number} of a Drawn, as the present code gives its pictures."""
    ys, xs = np.nonzero(drawn.numbers)
    return dict(zip(zip((xs + drawn.left).tolist(), (ys + drawn.top).tolist()),
                    drawn.numbers[ys, xs].tolist()))


def same_rows(drawn, rows):
    old = np.array([list(r) for r in rows], np.uint8)
    return old.shape == drawn.numbers.shape and (old == drawn.numbers).all()


def bank_pictures(rom, store):
    count, bad = {4: 0, 8: 0}, []
    for entry in banks.known():
        data = banks.vram(store, entry)
        pixels = {bpp: gba.tiles(data, bpp) for bpp in (4, 8)}
        add = entry.get('tile_add', 0)
        maps = 'maps' in entry
        mine = [] if maps else [gba.piece_list(rom, at)
                                for at in banks.lists(rom, entry)]
        if maps:
            for m in entry['maps']:
                at = int(m['source'], 16) - banks.B
                words = struct.unpack_from(
                    '<%dH' % (m['width'] * m['height']), rom, at)
                mine.append(gba.map_pieces(words, m['width'],
                                           m.get('add', 0)))
        for n, objects in enumerate(banks.pictures(rom, entry)):
            if not objects:
                continue
            bpp = objects[0][8]
            pieces = [p._replace(tile=p.tile + add) for p in mine[n]]
            got = noted(draw.compose(pixels[bpp], pieces), pixels[bpp])
            count[bpp] += 1
            if points(got) != banks.draw(data, objects, add):
                bad.append((entry['name'], n))
    t.check('%d 4bpp and %d 8bpp pictures of the banks as banks.draw'
            % (count[4], count[8]), not bad and all(count.values()),
            '%d differ: %s' % (len(bad), bad[:5]))


def sprite_frames(rom):
    b = sp.bases(rom)
    records = {}
    for number in range(len(sp.sprite_sets(rom, b))):
        for _, frames in sheets.actions(rom, b, number):
            records.update((r, number) for _, r in frames if r)
    bad = []
    for record, number in records.items():
        to, oa = struct.unpack_from('<2I', rom, record - sp.BASE)
        dx, dy = struct.unpack_from('<2h', rom, record - sp.BASE + 0x0C)
        frame = Frame(gba.piece_list(rom, b['oam'] + oa - sp.BASE), 0, dx, dy,
                      rom[record - sp.BASE + 0x11] != 0,
                      rom[record - sp.BASE + 0x12] != 0)
        pieces = draw.placed(frame)
        end = max(p.tile + p.w * p.h // 64 for p in pieces)
        at = b['tiles'] - sp.BASE + to
        pixels = gba.tiles(rom[at:at + 32 * end], 4)
        got = noted(draw.compose(pixels, pieces), pixels)
        if points(got) != sheets.picture(rom, b, record):
            bad.append((number, hex(record)))
    t.check('%d frames of %d sprite sets as sheets.picture'
            % (len(records), len(set(records.values()))),
            not bad and len(records) > 1000,
            '%d differ: %s' % (len(bad), bad[:5]))


def portrait_pictures(rom):
    """portraits.render with a palette that shows each number as its red."""
    arc = portraits.OffsetArchive(rom, portraits.PORTRAITS)
    places = portraits.OffsetArchive(rom, portraits.FRAMES)
    every = sorted(portraits.palettes(rom))
    colours = [(v, 0, 0) for v in range(portraits.PAL_BASE, 256)]
    stray = np.array(portraits.STRAY)
    bad = []
    for i in every:
        at = places.entry_offset(i)
        data = portraits.portrait_tiles(rom, arc, i)[0]
        pixels = gba.tiles(data, 8)
        got = noted(draw.compose(pixels, gba.piece_list(rom, at)), pixels)
        w, h, rows = portraits.render(data, portraits.frame(rom, at), colours,
                                      bg=(0, 0, 0))
        n = got.numbers
        want = np.zeros(n.shape + (3,), np.int64)
        want[..., 0] = n
        want[(n != 0) & (n < portraits.PAL_BASE)] = stray
        if n.shape != (h, w) or not (np.array(rows).reshape(h, w, 3)
                                     == want).all():
            bad.append(i)
    t.check('%d portraits as portraits.render' % len(every),
            not bad and len(every) > 100,
            '%d differ: %s' % (len(bad), bad[:5]))


def screen_maps(rom, store):
    every = screens_export.pictures(rom)
    bad, unlike, depths = [], [], set()
    for pic in every:
        _, entries = screens_export.map_entries(store, pic.map)
        pixels = gba.tiles(screens_export.tile_space(store, pic), pic.bpp)
        got = noted(draw.text_map(pixels, entries, pic.map.width,
                                  bpp=pic.bpp), pixels)
        depths.add(pic.bpp)
        if not same_rows(got, screens_export.render_picture(store, pic)):
            bad.append(pic.name)
        one = draw.compose(pixels, gba.map_pieces(entries, pic.map.width,
                                                  bpp=pic.bpp))
        if not ((one.numbers == got.numbers).all()
                and (one.source == got.source).all()):
            unlike.append(pic.name)
    name = '%d tilemapped screen pictures (%s bpp)' \
        % (len(every), ' and '.join(map(str, sorted(depths))))
    t.check(name + ' as screens_export.render_picture', not bad, str(bad[:5]))
    t.check(name + ': text_map equals compose of map_pieces', not unlike,
            str(unlike[:5]))


def field_maps(rom):
    bad = []
    for number in range(1, mapdata.COUNT + 1):
        data = mapdata.read_map(rom, number)
        # tile VRAM at the start of the animations
        vram = np.zeros((1024, 8, 8), np.uint8)
        base = data['tile_base']
        block = gba.tiles(data['tiles'], 4)[:1024 - base]
        vram[base:base + len(block)] = block
        for _, anim in sorted(data['anims'].items()):
            first = (anim['dest'] & 0xFFFF) // 32
            at = 32 * anim['frames'][0][1]
            moved = gba.tiles(anim['tiles'][at:at + anim['size']], 4)
            vram[first:first + len(moved)] = moved
        # an entry of 0 shows nothing, even where the map's tiles begin at
        # tile 0 with one that is not blank (63, 67; seen in mGBA)
        vram[0] = 0
        for layer in (0, 1):
            entries = struct.unpack_from('<4096H', data['layers'],
                                         layer * 8192)
            got = noted(draw.text_map(vram, entries, 64), vram)
            if not same_rows(got, render_maps.layer_rows(data, layer)):
                bad.append((number, layer))
    t.check('%d field maps, both layers, as render_maps.layer_rows'
            % mapdata.COUNT, not bad,
            '%d differ: %s' % (len(bad), bad[:5]))


def shipped_lists(rom):
    """The offset of every shipped OAM list."""
    for entry in banks.known():
        if 'maps' not in entry:
            yield from banks.lists(rom, entry)
    b = sp.bases(rom)
    for number in range(len(sp.sprite_sets(rom, b))):
        for _, frames in sheets.actions(rom, b, number):
            for _, record in frames:
                if record:
                    oa = struct.unpack_from('<I', rom, record - sp.BASE + 4)
                    yield b['oam'] + oa[0] - sp.BASE
    places = portraits.OffsetArchive(rom, portraits.FRAMES)
    for i in portraits.palettes(rom):
        yield places.entry_offset(i)


def bits(rom):
    total = other = 0
    bad = []
    for at in set(shipped_lists(rom)):
        for k in range(struct.unpack_from('<H', rom, at)[0]):
            was = struct.unpack_from('<3H', rom, at + 2 + 6 * k)
            # what a Piece holds; not affine, mosaic, mode, or 8bpp's row
            held = (0xE0FF, 0xF1FF, 0x0FFF if was[0] & 0x2000 else 0xFFFF)
            if any(v & ~m for v, m in zip(was, held)):
                other += 1
                continue
            total += 1
            if gba.attributes(gba.piece(*was)) != was:
                bad.append(hex(at))
    t.check('attributes(piece()) gives back the bits of %d shipped objects '
            '(%d with other bits left out)' % (total, other),
            not bad and total > 1000, str(bad[:5]))


def clipping():
    pixels = gba.tiles(bytes(range(256)) * 2, 4)
    pieces = [gba.Piece(-5, -3, 16, 16, 1, 2, True, False),
              gba.Piece(0, 0, 16, 16, 14)]      # half past the tiles
    whole = draw.compose(pixels, pieces)
    cut = draw.compose(pixels, pieces, box=(-2, -1, 10, 9))
    t.check('a box clips, tiles past the block draw nothing, none is 0x0',
            (cut.numbers == whole.numbers[2:11, 3:13]).all()
            and (cut.left, cut.top) == (-2, -1)
            and noted(whole, pixels).source.max() < pixels.size
            and draw.compose(pixels, []).numbers.shape == (0, 0))


def main():
    rom = t.rom()
    store = screens_export.Store(rom)
    imports()
    forms(rom)
    clipping()
    bank_pictures(rom, store)
    sprite_frames(rom)
    portrait_pictures(rom)
    screen_maps(rom, store)
    field_maps(rom)
    bits(rom)
    t.check('source read back through the tiles gives numbers, in %d drawings'
            % drawn_count[0], not wrong_source, str(wrong_source[:5]))
    t.finish()


if __name__ == '__main__':
    main()
