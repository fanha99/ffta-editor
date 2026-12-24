"""Parts of an effect's files (ffta.scene.effectfiles) whose records are not
one fixed row each: the cells and steps of an object's pictures, a palette
script, a sequence of blend weights, a layer's map.  And the spell player's
routines run on their values, for an effect read from files.

    Fixed       a Table the game's loader reads: shown, not to be changed
    Cells       the pieces of an object's pictures            <name>.tsv
    Steps       which picture an object shows how long
    Script      a palette script (ffta.gfx.spell.Spell.scripts)
    Blend       the blend weights over time (Spell.blend_values)
    Grid        a layer's map as the loader makes it from
    Played      a Spell that draws from such values

The loader's records and the tables of an object's particles are the same for
every effect: cue, entries, colouring, layout, head, particles, songs.
"""
import struct

from ffta.core.build import B
from ffta.gfx.spell import Spell
from ffta.scene import effectfiles


def _tsv(path):
    with open(path, encoding='utf-8-sig') as f:
        lines = [s.rstrip('\r\n') for s in f
                 if s.strip() and not s.startswith('#')]
    header = lines[0].split('\t')
    return [dict(zip(header, s.split('\t'))) for s in lines[1:]]


def _number(text, low, high, what):
    value = int(text, 0)
    if not low <= value <= high:
        raise ValueError('%s is %d..%d' % (what, low, high))
    return value


def _words(rom, address, count):
    return struct.unpack_from('<%dH' % count, rom, address - B)


class Fixed(effectfiles.Table):
    def put(self, builder, values):
        if values != self.read(builder.src):
            raise ValueError('the game\'s loader reads this: a build does not '
                             'change it')


def cue(clip):
    """The units of the record of `clip n`."""
    return Fixed('cue', 0x083A8194 + 4 * (clip - 1),
                 (('kind', 'B'), ('first', 'B'), ('second', 'B'),
                  ('other', 'B')), 1, 'the units of the clip\'s record')


def entries(address, count, name='entries'):
    """The loader entries that put tiles up."""
    return Fixed(name, address,
                 (('kind', 'B'), ('other', 'B'), ('size', 'H'),
                  ('source', 'I'), ('dest', 'I')), count,
                 'the loader\'s tile entries: bytes and place of each')


def loads(address, count):
    return Fixed('loads', address, (('block', 'I'), ('value', 'I')), count,
                 'the tile blocks of spells/tiles the loader puts up')


def colouring(address, count):
    return Fixed('colouring', address,
                 (('block', 'I'), ('row', 'B'), ('bank', 'B'),
                  ('first', 'B'), ('rows', 'B')), count,
                 'the rows of spells/palettes.tsv the loader puts up: where, '
                 'whether the objects\', which')


def layout(name, address):
    return effectfiles.Table(name, address,
                             (('_map', 'I'), ('base', 'H'), ('row', 'B'),
                              ('_', 'B')), 1,
                             'first tile and palette row of a map')


def head(name, address):
    return Fixed(name, address,
                 (('wide', 'B'), ('high', 'B'), ('x', 'B'), ('y', 'B'),
                  ('mode', 'B'), ('flags', 'B')), 1,
                 'a map: its size and how it is mirrored')


def particles(name, address, count):
    return effectfiles.Table(
        name, address,
        (('_resource', 'I'), ('sequence', 'H'), ('_a', 'H'), ('x', 'h'),
         ('y', 'h'), ('_depth', 'H'), ('tile', 'H'), ('palette', 'B'),
         ('_b', 'B'), ('flags', 'H'), ('priority', 'B'), ('_c', 'B'),
         ('start', 'H')), count, 'objects: where, which pictures, from when')


def songs(address, count, name='sounds'):
    return effectfiles.Table(name, address,
                             (('tick', 'H'), ('_a', 'B'), ('_b', 'B'),
                              ('song', 'H'), ('_c', 'H')), count, 'sounds')


def spell_data(data, found):
    """(tile blocks' pixels, colouring records' colour rows) of an effect's
    values, from what spells/ holds."""
    tiles = [effectfiles.spell_tiles(data, block)
             for block, _ in found['loads']]
    colours = [effectfiles.spell_colours(data, block)[first:first + rows]
               for block, _, _, first, rows in found['colouring']]
    return tiles, colours


def load_valued(spell, blocks):
    """Spell.load_tiles of a loader that names colours: a 1-bit block is drawn
    in the colour its record gives."""
    values = [value & 0xFF for _, value in spell.found['loads']]
    Played.load_tiles(spell, [
        [p and add for p in pixels] if add and max(pixels) == 1 else pixels
        for pixels, add in zip(blocks, values)])


class _Part:
    ext = 'tsv'

    def __init__(self, name, address, what):
        self.name, self.address, self.what = name, address, what

    def _lay(self, builder, values, places):
        """Write `values` of the shape read() gives at `places(rom)`,
        [(address, struct letters)] one a row."""
        where = places(builder.src)
        if len(values) != len(where):
            raise ValueError('%d rows, not %d' % (len(values), len(where)))
        for (at, fmt, lead), row in zip(where, values):
            data = struct.pack('<' + fmt, *row[lead:])
            if data != builder.src[at - B:at - B + len(data)]:
                builder.write(at, data)


class Cells(_Part):
    """(cell, piece, attr0, attr1, tile) of the cells `cells` of an object
    resource; how many pieces each has stays."""

    def __init__(self, name, address, cells, what):
        super().__init__(name, address, what)
        self.cells = cells

    def _places(self, rom):
        data = self.address + 4
        out = []
        for k in self.cells:
            at = data + _words(rom, data + 2 * k, 1)[0]
            out += [(at + 2 + 6 * i, 'HHH', 2)
                    for i in range(_words(rom, at, 1)[0])]
        return out

    def read(self, rom):
        data, out = self.address + 4, []
        for k in self.cells:
            at = data + _words(rom, data + 2 * k, 1)[0]
            out += [(k, i, *_words(rom, at + 2 + 6 * i, 3))
                    for i in range(_words(rom, at, 1)[0])]
        return out

    def save(self, rom, path):
        effectfiles._write(path, self.what,
                           ['cell', 'piece', 'attr0', 'attr1', 'tile'],
                           [(k, i, '0x%04X' % a, '0x%04X' % b, t)
                            for k, i, a, b, t in self.read(rom)])

    def parse(self, path):
        return [(int(r['cell']), int(r['piece']),
                 *(_number(r[n], 0, 0xFFFF, n)
                   for n in ('attr0', 'attr1', 'tile'))) for r in _tsv(path)]

    def put(self, builder, values):
        if [v[:2] for v in values] != [v[:2] for v in self.read(builder.src)]:
            raise ValueError('keep the cells and their pieces')
        self._lay(builder, values, self._places)


class Steps(_Part):
    """(sequence, step, cell, frames) of the sequences `sequences` of an
    object resource."""

    def __init__(self, name, address, sequences, what):
        super().__init__(name, address, what)
        self.sequences = sequences

    def _found(self, rom):
        table = self.address + _words(rom, self.address + 2, 1)[0]
        for s in self.sequences:
            at = table + _words(rom, table + 2 * s, 1)[0]
            for i in range(_words(rom, at, 1)[0]):
                yield s, i, at + 2 + 2 * i

    def read(self, rom):
        return [(s, i, *struct.unpack_from('<2B', rom, at - B))
                for s, i, at in self._found(rom)]

    def save(self, rom, path):
        effectfiles._write(path, self.what,
                           ['sequence', 'step', 'cell', 'frames'],
                           self.read(rom))

    def parse(self, path):
        return [(int(r['sequence']), int(r['step']),
                 _number(r['cell'], 0, 255, 'cell'),
                 _number(r['frames'], 1, 255, 'frames')) for r in _tsv(path)]

    def put(self, builder, values):
        if [v[:2] for v in values] != [v[:2] for v in self.read(builder.src)]:
            raise ValueError('keep the sequences and their steps')
        self._lay(builder, values,
                  lambda rom: [(at, 'BB', 2) for _, _, at in self._found(rom)])


# the words of a palette command's data, by operation (Spell.scripts)
def _size(op, timed, count, first):
    if op in (12,):
        return 3
    if op == 13 or op == 1:
        return 0
    if op == 0:
        return count
    if op == 7:
        return 2
    if op == 11:
        return 1 + (first & 0xFF)
    return 1


class Script(_Part):
    """A palette script as (command, op, timed, length, data words) rows; the
    first row is the head: op is the first colour, timed the flags, length the
    colours and the word the delay."""

    def _commands(self, rom):
        start, flags, count, n, delay = struct.unpack_from(
            '<4BH', rom, self.address - B)
        out = []
        for i in range(n):
            op, timed, length, offset = struct.unpack_from(
                '<BBHH', rom, self.address - B + 6 + 6 * i)
            data = self.address + offset
            size = _size(op, timed, count, _words(rom, data, 1)[0])
            out.append((op, timed, length, offset, _words(rom, data, size)))
        return (start, flags, count, delay), out

    def read(self, rom):
        (start, flags, count, delay), commands = self._commands(rom)
        return [(-1, start, flags, count, (delay,))] + [
            (i, op, timed, length, words)
            for i, (op, timed, length, _, words) in enumerate(commands)]

    def save(self, rom, path):
        effectfiles._write(
            path, self.what, ['command', 'op', 'timed', 'length', 'words'],
            [(i, op, timed, length, ' '.join('0x%04X' % w for w in words))
             for i, op, timed, length, words in self.read(rom)])

    def parse(self, path):
        return [(int(r['command']), _number(r['op'], 0, 255, 'op'),
                 _number(r['timed'], 0, 255, 'timed'),
                 _number(r['length'], 0, 0xFFFF, 'length'),
                 tuple(_number(w, 0, 0xFFFF, 'word')
                       for w in r['words'].split())) for r in _tsv(path)]

    def put(self, builder, values):
        old = self.read(builder.src)
        if [(v[0], len(v[4])) for v in values] != \
                [(v[0], len(v[4])) for v in old] or values[0][1:4] != old[0][1:4]:
            raise ValueError('keep the commands, their words and the head\'s '
                             'colours')
        for i, op, timed, _, words in values[1:]:
            if len(words) != _size(op, timed, values[0][3],
                                   words[0] if words else 0):
                raise ValueError('command %d: operation %d takes other words '
                                 'than these' % (i, op))
        builder.write(self.address + 4, struct.pack('<H', values[0][4][0]))
        offsets = [c[3] for c in self._commands(builder.src)[1]]
        for (i, op, timed, length, words), offset in zip(values[1:], offsets):
            builder.write(self.address + 6 + 6 * i,
                          struct.pack('<BBH', op, timed, length))
            if words:
                builder.write(self.address + offset,
                              struct.pack('<%dH' % len(words), *words))

    @staticmethod
    def blob(values):
        """The bytes Spell.scripts reads."""
        (_, start, flags, count, (delay,)), commands = values[0], values[1:]
        head = struct.pack('<4BH', start, flags, count, len(commands), delay)
        at = len(head) + 6 * len(commands)
        table, data = b'', b''
        for _, op, timed, length, words in commands:
            table += struct.pack('<BBHH', op, timed, length, at + len(data))
            data += struct.pack('<%dH' % len(words), *words)
        return head + table + data


class Blend(_Part):
    """(row, control or frames, eva, evb): row -1 is BLDCNT and the first
    weights, then the steps."""

    def read(self, rom):
        control, eva, evb, count = struct.unpack_from('<H2BH', rom,
                                                      self.address - B)
        return [(-1, control, eva, evb)] + [
            (i, *struct.unpack_from('<H2B', rom, self.address - B + 6 + 4 * i))
            for i in range(count)]

    def save(self, rom, path):
        effectfiles._write(path, self.what, ['row', 'frames', 'eva', 'evb'],
                           self.read(rom))

    def parse(self, path):
        return [(int(r['row']), _number(r['frames'], 0, 0xFFFF, 'frames'),
                 _number(r['eva'], 0, 31, 'eva'),
                 _number(r['evb'], 0, 31, 'evb')) for r in _tsv(path)]

    def put(self, builder, values):
        if len(values) != len(self.read(builder.src)):
            raise ValueError('keep the number of steps')
        builder.write(self.address, self.blob(values))

    @staticmethod
    def blob(values):
        _, control, eva, evb = values[0]
        return struct.pack('<H2BH', control, eva, evb, len(values) - 1) + \
            b''.join(struct.pack('<H2B', *row[1:]) for row in values[1:])


def _encode(values):
    """Runs of map values (Spell._runs), the fewest words greedily."""
    out, literal, i = [], [], 0
    while i < len(values):
        same = rise = 1
        while i + same < len(values) and values[i + same] == values[i]:
            same += 1
        while i + rise < len(values) and values[i + rise] == values[i] + rise:
            rise += 1
        n = max(same, rise)
        if n < 3:
            literal.append(values[i])
            i += 1
            continue
        if literal:
            out += [len(literal), *literal]
            literal = []
        out += [n | (0x4000 if same >= rise else 0x8000), values[i]]
        i += n
    if literal:
        out += [len(literal), *literal]
    return struct.pack('<%dH' % len(out), *out)


class Grid(_Part):
    """(row, values): a map's `high` rows of `wide` tile numbers, run length
    coded after a head of six bytes at the address."""

    def _stored(self, rom):
        wide, high = struct.unpack_from('<2B', rom, self.address - B)
        at, count = self.address - B + 6, 0
        while count < wide * high:
            word = struct.unpack_from('<H', rom, at)[0]
            n = word & 0x3FFF
            at += 4 if word & 0xC000 else 2 + 2 * n
            count += n
        reader = Spell.__new__(Spell)
        reader.rom = rom
        return wide, high, reader._runs(self.address + 6, wide * high), \
            at - (self.address - B + 6)

    def read(self, rom):
        wide, high, values, _ = self._stored(rom)
        return [(r, tuple(values[r * wide:(r + 1) * wide]))
                for r in range(high)]

    def save(self, rom, path):
        effectfiles._write(path, self.what, ['row', 'tiles'],
                           [(r, ' '.join(map(str, v)))
                            for r, v in self.read(rom)])

    def parse(self, path):
        return [(int(r['row']), tuple(_number(v, 0, 0xFFFF, 'tile')
                                      for v in r['tiles'].split()))
                for r in _tsv(path)]

    def put(self, builder, values):
        wide, high, _, room = self._stored(builder.src)
        if len(values) != high or any(len(v) != wide for _, v in values):
            raise ValueError('keep the %d rows of %d' % (high, wide))
        data = _encode([v for _, row in values for v in row])
        if len(data) > room:
            raise ValueError('packs to %d bytes, %d there' % (len(data), room))
        builder.write(self.address + 6, data)


class Model(_Part):
    """(cell, row, tiles) of a background model: u16 flags, u16 steps at,
    then the cells, each {u8 wide, high, x, y} and its tile numbers run
    length coded.  A cell keeps its size and has to pack no longer."""

    def __init__(self, name, address, cells, what):
        super().__init__(name, address, what)
        self.cells = cells

    def _stored(self, rom, k):
        data = self.address + 4
        at = data + _words(rom, data + 2 * k, 1)[0]
        wide, high = struct.unpack_from('<2B', rom, at - B)
        end, count = at - B + 4, 0
        while count < wide * high:
            word = struct.unpack_from('<H', rom, end)[0]
            n = word & 0x3FFF
            end += 4 if word & 0xC000 else 2 + 2 * n
            count += n
        reader = Spell.__new__(Spell)
        reader.rom = rom
        return wide, high, reader._runs(at + 4, wide * high), at, \
            end - (at - B + 4)

    def read(self, rom):
        out = []
        for k in range(self.cells):
            wide, high, values, _, _ = self._stored(rom, k)
            out += [(k, r, tuple(values[r * wide:(r + 1) * wide]))
                    for r in range(high)]
        return out

    def save(self, rom, path):
        effectfiles._write(path, self.what, ['cell', 'row', 'tiles'],
                           [(k, r, ' '.join(map(str, v)))
                            for k, r, v in self.read(rom)])

    def parse(self, path):
        return [(int(r['cell']), int(r['row']),
                 tuple(_number(v, 0, 0xFFFF, 'tile')
                       for v in r['tiles'].split())) for r in _tsv(path)]

    def put(self, builder, values):
        old = self.read(builder.src)
        if [(k, r, len(v)) for k, r, v in values] != \
                [(k, r, len(v)) for k, r, v in old]:
            raise ValueError('keep the cells, their rows and widths')
        for k in range(self.cells):
            new = [v for c, _, line in values if c == k for v in line]
            _, _, was, at, room = self._stored(builder.src, k)
            if new == was:
                continue
            data = _encode(new)
            if len(data) > room:
                raise ValueError('cell %d packs to %d bytes, %d there'
                                 % (k, len(data), room))
            builder.write(at + 4, data)


class ModelSteps(_Part):
    """(step, cell, frames) of the animation of a background model."""

    def _found(self, rom):
        at = self.address + _words(rom, self.address + 2, 1)[0]
        return [at + 2 + 2 * i for i in range(_words(rom, at, 1)[0])]

    def read(self, rom):
        return [(i, *struct.unpack_from('<2B', rom, at - B))
                for i, at in enumerate(self._found(rom))]

    def save(self, rom, path):
        effectfiles._write(path, self.what, ['step', 'cell', 'frames'],
                           self.read(rom))

    def parse(self, path):
        return [(int(r['step']), _number(r['cell'], 0, 255, 'cell'),
                 _number(r['frames'], 1, 255, 'frames')) for r in _tsv(path)]

    def put(self, builder, values):
        if len(values) != len(self._found(builder.src)):
            raise ValueError('keep the number of steps')
        self._lay(builder, values,
                  lambda rom: [(at, 'BB', 1) for at in self._found(rom)])


def _runs8(rom, at, count):
    """`count` map bytes at `at`, run length coded as an affine layer's, and
    the bytes they take."""
    values, o = [], at - B
    while len(values) < count:
        word = struct.unpack_from('<H', rom, o)[0]
        n, o = word & 0x3FFF, o + 2
        if word & 0xC000:
            first = struct.unpack_from('<H', rom, o)[0]
            values += [first + (i if word & 0x8000 else 0) for i in range(n)]
            o += 2
        else:
            values += rom[o:o + n]
            o += n + (n & 1)
    return values[:count], o - (at - B)


def _encode8(values):
    """_runs8's runs, the fewest bytes greedily."""
    out, literal, i = b'', [], 0

    def flush():
        return struct.pack('<H', len(literal)) + \
            bytes(literal) + bytes(len(literal) & 1) if literal else b''

    while i < len(values):
        same = rise = 1
        while i + same < len(values) and values[i + same] == values[i]:
            same += 1
        while i + rise < len(values) and values[i + rise] == values[i] + rise:
            rise += 1
        n = max(same, rise)
        if n < 4:
            literal.append(values[i])
            i += 1
            continue
        out += flush() + struct.pack(
            '<HH', n | (0x4000 if same >= rise else 0x8000), values[i])
        literal, i = [], i + n
    return out + flush()


class Grid8(_Part):
    """(row, tiles): an affine layer's map: a head of six bytes (its size
    first) at the address, then the tile numbers, a byte each, run length
    coded."""

    def _stored(self, rom):
        wide, high = struct.unpack_from('<2B', rom, self.address - B)
        values, room = _runs8(rom, self.address + 6, wide * high)
        return wide, high, values, room

    def read(self, rom):
        wide, high, values, _ = self._stored(rom)
        return [(r, tuple(values[r * wide:(r + 1) * wide]))
                for r in range(high)]

    save = Grid.save

    def parse(self, path):
        return [(int(r['row']), tuple(_number(v, 0, 0xFF, 'tile')
                                      for v in r['tiles'].split()))
                for r in _tsv(path)]

    def put(self, builder, values):
        wide, high, _, room = self._stored(builder.src)
        if len(values) != high or any(len(v) != wide for _, v in values):
            raise ValueError('keep the %d rows of %d' % (high, wide))
        data = _encode8([v for _, row in values for v in row])
        if len(data) > room:
            raise ValueError('packs to %d bytes, %d there' % (len(data), room))
        builder.write(self.address + 6, data)


class Played(Spell):
    """A Spell on values of parts, not on a ROM: the routines that read
    records are given them as bytes."""

    def __init__(self, found, x=120, y=96, palette=None):
        self.found, self.cells = found, {}
        super().__init__(bytearray(), x, y, palette)

    def place(self, data):
        """The address `data` is read at."""
        at = B + len(self.rom)
        self.rom += data
        return at

    def load_tiles(self, blocks):
        """Put the tile blocks where the loader's entries say."""
        for pixels, (_, _, size, _, dest) in zip(blocks,
                                                 self.found['entries']):
            data = bytes(a | b << 4 for a, b in
                         zip(pixels[::2], pixels[1::2]))[:size]
            at = dest - 0x06000000
            self.vram[at:at + len(data)] = data

    def load_colours(self, lines):
        """Put the colour rows where the loader's records say."""
        for (_, row, bank, _, _), rows in zip(self.found['colouring'],
                                              lines):
            palette = self.obj_base if bank else self.bg_base
            for j, line in enumerate(rows):
                at = (row + j) * 16 + 1
                palette[at:at + len(line)] = line

    def particle_frames(self, resource, rows, steps, at, begin):
        """Spell.objects of the particle rows `rows` around `at`."""
        sequences = {}
        for sequence, _, cell, frames in steps:
            sequences.setdefault(sequence, []).append((cell, frames))
        found = [dict(resource=resource, x=x, y=y, base=tile,
                      palette=palette, priority=priority, start=start,
                      window=bool(flags & 0x8000), mirror=bool(flags & 0x20),
                      steps=sequences[sequence])
                 for sequence, x, y, tile, palette, flags, priority, start
                 in rows]
        return self.objects(found, at, begin)

    def palette_frames(self, script):
        """Spell.scripts of a Script part's values.

        What operation 12 adds stays for a command of another kind after it
        (seen, `clip 20`'s light), which Spell.scripts starts from the colours
        before the addition: such a script is run in pieces."""
        head, commands = script[0], script[1:]
        _, first, flags, count, (delay,) = head
        start = first + (256 if flags & 2 else 0)
        base = self.bg_base, self.obj_base
        colours = list(self.bg_base) + list(self.obj_base)
        commands = self._whitened(head, commands)
        cuts = [i + 1 for i, (a, b) in enumerate(zip(commands, commands[1:]))
                if a[1] == 12 and b[1] != 12]
        out = {}
        for i, j in zip([0] + cuts, cuts + [len(commands)]):
            piece = [(-1, first, flags, count, (delay,))] + commands[i:j]
            self.bg_base, self.obj_base = colours[:256], colours[256:]
            made = self.scripts([(self.place(Script.blob(piece)), None)])
            for k, changes in sorted(made.items()):
                out.setdefault(k, []).extend(changes)
                for _, new, _ in changes:
                    colours[start:start + len(new)] = new
            delay = max(made, default=delay + 1) - 1
        self.bg_base, self.obj_base = base
        return out

    def _whitened(self, head, commands):
        """`commands` with each operation 8, every channel `words[0]`
        sixteenths towards white (0x081482D4), as operation 0 to the colours
        that gives: those before it are what the commands before it leave."""
        _, first, flags, count, (delay,) = head
        start = first + (256 if flags & 2 else 0)
        out = list(commands)
        for i, (n, op, timed, length, words) in enumerate(commands):
            if op != 8:
                continue
            made = self.scripts([(self.place(Script.blob(
                [(-1, first, flags, count, (delay,))] + out[:i])), None)])
            colours = (list(self.bg_base) + list(self.obj_base))[
                start:start + count]
            for k in sorted(made):
                colours = made[k][-1][1]
            much = words[0] & 0xFF
            out[i] = (n, 0, timed, length, tuple(sum(
                min(31, (c >> at & 31) + ((31 - (c >> at & 31)) * much >> 4))
                << at for at in (0, 5, 10)) for c in colours))
        return out

    def weights(self, blend):
        """Spell.blend_values of a Blend part's values."""
        return self.blend_values(self.place(Blend.blob(blend)))

    def layer(self, offset, grid, head, base, row):
        """screen_map(offset) then gives the map of `grid`."""
        values = [v for _, line in grid for v in line]
        record = self.place(struct.pack('<6B', *head) + _encode(values))
        self.screens[offset] = self.place(struct.pack('<IHB', record, base,
                                                      row))

    def use_cells(self, resource, rows):
        cells = {}
        for k, _, a0, a1, tile in rows:
            cells.setdefault(k, []).append(
                (a0, a1, tile, (a1 & 0x1FF) - 512 * (a1 >> 8 & 1),
                 (a0 & 0xFF) - 256 * (a0 >> 7 & 1)))
        self.cells[resource] = cells

    def object_cell(self, resource, k):
        return self.cells[resource].get(k, [])


def weighted(blend):
    """Spell.blend_values of a Blend part's values, without a Spell."""
    reader = Played.__new__(Played)
    reader.rom = bytearray()
    return reader.weights(blend)


def picture(spell, offset, rows):
    """[[palette index a pixel] a line] of the layer whose map is at VRAM
    `offset`, the lines `rows` of it, 240 wide."""
    entries, out = spell.screen_map(offset), []
    for row in rows:
        line = []
        for x in range(240):
            entry = entries[(row >> 3 & 31) * 32 + (x >> 3)]
            px = 7 - (x & 7) if entry & 0x400 else x & 7
            py = 7 - (row & 7) if entry & 0x800 else row & 7
            byte = spell.vram[0x8000 + (entry & 0x3FF) * 32 + py * 4 + px // 2]
            line.append(byte >> (4 * (px & 1)) & 15)
        out.append(line)
    return out
