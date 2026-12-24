#!/usr/bin/env python3
"""Write edited screens_export.py PNGs back into a copy of the ROM.

    python -m ffta.gfx.screens_import ROM DIR OUT.gba [--force] [--remap]

DIR is an export directory; the bank sheets under DIR/banks are written too
(ffta/gfx/bankimport.py).  PNGs that are missing are left alone, and so are
pixels that still match the ROM, so an untouched export gives a byte-identical
image.  --force stores every compressed block again even when unchanged, which
exercises the compressors and relocation (the pictures must not change).

--remap writes tilemaps too, so that a picture with a tilemap can be drawn
anew: the PNGs are then what appears, anywhere on them.  A changed picture is
rebuilt together with those that share its tiles.  The limit is the number of
different 8x8 tiles (flipped copies count once) the original block holds; each
4bpp cell takes its colours from one bank.  Sheets have no tilemap and follow
the rules below either way.

Rules, each refused with a message:
  - a picture keeps its size;
  - a pixel uses colour 0 or a colour of its tile's own 16-colour bank
    (palettes are not written);
  - without --remap, a tile drawn in several places must be edited the same way
    in each place that is edited (the other places change with it), and nothing
    can be drawn where the tilemap or sheet has no tile.
"""
import os
import struct
import sys


from ffta.gfx import bankimport
from ffta.gfx import screens_assets as A
from ffta.gfx import screens_export as E
from ffta.gfx.screens_codec import Writer
from ffta.gfx.screens_gba import put_tile, read_indexed, tile


def fail(message):
    raise SystemExit('screens_import: ' + message)


def block(img, x, y):
    return [list(img[y + j][x:x + 8]) for j in range(8)]


def cells(store, item):
    """(x, y, resource, byte offset in it or None, bank, hflip, vflip) for each
    8x8 cell of an exported picture or sheet."""
    size = 8 * item.bpp
    if isinstance(item, A.Sheet):
        r, a, b = store.tiles(item.tiles)
        pos, w, h = E.sheet_layout(item, (b - a) // size)
        used = {}
        for n, (x, y, bank) in enumerate(pos):
            used[(x, y)] = (r, a + n * size, 0 if item.bpp == 8 else bank)
        for y in range(h):
            for x in range(w):
                r_, off, bank = used.get((x, y), (None, None, 0))
                yield x * 8, y * 8, r_, off, bank, False, False
        return
    _, entries = E.map_entries(store, item.map)
    slots = {}                      # tile number -> (resource, byte offset)
    for t in item.tiles:
        r, a, b = store.tiles(t)
        for n in range((b - a) // size):
            slots[t.at + n] = (r, a + n * size)
    for i, e in enumerate(entries[:len(entries) // item.map.width
                                  * item.map.width]):
        r, off = slots.get(e & 0x3FF, (None, None))
        yield (i % item.map.width * 8, i // item.map.width * 8, r, off,
               e >> 12 if item.bpp == 4 else 0, bool(e & 0x400),
               bool(e & 0x800))


def flipped(rows, flip):
    """`rows` mirrored: bit 0 of `flip` left-right, bit 1 top-bottom."""
    if flip & 2:
        rows = rows[::-1]
    if flip & 1:
        rows = [row[::-1] for row in rows]
    return tuple(tuple(row) for row in rows)


def remap(store, group, images, drawn):
    """Draw `images` for the pictures of `group`, which share their tiles,
    writing both the tiles and the tilemaps."""
    names = ', '.join(item.name for item in group)
    bpp = group[0].bpp
    size = 8 * bpp
    slots = {}                      # tile number -> (resource, byte offset)
    for t in group[0].tiles:
        r, a, b = store.tiles(t)
        for n in range((b - a) // size):
            slots[t.at + n] = (r, a + n * size)

    def pixels(number):
        r, off = slots[number]
        return tile(r.data, off // size, bpp)

    claimed, used, wanted = set(), set(), []
    for item in group:
        old = E.render_picture(store, item)
        new = images[item.name]
        r, entries = E.map_entries(store, item.map)
        width = item.map.width
        blank = None                # an entry that draws nothing
        for i, e in enumerate(entries[:len(entries) // width * width]):
            x, y = i % width * 8, i // width * 8
            got = block(new, x, y)
            number = e & 0x3FF
            if number in slots:
                used.add(number)
            elif blank is None:
                blank = e
            if got == block(old, x, y):
                claimed.add(number)
            else:
                wanted.append((item, r, i, x, y, got))
        images[item.name, 'blank'] = blank

    patterns = {}                   # pixels -> (tile number, flip bits)

    def offer(number):
        rows = pixels(number)
        for flip in range(4):
            patterns.setdefault(flipped(rows, flip), (number, flip))

    for number in sorted(claimed & set(slots)):
        offer(number)
    pending = []
    for item, r, i, x, y, got in wanted:
        bank = 0
        if bpp == 4:
            banks = {p >> 4 for row in got for p in row if p}
            if len(banks) > 1 or any(p and not p & 15
                                     for row in got for p in row):
                fail('%s at %d,%d: one 8x8 cell takes its colours from one '
                     '16-colour bank' % (item.name, x, y))
            bank = banks.pop() if banks else 0
            got = [[p & 15 for p in row] for row in got]
        blank = images[item.name, 'blank']
        if blank is not None and not any(map(any, got)):
            struct.pack_into('<H', r.data, 2 * i, blank)
            continue
        pending.append((r, i, flipped(got, 0), bank))

    # keep what the block already holds where the new picture uses it again
    held = {}
    for number in sorted(set(slots) - claimed):
        rows = pixels(number)
        for flip in range(4):
            held.setdefault(flipped(rows, flip), number)
    for _, _, rows, _ in pending:
        if rows not in patterns and rows in held:
            claimed.add(held[rows])
            offer(held[rows])

    # tiles this edit stops using first; then ones no map ever named
    def taken(number):
        r, off = slots[number]
        return r.codec == 'raw' and any(
            o is not r and x < r.addr + off + size and r.addr + off < y
            for o, spans in drawn.items() for x, y in spans)

    free = sorted((n for n in set(slots) - claimed if not taken(n)),
                  key=lambda n: (n not in used, n))
    missing = {min(flipped(rows, f) for f in range(4))
               for _, _, rows, _ in pending if rows not in patterns}
    if len(missing) > len(free):
        fail('%s: %d more different tiles than the block of %d holds'
             % (names, len(missing) - len(free), len(slots)))
    for r, i, rows, bank in pending:
        if rows not in patterns:
            number = free.pop(0)
            tiles, off = slots[number]
            put_tile(tiles.data, off // size, bpp, rows)
            offer(number)
        number, flip = patterns[rows]
        struct.pack_into('<H', r.data, 2 * i,
                         number | flip << 10 | bank << 12)


def apply(rom, indir, force=False, builder=None, redraw=False):
    """Returns (writer, names of the PNGs that had changes)."""
    store = E.Store(rom)
    edits = {}                      # (resource, offset) -> (rows, where)
    changed = []
    redrawn = {}                    # tiles -> {name: new picture}
    for item in E.pictures(rom) + A.SHEETS:
        render = E.render_sheet if isinstance(item, A.Sheet) \
            else E.render_picture
        path = os.path.join(indir, item.name + '.png')
        if not os.path.exists(path):
            continue
        old = render(store, item)
        new, _ = read_indexed(path)
        if (len(new), len(new[0])) != (len(old), len(old[0])):
            fail('%s is %dx%d, must stay %dx%d'
                 % (item.name, len(new[0]), len(new), len(old[0]), len(old)))
        if all(list(a) == list(b) for a, b in zip(old, new)):
            continue
        changed.append(item.name)
        if redraw and not isinstance(item, A.Sheet):
            redrawn.setdefault(tuple(item.tiles), {})[item.name] = new
            continue
        for x, y, r, off, bank, hf, vf in cells(store, item):
            got = block(new, x, y)
            if got == block(old, x, y):
                continue
            where = '%s at %d,%d' % (item.name, x, y)
            if r is None:
                fail('%s: there is no tile there to draw on' % where)
            if item.bpp == 4:
                for p in (p for row in got for p in row):
                    if p and (p >> 4 != bank or not p & 15):
                        fail('%s: colour %d is not in bank %d (%d..%d, or 0)'
                             % (where, p, bank, 16 * bank + 1, 16 * bank + 15))
                got = [[p & 15 for p in row] for row in got]
            if vf:
                got = got[::-1]
            if hf:
                got = [row[::-1] for row in got]
            key = (r, off, item.bpp)
            if key in edits and edits[key][0] != got:
                fail('%s and %s are one tile, edited two ways'
                     % (edits[key][1], where))
            edits[key] = (got, where)
    try:
        pixels, sheeted = bankimport.plan(rom, store, indir, edits)
    except ValueError as e:
        fail(str(e))
    for (r, off, bpp), (rows, _) in edits.items():
        put_tile(r.data, off // (8 * bpp), bpp, rows)
    for source, v in pixels.items():
        bankimport.put(source, v)
    changed += sheeted
    if redrawn:
        load(rom, store)
        drawn = shown(rom, store)
        for tiles, images in redrawn.items():
            group = [p for p in E.pictures(rom) if tuple(p.tiles) == tiles]
            for item in group:
                images.setdefault(item.name, E.render_picture(store, item))
            remap(store, group, images, drawn)
    refuse_shared_bytes(rom, store)
    also = bankimport.affected(rom, store, indir)
    w = Writer(rom, builder)
    for r in list(store.cache.values()):
        r.store(w, force)
    if also:
        line = 'also changes through shared tiles: ' + ', '.join(also)
        w.log.append(line)
        if builder is not None:
            builder.notes = getattr(builder, 'notes', []) + [line]
    return w, changed


def load(rom, store):
    """Decode every block, so that overlaps between raw ones can be seen."""
    for item in E.pictures(rom) + A.SHEETS:
        if isinstance(item, A.Sheet):
            store.tiles(item.tiles)
        else:
            for t in item.tiles:
                store.tiles(t)
            E.map_entries(store, item.map)


def shown(rom, store):
    """{raw block: [(start, end)] of the addresses some picture draws from}.
    A tile block may be declared longer than what its maps name, and run into
    the next block."""
    out = {}

    def add(r, a, b):
        if r.codec == 'raw':
            out.setdefault(r, []).append((r.addr + a, r.addr + b))

    for item in E.pictures(rom) + A.SHEETS:
        if isinstance(item, A.Sheet):
            add(*store.tiles(item.tiles))
            continue
        r, entries = E.map_entries(store, item.map)
        add(r, 0, len(r.data))
        named = {e & 0x3FF for e in entries}
        size = 8 * item.bpp
        for t in item.tiles:
            r, a, b = store.tiles(t)
            for n in range((b - a) // size):
                if t.at + n in named:
                    add(r, a + n * size, a + (n + 1) * size)
    return out


def refuse_shared_bytes(rom, store):
    """A byte two raw blocks both claim cannot be edited: changing one picture
    would change the other (or its tilemap)."""
    load(rom, store)
    drawn = shown(rom, store)
    raws = [r for r in store.cache.values() if r.codec == 'raw']
    for r in raws:
        for i, (a, b) in enumerate(zip(r.original, r.data)):
            if a == b:
                continue
            at = r.addr + i
            for other, spans in drawn.items():
                if other is not r and any(x <= at < y for x, y in spans):
                    fail('byte 0x%08X belongs to the blocks at 0x%08X and '
                         '0x%08X; leave that tile alone'
                         % (at, r.addr, other.addr))


def main(argv):
    force, redraw = '--force' in argv, '--remap' in argv
    argv = [a for a in argv if a not in ('--force', '--remap')]
    if len(argv) != 3:
        print(__doc__)
        return 2
    src, indir, out = argv
    if os.path.exists(out) and os.path.samefile(src, out):
        fail('refusing to overwrite the source ROM')
    with open(src, 'rb') as f:
        rom = f.read()
    w, changed = apply(rom, indir, force, redraw=redraw)
    with open(out, 'wb') as f:
        f.write(w.rom)
    for line in w.log:
        print('  ' + line)
    print('%d PNG(s) changed -> %s' % (len(changed), out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
