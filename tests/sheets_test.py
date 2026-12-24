#!/usr/bin/env python3
"""ffta/gfx/sheets.py and sheetimport.py: sheets against the scene renderer,
the way back into the tiles, and what it refuses.

    python tests/sheets_test.py
"""
import json
import os
import shutil
import struct
from array import array

import testlib as t
from ffta.gfx import sheetimport, sheets
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.scene import stage

SAMPLE = 8          # every SAMPLE-th set is set against the renderer


def has_qt():
    try:
        import PySide6                                          # noqa: F401
    except ImportError:
        print('(no PySide6: the sheets are not compared with the renderer)')
        return False
    return True


class Set:
    """An exported folder, its cells open to change."""

    def __init__(self, folder):
        self.folder = folder
        with open(os.path.join(folder, sheets.META)) as f:
            self.meta = json.load(f)
        self.rows, self.pal = read_indexed(os.path.join(folder, sheets.SHEET))
        self.width, self.height = self.meta['cell']
        self.cells = {tuple(frame['cell']): frame
                      for row in self.meta['rows']
                      for frame in row['frames'] if frame['cell']}

    def pixels(self, column, row):
        """{(x, y) from the unit's position: colour number} of a cell."""
        ax, ay = self.meta['anchor']
        left, top = column * self.width, row * self.height
        return {(x - ax, y - ay): self.rows[top + y][left + x]
                for y in range(self.height) for x in range(self.width)
                if self.rows[top + y][left + x]}

    def put(self, column, row, p, v):
        ax, ay = self.meta['anchor']
        self.rows[row * self.height + p[1] + ay][column * self.width
                                                 + p[0] + ax] = v

    def save(self, folder):
        os.makedirs(folder, exist_ok=True)
        shutil.copy(os.path.join(self.folder, sheets.META), folder)
        write_indexed(os.path.join(folder, sheets.SHEET), self.rows, self.pal,
                      transparent=[0])
        return folder


def composed(pieces):
    """{(x, y): ARGB} of the renderer's pieces."""
    from PySide6.QtGui import QImage
    out = {}
    for image, left, top in pieces:
        image = image.convertToFormat(QImage.Format_ARGB32)
        data = array('I', bytes(image.constBits()))
        width = image.width()
        for i, v in enumerate(data):
            if v >> 24:
                out[left + i % width, top + i // width] = v
    return out


def renderer_checks(rom, base, numbers):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from ffta.ui.stageview import View
    view = View(rom)
    b = sp.bases(rom)
    colours = sheets.palettes(rom, b)
    wrong, compared = [], 0
    for number in numbers:
        found = Set(os.path.join(base, '%03d' % number))
        where = colours.get(number, [('', (b['palettes'], 0))])[0][1]
        table = [0] + [0xFF000000 | r << 16 | g << 8 | b_
                       for r, g, b_ in sp.palette(rom, *where)[1:]]
        for r, row in enumerate(found.meta['rows']):
            back = row['view'] == 'back'
            for facing in (1, 2) if back else (0, 3):
                layer = row.get('layer', 0)
                if stage.action_of(row['animation'], facing) \
                        != row['action'] - sp.LAYER * layer:
                    wrong.append((number, r, facing, 'action'))
                over = None if not layer else view.data.layers(
                    number, row['action'] - sp.LAYER * layer)[
                        0 if layer == 1 else -1]
                frames = view._frames(number, (where[0] == b['special_palettes'],
                                               where[1]), row['action'], facing,
                                      over)
                if [d for d, _ in frames] \
                        != [f['duration'] for f in row['frames']]:
                    wrong.append((number, r, facing, 'durations'))
                    continue
                for c, (_, pieces) in enumerate(frames):
                    cell = row['frames'][c]['cell']
                    want = {(-x - 1 if facing & 2 else x, y): table[v]
                            for (x, y), v in (found.pixels(*cell) if cell
                                              else {}).items()}
                    compared += 1
                    if composed(pieces) != want:
                        wrong.append((number, r, facing, c))
    t.check('%d frames of %d sets are the renderer\'s, in all four facings'
            % (compared, len(numbers)), compared and not wrong, wrong[:5])


def covered(rom, b, found, column, row):
    """The places of a cell that an object lies on, those in the cell."""
    record = records(rom, b, found.meta['set'])[column, row]
    ax, ay = found.meta['anchor']
    found = sheetimport.places(rom, b, record,
                               (-ax, -ay, found.width, found.height))
    return {(x - ax, y - ay): s for (x, y), s in found.under.items()}


def records(rom, b, number):
    return {(c, r): record
            for r, (_, frames) in enumerate(sheets.actions(rom, b, number))
            for c, (_, record) in enumerate(frames) if record}


def refused(rom, folders, *words):
    try:
        sheetimport.plan(rom, folders)
    except ValueError as e:
        return all(w in str(e) for w in words), str(e)
    return False, 'not refused'


def refusal_checks(rom, base, temp):
    b = sp.bases(rom)
    source = os.path.join(base, '000')

    found = Set(source)
    at = next(c for c in found.cells
              if len(covered(rom, b, found, *c)) < found.width * found.height)
    ax, ay = found.meta['anchor']
    inside = covered(rom, b, found, *at)
    p = next((x - ax, y - ay) for y in range(found.height)
             for x in range(found.width) if (x - ax, y - ay) not in inside)
    found.put(*at, p, 1)
    outside = found.save(os.path.join(temp, 'outside'))
    t.check('a pixel no object covers is refused, the cell named', *refused(
        rom, [outside], 'row %d, column %d' % at[::-1], 'no object'))

    found = Set(source)
    at = min(found.cells)
    found.put(*at, min(found.pixels(*at)), 16)
    t.check('a colour the palette lacks is refused', *refused(
        rom, [found.save(os.path.join(temp, 'colour'))], 'palette lacks'))

    found = Set(source)
    found.rows = [row + [0] for row in found.rows]
    t.check('a sheet of another size is refused', *refused(
        rom, [found.save(os.path.join(temp, 'size'))], 'must stay'))

    found = Set(source)
    used = next(iter(found.pixels(*min(found.cells)).values()))
    found.pal = list(found.pal)
    found.pal[used] = (1, 2, 3)
    t.check('a changed palette is refused', *refused(
        rom, [found.save(os.path.join(temp, 'palette'))], 'palette'))

    empty = next((c, r) for r in range(len(found.meta['rows']))
                 for c in range(len(found.rows[0]) // found.width)
                 if (c, r) not in found.cells)
    found = Set(source)
    found.rows[empty[1] * found.height][empty[0] * found.width] = 1
    t.check('drawing in a cell with no picture is refused', *refused(
        rom, [found.save(os.path.join(temp, 'empty'))],
        'row %d, column %d' % empty[::-1], 'no picture'))

    # one picture in two cells, painted two ways
    found = Set(source)
    seen = {}
    for cell, frame in sorted(found.cells.items()):
        if frame['picture'] in seen:
            first, second = seen[frame['picture']], cell
            break
        seen[frame['picture']] = cell
    p, v = min(found.pixels(*first).items())
    found.put(*first, p, v % 15 + 1)
    found.put(*second, p, (v + 1) % 15 + 1)
    two = found.save(os.path.join(temp, 'two'))
    t.check('two colours for one tile pixel are refused, both cells named',
            *refused(rom, [two], 'row %d, column %d' % first[::-1],
                     'row %d, column %d' % second[::-1], 'two ways'))

    out = os.path.join(temp, 'refused.gba')
    code, text = t.tool('ffta.gfx.sheetimport', os.path.join(temp, 'size'),
                        source, out, '--rom', t.ROM)
    t.check('nothing is written when a folder is refused',
            code and not os.path.exists(out), text)


def stacked_checks(rom, base, temp):
    """No shipped frame puts an object on another: here the second object of
    one is moved onto the first."""
    b = sp.bases(rom)
    for (column, row), record in sorted(records(rom, b, 0).items()):
        at = b['oam'] - sp.BASE + struct.unpack_from(
            '<I', rom, record - sp.BASE + 4)[0]
        if len(sp.frame_sprites(rom, at + sp.BASE)) > 1:
            break
    image = bytearray(rom)
    image[at + 8:at + 12] = rom[at + 2:at + 6]      # y, shape; x, size
    image = bytes(image)
    x, y, w, h, _ = sp.frame_sprites(image, at + sp.BASE)[0]
    lone = bytearray(image)
    lone[at] = 1                                    # the first object alone
    first = sheets.picture(bytes(lone), b, record)
    both = sheets.picture(image, b, record)
    t.check('of two objects on each other the first is in front',
            first and all(both[p] == v for p, v in first.items()))

    sheets.export(image, os.path.join(temp, 'stacked'), [0])
    found = Set(os.path.join(temp, 'stacked', '000'))
    p, v = min((p, v) for p, v in found.pixels(column, row).items()
               if first.get(p) == v)
    found.put(column, row, p, v % 15 + 1)
    edits, _ = sheetimport.plan(image, [found.save(os.path.join(temp, 'front'))])
    new = sheetimport.patched(image, edits)
    t.check('and a pixel drawn there is written into the first',
            len(edits) == 1
            and sheets.picture(bytes(new), b, record)[p] == v % 15 + 1
            and sheets.picture(
                bytes(sheetimport.patched(bytes(lone), edits)), b,
                record)[p] == v % 15 + 1)


def edit_checks(rom, base, temp):
    b = sp.bases(rom)
    source = os.path.join(base, '000')
    found = Set(source)
    seen = {}
    for cell, frame in sorted(found.cells.items()):
        if frame['picture'] in seen:
            first, repeat = seen[frame['picture']], cell
            break
        seen[frame['picture']] = cell
    p, v = min(found.pixels(*first).items())
    new = v % 15 + 1
    found.put(*first, p, new)
    edited = found.save(os.path.join(temp, 'edited'))
    out = os.path.join(temp, 'edited.gba')
    code, text = t.tool('ffta.gfx.sheetimport', edited, out, '--rom', t.ROM)
    if not t.check('the command writes an image', not code
                   and os.path.exists(out), text):
        return
    with open(out, 'rb') as f:
        image = f.read()
    t.check('one tile pixel is one byte of it, and the input is as it was',
            len(t.diff_offsets(rom, image)) == 1 and t.rom() == rom)
    sheets.export(image, os.path.join(temp, 'again'), [0])
    again = Set(os.path.join(temp, 'again', '000'))
    t.check('the edit is in the next export, in the repeated frame too',
            again.pixels(*first).get(p) == new
            and again.pixels(*repeat).get(p) == new)
    t.check('the next export imports with nothing to change',
            sheetimport.plan(image, [again.folder]) == ({}, {}))
    t.check('the other cells that change are reported',
            'set 0 also changes' in text, text)

    # a pixel cleared, and one drawn where the frame showed nothing
    found = Set(source)
    at = min(found.cells)
    old = found.pixels(*at)
    gone = min(old)
    blank = min(p for p in covered(rom, b, found, *at) if p not in old)
    found.put(*at, gone, 0)
    found.put(*at, blank, 3)
    edits, _ = sheetimport.plan(rom, [found.save(os.path.join(temp, 'clear'))])
    shown = sheets.picture(sheetimport.patched(rom, edits), b,
                           records(rom, b, 0)[at])
    want = dict(old)
    del want[gone]
    want[blank] = 3
    t.check('a pixel cleared and one drawn on empty ground are shown so',
            all(shown.get(p) == want.get(p) for p in (gone, blank)))

    # sets 122 and 123 draw from the same tiles
    found = Set(os.path.join(base, '122'))
    at = min(found.cells)
    p, v = min(found.pixels(*at).items())
    found.put(*at, p, v % 15 + 1)
    edits, effects = sheetimport.plan(
        rom, [found.save(os.path.join(temp, 'shared'))])
    t.check('a set that shares the tiles is reported',
            edits and 123 in effects, sorted(effects))


def main():
    rom = t.rom()
    base = t.work('sheets', 'all', 'x')[:-2]
    temp = t.work('sheets', 'edit', 'x')[:-2]
    shutil.rmtree(base, ignore_errors=True)
    shutil.rmtree(temp, ignore_errors=True)
    os.makedirs(temp, exist_ok=True)

    numbers = sheets.export(rom, base)
    t.check('%d sets exported' % len(numbers), len(numbers) == 244,
            len(numbers))
    if has_qt():
        renderer_checks(rom, base, sorted({*numbers[::SAMPLE], 0, 122}))

    folders = [os.path.join(base, '%03d' % n) for n in numbers]
    edits, effects = sheetimport.plan(rom, folders)
    t.check('every set unedited imports to the same image',
            not edits and not effects
            and sheetimport.patched(rom, edits) == rom, len(edits))

    edit_checks(rom, base, temp)
    stacked_checks(rom, base, temp)
    refusal_checks(rom, base, temp)
    t.finish()


if __name__ == '__main__':
    main()
