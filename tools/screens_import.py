#!/usr/bin/env python3
"""Write edited screens_export.py PNGs back into a copy of the ROM.

    python tools/screens_import.py ROM DIR OUT.gba [--force]

DIR is an export directory; PNGs that are missing are left alone, and so are
pixels that still match the ROM, so an untouched export gives a byte-identical
image.  --force stores every compressed block again even when unchanged, which
exercises the compressors and relocation (the pictures must not change).

Rules, each refused with a message:
  - a picture keeps its size;
  - a pixel uses colour 0 or a colour of its tile's own 16-colour bank
    (palettes are not written);
  - a tile drawn in several places must be edited the same way in each place
    that is edited (the other places change with it);
  - nothing can be drawn where the tilemap or sheet has no tile.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import screens_assets as A
import screens_export as E
from screens_codec import Writer
from screens_gba import put_tile, read_indexed, tile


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


def apply(rom, indir, force=False, builder=None):
    """Returns (writer, names of the PNGs that had changes)."""
    store = E.Store(rom)
    edits = {}                      # (resource, offset) -> (rows, where)
    changed = []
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
    for (r, off, bpp), (rows, _) in edits.items():
        put_tile(r.data, off // (8 * bpp), bpp, rows)
    refuse_shared_bytes(rom, store)
    w = Writer(rom, builder)
    for r in list(store.cache.values()):
        r.store(w, force)
    return w, changed


def refuse_shared_bytes(rom, store):
    """A byte two raw blocks both claim cannot be edited: changing one picture
    would change the other (or its tilemap)."""
    for item in E.pictures(rom) + A.SHEETS:           # load every block
        if isinstance(item, A.Sheet):
            store.tiles(item.tiles)
        else:
            for t in item.tiles:
                store.tiles(t)
            E.map_entries(store, item.map)
    raws = [r for r in store.cache.values() if r.codec == 'raw']
    for r in raws:
        for i, (a, b) in enumerate(zip(r.original, r.data)):
            if a == b:
                continue
            at = r.addr + i
            for other in raws:
                if other is not r and other.addr <= at < other.addr + len(other.data):
                    fail('byte 0x%08X belongs to the blocks at 0x%08X and '
                         '0x%08X; leave that tile alone'
                         % (at, r.addr, other.addr))


def main(argv):
    force = '--force' in argv
    argv = [a for a in argv if a != '--force']
    if len(argv) != 3:
        print(__doc__)
        return 2
    src, indir, out = argv
    if os.path.exists(out) and os.path.samefile(src, out):
        fail('refusing to overwrite the source ROM')
    with open(src, 'rb') as f:
        rom = f.read()
    w, changed = apply(rom, indir, force)
    with open(out, 'wb') as f:
        f.write(w.rom)
    for line in w.log:
        print('  ' + line)
    print('%d PNG(s) changed -> %s' % (len(changed), out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
