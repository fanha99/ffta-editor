#!/usr/bin/env python3
"""Spell animations: who plays what, and the colours and tiles they load.

    python -m ffta.gfx.spells dump  <rom> <dir>
    python -m ffta.gfx.spells apply <rom> <dir> <out.gba>

dump writes animations.tsv and tiles.tsv (read only), palettes.tsv and
tiles/<block>.png.  A palettes.tsv cell
is a colour as RRGGBB; edit cells, apply writes the changed ones.  A palette
belongs to every animation listed on its row.  An optional `hue` column of
degrees turns all colours of its row.

A tile PNG is a strip of 8x8 tiles, eight across.  Its pixel values are the
ones stored (0..2^bits-1); the greys are only for looking at, the colours come
from a palette at play time.  apply writes the PNGs whose pixels differ.

Which animation an ability plays is the `animation` column of stats.py.
Format: docs/formats/battle-engine.md, "Spell animations".
"""
import bisect
import colorsys
import csv
import os
import struct
import sys

from ffta.gamedata.abilities import read_abilities, names_of
from ffta.core.build import B, RomBuilder
from ffta.core.find_callers import thumb_bl_graph
from ffta.core.lz77 import compress, lz77
from ffta.core.memo import of_rom
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.gfx.spells import numbers
from ffta.gamedata.stats import UI_NAMES

ANIMATIONS, COUNT = 0x083947D8, 341       # {u32 code, u16 work size, u16 ?}
CODE = (0x080D0000, 0x08122000)           # where the animation routines are
DATA = (0x08390000, 0x083B0000)           # and their sequences and tables
ENTRY = 12                                # {u8 kind, u8, u16, ptr, u32 dest}
PALETTE = 2                               # the entry kind that loads colours
TILES = 3                                 # the entry kind that loads tiles
SEQUENCES, PALETTES = 294, 205            # what the shipped ROM holds
TILE_BLOCKS = 373
ACROSS = 8                                # tiles in a row of a tile PNG


def read_animations(rom):
    out = []
    for i in range(COUNT):
        code, work, param = struct.unpack_from('<IHH', rom,
                                               ANIMATIONS - B + 8 * i)
        out.append({'id': i + 1, 'code': code & ~1, 'work': work,
                    'param': param})
    return out


def _pointer(rom, at):
    value = struct.unpack_from('<I', rom, at - B)[0]
    return value if B <= value < B + len(rom) else None


def _palette_block(rom, at):
    """(rows, columns) if `at` holds a block of BGR555 colours."""
    rows, cols = rom[at - B], rom[at - B + 1]
    if at & 1 or not (1 <= rows <= 64 and 1 <= cols <= 16):
        return None
    if any(rom[at - B + 3 + 2 * i] & 0x80 for i in range(rows * cols)):
        return None
    return rows, cols


def _palette_entry(rom, at):
    """The blocks a palette entry at `at` copies from, or None."""
    o = at - B
    if rom[o] != PALETTE or rom[o + 8:o + 12] != bytes(4):
        return None
    head = _pointer(rom, at + 4)
    if head is None or head & 3:
        return None
    count, records = rom[head - B], _pointer(rom, head + 4)
    if not 1 <= count <= 16 or rom[head - B + 1:head - B + 4] != bytes(3) \
            or records is None or records & 3:
        return None
    out = []
    for i in range(count):
        block = _pointer(rom, records + 8 * i)
        index, bank, first, n = rom[records - B + 8 * i + 4:records - B + 8 * i + 8]
        if block is None or index > 15 or bank > 1 or not n:
            return None
        shape = _palette_block(rom, block)
        if shape is None or first + n > shape[0]:
            return None
        out.append(block)
    return out


def read_sequences(rom):
    """{address of a palette entry: [palette blocks it loads]}."""
    plain = getattr(rom, 'plain', rom)
    out = {}
    for at in range(DATA[0], DATA[1], 4):
        blocks = _palette_entry(plain, at)
        if blocks:
            out[at] = blocks
    if plain is not rom:            # a recorder: what is found, not the scan
        for at in out:
            _palette_entry(rom, at)
    return out


def _is_entry(rom, at):
    dest = struct.unpack_from('<I', rom, at - B + 8)[0]
    return rom[at - B] <= 5 and _pointer(rom, at + 4) is not None \
        and (dest == 0 or 0x02000000 <= dest < 0x07020000)


def _entries_at(rom, at, depth=0, seen=None):
    """Loader entries reachable from a pointer a routine holds: a sequence,
    or a table (of tables) of sequences."""
    seen = set() if seen is None else seen
    out = set()
    if at in seen or at & 3:
        return out
    seen.add(at)
    if _is_entry(rom, at):
        while _is_entry(rom, at):
            out.add(at)
            at += ENTRY
    elif depth < 3:
        for _ in range(64):
            target = _pointer(rom, at)
            if target is None or not DATA[0] <= target < DATA[1]:
                break
            out |= _entries_at(rom, target, depth + 1, seen)
            at += 4
    return out


class Code:
    """What each routine calls and which data it names."""

    def __init__(self, rom):
        self.rom = rom
        graph = thumb_bl_graph(rom)
        self.starts = sorted(set(graph) |
                             {a['code'] for a in read_animations(rom)})
        self.calls = {}
        for target, sites in graph.items():
            for site in sites:
                i = bisect.bisect_right(self.starts, site) - 1
                if i >= 0:
                    self.calls.setdefault(self.starts[i], set()).add(target)

    def literals(self, start):
        i = bisect.bisect_right(self.starts, start)
        end = self.starts[i] if i < len(self.starts) else start + 0x1000
        for at in range(start, min(end, start + 0x2000), 2):
            half = struct.unpack_from('<H', self.rom, at - B)[0]
            if half & 0xF800 == 0x4800:
                lit = ((at + 4) & ~3) + 4 * (half & 0xFF)
                yield struct.unpack_from('<I', self.rom, lit - B)[0]

    def data_of(self, code):
        """Data pointers of a routine, what it calls and the tasks it starts."""
        seen, todo, data = set(), [code], set()
        while todo:
            f = todo.pop()
            if f in seen or not CODE[0] <= f < CODE[1]:
                continue
            seen.add(f)
            todo.extend(self.calls.get(f, ()))
            for value in self.literals(f):
                if value & 1 and CODE[0] <= value < CODE[1]:
                    todo.append(value - 1)
                elif DATA[0] <= value < DATA[1]:
                    data.add(value)
        return data


def routine_entries(rom):
    """{routine address: loader entries its sequences hold}."""
    code = Code(rom)
    out = {}
    for routine in sorted({a['code'] for a in read_animations(rom)}):
        found = set()
        for at in code.data_of(routine):
            found |= _entries_at(rom, at)
        out[routine] = found
    return out


def routine_palettes(rom, entries=None):
    """{routine address: sorted palette blocks its sequences load}."""
    sequences = read_sequences(rom)
    return {r: sorted({p for s in found if s in sequences
                       for p in sequences[s]})
            for r, found in (entries or routine_entries(rom)).items()}


def _tile_entry(rom, at):
    """(block address, address of the pointer to it, VRAM bytes) or None."""
    o = at - B
    if rom[o] != TILES:
        return None
    holder = _pointer(rom, at + 4)
    if holder is None or holder & 3:
        return None
    block = _pointer(rom, holder)
    size = struct.unpack_from('<H', rom, o + 2)[0]
    if block is None or not size or rom[block - B] not in (1, 2, 3, 4, 8) \
            or rom[block - B + 1] > 3:
        return None
    return block, holder, size


@of_rom
def read_tiles(rom):
    """{block address: {bits a pixel, 8bpp, compressed, pixels, holders,
    entries}}.  A block is {u8 bits, u8 flags (1: 8bpp, 2: LZ77), u16, data}."""
    plain = getattr(rom, 'plain', rom)
    out = {}
    for at in range(DATA[0], DATA[1], 4):
        found = _tile_entry(plain, at)
        if not found:
            continue
        if plain is not rom:
            _tile_entry(rom, at)
        block, holder, size = found
        bits, flags = rom[block - B], rom[block - B + 1]
        t = out.setdefault(block, {
            'bits': bits, 'eight': bool(flags & 1),
            'compressed': bool(flags & 2),
            'pixels': size * (1 if flags & 1 else 2),
            'holders': set(), 'entries': set()})
        t['holders'].add(holder)
        t['entries'].add(at)
    return out


def _stored(rom, block, tile):
    """(the block's data unpacked, bytes it takes in the ROM after the head)."""
    size = tile['pixels'] * tile['bits'] // 8
    if not tile['compressed']:
        return rom[block - B + 4:block - B + 4 + size], size
    data, used = lz77(rom, block - B + 4)
    if len(data) != size:
        raise ValueError('0x%08X unpacks to %d bytes, not %d'
                         % (block, len(data), size))
    return data, used


def unpack_pixels(data, bits, count):
    """`count` pixels, low bits first."""
    value = int.from_bytes(data, 'little')
    return [value >> i * bits & (1 << bits) - 1 for i in range(count)]


def pack_pixels(pixels, bits):
    value = 0
    for i, p in enumerate(pixels):
        value |= p << i * bits
    return value.to_bytes(len(pixels) * bits // 8, 'little')


def _strip(pixels):
    """Tile-ordered pixels as rows, ACROSS tiles wide."""
    tiles = (len(pixels) + 63) // 64
    wide = min(tiles, ACROSS)
    rows = [[0] * (8 * wide) for _ in range(8 * ((tiles + wide - 1) // wide))]
    for i, p in enumerate(pixels):
        k = i // 64
        rows[k // wide * 8 + i % 64 // 8][k % wide * 8 + i % 8] = p
    return rows


def _unstrip(rows, count):
    wide = len(rows[0]) // 8
    return [rows[i // 64 // wide * 8 + i % 64 // 8]
            [i // 64 % wide * 8 + i % 8] for i in range(count)]


def read_picture(rom, block, tile):
    """The rows of a tile block."""
    return _strip(unpack_pixels(_stored(rom, block, tile)[0], tile['bits'],
                                tile['pixels']))


def write_picture(builder, block, tile, rows):
    """Put `rows` into a block.  Returns False if nothing differs."""
    rom = builder.src
    old = read_picture(rom, block, tile)
    if (len(rows), {len(r) for r in rows}) != (len(old), {len(old[0])}):
        raise ValueError('keep the size %dx%d' % (len(old[0]), len(old)))
    if any(not 0 <= v < 1 << tile['bits'] for r in rows for v in r):
        raise ValueError('pixel values are 0..%d' % ((1 << tile['bits']) - 1))
    if [list(r) for r in rows] == old:
        return False
    pixels = _unstrip(rows, tile['pixels'])
    if _strip(pixels) != [list(r) for r in rows]:
        raise ValueError('something is drawn past the last tile')
    data = pack_pixels(pixels, tile['bits'])
    if not tile['compressed']:
        builder.write(block + 4, data)
        return True
    packed = compress(data)
    if len(packed) <= _stored(rom, block, tile)[1]:
        builder.write(block + 4, packed)
    else:                                   # longer: move the whole block
        moved = builder.alloc(rom[block - B:block - B + 4] + packed)
        for holder in sorted(tile['holders']):
            builder.set_u32(holder, moved)
    return True


def colour(value):
    """BGR555 as RRGGBB."""
    return ''.join('%02X' % (c << 3 | c >> 2) for c in
                   (value & 31, value >> 5 & 31, value >> 10 & 31))


def parse_colour(text):
    text = text.strip().lstrip('#')
    if len(text) != 6:
        raise ValueError('%r is not RRGGBB' % text)
    r, g, b = (int(text[i:i + 2], 16) >> 3 for i in (0, 2, 4))
    return r | g << 5 | b << 10


def turn(value, degrees):
    """A BGR555 colour with its hue turned."""
    r, g, b = ((value >> s & 31) / 31 for s in (0, 5, 10))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb((h + degrees / 360) % 1, l, s)
    return round(r * 31) | round(g * 31) << 5 | round(b * 31) << 10


def read_block(rom, at):
    """[[BGR555]] for the block at `at`."""
    rows, cols = rom[at - B], rom[at - B + 1]
    return [list(struct.unpack_from('<%dH' % cols, rom,
                                    at - B + 2 + 2 * cols * r))
            for r in range(rows)]


def abilities_by_animation(rom):
    out = {}
    for a in read_abilities(rom, names_of(rom, UI_NAMES)):
        if a['animation']:
            out.setdefault(a['animation'], []).append(a['name'] or '#%d'
                                                      % a['id'])
    return out


def write_tiles(rom, outdir, block, tile):
    """Write tiles/<block>.png; `tile` is the block's in read_tiles()."""
    colours = 1 << tile['bits']
    greys = [(v * 255 // (colours - 1),) * 3 for v in range(colours)]
    write_indexed(os.path.join(outdir, 'tiles', '%08X.png' % block),
                  read_picture(rom, block, tile), greys, transparent=[0])


def dump(rom, outdir, pictures=True):
    os.makedirs(outdir, exist_ok=True)
    used = abilities_by_animation(rom)
    entries = routine_entries(rom)
    palettes = routine_palettes(rom, entries)
    tiles = read_tiles(rom)
    users, tile_users = {}, {}
    animations = read_animations(rom)
    for a in animations:
        for block in palettes[a['code']]:
            users.setdefault(block, []).append(a['id'])
        for block, tile in tiles.items():
            if tile['entries'] & entries[a['code']]:
                tile_users.setdefault(block, []).append(a['id'])

    def tsv(name, header, rows):
        with open(os.path.join(outdir, name), 'w', encoding='utf-8',
                  newline='') as f:
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            w.writerow(header)
            w.writerows(rows)

    tsv('animations.tsv', ['animation', 'routine', 'abilities', 'palettes'],
        [[a['id'], '0x%08X' % a['code'], ', '.join(used.get(a['id'], [])),
          ' '.join('0x%08X' % p for p in palettes[a['code']])]
         for a in animations])

    blocks = sorted({p for ps in read_sequences(rom).values() for p in ps})
    rows = []
    for block in blocks:
        names = sorted({n for i in users.get(block, ())
                        for n in used.get(i, ())})
        for r, values in enumerate(read_block(rom, block)):
            rows.append(['0x%08X' % block, r,
                         ' '.join(map(str, users.get(block, ()))),
                         ', '.join(names)]
                        + [colour(v) for v in values]
                        + [''] * (16 - len(values)))
    tsv('palettes.tsv', ['palette', 'row', 'animations', 'abilities']
        + ['c%d' % i for i in range(16)], rows)

    rows = []
    for block, tile in sorted(tiles.items()):
        if pictures:
            write_tiles(rom, outdir, block, tile)
        used_by = tile_users.get(block, ())
        rows.append(['0x%08X' % block, tile['bits'], 8 if tile['eight'] else 4,
                     (tile['pixels'] + 63) // 64,
                     ' '.join(map(str, used_by)),
                     ', '.join(sorted({n for i in used_by
                                       for n in used.get(i, ())}))])
    tsv('tiles.tsv', ['tiles', 'bits', 'depth', 'count', 'animations',
                      'abilities'], rows)
    numbers.dump(rom, outdir)
    print('%d animations, %d palettes, %d tile blocks -> %s'
          % (COUNT, len(blocks), len(tiles), outdir))


def apply_tiles(builder, folder):
    """Write the changed PNGs of `folder`.  Returns their number."""
    tiles = read_tiles(builder.src)
    total = 0
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not name.lower().endswith('.png'):
            continue
        try:
            block = int(name[:-4], 16)
            if block not in tiles:
                raise ValueError('not named after a tile block')
            total += write_picture(builder, block, tiles[block],
                                   read_indexed(path)[0])
        except ValueError as e:
            raise SystemExit('%s: %s' % (path, e))
    return total


def apply(builder, indir):
    """Write the changed cells of DIR/palettes.tsv, the changed pictures of
    DIR/tiles, the changed values of DIR/numbers.tsv and the changed rows of
    DIR/data.  Returns how many colours plus pictures, numbers and rows."""
    from ffta.gfx.spells import playfiles       # it reads this module
    folder = os.path.join(indir, 'tiles')
    drawn = apply_tiles(builder, folder) if os.path.isdir(folder) else None
    path = os.path.join(indir, 'numbers.tsv')
    if os.path.exists(path):
        changed = numbers.apply(builder, path)
        if changed:
            builder.log.append(('spells', path, changed))
            drawn = (drawn or 0) + changed
    path = os.path.join(indir, playfiles.DATA)
    if os.path.isdir(path):
        changed = playfiles.apply(builder, path)
        if changed:
            builder.log.append(('spells', path, changed))
        drawn = (drawn or 0) + changed
    path = os.path.join(indir, 'palettes.tsv')
    if not os.path.exists(path):
        if drawn is None and not os.path.exists(
                os.path.join(indir, 'player.tsv')):   # the player's only
            raise SystemExit('no palettes.tsv or tiles/ in %s' % indir)
        builder.log.append(('spells', indir, drawn or 0))
        return drawn or 0
    rom = builder.src
    blocks = {p for ps in read_sequences(rom).values() for p in ps}
    path = os.path.join(indir, 'palettes.tsv')
    total, seen = 0, set()
    with open(path, encoding='utf-8-sig', newline='') as f:
        for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
            try:
                block, r = int(row['palette'], 0), int(row['row'])
                if block not in blocks:
                    raise ValueError('0x%08X is not a palette' % block)
                values = read_block(rom, block)
                if not 0 <= r < len(values):
                    raise ValueError('row %d does not exist' % r)
                if (block, r) in seen:
                    raise ValueError('the row appears twice')
                seen.add((block, r))
                degrees = float((row.get('hue') or '0').strip() or 0)
                for i in range(16):
                    text = (row.get('c%d' % i) or '').strip()
                    if i >= len(values[r]):
                        if text:
                            raise ValueError('c%d: the row has %d colours'
                                             % (i, len(values[r])))
                        continue
                    old = values[r][i]
                    new = old
                    if text and text.upper() != colour(old):
                        new = parse_colour(text)
                    if degrees:
                        new = turn(new, degrees)
                    if new != old:
                        builder.write(block + 2 + 2 * (len(values[r]) * r + i),
                                      struct.pack('<H', new))
                        total += 1
            except (ValueError, KeyError, TypeError) as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
    total += drawn or 0
    builder.log.append(('spells', path, total))
    return total


def main(argv):
    verb = argv[0] if argv else None
    if (verb, len(argv)) not in (('dump', 3), ('apply', 4)):
        print(__doc__)
        return 2
    with open(argv[1], 'rb') as f:
        rom = f.read()
    if verb == 'dump':
        dump(rom, argv[2])
        return 0
    out = argv[3]
    if os.path.exists(out) and os.path.samefile(out, argv[1]):
        raise SystemExit('refusing to overwrite the source ROM')
    builder = RomBuilder(rom)
    n = apply(builder, argv[2])
    with open(out, 'wb') as f:
        f.write(builder.result())
    print('%d colour(s) and picture(s) changed -> %s' % (n, out))
    return 0

