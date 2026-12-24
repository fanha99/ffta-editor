#!/usr/bin/env python3
"""Put edited sprite sheets (ffta/gfx/sheets.py) back into the sprite tiles.

    python -m ffta.gfx.sheetimport FOLDER [FOLDER ...] OUT.gba

Only pixels that differ from what the ROM draws are written, in place: tiles,
objects and frames stay as they are.  A tile pixel that shows in several cells
takes the one change made to it; two different changes are refused, as are
pixels no object of the frame covers and another sheet size.  A sheet saved in
other colours (changed palette, RGB, RGBA) is reduced to 15, all the set's
tiles are renumbered and the special units that draw it get that palette
(ffta/gfx/ownpal.py, which refuses a set a job draws).  Other frames that
change because they share tiles are listed.  Nothing is written if anything is
refused.
"""
import json
import os
import struct
import sys

from ffta.core.build import RomBuilder
from ffta.core.rompath import take_rom
from ffta.gfx import ownpal, sheets
from ffta.gfx import sprites as sp


def layers(rom, b, record):
    """{(x, y): [(offset, high nibble), ...]}: the tile pixels that lie at each
    place of a frame, in the order sheets.picture() draws them."""
    tiles, oam = struct.unpack_from('<2I', rom, record - sp.BASE)
    tiles += b['tiles'] - sp.BASE
    dx, dy = struct.unpack_from('<2h', rom, record - sp.BASE + 0x0C)
    mirror = bool(rom[record - sp.BASE + 0x11])
    flip = bool(rom[record - sp.BASE + 0x12])
    out = {}
    for x, y, w, h, tile in sp.frame_sprites(rom, b['oam'] + oam):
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
                out.setdefault((x + column, y + row), []).append((at, px & 1))
    return out


def _value(rom, source):
    at, high = source
    return rom[at] >> 4 * high & 15


def _shown(value, sources, wanted):
    """(colour, source that gives it) with the edits `wanted` made."""
    for source in reversed(sources):
        v = wanted[source][0] if source in wanted else value(source)
        if v:
            return v, source
    return 0, None


def _read(rom, b, folder):
    """(meta, {(column, row): (record, {(x, y): colour})}, own colours or
    None) of a set folder, x and y from the unit's position."""
    with open(os.path.join(folder, sheets.META)) as f:
        meta = json.load(f)
    path = os.path.join(folder, sheets.SHEET)
    rows, own = sheets.read(path, meta)
    width, height = meta['cell']
    columns = sheets.across(meta)

    # the frames of the ROM, which the sheet has to be of
    number = meta['set']
    other = ValueError('%s: sprite.json does not fit set %s of this ROM; '
                       'export it again' % (folder, number))
    if not 0 <= number < len(sp.sprite_sets(rom, b)):
        raise other
    listed = {r['action'] for r in meta['rows']}
    # a sheet exported before the layers lacks their rows
    every = sheets.actions(rom, b, number)
    found = [f for f in every if f[0] < sp.LAYER or f[0] in listed]
    if own is not None and len(found) != len(every):
        raise other                     # every tile is to be renumbered
    if [a for a, _ in found] != [r['action'] for r in meta['rows']]:
        raise other
    records = {}
    for row, ((_, frames), told) in enumerate(zip(found, meta['rows'])):
        if len(frames) != len(told['frames']):
            raise other
        column = 0
        for (_, record), cell in zip(frames, told['frames']):
            shown = record is not None and sheets.picture(rom, b, record)
            if bool(shown) != bool(cell['cell']):
                raise other
            if not shown:
                continue
            if cell['cell'] != [column, row]:
                raise other
            tiles, oam = struct.unpack_from('<2I', rom, record - sp.BASE)
            if cell['picture'] != '%08X_%08X' % (b['tiles'] + tiles,
                                                 b['oam'] + oam):
                raise other
            records[column, row] = record
            column += 1

    left, top = -meta['anchor'][0], -meta['anchor'][1]
    cells = {}
    for row in range(len(meta['rows'])):
        for column in range(columns):
            pixels = {}
            for y in range(height):
                line = rows[row * height + y][column * width:
                                              (column + 1) * width]
                if not any(line):
                    continue
                for x, v in enumerate(line):
                    if not v:
                        continue
                    if (column, row) not in records:
                        raise ValueError(
                            '%s: row %d, column %d, pixel %d,%d: drawn in a '
                            'cell that has no picture' % (folder, row, column,
                                                          x, y))
                    pixels[x + left, y + top] = v
            if (column, row) in records:
                cells[column, row] = records[column, row], pixels
    return meta, cells, own


def plan(rom, folders, own=None):
    """({(offset, high nibble): colour}, side effects) for the set folders.
    `own` gets {set: colours} of the sheets in colours of their own, which are
    refused without it.  Raises ValueError for anything that cannot be
    stored."""
    b = sp.bases(rom)
    read, palettes = [], {}
    for folder in folders:
        meta, cells, colours = _read(rom, b, folder)
        read.append((folder, meta, cells))
        if colours is None:
            continue
        number = meta['set']
        if own is None:
            raise ValueError('%s: the palette was changed; keep the exported '
                             'palette' % folder)
        if number in ownpal.SHARED_TILES:
            raise ValueError('set %d shares its tiles with set %d: keep the '
                             'exported palette'
                             % (number, ownpal.SHARED_TILES[number]))
        palettes[number] = colours
    drawn = {}                      # record -> layers()

    def of(record):
        if record not in drawn:
            drawn[record] = layers(rom, b, record)
        return drawn[record]

    changes = []        # (who, x, y in the cell, sources, was, now)
    for folder, meta, cells in read:
        ax, ay = meta['anchor']
        for (column, row), (record, pixels) in sorted(
                cells.items(), key=lambda c: (c[0][1], c[0][0])):
            who = '%s: row %d, column %d' % (folder, row, column)
            was = sheets.picture(rom, b, record)
            if was == pixels:
                continue
            places = of(record)
            for p in sorted(pixels.keys() | was.keys(),
                            key=lambda p: (p[1], p[0])):
                v, old = pixels.get(p, 0), was.get(p, 0)
                if v == old:
                    continue
                x, y = p[0] + ax, p[1] + ay
                if p not in places:
                    raise ValueError('%s, pixel %d,%d: no object of the frame '
                                     'covers it, it cannot be stored'
                                     % (who, x, y))
                changes.append((who, x, y, places[p], old, v))

    edits = resolve(lambda source: _value(rom, source), changes)
    effects = _side_effects(rom, b, edits, read)
    if own is not None:
        own.update(palettes)
    return edits, effects


def resolve(value, changes):
    """{source: colour} that makes the changes, [(who, x, y, sources, was,
    now)] with `sources` the tile pixels that lie at the place and `value`
    giving the colour one holds."""
    wanted = {}                     # source -> (colour, who, x, y)

    def want(source, v, who, x, y):
        first = wanted.setdefault(source, (v, who, x, y))
        if first[0] != v:
            raise ValueError(
                'one tile pixel is changed two ways: %s, pixel %d,%d (colour '
                '%d) and %s, pixel %d,%d (colour %d)'
                % (first[1], first[2], first[3], first[0], who, x, y, v))

    later = []                      # drawn where the frame showed nothing
    for who, x, y, sources, old, v in changes:
        if not v:                   # clear every object that lies there
            for source in sources:
                want(source, 0, who, x, y)
        elif old:                   # the object that shows
            want(_shown(value, sources, {})[1], v, who, x, y)
        else:
            later.append((who, x, y, sources, v))
    for who, x, y, sources, v in later:
        # several empty objects may lie there: one that has the colour, else
        # the top one
        best = next((s for s in reversed(sources)
                     if s in wanted and wanted[s][0] == v), sources[-1])
        want(best, v, who, x, y)

    for who, x, y, sources, _, v in changes:
        got, source = _shown(value, sources, wanted)
        if got != v:
            first = wanted[source]
            raise ValueError(
                'overlapping objects are changed two ways: %s, pixel %d,%d '
                '(colour %d) and %s, pixel %d,%d (colour %d)'
                % (first[1], first[2], first[3], got, who, x, y, v))

    return {s: w[0] for s, w in wanted.items() if w[0] != value(s)}


def _side_effects(rom, b, edits, read):
    """{set: {action: [frame column]}} of the frames that will look changed
    and are not drawn so in an imported sheet."""
    if not edits:
        return {}
    new = patched(rom, edits)
    touched = {at // 32 for at, _ in edits}
    asked = {(meta['set'], meta['rows'][row]['action'], column): pixels
             for _, meta, cells in read
             for (column, row), (_, pixels) in cells.items()}
    cache, out = {}, {}
    for number in range(len(sp.sprite_sets(rom, b))):
        for action, frames in sheets.actions(rom, b, number):
            for column, (_, record) in enumerate(frames):
                if not record:
                    continue
                if record not in cache:
                    cache[record] = None
                    tiles, oam = struct.unpack_from('<2I', rom,
                                                    record - sp.BASE)
                    first = b['tiles'] + tiles - sp.BASE
                    if any(touched.intersection(range(
                            (first + 32 * t) // 32,
                            (first + 32 * (t + w * h // 64) + 31) // 32))
                            for _, _, w, h, t in
                            sp.frame_sprites(rom, b['oam'] + oam)):
                        after = sheets.picture(new, b, record)
                        if after != sheets.picture(rom, b, record):
                            cache[record] = after
                after = cache[record]
                if after is not None \
                        and asked.get((number, action, column)) != after:
                    out.setdefault(number, {}).setdefault(action, []) \
                        .append(column)
    return out


def patched(rom, edits):
    """A copy of `rom` with the edits of plan()."""
    out = bytearray(rom)
    for (at, high), v in edits.items():
        out[at] = out[at] & 0x0F | v << 4 if high else out[at] & 0xF0 | v
    return out


def describe(effects):
    """The side effects of plan(), a line a set."""
    return ['set %d also changes: %s' % (number, '; '.join(
        'action %d column%s %s' % (action, 's' if len(columns) > 1 else '',
                                  ','.join(map(str, columns)))
        for action, columns in sorted(found.items())))
        for number, found in sorted(effects.items())]


def apply(builder, folders):
    """Write the folders into a core.build.RomBuilder, all of them or, with a
    ValueError, none.  Returns (tile pixels changed, side effects).  Own
    colours are left in builder.own_sets for ownpal.write."""
    edits, effects = plan(builder.src, folders, builder.own_sets)
    new = patched(builder.src, edits)
    for at in sorted({at for at, _ in edits}):
        builder.set_u8(sp.BASE + at, new[at])
    return len(edits), effects


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) < 2 or not argv[-1].lower().endswith('.gba'):
        print(__doc__)
        return 2
    folders, out = argv[:-1], argv[-1]
    if os.path.exists(out) and os.path.samefile(out, rom_path):
        raise SystemExit('refusing to write over the source ROM')
    with open(rom_path, 'rb') as f:
        rom = f.read()
    try:
        own = {}
        edits, effects = plan(rom, folders, own)
        image = patched(rom, edits)
        if own:
            builder = RomBuilder(rom)
            builder.own_sets.update(own)
            for at in sorted({at for at, _ in edits}):
                builder.set_u8(sp.BASE + at, image[at])
            ownpal.write(builder)
            image = builder.result()
    except (ValueError, OSError) as e:
        raise SystemExit(str(e))
    for line in describe(effects):
        print(line)
    with open(out, 'wb') as f:
        f.write(image)
    print('%d tile pixel(s) changed -> %s' % (len(edits), out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
