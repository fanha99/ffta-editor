#!/usr/bin/env python3
"""The screens' bank sheets (ffta/gfx/banks.py, bankimport.py): exported,
edited, written back into the tiles.

    python tests/bankimport_test.py
"""
import os
import re

import testlib as t

from ffta.gfx import bankimport, banks, screens_import
from ffta.gfx import screens_export as X
from ffta.gfx.screens_gba import read_indexed, write_indexed

rom = t.rom()
out = os.path.dirname(t.work('bankimport', 'screens', 'x'))
banks.export(rom, os.path.join(out, 'banks'))
bankimport.export_coverage(rom, out)
store = X.Store(rom)
composed = {p.name: p for p in bankimport.pictures(rom, store)}

w, changed = screens_import.apply(rom, out)
t.check('unedited pictures build the same ROM',
        not changed and bytes(w.rom) == rom, str(changed))
same = all([bytes(r) for r in read_indexed(os.path.join(out, n + '.png'))[0]]
           == [bytes(r) for r in p.render()] for n, p in composed.items())
t.check('%d bank sheets are what their pieces draw' % len(composed), same)


def path(name):
    return os.path.join(out, name + '.png')


class Edit:
    """Pixels of some pictures changed for one import."""

    def __init__(self, *edits, size=None):
        self.edits, self.size = edits, size

    def __enter__(self):
        self.kept = {}
        for name, x, y, v in self.edits:
            if name not in self.kept:
                with open(path(name), 'rb') as f:
                    self.kept[name] = f.read()
            rows, colours = read_indexed(path(name))
            rows = [bytearray(r) for r in rows]
            if self.size:
                rows = rows[:-8]
            else:
                rows[y][x] = v
            write_indexed(path(name), rows, colours,
                          transparent=list(range(0, len(colours), 16)))
        try:
            w, self.changed = screens_import.apply(rom, out)
            self.image, self.log, self.error = bytes(w.rom), w.log, None
        except SystemExit as e:
            self.image, self.log, self.error = None, [], str(e)
        return self

    def __exit__(self, *exc):
        for name, data in self.kept.items():
            with open(path(name), 'wb') as f:
                f.write(data)


def rows_of(image, name, log=()):
    """The sheet as `image` draws it, a moved block read where it went."""
    moved = {m[0].upper(): m[1] for line in log
             for m in re.findall(r'moved (0x\w+) -> (0x\w+)', line)}
    entry = next(e for e in banks.known()
                 if 'banks/%s/sheet' % e['name'] == name)
    tiles = [dict(x, source=moved.get(x['source'].upper(), x['source']))
             for x in entry['tiles']]
    s = X.Store(image)
    return bankimport.picture(image, s, dict(entry, tiles=tiles)).render()


def shows(sources):
    """The tile pixel that shows where `sources` of a Picture's places lie."""
    for source, _ in reversed(sources):
        if bankimport.value(source):
            return source
    return None


def places(p):
    """{tile pixel: [(x, y)]} of the pixels that show."""
    found = {}
    for (x, y), sources in sorted(p.places.items()):
        source = shows(sources)
        if source:
            found.setdefault(source, []).append((x, y))
    return found


def other(p, x, y):
    """Another colour of the bank shown at (x, y)."""
    v = p.render()[y][x]
    return (v & 0xF0) + (v & 15) % 15 + 1


def one_tile_two_places():
    for name, p in composed.items():
        if p.bpp == 4:
            for source, at in places(p).items():
                if len(at) > 1:
                    return name, p, at
    raise AssertionError('no tile shows twice')


name, p, at = one_tile_two_places()
(x, y), (x2, y2) = at[0], at[1]
with Edit((name, x, y, other(p, x, y))) as e:
    t.check('one pixel of %s is written' % name,
            e.error is None and e.changed == [name]
            and sum(a != b for a, b in zip(e.image, rom)) >= 1, str(e.error))
    if e.image:
        got = rows_of(e.image, name, e.log)
        t.check('it shows at every place of the tile',
                got[y][x] == other(p, x, y)
                and got[y2][x2] & 15 == got[y][x] & 15)
with Edit((name, x, y, other(p, x, y)), (name, x2, y2, 0)) as e:
    t.check('two changes of one tile pixel are refused',
            e.error and 'two ways' in e.error, str(e.error))

name, p = next((n, p) for n, p in composed.items()
               if n == 'banks/title/menu_words/sheet')
hole = next((x, y) for y in range(p.height) for x in range(p.width)
            if (x, y) not in p.places)
with Edit((name, hole[0], hole[1], 1)) as e:
    t.check('a pixel no piece covers is refused',
            e.error and 'no piece' in e.error, str(e.error))
with Edit((name, 0, 0, 0), size=True) as e:
    t.check('another size is refused',
            e.error and 'must stay' in e.error, str(e.error))
x, y = next(at for at, s in sorted(p.places.items())
            if shows(s))
bank = p.render()[y][x] >> 4
with Edit((name, x, y, ((bank + 1) % 16) * 16 + 1)) as e:
    t.check('a colour of another bank is refused',
            e.error is not None, str(e.error))

# a clear piece of one cell reaching into the next takes nothing drawn there
def cell_of(p, x, y):
    return next((c for c, _ in p.cells
                 if 0 <= x - c[0] < c[2] and 0 <= y - c[1] < c[3]), None)


def reached():
    for name, p in composed.items():
        for cell, found in p.cells:
            for _, _, x, y, _, _, bank in found:
                for at in ((x + i, y + j) for j in range(8) for i in range(8)):
                    if p.bpp == 4 and p._inside(*at) and at not in p.places \
                            and cell_of(p, *at) not in (None, cell):
                        return name, at, bank
    raise AssertionError('no piece reaches into another cell')


name, (x, y), bank = reached()
with Edit((name, x, y, bank * 16 + 1)) as e:
    t.check('a pixel only a piece of another cell reaches is refused',
            e.error and 'no piece' in e.error, str(e.error))

# the same tile pixel from a composed picture and from its loose sheet
sheet = 'menu/obj_b'
item = next(s for s in screens_import.A.SHEETS if s.name == sheet)
store = X.Store(rom)
loose = {}
for cx, cy, r, off, bank, _, _ in screens_import.cells(store, item):
    if r is None:
        continue
    for j in range(8):
        for i in range(8):
            s = bankimport.pixel(r, off, item.bpp, i, j)
            loose[s[0].addr, s[1], s[2]] = cx + i, cy + j, bank
os.makedirs(os.path.join(out, 'menu'), exist_ok=True)
write_indexed(path(sheet), X.render_sheet(store, item),
              X.colours(rom, item.pal), [0])
store = X.Store(rom)
composed = {p.name: p for p in bankimport.pictures(rom, store)}
name = 'banks/menu/buttons/sheet'
p = composed[name]
(x, y), source = next(
    (at, shows(s)) for at, s in sorted(p.places.items())
    if shows(s))
lx, ly, bank = loose[source[0].addr, source[1], source[2]]
c = bankimport.value(source) % 15 + 1
in_picture = (name, x, y, (p.render()[y][x] & 0xF0) + c)
with Edit(in_picture, (sheet, lx, ly, bank * 16 + c)) as e:
    t.check('the same change in both is taken', e.error is None, str(e.error))
    both = e.image
with Edit(in_picture) as e:
    t.check('and is what the picture alone writes', e.image == both)
with Edit(in_picture, (sheet, lx, ly, bank * 16 + c % 15 + 1)) as e:
    t.check('different changes in both are refused',
            e.error and 'two ways' in e.error and sheet in e.error
            and name in e.error, str(e.error))
with Edit((sheet, lx, ly, bank * 16 + c)) as e:
    t.check('a change of the sheet reports the pictures it reaches',
            e.error is None and any(name in line for line in e.log),
            str(e.log))

# a background tilemap: its flipped and shared tiles
name = 'banks/menu/name_plate/sheet'
p = composed[name]
x, y = next(at for at, s in sorted(p.places.items())
            if shows(s))
v = other(p, x, y)
with Edit((name, x, y, v)) as e:
    t.check('a tilemap picture is written',
            e.error is None and rows_of(e.image, name, e.log)[y][x] == v,
            str(e.error))

# a piece bank sheet
name = 'banks/menu/unit_oval/sheet'
p = composed[name]
x, y = next(at for at, s in sorted(p.places.items())
            if shows(s))
v = other(p, x, y)
with Edit((name, x, y, v)) as e:
    t.check('a piece bank sheet is written',
            e.error is None and rows_of(e.image, name, e.log)[y][x] == v,
            str(e.error))

# rectangles the code lays out
name = 'banks/menu/ability_labels/sheet'
p = composed[name]
t.check('every tile of the rectangles is a piece of its own block',
        len(p.pieces) == 33 and len({off for _, off, *_ in p.pieces}) == 33)
x, y = next(at for at, s in sorted(p.places.items())
            if shows(s))
v = other(p, x, y)
with Edit((name, x, y, v)) as e:
    t.check('a picture of rectangles is written',
            e.error is None and rows_of(e.image, name, e.log)[y][x] == v,
            str(e.error))
t.finish()
