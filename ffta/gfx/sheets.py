#!/usr/bin/env python3
"""Unit sprites as sheets a person can read: one folder a set, holding
sheet.png and sprite.json.

    python -m ffta.gfx.sheets OUTDIR [SET ...]

sheet.png is indexed, colour 0 clear.  A row is an action of the set, its
cells that action's pictures in order (a frame showing nothing gets no cell),
and every cell has the same size with the unit's position at the same place
(`anchor`).  sprite.json says which cell each frame shows.

sprite.json:
  cell      [width, height]
  anchor    [x, y] of the unit's position in a cell
  palettes  [{"users": [...], "colours": [[r, g, b] x 16]}]; the first colours
            the PNG
  rows      [{action, animation, view, frames: [{cell: [column, row] or null,
            duration, picture}]}].  `view` front shows facing 0 and, mirrored
            at the anchor, facing 3; back shows facing 1 and, mirrored, 2.
            A null cell is a blank frame.
  sha1      of sheet.png as written, to tell an edited one

A sheet saved with other colours than it was written with (changed palette
entries, or RGB or RGBA) has colours of its own: read() reduces them to 15.
"""
import hashlib
import json
import os
import struct
import sys

from ffta.core.rompath import take_rom
from ffta.gfx import ownpal
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import write_indexed

SHEET, META = 'sheet.png', 'sprite.json'


def palettes(rom, b):
    """{set: [(who, (table, index))]}, the one to show the set in first."""
    jobs, units = {}, {}

    def add(out, number, who, table, index):
        if number != 0xFFFF and (table != b['palettes'] or index <= 2):
            out.setdefault(number, []).append((who, (table, index)))

    for i in range(sp.JOB_COUNT):
        at = sp.JOBS - sp.BASE + i * sp.JOB_REC
        for number, what in ((sp.u16(rom, sp.BASE + at + 7), 'job %d' % i),
                             (sp.u16(rom, sp.BASE + at + 9),
                              'job %d in water' % i)):
            add(jobs, number, what + ', player', b['palettes'],
                rom[at + 0x0B] & 15)
            add(jobs, number, what + ', enemy', b['palettes'],
                rom[at + 0x0B] >> 4)
    for i in range(sp.UNIT_FIRST, sp.UNIT_LAST + 1):
        at = sp.UNITS - sp.BASE + i * sp.UNIT_REC
        number, water, word = struct.unpack_from('<3H', rom, at + 4)
        own = word >> 4 & 0xFF
        where = (b['special_palettes'], own - 1) if own \
            else (b['palettes'], word & 15)
        add(units, number, 'unit %d' % i, *where)
        add(units, water, 'unit %d in water' % i, *where)
    return {n: jobs.get(n, []) + units.get(n, [])
            for n in jobs.keys() | units.keys()}


def picture(rom, b, record):
    """{(x, y): colour number} of the frame whose record is at `record`, from
    the unit's position, as facing 0 and 1 show it."""
    tiles, oam = struct.unpack_from('<2I', rom, record - sp.BASE)
    tiles += b['tiles'] - sp.BASE
    dx, dy = struct.unpack_from('<2h', rom, record - sp.BASE + 0x0C)
    mirror = bool(rom[record - sp.BASE + 0x11])
    flip = bool(rom[record - sp.BASE + 0x12])
    out = {}
    # the first object is in front, so it is drawn last
    for x, y, w, h, tile in reversed(sp.frame_sprites(rom, b['oam'] + oam)):
        y = y - 256 if y >= 128 else y
        # a frame's flips turn each object about the unit's place; the
        # offset is added after
        if mirror:
            x = -x - w
        if flip:
            y = -y - h
        x, y = x + dx, y + dy
        for row in range(h):
            for column in range(w):
                px = w - 1 - column if mirror else column
                py = h - 1 - row if flip else row
                at = tiles + (tile + py // 8 * (w // 8) + px // 8) * 32 \
                    + py % 8 * 4 + px % 8 // 2
                v = rom[at] >> 4 * (px & 1) & 15
                if v:
                    out[x + column, y + row] = v
    return out


def actions(rom, b, number, sets=None):
    """[(action, [[duration, record or None for a blank]])] of a set."""
    out = []
    for action, anim in sp.every(rom, b, number, sets):
        frames = []
        for f in range(sp.u16(rom, anim)):
            record = anim + 4 + sp.FRAME_REC * f
            duration, command = rom[record - sp.BASE + 8:record - sp.BASE + 10]
            if command == sp.EVENT:
                if frames:              # the picture before stays
                    frames[-1][0] += duration
                continue
            frames.append([duration,
                           None if command == sp.BLANK
                           or sp.empty(rom, record) else record])
        if frames:
            out.append((action, frames))
    return out


def read(path, meta):
    """(rows of colour numbers, None) of a sheet in the exported palette, else
    (rows, its own colours: at most 15 BGR555 of the numbers 1..).  ValueError
    for a sheet of another size."""
    expected = [tuple(c) for c in meta['palettes'][0]['colours']]
    try:
        rows, colours = ownpal.exported(path, expected), None
        if rows is None:
            pictures = [ownpal.load(path)]
            ownpal._background(pictures)
            colours, (rows,) = ownpal.quantize(pictures, 15)
    except IndexError:
        raise ValueError('%s: a pixel has a colour the palette lacks' % path)
    width, height = meta['cell']
    want = across(meta) * width, len(meta['rows']) * height
    if (len(rows[0]), len(rows)) != want:
        raise ValueError('%s: the sheet is %dx%d, it must stay %dx%d'
                         % ((path, len(rows[0]), len(rows)) + want))
    return rows, colours


def edited(folder):
    """(meta, rows, own colours or None) of a sheet changed since it was
    written, else None."""
    try:
        with open(os.path.join(folder, META)) as f:
            meta = json.load(f)
        path = os.path.join(folder, SHEET)
        with open(path, 'rb') as f:
            if hashlib.sha1(f.read()).hexdigest() == meta['sha1']:
                return None
    except OSError:
        return None
    return (meta, *read(path, meta))


def across(meta):
    """The number of columns of a set's sheet."""
    return max(sum(1 for f in r['frames'] if f['cell']) for r in meta['rows'])


def export_set(rom, number, folder, b, colours):
    """Write one set; False if it has no picture."""
    rows = actions(rom, b, number)
    drawn = {record: picture(rom, b, record)
             for _, frames in rows for _, record in frames if record}
    points = [p for pixels in drawn.values() for p in pixels]
    if not points:
        return False
    left, top = min(x for x, _ in points), min(y for _, y in points)
    width = max(x for x, _ in points) - left + 1
    height = max(y for _, y in points) - top + 1
    columns = max(sum(1 for _, record in frames if drawn.get(record))
                  for _, frames in rows)
    sheet = [bytearray(columns * width) for _ in range(len(rows) * height)]

    meta = []
    for row, (action, frames) in enumerate(rows):
        cells, column = [], 0
        for duration, record in frames:
            cell = {'cell': None, 'duration': duration}
            if drawn.get(record):
                for (x, y), v in drawn[record].items():
                    sheet[row * height + y - top][column * width + x - left] = v
                tiles, oam = struct.unpack_from('<2I', rom, record - sp.BASE)
                cell['cell'] = [column, row]
                cell['picture'] = '%08X_%08X' % (b['tiles'] + tiles,
                                                 b['oam'] + oam)
                column += 1
            cells.append(cell)
        layer, plain = divmod(action, sp.LAYER)
        meta.append({'action': action, 'animation': plain // 2,
                     'view': 'back' if plain & 1 else 'front',
                     'frames': cells, **({'layer': layer} if layer else {})})

    shown = []
    for who, (table, index) in colours.get(number) \
            or [('no known user', (b['palettes'], 0))]:
        found = [list(c) for c in sp.palette(rom, table, index)]
        same = next((p for p in shown if p['colours'] == found), None)
        if same:
            same['users'].append(who)
        else:
            shown.append({'users': [who], 'colours': found})

    path = os.path.join(folder, SHEET)
    write_indexed(path, sheet, shown[0]['colours'], transparent=[0])
    with open(path, 'rb') as f:
        digest = hashlib.sha1(f.read()).hexdigest()
    with open(os.path.join(folder, META), 'w', newline='\n') as f:
        json.dump({'set': number, 'cell': [width, height],
                   'anchor': [-left, -top], 'palettes': shown, 'rows': meta,
                   'sha1': digest}, f, separators=(',', ':'))
    return True


def export(rom, outdir, only=None):
    """Write every set (or `only`) to OUTDIR/NNN; the numbers written."""
    b = sp.bases(rom)
    colours = palettes(rom, b)
    numbers = only or range(len(sp.sprite_sets(rom, b)))
    return [n for n in numbers
            if export_set(rom, n, os.path.join(outdir, '%03d' % n), b, colours)]


def main(argv):
    rom_path, argv = take_rom(argv)
    if not argv:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    done = export(rom, argv[0], [int(a) for a in argv[1:]])
    print('%d sheets -> %s' % (len(done), argv[0]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
