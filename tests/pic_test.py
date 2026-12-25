#!/usr/bin/env python3
"""The picture library (ffta/pic) against the code that draws each kind now:
every picture must have the same colour numbers in both.

    python tests/pic_test.py
"""
import ast
import glob
import json
import os
import random
import shutil
import struct
import subprocess
import sys

import testlib as t

import numpy as np

from ffta.field import mapdata, render_maps
from ffta.gfx import bankimport, banks, portraits, screens_export
from ffta.gfx import sheetimport, sheets
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.gfx.screens_gba import rgb as old_rgb
from ffta.pic import cut, draw, gba
from ffta.pic.model import Frame, Piece, Tiles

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


def pieces_of(rom, entry):
    """[[Piece]] of every picture of a bank, read by ffta.pic."""
    if 'rects' in entry:
        return [[Piece((x + c) * 8, (y + q) * 8, 8, 8, first + q * w + c, bank)
                 for first, bank, x, y, w, h in rects
                 for q in range(h) for c in range(w)]
                for rects in entry['rects']]
    if 'maps' in entry:
        return [gba.map_pieces(struct.unpack_from(
            '<%dH' % (m['width'] * m['height']), rom,
            int(m['source'], 16) - banks.B), m['width'], m.get('add', 0))
            for m in entry['maps']]
    return [gba.piece_list(rom, at) for at in banks.lists(rom, entry)]


def bank_pictures(rom, store):
    count, bad = {4: 0, 8: 0}, []
    for entry in banks.known():
        data = banks.vram(store, entry)
        pixels = {bpp: gba.tiles(data, bpp) for bpp in (4, 8)}
        add = entry.get('tile_add', 0)
        mine = pieces_of(rom, entry)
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


def portrait_reference(data, sprites, colours):
    """(w, h, rows of r, g, b) of a portrait, decoded pixel by pixel:
    colours[v - PAL_BASE], or STRAY past them; clear pixels black."""
    x0 = min(s['x'] for s in sprites)
    y0 = min(s['y'] for s in sprites)
    w = max(s['x'] + s['w'] for s in sprites) - x0
    h = max(s['y'] + s['h'] for s in sprites) - y0
    canvas = [[0] * (w * 3) for _ in range(h)]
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
                    v = data[o] if o < len(data) else 0
                    if v:
                        row[(tx + px) * 3:(tx + px) * 3 + 3] = \
                            colours[v - portraits.PAL_BASE] \
                            if 0 <= v - portraits.PAL_BASE < len(colours) \
                            else portraits.STRAY
    return w, h, canvas


def portrait_pictures(rom):
    """The library and portraits.numbers against portrait_reference, with a
    palette that shows each number as its red."""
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
        w, h, rows = portrait_reference(data, portraits.frame(rom, at),
                                        colours)
        n = got.numbers
        want = np.zeros(n.shape + (3,), np.int64)
        want[..., 0] = n
        want[(n != 0) & (n < portraits.PAL_BASE)] = stray
        if n.shape != (h, w) or not (np.array(rows).reshape(h, w, 3)
                                     == want).all() \
                or portraits.numbers(rom, i) != np.where(
                    n != 0, n.astype(int) - portraits.PAL_BASE, 0).tolist():
            bad.append(i)
    t.check('%d portraits as portrait_reference' % len(every),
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


def layer_reference(data, layer):
    """One layer of a map as 512 rows of palette indices, decoded pixel by
    pixel: what render_maps.layer_rows is held against."""
    tiles, base = data['tiles'], data['tile_base']
    moving = {}                     # VRAM tile -> (tiles, offset) of frame 0
    for _, anim in sorted(data['anims'].items()):
        first = (anim['dest'] & 0xFFFF) // 32
        for k in range(anim['size'] // 32):
            moving[first + k] = anim['tiles'], 32 * (anim['frames'][0][1] + k)
    entries = struct.unpack_from('<4096H', data['layers'], layer * 8192)
    rows = [bytearray(512) for _ in range(512)]
    for cell, e in enumerate(entries):
        if not e:
            continue
        raw = e & 0x3FF
        if raw in moving:
            source, at = moving[raw]
        elif 0 <= raw - base < len(tiles) // 32:
            source, at = tiles, 32 * (raw - base)
        else:
            continue
        flip_x, flip_y, bank = e >> 10 & 1, e >> 11 & 1, e >> 12
        left, top = cell % 64 * 8, cell // 64 * 8
        for y in range(8):
            row = rows[top + y]
            sy = 7 - y if flip_y else y
            for x in range(8):
                sx = 7 - x if flip_x else x
                v = source[at + sy * 4 + sx // 2] >> (sx & 1) * 4 & 15
                if v:
                    row[left + x] = bank * 16 + v
    return rows


def field_maps(rom):
    bad = []
    past = dict(mapdata.read_map(rom, 1), tile_base=1100)
    t.check('a tile base past the tile numbers leaves the memory blank',
            not render_maps.tile_memory(past).any())
    for number in range(1, mapdata.COUNT + 1):
        data = mapdata.read_map(rom, number)
        anims = render_maps.animations(data)
        vram = render_maps.copied(render_maps.tile_memory(data), anims,
                                  [0] * len(anims))
        for layer in (0, 1):
            entries = struct.unpack_from('<4096H', data['layers'],
                                         layer * 8192)
            old = layer_reference(data, layer)
            # an entry of 0 shows nothing, even where the map's tiles begin
            # at tile 0 with one that is not blank (63, 67; seen in mGBA)
            got = noted(draw.text_map(vram, entries, 64), vram)
            draw.cells_of(got.numbers)[
                np.reshape(entries, (64, 64)) == 0] = 0
            got.source[got.numbers == 0] = -1
            new = render_maps.layer_rows(data, layer)
            if not (same_rows(got, old) and new == old):
                bad.append((number, layer))
    t.check('%d field maps, both layers: text_map and layer_rows as decoded '
            'pixel by pixel'
            % mapdata.COUNT, not bad,
            '%d differ: %s' % (len(bad), bad[:5]))


def shipped_lists(rom):
    """The offset of every shipped OAM list."""
    for entry in banks.known():
        if 'bank' in entry or 'lists' in entry:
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


# ------------------------------------------------------------- cut.py

def cuts():
    """places() and changes() on tiles made here, the edits worked out by
    hand.  Tiles 0 and 3 are clear, 1 is all 1s, 2 all 2s."""
    pixels = np.zeros((4, 8, 8), np.uint8)
    pixels[1], pixels[2] = 1, 2
    # 1 over 2 at x 4..7; two clear ones on each other at 16; tile 1 again at
    # 24, the clear tile 0 again at 32
    found = cut.places(Tiles(pixels, 4, 's'), [
        Piece(x, 0, 8, 8, tile, row) for x, tile, row in (
            (0, 1, 0), (4, 2, 3), (16, 0, 2), (16, 3, 5), (24, 1, 0),
            (32, 0, 2))])
    old = np.zeros((8, 40), np.uint8)
    old[:, 0:8], old[:, 8:12], old[:, 24:32] = 1, 50, 1

    def made(edits, already=None):
        new = old.copy()
        for x, v in edits:
            new[0, x] = v
        try:
            got = cut.changes([('p', found, old, new)], already)
        except ValueError as e:
            return str(e)
        return {i: v for (_, i), v in got.items()}

    stored = [([], {}), ([(5, 7)], {69: 7}), ([(5, 0)], {69: 0, 129: 0}),
              ([(9, 53)], {133: 5}), ([(17, 84)], {193: 4}),
              ([(17, 36)], {1: 4}), ([(0, 3), (24, 3)], {64: 3})]
    bad = [(e, made(e)) for e, want in stored if made(e) != want]
    t.check('changes() of tiles made here: %d edits stored as worked out'
            % len(stored), not bad, str(bad[:3]))
    sheet = {('s', 69): (3, 'a tile sheet')}
    refused = [
        (made([(13, 1)]), 'p, pixel 13,0: no piece covers it'),
        (made([(17, 116)]), 'p, pixel 17,0: colour 116 is not of the palette'),
        (made([(5, 36)]), 'p, pixel 5,0: colour 36 is not of the palette'),
        (made([(0, 3), (24, 4)]), 'two ways: p, pixel 0,0 (colour 3) and p, '
                                  'pixel 24,0 (colour 4)'),
        (made([(17, 84), (33, 41)]), 'overlapping pieces are changed two ways'),
        (made([(5, 7)], sheet), 'two ways: a tile sheet (colour 3) and p, '
                                'pixel 5,0 (colour 7)')]
    bad = [(got, want) for got, want in refused if want not in str(got)]
    t.check('changes() of tiles made here: %d refusals' % len(refused),
            not bad and made([(5, 3)], sheet) == {69: 3}, str(bad[:3]))


def top(under, value):
    """(number, key) of the dot `under` of a Places, (0, None) if clear."""
    for key, row in reversed(under):
        if value(key):
            return value(key) + 16 * row, key
    return 0, None


def bank_edits(rom, store):
    """bankimport's places() against what its sheets draw, and plan() of
    sheets drawn from changed tiles."""
    shown = bankimport.pictures(rom, store)
    bad = []
    for p in shown:
        rows = p.render()
        eight = p.bpp == 8
        for y in range(p.height):
            for x in range(p.width):
                under = p.places.get((x, y), [])
                got = top([(k, 0) for k, _ in under] if eight else under,
                          bankimport.value)[0]
                if got != rows[y][x]:
                    bad.append((p.name, x, y))
    t.check('places() of %d bank sheets shows what they draw' % len(shown),
            not bad and len(shown) > 50, str(bad[:5]))

    # another colour in some tile pixels, the sheets drawn from that
    dice = random.Random(3)
    every = sorted({k for p in shown for u in p.places.values()
                    for k, _ in u if bankimport.value(k)},
                   key=lambda k: (k[0].addr, k[1], str(k[2])))
    colours = {}
    for k in every:
        if k[2] is None:
            colours.setdefault(k[0], set()).add(bankimport.value(k))
    patch, was = {}, {p.name: p.render() for p in shown}
    for k in dice.sample(every, len(every) // 20):
        v = bankimport.value(k)
        others = sorted(colours[k[0]] - {v}) if k[2] is None else [v % 15 + 1]
        if others:
            patch[k] = v, dice.choice(others)
    for k, (_, v) in patch.items():
        bankimport.put(k, v)
    root = t.work('pic', 'banks', 'x')[:-2]
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(os.path.join(root, 'banks'))
    want = {}
    for p in shown:
        rows = p.render()
        if rows != was[p.name]:
            want[p.name] = rows
            path = os.path.join(root, *(p.name + '.png').split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            write_indexed(path, rows, p.colours,
                          transparent=list(range(0, len(p.colours), 16)))
    for k, (v, _) in patch.items():
        bankimport.put(k, v)
    edits, changed = bankimport.plan(rom, store, root, {})
    wrong = [k for k, v in edits.items() if k not in patch or patch[k][1] != v]
    for k, v in edits.items():
        bankimport.put(k, v)
    redrawn = [p.name for p in shown
               if p.render() != want.get(p.name, was[p.name])]
    for k in edits:
        bankimport.put(k, patch.get(k, (bankimport.value(k),))[0])
    t.check('plan() of %d bank sheets drawn from changed tiles: %d of those '
            'tile pixels and no others' % (len(want), len(edits)),
            edits and not wrong and not redrawn
            and sorted(changed) == sorted(want),
            '%d wrong, redrawn: %s' % (len(wrong), redrawn[:5]))


def sprite_edits(rom):
    """The same for sheetimport and the sprite sheets."""
    b = sp.bases(rom)
    numbers = list(range(0, len(sp.sprite_sets(rom, b)), 12))
    base = t.work('pic', 'sets', 'x')[:-2]
    shutil.rmtree(base, ignore_errors=True)
    numbers = sheets.export(rom, base, numbers)
    keep = sheetimport._side_effects
    sheetimport._side_effects = lambda *a: {}
    dice = random.Random(5)
    bad, wrong, total, frames = [], [], 0, 0
    for number in numbers:
        folder = os.path.join(base, '%03d' % number)
        with open(os.path.join(folder, sheets.META)) as f:
            meta = json.load(f)
        (ax, ay), (width, height) = meta['anchor'], meta['cell']
        cells = {}                  # (column, row) -> record
        for row, (_, found) in enumerate(sheets.actions(rom, b, number)):
            column = 0
            for _, record in found:
                if record and sheets.picture(rom, b, record):
                    cells[column, row] = record
                    column += 1
        values = {}
        for record in set(cells.values()):
            found = sheetimport.places(rom, b, record,
                                       (-ax, -ay, width, height))
            values.update(found.values)
            got = {(x - ax, y - ay): top(u, found.values.get)[0]
                   for (x, y), u in found.under.items()}
            frames += 1
            if {p: v for p, v in got.items() if v} \
                    != sheets.picture(rom, b, record):
                bad.append((number, hex(record)))
        every = sorted(k for k, v in values.items() if v)
        patch = {k: values[k] % 15 + 1
                 for k in dice.sample(every, max(1, len(every) // 8))}
        image = bytes(sheetimport.patched(rom, patch))
        path = os.path.join(folder, sheets.SHEET)
        rows, pal = read_indexed(path)
        rows = [bytearray(len(rows[0])) for _ in rows]
        for (column, row), record in cells.items():
            for (x, y), v in sheets.picture(image, b, record).items():
                rows[row * height + y + ay][column * width + x + ax] = v
        write_indexed(path, rows, pal, transparent=[0])
        edits, _ = sheetimport.plan(rom, [folder])
        total += len(edits)
        new = sheetimport.patched(rom, edits)
        if not edits or any(patch.get(k) != v for k, v in edits.items()) \
                or any(sheets.picture(new, b, r) != sheets.picture(image, b, r)
                       for r in cells.values()):
            wrong.append(number)
    sheetimport._side_effects = keep
    t.check('places() of %d sprite frames shows what sheets.picture does'
            % frames, not bad and frames > 100, str(bad[:5]))
    t.check('plan() of %d sprite sheets drawn from changed tiles: %d of those '
            'tile pixels and no others' % (len(numbers), total),
            not wrong and len(numbers) > 10, str(wrong[:5]))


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
    cuts()
    bank_edits(rom, screens_export.Store(rom))
    sprite_edits(rom)
    t.check('source read back through the tiles gives numbers, in %d drawings'
            % drawn_count[0], not wrong_source, str(wrong_source[:5]))
    t.finish()


if __name__ == '__main__':
    main()
