#!/usr/bin/env python3
"""Write unit sprites: edit the pixels of a set, or make a new one.

    python -m ffta.gfx.spritewrite <rom> export SET DIR
    python -m ffta.gfx.spritewrite <rom> import SET DIR OUT.gba
    python -m ffta.gfx.spritewrite <rom> clone SET DONOR DIR OUT.gba
    python -m ffta.gfx.spritewrite <rom> build SET DONOR DIR OUT.gba

`export` writes one indexed PNG for every different picture of a sprite set,
and frames.tsv; `import` puts edited pixels back where the tiles are.  A picture keeps its size
and layout.  A tile that other frames or sets also use changes for them too.

`clone` fills an empty set with a copy of DONOR redrawn from DIR, the edited
`export DONOR DIR`: every pose, sizes as the donor's.  Empty sets are 112, 117,
186 and then 248..255, the new ones taken in that order.
`build` fills an empty set from DIR's frames.tsv: pictures of any size up to 24
tiles, any number of frames.  Start from `export DONOR DIR`; DONOR gives the
actions, palette users and the small picture.  `x y` is where a picture's top
left corner goes, from the unit's position.

`new_set()` (used by demo/make.py) builds a set from four pictures only.  Formats: docs/formats/graphics.md.
"""
import os
import struct
import sys
import tempfile


from ffta.gfx import sprites as sp
from ffta.gfx import ownpal
from ffta.gfx.screens_gba import read_indexed, write_indexed

INDEX_TABLE = 0x08390E44

B = 0x08000000
EMPTY_SETS = (112, 117, 186)
SHIPPED, MAX_SETS = 248, 256            # one screen keeps a set in a byte
# the other two per-set u16 tables: VRAM tiles, and the small picture
SIZE_TABLE, SIZE_PTRS = 0x08391224, (0x08021060,)
ICON_TABLE, ICON_PTRS = 0x08393F0C, (0x08087BD4, 0x08087C54, 0x08087D8C)
MAX_TILES, MAX_OBJECTS = 24, 9  # the engine skips more; 9 is the most shipped
SHOW = 1                        # the frame command that loads a picture
SHEET = 'frames.tsv'
COLUMNS = ('action', 'frame', 'command', 'duration', 'value', 'setting',
           'dx', 'dy', 'flip_x', 'flip_y', 'picture', 'x', 'y')
# (byte of the 20-byte frame record, struct code) for the columns after `frame`
FIELDS = ((9, 'B'), (8, 'B'), (10, 'B'), (11, 'B'), (12, 'H'), (14, 'H'),
          (17, 'B'), (18, 'B'))
# (cells wide, cells high) -> (OAM shape, size), largest first
OBJECTS = (((2, 2), (0, 1)), ((2, 1), (1, 0)), ((1, 2), (2, 0)),
           ((1, 1), (0, 0)))
PICTURE_W, PICTURE_H = 16, 32           # 8 tiles: no more than the game's own
FRONT, BACK, FRONT2, BACK2 = range(4)


def pictures(rom, number):
    """{(tile address, oam address): [(x, y, w, h, tile)]} of one set."""
    b = sp.bases(rom)
    out = {}
    for _, anim in sp.every(rom, b, number):
        for f, (tiles, oam) in enumerate(sp.frames_of(rom, b, anim)):
            if rom[anim - B + 4 + 0x14 * f + 9] not in (sp.BLANK, sp.EVENT) \
                    and not sp.empty(rom, anim + 4 + 0x14 * f):
                out[tiles, oam] = sp.frame_sprites(rom, oam)
    return out


def _signed(sprites):
    """The frame with y as the signed offset it is (OAM keeps 8 bits)."""
    return [(x, y - 256 if y >= 128 else y, w, h, t)
            for x, y, w, h, t in sprites]


def _places(sprites):
    """(x, y, tile byte offset, high nibble) for every pixel of a frame."""
    sprites = _signed(sprites)
    x0 = min(s[0] for s in sprites)
    y0 = min(s[1] for s in sprites)
    for sx, sy, w, h, tile in sprites:
        for k in range(w // 8 * (h // 8)):
            for py in range(8):
                for px in range(8):
                    yield (sx - x0 + k % (w // 8) * 8 + px,
                           sy - y0 + k // (w // 8) * 8 + py,
                           (tile + k) * 32 + py * 4 + px // 2, px & 1)


def _name(tiles, oam):
    return '%08X_%08X.png' % (tiles, oam)


def export(rom, number, folder):
    os.makedirs(folder, exist_ok=True)
    pal = sp.palette(rom, sp.bases(rom)['palettes'], 0)
    found = pictures(rom, number)
    for (tiles, oam), sprites in found.items():
        at = list(_places(sprites))
        rows = [[0] * (max(p[0] for p in at) + 1)
                for _ in range(max(p[1] for p in at) + 1)]
        for x, y, off, high in at:
            v = rom[tiles - B + off]
            rows[y][x] = v >> 4 if high else v & 15
        write_indexed(os.path.join(folder, _name(tiles, oam)), rows, pal,
                      transparent=[0])
    _export_sheet(rom, number, found, folder)
    return len(found)


def _export_sheet(rom, number, found, folder):
    b = sp.bases(rom)
    lines = ['\t'.join(COLUMNS)]
    for a, anim in sp.every(rom, b, number):
        for f, (tiles, oam) in enumerate(sp.frames_of(rom, b, anim)):
            rec = anim - B + 4 + 0x14 * f
            row = [a, f] + [struct.unpack_from('<' + code, rom, rec + at)[0]
                            for at, code in FIELDS]
            if rom[rec + 9] == SHOW:
                sprites = _signed(found[tiles, oam])
                row += [_name(tiles, oam), min(s[0] for s in sprites),
                        min(s[1] for s in sprites)]
            else:
                row += ['-', 0, 0]
            lines.append('\t'.join(map(str, row)))
    with open(os.path.join(folder, SHEET), 'w', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def export_frames(rom, number, folder):
    """export() without the pictures: an export folder has them in sheet.png."""
    os.makedirs(folder, exist_ok=True)
    _export_sheet(rom, number, pictures(rom, number), folder)


def _edits(rom, found, folder):
    """({(address, high nibble): colour}, pictures changed) for `folder`."""
    edits, changed = {}, 0
    for (tiles, oam), sprites in found.items():
        path = os.path.join(folder, _name(tiles, oam))
        if not os.path.exists(path):
            continue
        rows = read_indexed(path)[0]
        differs = False
        for x, y, off, high in _places(sprites):
            v = rom[tiles - B + off]
            was = v >> 4 if high else v & 15
            if y >= len(rows) or x >= len(rows[y]) or not 0 <= rows[y][x] < 16:
                raise ValueError('%s: keep the size and colours 0..15' % path)
            if rows[y][x] != was:
                key = (tiles + off, high)
                if edits.get(key, rows[y][x]) != rows[y][x]:
                    raise ValueError('%s: a shared tile is edited two ways'
                                     % path)
                edits[key] = rows[y][x]
                differs = True
        changed += differs
    return edits, changed


def _nibble(byte, high, v):
    return byte & 0x0F | v << 4 if high else byte & 0xF0 | v


def apply(builder, number, folder):
    """Write the PNGs of `folder` back.  Returns how many pictures changed."""
    found = pictures(builder.src, number)
    with tempfile.TemporaryDirectory() as temp:
        names = [_name(*key) for key in found]
        ready = ownpal.prepare(builder, number, folder, names, temp, number)
        if ready != folder and number in ownpal.SHARED_TILES:
            raise ValueError('set %d shares its tiles with set %d: keep the '
                             'exported palette'
                             % (number, ownpal.SHARED_TILES[number]))
        edits, changed = _edits(builder.src, found, ready)
    for (addr, high), v in sorted(edits.items()):
        builder.set_u8(addr, _nibble(builder.u8(addr), high, v))
    return changed


def tiles_of(rows):
    """A 16x32 picture of values 0..15 as 8 4bpp tiles."""
    if len(rows) != PICTURE_H or any(len(r) != PICTURE_W for r in rows):
        raise ValueError('a picture is %dx%d' % (PICTURE_W, PICTURE_H))
    if any(not 0 <= v < 16 for r in rows for v in r):
        raise ValueError('colours are 0..15')
    return bytes(rows[ty + y][tx + x] | rows[ty + y][tx + x + 1] << 4
                 for ty in range(0, PICTURE_H, 8)
                 for tx in range(0, PICTURE_W, 8)
                 for y in range(8) for x in range(0, 8, 2))


def _extend(builder):
    """Move the three per-set tables to free space, MAX_SETS long (once)."""
    if builder.u32(sp.SPRITE_INDEX_PTR) != INDEX_TABLE:
        return
    spare = MAX_SETS - SHIPPED
    for table, literals, data in (
            (INDEX_TABLE, (sp.SPRITE_INDEX_PTR,),
             bytes(builder.buf[INDEX_TABLE - B:][:4 * SHIPPED])
             + bytes(4 * spare)),
            (SIZE_TABLE, SIZE_PTRS,
             bytes(builder.buf[SIZE_TABLE - B:][:2 * SHIPPED])
             + struct.pack('<H', 16) * spare),
            # read past its end by the game already: keep what it sees
            (ICON_TABLE, ICON_PTRS,
             bytes(builder.buf[ICON_TABLE - B:][:2 * MAX_SETS]))):
        address = builder.alloc(data)
        for literal in literals:
            builder.repoint(literal, address, expect=table)


def _install(builder, number, donor, place):
    """Give empty set `number` a copy of `donor`'s actions and frame records;
    place(action, frame, count, record) returns the frame's (tiles, oam)."""
    rom = builder.src
    donor_set = sp.sprite_sets(rom, sp.bases(rom))[donor]
    blocks = {}
    for a, anim in enumerate(donor_set['actions']):
        if anim is None:
            continue
        count = sp.u16(rom, anim)
        block = bytearray(rom[anim - B:anim - B + 4 + 0x14 * count])
        for f in range(count):
            rec = 4 + 0x14 * f
            if block[rec + 9] in (sp.BLANK, sp.EVENT):
                continue
            struct.pack_into('<II', block, rec,
                             *place(a, f, count, anim + rec))
        blocks[a] = builder.alloc(bytes(block))
    _place_set(builder, number, donor, blocks)


def _place_set(builder, number, donor, blocks, tiles=None):
    """Point empty set `number` at {action: address of its frames}."""
    rom = builder.src
    count = len(sp.sprite_sets(builder.buf, sp.bases(builder.buf)))
    free = EMPTY_SETS + ((count,) if count < MAX_SETS else ())
    if number not in free:
        raise ValueError('set %d is not free; free now: %s'
                         % (number, ', '.join(map(str, free))))
    donor_set = sp.sprite_sets(rom, sp.bases(rom))[donor]
    table = bytearray(rom[donor_set['addr'] - B:]
                      [:12 * len(donor_set['actions'])])
    for a, address in blocks.items():
        struct.pack_into('<I', table, 12 * a, address)
    table += b'\xFF' * 12                          # where sprites.py stops
    address = builder.alloc(bytes(table))
    _extend(builder)
    builder.set_u32(builder.u32(sp.SPRITE_INDEX_PTR) + 4 * number, address)
    for literal in SIZE_PTRS[0], ICON_PTRS[0]:     # as big as the donor
        t = builder.u32(literal)
        builder.set_u16(t + 2 * number, builder.u16(t + 2 * donor))
    if tiles:
        builder.set_u16(builder.u32(SIZE_PTRS[0]) + 2 * number, tiles)


def _cover(filled, loose):
    """[(cx, cy, cells wide, cells high)] covering the 8x8 cells `filled`.
    `loose` also takes a 16x16 object with one empty cell."""
    left, out = set(filled), []
    for cx, cy in sorted(filled, key=lambda c: (c[1], c[0])):
        if (cx, cy) not in left:
            continue
        for (w, h), _ in OBJECTS:
            cells = {(cx + i, cy + j) for i in range(w) for j in range(h)}
            spare = 1 if loose and w == h == 2 else 0
            if len(cells - left) <= spare:
                break
        left -= cells
        out.append((cx, cy, w, h))
    return out


def split(rows):
    """Cut a picture into OAM objects: (tile data, [(x, y, shape, size, tile)])
    with x, y from the picture's top left."""
    points = [(x, y) for y, row in enumerate(rows)
              for x, v in enumerate(row) if v]
    if not points:
        raise ValueError('the picture is empty')
    if any(not 0 <= v < 16 for r in rows for v in r):
        raise ValueError('colours are 0..15')
    left = min(p[0] for p in points)
    top = min(p[1] for p in points)
    best = None
    for gx in range(left - 7, left + 1):
        for gy in range(top - 7, top + 1):
            filled = {((x - gx) // 8, (y - gy) // 8) for x, y in points}
            for loose in (False, True):
                objects = _cover(filled, loose)
                tiles = sum(w * h for _, _, w, h in objects)
                cost = (len(objects) > MAX_OBJECTS, tiles, len(objects))
                if best is None or cost < best[0]:
                    best = cost, gx, gy, objects
    (many, tiles, _), gx, gy, objects = best
    if many or tiles > MAX_TILES:
        raise ValueError('too big: %d tiles in %d objects (at most %d and %d)'
                         % (tiles, len(objects), MAX_TILES, MAX_OBJECTS))

    def pixel(x, y):
        inside = 0 <= y < len(rows) and 0 <= x < len(rows[y])
        return rows[y][x] if inside else 0

    data, out, first = bytearray(), [], 0
    for cx, cy, w, h in objects:
        x0, y0 = gx + 8 * cx, gy + 8 * cy
        for ty in range(y0, y0 + 8 * h, 8):
            for tx in range(x0, x0 + 8 * w, 8):
                data += bytes(pixel(tx + x, ty + y)
                              | pixel(tx + x + 1, ty + y) << 4
                              for y in range(8) for x in range(0, 8, 2))
        shape, size = dict(OBJECTS)[w, h]
        out.append((x0, y0, shape, size, first))
        first += w * h
    return bytes(data), out


def _sheet(folder):
    path = os.path.join(folder, SHEET)
    with open(path) as f:
        lines = [line.rstrip('\r\n').split('\t') for line in f
                 if line.strip()]
    if not lines or tuple(lines[0]) != COLUMNS:
        raise ValueError('%s: the first line must be the columns %s'
                         % (path, ' '.join(COLUMNS)))
    out = {}
    for n, line in enumerate(lines[1:], 2):
        if len(line) != len(COLUMNS):
            raise ValueError('%s line %d: %d columns' % (path, n, len(line)))
        row = dict(zip(COLUMNS, line))
        for key in COLUMNS:
            if key != 'picture':
                row[key] = int(row[key])
        if row['action'] < sp.LAYER:    # a new set has no layers
            out.setdefault(row['action'], []).append(row)
    for a, rows in out.items():
        rows.sort(key=lambda r: r['frame'])
        if [r['frame'] for r in rows] != list(range(len(rows))):
            raise ValueError('%s: action %d must number its frames from 0'
                             % (path, a))
    return out


def build(builder, number, donor, folder):
    with tempfile.TemporaryDirectory() as temp:
        names = sorted(n for n in os.listdir(folder) if n.endswith('.png'))
        return _build(builder, number, donor,
                      ownpal.prepare(builder, number, folder, names, temp))


def _build(builder, number, donor, folder):
    """Make empty set `number` draw the frames of `folder`/frames.tsv.  It needs
    a frame for every action DONOR has.  Returns (frames, most tiles of one)."""
    rom = builder.src
    b = sp.bases(rom)
    actions = sp.sprite_sets(rom, b)[donor]['actions']
    sheet = _sheet(folder)
    used = {a for a, anim in enumerate(actions) if anim is not None}
    if set(sheet) != used:
        raise ValueError('frames.tsv must have the donor\'s actions: missing '
                         '%s, extra %s' % (sorted(used - set(sheet)),
                                           sorted(set(sheet) - used)))
    cut, placed, most = {}, {}, 0

    def picture(row):
        nonlocal most
        key = row['picture'], row['x'], row['y']
        if key not in placed:
            if row['picture'] not in cut:
                path = os.path.join(folder, row['picture'])
                try:
                    data, objects = split(read_indexed(path)[0])
                except ValueError as e:
                    raise ValueError('%s: %s' % (path, e))
                cut[row['picture']] = builder.alloc(data), len(data), objects
            tiles, length, objects = cut[row['picture']]
            oam = bytearray(struct.pack('<H', len(objects)))
            for x, y, shape, size, first in objects:
                x, y = x + row['x'], y + row['y']
                if not (-256 <= x < 256 and -128 <= y < 128):
                    raise ValueError('%s: %d,%d is off the range -256..255, '
                                     '-128..127' % (row['picture'], x, y))
                oam += struct.pack('<HHH', (y & 0xFF) | shape << 14,
                                   (x & 0x1FF) | size << 14, first)
            placed[key] = (tiles - b['tiles'],
                           builder.alloc(bytes(oam)) - b['oam'])
            most = max(most, length // 32)
        return placed[key]

    blocks, total = {}, 0
    for a, rows in sorted(sheet.items()):
        anim = actions[a]
        count = sp.u16(rom, anim)
        block = bytearray(rom[anim - B:anim - B + 4])
        struct.pack_into('<H', block, 0, len(rows))
        shown = None
        for row in rows:
            # the two bytes no column names come from the donor's frame
            old = anim - B + 4 + 0x14 * min(row['frame'], count - 1)
            rec = bytearray(rom[old:old + 0x14])
            for key, (at, code) in zip(COLUMNS[2:], FIELDS):
                struct.pack_into('<' + code, rec, at, row[key])
            if row['command'] == SHOW:
                if row['picture'] == '-':
                    raise ValueError('action %d frame %d shows no picture'
                                     % (a, row['frame']))
                shown = picture(row)
            struct.pack_into('<II', rec, 0, *(shown or (0, 0)))
            block += rec
        blocks[a] = bytes(block)
        total += len(rows)
    _place_set(builder, number, donor,
               {a: builder.alloc(d) for a, d in blocks.items()},
               24 if most > 16 else 16)
    return total, most


def new_set(builder, number, donor, four):
    """Make empty set `number` draw `four` pictures with `donor`'s animations.

    `four` is [front, back, front again, back again]; the second pair is the
    other half of the standing and walking cycle.  Even actions are taken to be
    the front view, odd ones the back; the game mirrors them for the other two
    directions.  A unit in this set also attacks and falls in these pictures;
    clone() keeps the donor's poses.
    """
    b = sp.bases(builder.src)
    tiles = [builder.alloc(tiles_of(rows)) - b['tiles'] for rows in four]
    # one 16x32 object, its foot at the unit's position
    oam = builder.alloc(struct.pack(
        '<HHHH', 1, (-32 & 0xFF) | 2 << 14, (-8 & 0x1FF) | 2 << 14, 0)
    ) - b['oam']

    def place(a, f, count, record):
        view = a % 2 + (2 if f % 4 in (1, 2) and count > 1 else 0)
        return tiles[view], oam

    _install(builder, number, donor, place)


def four_folder(builder, number, donor, folder):
    """new_set() from `folder`/0.png .. 3.png."""
    names = ['%d.png' % i for i in range(4)]
    for n in names:
        if not os.path.isfile(os.path.join(folder, n)):
            raise ValueError('%s: %s is missing' % (folder, n))
    with tempfile.TemporaryDirectory() as temp:
        ready = ownpal.prepare(builder, number, folder, names, temp)
        new_set(builder, number, donor,
                [read_indexed(os.path.join(ready, n))[0] for n in names])


def clone(builder, number, donor, folder=None):
    """Make empty set `number` a copy of `donor` with tiles of its own, drawn
    from the PNGs that export() of `donor` wrote into `folder` and you edited.
    Every pose keeps its size; `donor` is unchanged.  Returns how many pictures
    differ from the donor's."""
    rom = builder.src
    found = pictures(rom, donor)
    size = {}
    for (tiles, _), sprites in found.items():
        end = max(t + w * h // 64 for _, _, w, h, t in sprites) * 32
        size[tiles] = max(end, size.get(tiles, 0))
    data = {a: bytearray(rom[a - B:a - B + n]) for a, n in size.items()}
    edits, changed = {}, 0
    if folder:
        with tempfile.TemporaryDirectory() as temp:
            names = [_name(*key) for key in found]
            ready = ownpal.prepare(builder, number, folder, names, temp, donor)
            edits, changed = _edits(rom, found, ready)
    for (addr, high), v in edits.items():
        for tiles, block in data.items():
            if 0 <= addr - tiles < len(block):
                block[addr - tiles] = _nibble(block[addr - tiles], high, v)
    b = sp.bases(rom)
    moved = {a: builder.alloc(bytes(d)) - b['tiles'] for a, d in data.items()}

    def place(a, f, count, record):
        tiles = b['tiles'] + sp.u32(rom, record)
        return moved[tiles], sp.u32(rom, record + 4)

    _install(builder, number, donor, place)
    return changed


def main(argv):
    lengths = {'export': 4, 'import': 5, 'clone': 6, 'build': 6}
    if len(argv) < 2 or len(argv) != lengths.get(argv[1]):
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    if argv[1] == 'export':
        print('%d pictures -> %s' % (export(rom, int(argv[2]), argv[3]),
                                     argv[3]))
        return 0
    from ffta.core.build import RomBuilder
    out = argv[-1]
    if os.path.exists(out) and os.path.samefile(out, argv[0]):
        raise SystemExit('refusing to write over the source ROM')
    builder = RomBuilder(rom)
    try:
        if argv[1] == 'build':
            frames, most = build(builder, int(argv[2]), int(argv[3]), argv[4])
        elif argv[1] == 'import':
            n = apply(builder, int(argv[2]), argv[3])
        else:
            n = clone(builder, int(argv[2]), int(argv[3]), argv[4])
    except ValueError as e:
        raise SystemExit(str(e))
    try:
        ownpal.write(builder)
    except ValueError as e:
        raise SystemExit(str(e))
    with open(out, 'wb') as f:
        f.write(builder.result())
    if argv[1] == 'build':
        print('%d frames, at most %d tiles -> %s' % (frames, most, out))
    else:
        print('%d picture(s) changed -> %s' % (n, out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
