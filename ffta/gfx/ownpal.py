"""Pictures with colours of their own: give them a new palette.

A unit sprite or portrait PNG that keeps the exported palette is written by
its colour numbers, as before.  Any other PNG (RGB, RGBA or another palette)
is reduced to 15 colours (a sprite set, all its pictures together) or 47 (a
portrait), and the palette goes into the game:

    sprite    an unused own palette of the three COLOR MODE tables; every
              special unit that draws the set is pointed at it, in bank 4 or 3
    portrait  a new entry at the end of the three portrait palette archives;
              every special unit and job with that portrait is pointed at it

Transparent is alpha below 128; a picture with nothing transparent takes the
colour of its top left pixel as the background.  Only a special unit can draw
a sprite in its own colours: a job uses the shared palettes.
(docs/formats/graphics.md, "Own palettes")
"""
import os
import shutil
import struct
import sys
import zlib

from ffta.field.picmap import read_png
from ffta.gamedata import specials
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed

B = 0x08000000
UNIT_TABLES = (0x0841A560, 0x0841BB40, 0x0841B060)
UNIT_SLOTS = range(9, 87)       # entries no shipped record names, in all three
BANKS = (4, 3)                  # the banks shipped records load own palettes in
PORTRAIT_ARCHIVES = (              # (archive, the literal that points at it)
    (0x083D5A1C, 0x080CB924), (0x083D965C, 0x080CB910),
    (0x083DD360, 0x080CB900))
CODEBOOK = 4 + 1023 + 34        # header and the longest dictionary reachable
JOBS, JOB_REC, JOB_COUNT = 0x08521A14, 0x34, 116
# sets drawing from the same tiles as another: recolouring one changes both
SHARED_TILES = {45: 84, 84: 45, 86: 106, 106: 86, 122: 123, 123: 122,
                126: 187, 187: 126}


def rgb(v):
    """A BGR555 colour as the exporters show it."""
    return tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))


def bgr555(c):
    return c[0] >> 3 | c[1] >> 3 << 5 | c[2] >> 3 << 10


def load(path):
    """Rows of (r, g, b), None where transparent, of any PNG."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('%s is not a PNG' % path)
    if data[25] != 3:
        return read_png(path)
    rows, pal = read_indexed(path)
    at, clear = 8, b''
    while at < len(data):
        n = struct.unpack_from('>I', data, at)[0]
        if data[at + 4:at + 8] == b'tRNS':
            clear = data[at + 8:at + 8 + n]
        at += 12 + n
    return [[None if v < len(clear) and clear[v] < 128 else pal[v]
             for v in row] for row in rows]


def exported(path, expected):
    """The colour numbers of `path` if it uses palette `expected`, else None."""
    with open(path, 'rb') as f:
        head = f.read(26)
    if head[:8] != b'\x89PNG\r\n\x1a\n' or head[25] != 3:
        return None
    rows, pal = read_indexed(path)
    for v in {v for row in rows for v in row if v}:
        if v >= len(expected) or v >= len(pal) or tuple(pal[v]) != expected[v]:
            return None
    return rows


def _background(pictures):
    """Make the top left colour transparent where a picture has no None."""
    for rows in pictures:
        if all(c is not None for row in rows for c in row):
            back = rows[0][0]
            for row in rows:
                row[:] = [None if c == back else c for c in row]


def quantize(pictures, limit):
    """(at most `limit` BGR555 colours, the pictures as numbers 1..; 0 none)."""
    count = {}
    for rows in pictures:
        for row in rows:
            for c in row:
                if c is not None:
                    v = bgr555(c)
                    count[v] = count.get(v, 0) + 1
    boxes = [sorted(count)] if count else []

    def spread(box, s):
        values = [v >> s & 31 for v in box]
        return max(values) - min(values)

    while len(boxes) < limit:           # median cut
        wide = [(spread(box, s) * sum(count[v] for v in box), i, s)
                for i, box in enumerate(boxes) if len(box) > 1
                for s in (0, 5, 10)]
        if not wide:
            break
        _, i, s = max(wide)
        box = sorted(boxes[i], key=lambda v: (v >> s & 31, v))
        half, seen, cut = sum(count[v] for v in box) / 2, 0, 1
        for cut, v in enumerate(box[:-1], 1):
            seen += count[v]
            if seen >= half:
                break
        boxes[i:i + 1] = [box[:cut], box[cut:]]
    colours, number = [], {}
    for box in boxes:
        total = sum(count[v] for v in box)
        mean = [(sum((v >> s & 31) * count[v] for v in box) + total // 2)
                // total for s in (0, 5, 10)]
        colours.append(mean[0] | mean[1] << 5 | mean[2] << 10)
        number.update(dict.fromkeys(box, len(colours)))
    return colours, [[[0 if c is None else number[bgr555(c)] for c in row]
                      for row in rows] for rows in pictures]


def shared_palette(rom):
    return sp.palette(rom, sp.bases(rom)['palettes'], 0)


def prepare(builder, number, folder, names, temp, source=None):
    """The folder to write set `number` from.  `folder` itself when its PNGs
    keep the exported palette; else `temp`, holding every picture renumbered
    into a palette of the set's own.  `source` is the set whose shipped
    pictures stand in for the ones `folder` does not have."""
    pal = shared_palette(builder.src)
    present = [n for n in names if os.path.isfile(os.path.join(folder, n))]
    if all(exported(os.path.join(folder, n), pal) is not None for n in present):
        return folder
    if source is not None:
        from ffta.gfx import spritewrite
        spritewrite.export(builder.src, source, temp)
    if os.path.isfile(os.path.join(folder, 'frames.tsv')):
        shutil.copy(os.path.join(folder, 'frames.tsv'), temp)
    for n in present:
        shutil.copy(os.path.join(folder, n), temp)
    names = sorted(n for n in os.listdir(temp) if n.endswith('.png'))
    pictures = [load(os.path.join(temp, n)) for n in names]
    _background(pictures)
    colours, numbered = quantize(pictures, 15)
    out_pal = [(0, 0, 0)] + [rgb(v) for v in colours]
    out_pal += [(0, 0, 0)] * (16 - len(out_pal))
    for n, rows in zip(names, numbered):
        # the writers take numbers, so the palette in the file does not matter
        write_indexed(os.path.join(temp, n), rows, out_pal, transparent=[0])
    builder.own_sets[number] = colours
    return temp


def portrait(builder, i, path, canvas, covered):
    """Rows of numbers 0..47 for portrait i from any picture; notes its
    palette.  `canvas` is (w, h), `covered` the pixels its sprites draw."""
    rows = load(path)
    w, h = canvas
    if len(rows) != h or any(len(r) != w for r in rows):
        raise ValueError('portrait %d is %dx%d' % (i, w, h))
    _background([rows])
    lost = sum(rows[y][x] is not None for y in range(h) for x in range(w)
               if (x, y) not in covered)
    if lost:
        print('warning: portrait %d: %d pixel(s) outside its shape are left out'
              % (i, lost), file=sys.stderr)
    for y in range(h):
        rows[y] = [c if (x, y) in covered else None
                   for x, c in enumerate(rows[y])]
    colours, numbered = quantize([rows], 47)
    builder.own_portraits[i] = colours
    return numbered[0]


def _records(builder):
    """Addresses of the special unit records as the image now has them."""
    table = builder.u32(specials.LITERALS[0])
    return [table + i * specials.REC
            for i in range(specials.FIRST, builder.special_end)]


def _write_units(builder):
    records = _records(builder)
    taken = set()
    for a in records:
        word = builder.u16(a + 8)
        taken.add((word >> 4 & 255) - 1)
        taken.add(builder.u8(a + 10) - 1)
    slots = [i for i in UNIT_SLOTS if i not in taken]
    given = 0
    for number, colours in sorted(builder.own_sets.items()):
        jobs = [j for j in range(JOB_COUNT)
                for at in (7, 9)
                if builder.u16(JOBS + j * JOB_REC + at) == number]
        if jobs:
            raise ValueError(
                'sprite set %d has colours of its own, but job %d draws it too '
                'and a job uses the shared palettes: keep the exported palette'
                % (number, jobs[0]))
        users = [a for a in records
                 if number in (builder.u16(a + 4), builder.u16(a + 6))]
        if not users:
            raise ValueError(
                'sprite set %d has colours of its own, but no special unit '
                'draws it: give one this sprite in stats/specials.tsv' % number)
        if not slots:
            raise ValueError('no own palette is left')
        slot = slots.pop(0)
        data = struct.pack('<16H', 0, *(colours + [0] * (15 - len(colours))))
        for table in UNIT_TABLES:
            builder.write(table + 32 * slot, data)
        # a unit that already has an own palette keeps its bank
        old = [builder.u16(a + 8) & 15 for a in users
               if builder.u16(a + 8) >> 4 & 255]
        bank = old[0] if old else BANKS[given % len(BANKS)]
        given += not old
        for a in users:
            builder.set_u16(a + 8, bank | (slot + 1) << 4 | bank << 12)
            builder.set_u8(a + 10, slot + 1)
    if given > len(BANKS):
        print('warning: %d new sprite palettes share %d banks: two sets in one '
              'bank show the same colours when both are on screen'
              % (given, len(BANKS)), file=sys.stderr)


def _literal_entry(data):
    """`data` as an 'A7' entry of literal runs only (codebook mode 0)."""
    return b''.join(bytes([0x80 | len(part) - 1]) + part
                    for part in (data[k:k + 128]
                                 for k in range(0, len(data), 128)))


def _write_portraits(builder):
    order = sorted(builder.own_portraits)
    first = None
    for address, literal in PORTRAIT_ARCHIVES:
        o = address - B
        src = builder.src
        count = struct.unpack_from('>H', src, o + 2)[0]
        total = struct.unpack_from('>I', src, o + 4)[0]
        offsets = struct.unpack_from('>%dI' % count, src, o + 8)
        if first is None:
            first = count
        if count != first or count + len(order) > 256:
            raise ValueError('no portrait palette is left')
        entries = [src[o + s:o + e] for s, e
                   in zip(offsets, offsets[1:] + (total,))]
        for i in order:
            colours = builder.own_portraits[i]
            entries.append(_literal_entry(struct.pack(
                '<48H', 0, *(colours + [0] * (47 - len(colours))))))
        at = 8 + 4 * len(entries)
        head = []
        for e in entries:
            head.append(at)
            at += len(e)
        archive = (b'A7' + struct.pack('>HI%dI' % len(entries), len(entries),
                                       at, *head) + b''.join(entries))
        moved = builder.alloc(archive + src[o + total:o + total + CODEBOOK])
        builder.repoint(literal, moved, expect=address)
    new = {i: first + k for k, i in enumerate(order)}
    for a in _records(builder):
        if builder.u8(a + 11) in new:
            builder.set_u8(a + 12, new[builder.u8(a + 11)])
            builder.set_u8(a + 13, new[builder.u8(a + 11)])
    for j in range(JOB_COUNT):
        a = JOBS + j * JOB_REC
        if builder.u8(a + 13) in new:
            builder.set_u8(a + 14, new[builder.u8(a + 13)])
            builder.set_u8(a + 15, new[builder.u8(a + 13)])


def write(builder, _=None):
    """Put the palettes the other steps asked for into the image."""
    if builder.own_sets:
        _write_units(builder)
    if builder.own_portraits:
        _write_portraits(builder)
    builder.own_sets, builder.own_portraits = {}, {}
