#!/usr/bin/env python3
"""The picture library (ffta/pic) against the code that draws each kind now:
every picture must have the same colour numbers in both.

    python tests/pic_test.py
"""
import ast
import glob
import os
import random
import struct
import subprocess
import sys

import testlib as t

import numpy as np

from ffta.field import mapdata, render_maps
from ffta.gfx import bankimport, banks, portraits, screens_export
from ffta.gfx import sheetimport, sheets
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import rgb as old_rgb
from ffta.pic import cut, draw, gba
from ffta.pic.model import Frame, Tiles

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


# ------------------------------------------------------------- cut.py

def bank_cut(rom, store, entry):
    """(Places, compose's arguments) of a bank's sheet, the pictures placed
    as banks.layout places them and tile pixels named as bankimport does."""
    data = banks.vram(store, entry)
    made = banks.layout(rom, data, entry)
    if made is None:
        return None
    backing = {}                    # VRAM byte -> (resource, offset)
    for tiles in entry['tiles']:
        r = store.get(int(tiles['source'], 16), tiles['codec'],
                      tiles['length'] if tiles['codec'] == 'raw' else None)
        at = int(tiles['vram'], 16) - banks.vram_base(entry)
        for k in range(min(tiles['length'], len(r.data))):
            backing[at + k] = r, k
    pieces = []
    for n in reversed(made['shown']):           # the later cell is on top
        column, row = made['cells'][n]
        if 'maps' in entry:
            m = entry['maps'][n]
            words = struct.unpack_from('<%dH' % (m['width'] * m['height']),
                                       rom, int(m['source'], 16) - banks.B)
            found = gba.map_pieces(words, m['width'], m.get('add', 0))
        else:
            found = gba.piece_list(rom, banks.lists(rom, entry)[n])
        pieces += [p._replace(
            tile=p.tile + entry.get('tile_add', 0),
            x=p.x + column * made['width'] - made['left'],
            y=p.y + row * made['height'] - made['top']) for p in found]
    bpp = pieces[0].bpp
    size = 8 * bpp

    def key(i):
        at = i // 64 * size
        if at not in backing:
            return None
        r, off = backing[at]
        if off + size > len(r.data):
            return None
        return bankimport.pixel(r, off, bpp, i % 8, i % 64 // 8)

    tiles = Tiles(gba.tiles(data, bpp), bpp, entry['name'])
    box = 0, 0, made['across'] * made['width'], made['rows'] * made['height']
    return cut.places(tiles, pieces, box, key), (tiles, pieces, box, key)


def recomposed(how, edits):
    """The picture of compose's arguments `how` with `edits` in the tiles."""
    tiles, pieces, box, key = how
    flat = tiles.pixels.reshape(-1).copy()
    for i in range(flat.size):
        name = key(i)
        if name in edits:
            flat[i] = edits[name]
    return draw.compose(flat.reshape(-1, 8, 8), pieces, box).numbers


class Editor:
    """Seeded random edits, legal and not, of [(name, Places, numbers)]."""

    def __init__(self, pictures, seed, rows=True):
        self.pictures, self.dice = pictures, random.Random(seed)
        self.rows = rows            # whether the sheet has palette rows
        self.dots, several = [], {}
        for n, (_, found, _) in enumerate(pictures):
            for at, under in found.under.items():
                self.dots.append((n, at))
                for key, _ in under:
                    several.setdefault(key, []).append((n, at))
        self.shared = [v for v in several.values() if len(v) > 1]
        self.stacked = [(n, at) for n, at in self.dots
                        if len(pictures[n][1].under[at]) > 1]
        # (a dot that shows, another dot of an empty piece lying over it)
        self.covered = []
        for n, at in self.stacked:
            found = pictures[n][1]
            under = found.under[at]
            shows = [k for k, (key, _) in enumerate(under)
                     if found.values[key]]
            if shows:
                self.covered += [((n, at), other)
                                 for key, _ in under[shows[-1] + 1:]
                                 for other in several[key]
                                 if other != (n, at)][:1]

    def value(self, n, at):
        """A number of the row of a piece at the dot."""
        found = self.pictures[n][1]
        row = self.dice.choice(found.under[at])[1]
        old = int(self.pictures[n][2][at[1], at[0]])
        if old and self.dice.random() < 0.8:
            row = old >> 4
        if found.bpp == 8:
            return self.dice.randrange(1, 64)
        return 16 * row + self.dice.randrange(1, 16)

    def trial(self):
        dice = self.dice
        new = [old.copy() for _, _, old in self.pictures]

        def put(n, at, v):
            new[n][at[1], at[0]] = v

        for _ in range(dice.choice((1, 1, 2, 3, 6))):
            what = dice.choice(('draw', 'draw', 'clear', 'shared', 'stacked',
                                'row', 'outside', 'under'))
            if what == 'under' and self.covered:
                below, over = dice.choice(self.covered)
                put(*below, self.value(*below))
                put(*over, self.value(*over))
                continue
            if what == 'shared' and self.shared:
                two = dice.sample(dice.choice(self.shared), 2)
                v = self.value(*two[0])
                for n, at in two:
                    put(n, at, v if dice.random() < 0.6
                        else self.value(n, at))
                continue
            n, at = dice.choice(self.stacked if what == 'stacked'
                                and self.stacked else self.dots)
            if what == 'clear':
                put(n, at, 0)
            elif what == 'row' and self.rows \
                    and self.pictures[n][1].bpp == 4:
                put(n, at, 16 * dice.randrange(16) + dice.randrange(1, 16))
            elif what == 'outside':
                high, wide = new[n].shape
                for _ in range(50):
                    at = dice.randrange(wide), dice.randrange(high)
                    if at not in self.pictures[n][1].under:
                        put(n, at, 1)
                        break
            else:
                put(n, at, self.value(n, at))
        return new


REFUSALS = ('no piece covers', 'two ways: ', 'palette bank',
            'overlapping pieces')


def outcome(call):
    try:
        return call(), None
    except ValueError as e:
        return None, str(e)


def tally(found, edits, why):
    name = 'stored' if why is None else next(
        r for r in reversed(REFUSALS) if r in why)
    found[name] = found.get(name, 0) + 1


def bank_edits(rom, store):
    """cut.changes against bankimport.plan."""
    shown, built = [], {}
    unlike = []
    for entry in banks.known():
        picture = bankimport.picture(rom, store, entry)
        if picture is None:
            continue
        found, how = bank_cut(rom, store, entry)
        shown.append(picture)
        built[picture.name] = entry, found, how
        if found.under != picture.places:
            unlike.append(entry['name'])
    t.check('places() of %d bank sheets is bankimport\'s' % len(shown),
            not unlike, str(unlike[:5]))

    def sources(name):
        return {x['source'] for x in built[name][0]['tiles']}

    def marks(name):
        _, found, (_, pieces, _, _) = built[name]
        return (sum(len(u) > 1 for u in found.under.values()),
                any(p.hflip or p.vflip for p in pieces), found.bpp)

    names = sorted(built, key=lambda n: (-marks(n)[0], n))
    deep = [n for n in names if marks(n)[2] == 8]
    over = [n for n in names if marks(n)[1]][:3]
    pairs = [[a, b] for i, a in enumerate(names) for b in names[i + 1:]
             if sources(a) & sources(b)]
    pairs = sorted(pairs, key=lambda g: (sum(len(built[n][1].under)
                                             for n in g), g))[:3]
    groups = [deep[:2], *([n] for n in over), *pairs]

    keep = bankimport.pictures, bankimport._read
    bad, seen, redrawn = [], {}, []
    for number, group in enumerate(groups):
        chosen = [p for p in shown if p.name in group]
        root = t.work('pic', str(number), 'x')[:-1]
        rows, pictures = {}, []
        for p in chosen:
            path = os.path.join(root, *(p.name + '.png').split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, 'wb').close()
            was = p.render()
            p.render = lambda was=was: was
            pictures.append((p.name, built[p.name][1], np.array(
                [list(r) for r in was], np.uint8)))
        bankimport.pictures = lambda rom, store, chosen=chosen: chosen
        bankimport._read = lambda path, p: rows[p.name]
        editor = Editor(pictures, number)
        for trial in range(40):
            new = editor.trial()
            rows.update((n, a.tolist()) for (n, _, _), a in zip(pictures, new))
            loose, already = {}, {}
            if trial % 4 == 3:      # a tile sheet changes a pixel as well
                (r, at, high), _ = editor.dice.choice(
                    list(pictures[0][1].under.values()))[-1]
                bpp = pictures[0][1].bpp
                off = at // (8 * bpp) * 8 * bpp
                cells = [[bankimport.value(bankimport.pixel(r, off, bpp, i, j))
                          for i in range(8)] for j in range(8)]
                j = (at - off) // bpp
                i = at - off - j * bpp if bpp == 8 \
                    else (at - off - j * 4) * 2 + high
                cells[j][i] = (cells[j][i] + 1) % 16
                loose = {(r, off, bpp): (cells, 'a tile sheet')}
                already = {(r, at, high): (cells[j][i], 'a tile sheet')}
            theirs, why = outcome(lambda: bankimport.plan(rom, store, root,
                                                          loose)[0])
            mine, mine_why = outcome(lambda: cut.changes(
                [(*p, a) for p, a in zip(pictures, new)], already))
            # plan returns nothing when no sheet differs, loose or not
            if theirs == {} and all((old == a).all() for (_, _, old), a
                                    in zip(pictures, new)):
                mine = {}
            tally(seen, theirs, why)
            if (mine, mine_why) != (theirs, why):
                bad.append((group, trial, why, mine_why))
            elif mine_why is None:
                for (name, _, old), a in zip(pictures, new):
                    got = recomposed(built[name][2], mine)
                    if not (got == a)[old != a].all():
                        redrawn.append((name, trial))
    bankimport.pictures, bankimport._read = keep
    t.check('changes() of %d bank groups as bankimport.plan: %s'
            % (len(groups), ', '.join('%d %s' % (seen[k], k) for k in seen)),
            not bad and deep and pairs and len(seen) == len(REFUSALS) + 1,
            '%d differ: %s' % (len(bad), bad[:3]))
    t.check('the changed tiles of the banks draw the new numbers',
            not redrawn, str(redrawn[:5]))


def sprite_edits(rom):
    """cut.changes against sheetimport.plan."""
    b = sp.bases(rom)
    keep = sheetimport._read, sheetimport._side_effects
    bad, seen, redrawn, unlike = [], {}, [], []
    stacked = dots = 0
    dice = random.Random(5)
    numbers = range(0, len(sp.sprite_sets(rom, b)), 12)
    for number in numbers:
        actions = sheets.actions(rom, b, number)
        every = [(row, column, record)
                 for row, (_, frames) in enumerate(actions)
                 for column, record in enumerate(r for _, r in frames if r)]
        if not every:
            continue
        chosen = sorted(dice.sample(every, min(4, len(every))))
        frames = []
        for row, column, record in chosen:
            to, oa = struct.unpack_from('<2I', rom, record - sp.BASE)
            dx, dy = struct.unpack_from('<2h', rom, record - sp.BASE + 0x0C)
            frames.append(draw.placed(Frame(
                gba.piece_list(rom, b['oam'] + oa - sp.BASE), 0, dx, dy,
                rom[record - sp.BASE + 0x11] != 0,
                rom[record - sp.BASE + 0x12] != 0)))
        left, top, width, height = draw.bounds(
            [p for pieces in frames for p in pieces])
        box = left - 1, top - 1, width + 2, height + 2
        pictures, how = [], []
        for (row, column, record), pieces in zip(chosen, frames):
            at = b['tiles'] - sp.BASE + struct.unpack_from(
                '<I', rom, record - sp.BASE)[0]
            end = max(p.tile + p.w * p.h // 64 for p in pieces)
            tiles = Tiles(gba.tiles(rom[at:at + 32 * end], 4), 4, at)

            def key(i, at=at):
                return at + i // 2, i & 1

            found = cut.places(tiles, pieces, box, key)
            theirs = {(x - box[0], y - box[1]): under for (x, y), under
                      in sheetimport.layers(rom, b, record).items()}
            dots += len(theirs)
            stacked += sum(len(u) > 1 for u in theirs.values())
            if {at_: [k for k, _ in u]
                    for at_, u in found.under.items()} \
                    != {at_: u[::-1] for at_, u in theirs.items()}:
                unlike.append((number, row, column))
            old = draw.compose(tiles.pixels, pieces, box).numbers
            pictures.append(('set: row %d, column %d' % (row, column), found,
                             old))
            how.append((tiles, pieces, box, key))
        cells = {}
        meta = {'set': number, 'anchor': [-box[0], -box[1]],
                'rows': [{'action': a} for a, _ in actions]}
        sheetimport._read = lambda rom, b, folder: (meta, cells, None)
        sheetimport._side_effects = lambda *a: {}
        editor = Editor(pictures, number, rows=False)
        for trial in range(12):
            new = editor.trial()
            for (row, column, record), a in zip(chosen, new):
                ys, xs = np.nonzero(a)
                cells[column, row] = record, dict(zip(
                    zip((xs + box[0]).tolist(), (ys + box[1]).tolist()),
                    a[ys, xs].tolist()))
            theirs, why = outcome(
                lambda: sheetimport.plan(rom, ['set'])[0])
            if why:
                why = why.replace('object of the frame', 'piece') \
                    .replace('overlapping objects', 'overlapping pieces')
            mine, mine_why = outcome(lambda: cut.changes(
                [(*p, a) for p, a in zip(pictures, new)]))
            tally(seen, theirs, why)
            if (mine, mine_why) != (theirs, why):
                bad.append((number, trial, why, mine_why))
            elif mine_why is None:
                for h, (_, _, old), a in zip(how, pictures, new):
                    if not (recomposed(h, mine) == a)[old != a].all():
                        redrawn.append((number, trial))
    sheetimport._read, sheetimport._side_effects = keep
    t.check('places() of sprite frames is sheetimport\'s tile pixels (%d of '
            '%d dots have two objects, where its order is the reverse)'
            % (stacked, dots), not unlike, str(unlike[:5]))
    t.check('changes() of %d sprite sets as sheetimport.plan: %s'
            % (len(numbers), ', '.join('%d %s' % (seen[k], k) for k in seen)),
            not bad and 'stored' in seen and 'two ways: ' in seen,
            '%d differ: %s' % (len(bad), bad[:3]))
    t.check('the changed tiles of the sprites draw the new numbers',
            not redrawn, str(redrawn[:5]))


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
    bank_edits(rom, screens_export.Store(rom))
    sprite_edits(rom)
    t.check('source read back through the tiles gives numbers, in %d drawings'
            % drawn_count[0], not wrong_source, str(wrong_source[:5]))
    t.finish()


if __name__ == '__main__':
    main()
