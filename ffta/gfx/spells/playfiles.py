"""What the spell and scene effects read, as files a person can edit: the
folders spells/ and scene/data/ of an export.

    export(rom, root, recorded, spell_bytes)    write the rows
    overlay(image, root)                        put them into an image
    apply(builder, folder)                      write folder/ (a data/ folder)

A byte has one source:

    tile block data          spells/tiles/<block>.png, packed here as the
                             game's packer does it
    palettes                 spells/palettes.tsv
    spell routines' numbers  spells/numbers.tsv
    scene numbers            scene/numbers.tsv
    a scene effect's parts   scene/effects/<name>/
    everything else          spells/data/*.tsv (scene/data/*.tsv: what only
                             the scene effects read)

A row of data/ is a record at its address: `address`, then a column a field, in
decimal (pointers in hex).  Columns a build will not change (sizes, counts,
offsets inside a record) are named in the file's first line.  layout.tsv is how
long each row is in the ROM (read only): a build writes no row of another size.
Format: docs/formats/battle-engine.md, "Editable spell data".
"""
import os
import struct

from ffta.core import files
from ffta.core.build import B, RomBuilder
from ffta.gfx.screens_gba import read_indexed
from ffta.gfx.spells import assets, numbers, tablenames
from ffta.scene import effectfiles
from ffta.scene import numbers as scene_numbers

DATA = 'data'
LAYOUT = 'layout.tsv'       # address, bytes
BLOCKS = 'blocks.tsv'       # tile block heads
CODE = 'code.tsv'           # the other byte of a spell number's instruction
FROM = 'from_effects.tsv'   # parts of scene/effects/ the players' image needs
ROOM = 0x08F00000           # where a tile block that packs longer goes


class Kind:
    """One file.  `fields`: (name, struct letter, flags), 'f' fixed, 'p' a
    pointer; with `many` the last is a list that fills the record."""

    def __init__(self, name, fields, what, many=False):
        self.name, self.what, self.many = name, what, many
        self.fields = [(f[0], f[1], f[2] if len(f) > 2 else '')
                       for f in fields]


def _f(*text):
    return [tuple(t.split(':')) for t in text]


KINDS = {k.name: k for k in (
    Kind('loader', _f('kind:B:f', 'flags:B:f', 'size:H:f', 'source:I:p',
                      'vram:I:f'),
         'loader entries: 2 colours, 3 tiles, 4 a map (0x080DD1C4)'),
    Kind('palette_lists', _f('count:I:f', 'records:I:p'),
         'what a colour entry loads'),
    Kind('palette_loads', _f('block:I:p', 'row:B', 'bank:B:f', 'first:B',
                             'rows:B'),
         'rows of a palette block and where they go'),
    Kind('tile_refs', _f('block:I:p', 'value:I'),
         'what a tile entry loads; value: the colour of a 1-bit block'),
    Kind('tile_pointers', _f('block:I:p'), 'the same, never drawn here'),
    Kind('animations', _f('code:I:f', 'work:H:f', 'casting:H'),
         'the animation table 0x083947D8, a row an animation'),
    Kind('objects', _f('resource:I:p', 'sequence:H', 'a:H:f', 'x:h', 'y:h',
                       'b:H:f', 'tile:H', 'palette:B', 'c:B:f', 'mode:H',
                       'priority:B', 'd:B:f', 'start:H'),
         'particle objects (spell:object_entry)'),
    Kind('resources', _f('flags:H:f', 'sequences_at:H:f'),
         'head of an object\'s cells and steps (spell:object_entry)'),
    Kind('cell_words', _f('value:H:f'),
         'where a cell is, or its pieces (spell:object_cell)'),
    Kind('pieces', _f('attr0:H', 'attr1:H', 'tile:H'),
         'hardware objects of a cell (spell:object_cell)'),
    Kind('map_cells', _f('wide:B:f', 'high:B:f', 'x:B', 'y:B'),
         'head of a BG model\'s cell: size in tiles, anchor (spell:map_cell)'),
    Kind('screen_maps', _f('wide:B:f', 'high:B:f', 'a:B', 'b:B', 'mode:B',
                           'flags:B:f'),
         'head of a box of tiles repeated over a map (spell:screen_map)'),
    Kind('screens', _f('map:I:p', 'tile:H', 'palette:B'),
         'what a map entry makes (spell:screen_map)'),
    Kind('runs', _f('value:H:f'), 'run words of a BG map: bits 14, 15 the '
         'kind of run, the rest its tiles (spell:_runs)'),
    Kind('tiles_of_runs', _f('values:H'), 'tiles of a BG map (spell:_runs)',
         many=True),
    Kind('bytes_of_runs', _f('values:B'), 'tiles of a map of a rotated BG '
         '(spell:_byte_runs)', many=True),
    Kind('step_words', _f('value:H:f'),
         'where a sequence is, or its steps (spell:steps)'),
    Kind('steps', _f('cell:B', 'frames:B'), 'animation steps (spell:steps)'),
    Kind('scripts', _f('first:B:f', 'flags:B:f', 'count:B:f', 'commands:B:f',
                       'delay:H'),
         'palette scripts: colours changed, wait (spell:scripts)'),
    Kind('commands', _f('op:B:f', 'timed:B:f', 'length:H', 'operand:H:f'),
         'commands of a palette script (spell:scripts)'),
    Kind('blends', _f('control:H', 'eva:B', 'evb:B', 'steps:H:f'),
         'blend sequences: BLDCNT, first weights (spell:blend_values)'),
    Kind('blend_steps', _f('frames:H', 'eva:B', 'evb:B'),
         'steps of a blend sequence; 65535: at once'),
    Kind('sounds', _f('frame:H', 'a:B:f', 'b:B:f', 'song:H', 'c:H:f'),
         'a sound and its frame (spell:song_events)'),
    Kind('colour_heads', _f('rows:B:f', 'columns:B:f'),
         'size of a colour block no palette of palettes.tsv'),
    Kind('colours', _f('colours:H'), 'colours, RRGGBB (spell:colour_rows)',
         many=True),
)}
TABLES = Kind('tables', _f('type:s:f', 'values:s'),
              'other records: type is the struct letters of the values; '
              'reader: the function that reads them')

# (reader, format) of a logged read -> kind
_READ = {
    ('spell.load_sequence', '<BBHII'): 'loader',
    ('spell.load_sequence', '<B3xI'): 'palette_lists',
    ('spell.load_sequence', '<I4B'): 'palette_loads',
    ('spell.load_sequence', '<II'): 'tile_refs',
    ('assets.read_animations', '<IHH'): 'animations',
    ('spell.object_entry', '<IHHhhHHBBHBBH'): 'objects',
    ('spell.object_entry', '<HH'): 'resources',
    ('spell.object_steps', '<HH'): 'resources',
    ('spell.object_cell', '<H'): 'cell_words',
    ('spell.object_cell', '<3H'): 'pieces',
    ('spell.map_cell', '<4B'): 'map_cells',
    ('spell.screen_map', '<6B'): 'screen_maps',
    ('spell.screen_map', '<IHB'): 'screens',
    ('spell.affine_screen', '<6B'): 'screen_maps',
    ('spell.affine_screen', '<IHB'): 'screens',
    ('spell.steps', '<H'): 'step_words',
    ('spell.steps', '<2B'): 'steps',
    ('spell._commands', '<4BH'): 'scripts',
    ('spell._commands', '<BBHH'): 'commands',
    ('spell.blend_values', '<H2BH'): 'blends',
    ('spell.blend_values', '<H2B'): 'blend_steps',
    ('spell.song_events', '<H2B2H'): 'sounds',
}
_ORDER = list(KINDS)


# ---- the game's packer -------------------------------------------------------

def pack(data):
    """The BIOS LZ77 stream the game's own packer makes: the nearest of the
    longest matches at least 2 back, no padding.  It gives every packed tile
    block of the ROM back byte for byte."""
    data = bytes(data)
    n = len(data)
    out = bytearray([0x10, n & 0xFF, n >> 8 & 0xFF, n >> 16 & 0xFF])
    chains, i, added, at, bit = {}, 0, 0, 0, 8
    while i < n:
        if bit == 8:
            at, bit = len(out), 0
            out.append(0)
        while added < i:
            chains.setdefault(data[added:added + 3], []).append(added)
            added += 1
        best, disp, cap = 0, 0, min(18, n - i)
        for pos in reversed(chains.get(data[i:i + 3], ())):
            back = i - pos
            if back > 0x1000:
                break
            if back < 2 or best and data[pos + best] != data[i + best]:
                continue
            length = 0
            while length < cap and data[pos + length] == data[i + length]:
                length += 1
            if length > best:
                best, disp = length, back
                if best == cap:
                    break
        if best >= 3:
            out[at] |= 0x80 >> bit
            out += bytes([(best - 3) << 4 | (disp - 1) >> 8, disp - 1 & 0xFF])
            i += best
        else:
            out.append(data[i])
            i += 1
        bit += 1
    return bytes(out)


# ---- files -------------------------------------------------------------------

def _hex(value):
    return '0x%08X' % value


def _write(folder, name, what, header, rows):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), 'w', encoding='utf-8',
              newline='\n') as f:
        f.write('# %s\n' % what)
        f.writelines('\t'.join(map(str, r)) + '\n' for r in [header, *rows])


def _cells(kind, values):
    """The cells of a record's values."""
    out = []
    for (name, letter, flags), value in zip(kind.fields, values):
        if 'p' in flags:
            value = _hex(value)
        elif kind.name == 'colours':
            value = ' '.join(assets.colour(v) for v in value)
        elif kind.many:
            value = ' '.join(map(str, value))
        out.append(value)
    return out


def _number(text, letter, name):
    low, high = effectfiles._RANGE[letter]
    try:
        value = int(str(text).strip(), 0)
    except ValueError:
        raise ValueError('%s: %r is not a number' % (name, text))
    if not low <= value <= high:
        raise ValueError('%s is %d..%d' % (name, low, high))
    return value


def _bytes(kind, row):
    """A row as its bytes."""
    if kind is TABLES:
        form = row['type']
        fmt = '<' + form
        values = str(row['values']).split()
        letters = []
        for count, letter in _parts(form):
            letters += [letter] * count
        if len(values) != len(letters):
            raise ValueError('%d values, not %d' % (len(values), len(letters)))
        return struct.pack(fmt, *(_number(v, l, 'values')
                                  for v, l in zip(values, letters)))
    if kind.many:
        name, letter, _ = kind.fields[0]
        words = str(row[name]).split()
        if kind.name == 'colours':
            values = [assets.parse_colour(w) for w in words]
        else:
            values = [_number(w, letter, name) for w in words]
        return struct.pack('<%d%s' % (len(values), letter), *values)
    values = [_number(row[n], l, n) for n, l, _ in kind.fields]
    # '<B3xI' and the like are written with their gaps as fields
    return struct.pack('<' + ''.join(l for _, l, _ in kind.fields), *values)


def _parts(form):
    count = ''
    for c in form:
        if c.isdigit():
            count += c
        else:
            yield int(count or 1), c
            count = ''


def _values(kind, data, at):
    """The fields of a record read from `data` at offset `at`, `size` bytes."""
    return list(struct.unpack_from(
        '<' + ''.join(l for _, l, _ in kind.fields), data, at))


# ---- export ------------------------------------------------------------------

def _records(rom, recorded):
    """[(kind, offset, size, fmt, reader)] of what the recorder logged, and of
    the loader records the scans find."""
    found = []
    for at in assets.read_sequences(rom):
        o = at - B
        head = struct.unpack_from('<I', rom, o + 4)[0]
        count, records = struct.unpack_from('<B3xI', rom, head - B)
        found.append(('loader', o, 12))
        found.append(('palette_lists', head - B, 8))
        found += [('palette_loads', records - B + 8 * i, 8)
                  for i in range(count)]
    holders = set()
    for tile in assets.read_tiles(rom).values():
        found += [('loader', at - B, 12) for at in tile['entries']]
        holders |= tile['holders']
    drawn = {o for o, fmt, reader in recorded.log
             if (reader, fmt) == ('spell.load_sequence', '<II')}
    found += [('tile_pointers', h - B, 4) for h in holders
              if h - B not in drawn]
    # a run word says what follows it
    follows = False
    for o, fmt, reader in recorded.log:
        size = struct.calcsize(fmt)
        kind = _READ.get((reader, fmt))
        if reader == 'spell._runs':
            if follows:
                kind, follows = 'tiles_of_runs', False
            elif fmt == '<H':
                kind = 'runs'
                follows = True      # a tile, or a list of them
                if not struct.unpack_from('<H', rom, o)[0] & 0xC000:
                    follows = 'list'
            else:
                kind = 'tiles_of_runs'
        elif reader == 'spell._byte_runs':
            kind = 'runs' if fmt == '<H' else 'bytes_of_runs'
        elif reader == 'spell.colour_rows':
            kind = 'colour_heads' if fmt == '<2B' else 'colours'
            if kind == 'colours' and any(
                    v & 0x8000 for v in struct.unpack_from(fmt, rom, o)):
                kind = None
        found.append((kind, o, size) if kind else
                     ('tables', o, size, fmt[1:], reader))
    return found


def _blocks(rom):
    """[(block, tile)] in order."""
    return sorted(assets.read_tiles(rom).items())


def export(rom, root, recorded, spell_bytes):
    """Write root/spells/data/ and root/scene/data/; `recorded` has `used`, a
    mask of the bytes read, and `log`, [(offset, format, reader)];
    `spell_bytes` the mask before the scene effects.  Returns the rows."""
    used = recorded.used
    claimed = bytearray(len(rom))
    spells = os.path.join(root, 'spells')
    if not os.path.exists(os.path.join(spells, 'palettes.tsv')):
        assets.dump(rom, spells)
    scene = os.path.join(root, 'scene')
    if not os.path.exists(os.path.join(scene, scene_numbers.FILE)):
        scene_numbers.export(rom, scene)

    def claim(at, size):
        claimed[at:at + size] = b'\1' * size

    def free(at, size):
        return not any(claimed[at:at + size])

    blocks = []
    for block, tile in _blocks(rom):
        o = block - B
        data, room = assets._stored(rom, block, tile)
        if tile['compressed'] and pack(data) != rom[o + 4:o + 4 + room]:
            continue            # not the game's packer: kept as tables
        claim(o, 4 + room)
        blocks.append([_hex(block), rom[o], rom[o + 1],
                       struct.unpack_from('<H', rom, o + 2)[0],
                       tile['pixels'], room])
    for block in {p for f in assets.read_sequences(rom).values() for p in f}:
        o = block - B
        claim(o, 2 + 2 * rom[o] * rom[o + 1])

    code = []
    for num, _, _ in numbers.declared():
        for at in num.addresses:
            if used[at - B]:
                claim(at - B, 2)
                code.append([_hex(at), _hex(num.address), rom[at - B + 1]])
    for sites, *_ in scene_numbers.ROM.values():
        for _, at in sites:
            if used[at - B]:
                claim(at - B, 2)

    # a scene effect's own file holds what it declares
    theirs = []
    for name, parts in effectfiles.effects().items():
        for part in parts:
            if not isinstance(part, effectfiles.Table):
                continue
            o, size = part.address - B, part.size * part.rows
            if any(used[o:o + size]) and free(o, size):
                for field, length in _shown(part):
                    claim(field, length)
                theirs.append([name, part.name])
                folder = os.path.join(scene, 'effects', name)
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, part.name + '.' + part.ext)
                if not os.path.exists(path):
                    part.save(rom, path)

    records = sorted(_records(rom, recorded),
                     key=lambda r: (_ORDER.index(r[0]) if r[0] in KINDS
                                    else len(_ORDER), r[1], -r[2]))
    rows = {}                       # (folder, kind) -> [(offset, size, cells)]

    def add(kind, o, size, cells):
        folder = spells if spell_bytes[o] else scene
        claim(o, size)
        rows.setdefault((folder, kind), []).append((o, size, cells))

    for r in records:
        name, o, size = r[:3]
        if not size or not free(o, size):
            continue
        if name == 'tables':
            form, reader = r[3], r[4]
            add(name, o, size,
                [form, ' '.join(map(str, struct.unpack_from('<' + form, rom,
                                                            o))), reader])
            continue
        kind = KINDS[name]
        if name == 'palette_lists':
            values = [rom[o], struct.unpack_from('<I', rom, o + 4)[0]]
        elif kind.many:
            letter = kind.fields[0][1]
            count = size // struct.calcsize(letter)
            values = [struct.unpack_from('<%d%s' % (count, letter), rom, o)]
        else:
            values = _values(kind, rom, o)
        add(name, o, size, _cells(kind, values))

    # what is left: bytes read one at a time or as a slice
    o = used.find(1)
    while o >= 0:
        if claimed[o]:
            o = used.find(1, o + 1)
            continue
        size = 1
        while size < 16 and used[o + size] and not claimed[o + size] \
                and spell_bytes[o + size] == spell_bytes[o]:
            size += 1
        add('tables', o, size, ['%dB' % size,
                                ' '.join(map(str, rom[o:o + size])), '-'])
        o = used.find(1, o + size)

    # what a table's record holds, and what of it a build holds back
    held, read = {}, {(o, fmt) for o, fmt, _ in recorded.log}
    for (folder, name), found in rows.items():
        if name != 'tables':
            continue
        for o, _, cells in found:
            text, fixed, counts = tablenames.describe(B + o, cells[0],
                                                      cells[2], rom, read)
            cells.append(text)
            held[o] = fixed, counts

    total = 0
    for folder in (spells, scene):
        data = os.path.join(folder, DATA)
        layout = []
        for (where, name), found in sorted(rows.items()):
            if where != folder:
                continue
            kind = TABLES if name == 'tables' else KINDS[name]
            header = ['address'] + [f[0] for f in kind.fields]
            if name == 'tables':
                header += ['reader', 'columns']
            fixed = [f[0] for f in kind.fields if 'f' in f[2]]
            found.sort()
            _write(data, name + '.tsv',
                   kind.what + (('.  Fixed: ' + ', '.join(fixed))
                                if fixed else ''),
                   header, [[_hex(B + o), *cells] for o, _, cells in found])
            layout += [(o, size) for o, size, _ in found]
            total += len(found)
        if folder == spells:
            _write(data, BLOCKS, 'heads of the tile blocks of tiles/; room: '
                   'bytes the block takes.  A build does not read this',
                   ['address', 'bits', 'flags', 'unused', 'pixels', 'room'],
                   blocks)
            _write(data, CODE, 'instructions of numbers.tsv: the byte that '
                   'is not the number.  A build does not read this',
                   ['address', 'number', 'opcode'], code)
            _write(data, FROM, 'parts of scene/effects/ the players read the '
                   'spells with.  A build does not read this',
                   ['effect', 'part'], theirs)
        _write(data, LAYOUT, 'bytes of each row in the ROM, and the values of '
               'a table\'s row (from 0) that are fixed or are counts, no more '
               'than shipped.  Read only', ['address', 'bytes', 'fixed',
                                            'counts'],
               [(_hex(B + o), size,
                 *(' '.join(map(str, v)) for v in held.get(o, ((), ()))))
                for o, size in sorted(layout)])
    return total


def _shown(part):
    """[(offset, bytes)] of the fields a Table's file holds (not its
    padding)."""
    at, out = 0, []
    letters = part.fmt[1:]
    for i, letter in enumerate(letters):
        size = struct.calcsize('<' + letter)
        if any(i == n for n, _, _ in part.shown):
            out += [(part.address - B + part.size * r + at, size)
                    for r in range(part.rows)]
        at += size
    return out


# ---- the players' image ------------------------------------------------------

def _kinds(folder):
    """[(Kind, rows)] of the files of a data/ folder."""
    out = []
    for kind in (*KINDS.values(), TABLES):
        rows = files.read(os.path.join(folder, kind.name + '.tsv'))
        if rows:
            out.append((kind, rows))
    return out


def _row_bytes(kind, row, path):
    try:
        at = int(row['address'], 0)
        if kind.name == 'palette_lists':
            data = struct.pack('<B', _number(row['count'], 'B', 'count'))
            data += b'\0' * 3 + struct.pack(
                '<I', _number(row['records'], 'I', 'records'))
        else:
            data = _bytes(kind, row)
    except (ValueError, KeyError, TypeError, struct.error) as e:
        raise ValueError('%s: %s: %s' % (path, row.get('address'), e))
    return at, data


def _palettes(path):
    """[(address, bytes)] of a palettes.tsv: each block's head and colours."""
    blocks = {}
    for row in files.read(path):
        blocks.setdefault(int(row['palette'], 0), {})[int(row['row'])] = row
    out = []
    for block, rows in blocks.items():
        values, wide = [], 0
        for n in sorted(rows):
            line = [rows[n].get('c%d' % i) for i in range(16)]
            line = [assets.parse_colour(c) for c in line if c]
            degrees = float((rows[n].get('hue') or '0').strip() or 0)
            if degrees:
                line = [assets.turn(c, degrees) for c in line]
            wide = len(line)
            values += line
        out.append((block, bytes([len(rows), wide])
                    + struct.pack('<%dH' % len(values), *values)))
    return out


def overlay(image, root):
    """Put the files of root/spells/ and root/scene/ into `image`, a
    bytearray of the ROM's size."""
    def put(at, data):
        image[at - B:at - B + len(data)] = data

    spells = os.path.join(root, 'spells')
    data = os.path.join(spells, DATA)
    for folder in (data, os.path.join(root, 'scene', DATA)):
        for kind, rows in _kinds(folder):
            path = os.path.join(folder, kind.name + '.tsv')
            for row in rows:
                put(*_row_bytes(kind, row, path))
    for block, stored in _palettes(os.path.join(spells, 'palettes.tsv')):
        put(block, stored)

    moved = []
    for row in files.read(os.path.join(data, BLOCKS)):
        block = int(row['address'], 0)
        bits, flags = int(row['bits']), int(row['flags'])
        count, room = int(row['pixels']), int(row['room'])
        path = os.path.join(spells, 'tiles', '%08X.png' % block)
        pixels = assets._unstrip(read_indexed(path)[0], count)
        stored = assets.pack_pixels(pixels, bits)
        if flags & 2:
            stored = pack(stored)
        head = struct.pack('<BBH', bits, flags, int(row['unused']))
        if len(stored) <= room:
            put(block, head + stored)
        else:
            moved.append((block, head + stored))
    if moved:       # an edited folder: a build has the real free space
        to = ROOM
        holders = {}
        for name in ('tile_refs', 'tile_pointers'):
            for row in files.read(os.path.join(data, name + '.tsv')):
                holders.setdefault(int(row['block'], 0), []).append(
                    int(row['address'], 0))
        for block, stored in moved:
            put(to, stored)
            for holder in holders.get(block, ()):
                put(holder, struct.pack('<I', to))
            to += len(stored) + 3 & ~3

    # the other byte of the instructions, the numbers in the spells' and the
    # scenes' own files
    shown = {int(r['address'], 0): int(r['value'])
             for r in files.read(os.path.join(spells, 'numbers.tsv'))}
    declared_numbers = {num.address: num for num, _, _ in numbers.declared()}
    for row in files.read(os.path.join(data, CODE)):
        num = declared_numbers[int(row['number'], 0)]
        value = shown[num.address]
        if num.code:            # data, not an instruction
            put(int(row['address'], 0), struct.pack('<' + num.code, value))
        else:
            put(int(row['address'], 0),
                bytes([abs(value) >> num.shift & 0xFF, int(row['opcode'])]))
    for row in files.read(os.path.join(root, 'scene', scene_numbers.FILE)):
        found = scene_numbers.ROM.get(row['name'])
        if found and row.get('value'):
            sites, bias = found[:2]
            for high, at in sites:
                put(at, bytes([int(row['value'], 0) - bias & 0xFF, high]))

    target = _Image(image)
    declared = effectfiles.effects()
    for row in files.read(os.path.join(data, FROM)):
        part = next(p for p in declared[row['effect']]
                    if p.name == row['part'])
        path = os.path.join(root, 'scene', 'effects', row['effect'],
                            '%s.%s' % (part.name, part.ext))
        # a part a build refuses to change is still put into this image
        effectfiles.Table.put(part, target, effectfiles._parse(part, path))


class _Image:
    """What a part's put writes into."""

    def __init__(self, image):
        self.src = self.buf = image

    def write(self, address, data):
        self.buf[address - B:address - B + len(data)] = data


# ---- build -----------------------------------------------------------------

def wanted(names):
    """`names` of changed files and what `apply` needs beside them."""
    return sorted(set(names) | {
        '%s/%s/%s' % (n.split('/')[0], DATA, LAYOUT) for n in names
        if n.split('/')[1] == DATA})


# ---- build, rows -------------------------------------------------------------------

def apply(builder, folder):
    """Write the rows of a data/ folder that differ from the ROM; returns how
    many."""
    found = _kinds(folder)
    if not found:
        return 0
    layout, held = {}, {}
    for r in files.read(os.path.join(folder, LAYOUT)):
        at = int(r['address'], 0)
        layout[at] = int(r['bytes'])
        held[at] = [[int(v) for v in (r.get(k) or '').split()]
                    for k in ('fixed', 'counts')]
    rom = builder.src
    # what a pointer may be moved to: whatever some pointer points at
    known = set(layout)
    total, edits = 0, []
    for kind, rows in found:
        for name, _, flags in kind.fields:
            if 'p' in flags:
                for row in rows:
                    at = int(row['address'], 0)
                    if at in layout:
                        offset = _offset(kind, name)
                        known.add(struct.unpack_from('<I', rom,
                                                     at - B + offset)[0])
        edits.append((kind, rows))
    for kind, rows in edits:
        path = os.path.join(folder, kind.name + '.tsv')
        seen = set()
        for row in rows:
            try:
                at, data = _row_bytes(kind, row, path)
                if at in seen:
                    raise ValueError('%s: 0x%08X appears twice' % (path, at))
                seen.add(at)
                if layout.get(at) != len(data):
                    raise ValueError(
                        '%s: 0x%08X: %s' % (path, at, 'no row starts there'
                        if at not in layout else
                        '%d bytes, %d there' % (len(data), layout[at])))
                old = rom[at - B:at - B + len(data)]
                if old == data:
                    continue
                _check(kind, path, at, old, data, known)
                if kind is TABLES:
                    _held(path, at, row, old, *held[at])
            except ValueError as e:
                raise SystemExit(str(e))
            builder.write(at, data)
            total += 1
    return total


def _held(path, at, row, old, fixed, counts):
    """Refuse a changed offset of a table, or a count past the shipped."""
    was = struct.unpack('<' + row['type'], old)
    new = [int(v, 0) for v in str(row['values']).split()]
    for i in fixed:
        if new[i] != was[i]:
            raise ValueError('%s: 0x%08X: value %d is an offset, not to be '
                             'changed' % (path, at, i))
    for i in counts:
        if new[i] != was[i] and not 1 <= new[i] <= was[i]:
            raise ValueError('%s: 0x%08X: value %d counts a table: 1..%d'
                             % (path, at, i, was[i]))


def _offset(kind, field):
    at = 0
    for name, letter, _ in kind.fields:
        if name == field:
            return at
        at += struct.calcsize('<' + letter)


def _check(kind, path, at, old, new, known):
    """Refuse a change of a fixed field, or a pointer to nothing known."""
    if kind is TABLES:
        for i in range(0, len(old) - 3, 4):
            a, b = (struct.unpack_from('<I', x, i)[0] for x in (old, new))
            if a != b and B <= a < B + 0x1000000 and b not in known:
                raise ValueError('%s: 0x%08X: 0x%08X is no record of the data'
                                 % (path, at, b))
        return
    if kind.many:
        return
    for name, letter, flags in kind.fields:
        o, size = _offset(kind, name), struct.calcsize('<' + letter)
        a, b = old[o:o + size], new[o:o + size]
        if a == b:
            continue
        if 'f' in flags:
            raise ValueError('%s: 0x%08X: %s is not to be changed'
                             % (path, at, name))
        if 'p' in flags and struct.unpack('<I', b)[0] not in known:
            raise ValueError('%s: 0x%08X: %s: 0x%08X is no record of the data'
                             % (path, at, name, struct.unpack('<I', b)[0]))
