"""A scene effect's data as files a modder edits, in scene/effects/<name>/ of
an export or a workspace.

An effect module says what it reads, one part a file, and nothing else:

    NAME = 'stars'
    PARTS = (
        Table('rise', 0x08390000, (('x', 'h'), ('y', 'h')), 8,
              'where each star starts'),                    # rise.tsv
        Colours('colours', 0x08390100, 16, 'the stars'),    # colours.tsv
        Tiles('tiles', 0x08390200, 4, 12, 'the stars'),     # tiles.png
    )

and is listed in MODULES below.  It then reads them with

    found = effectfiles.load(data, NAME)        {part: value}, or None

from a RomData (the ROM itself) or an AssetData (the files), with the same values from each.  None:
the export was made before the effect.  Values:

    Table    [(column, ...) a row]
    Colours  [BGR555]
    Tiles    [pixel value], 64 a tile, tile after tile

A part's bytes are its own: no other part or export holds them.  Data that
spells/ already exports (the loader's tile and palette blocks) is not declared
here: read it with `spell_tiles` and `spell_colours`.

    export(rom, folder)     write folder/<name>/...   (folder is scene/effects)
    apply(builder, folder)  write what differs from the ROM
    apply_scene(builder, scene)     the build's step for all of scene/
"""
import importlib
import os
import struct

from ffta.core.build import B
from ffta.core.lz77 import compress, lz77
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.gfx.spells import assets
from ffta.scene import numbers

# the effect modules that have parts
MODULES = ('ffta.scene.usefx', 'ffta.scene.swallowfx', 'ffta.scene.arrivalfx',
           'ffta.scene.raysfx',
           'ffta.scene.ritualfx',
           'ffta.scene.departfx',
           'ffta.scene.grimoirebook',
           'ffta.scene.grimoireshapes',
           'ffta.scene.grimoirepages',
           'ffta.scene.recolourfx',
           'ffta.scene.whiteoutfx',
           'ffta.scene.ripplefx',
           'ffta.scene.shatterfx',
           'ffta.scene.quenchfx',
           'ffta.scene.descentfx')

FOLDER = 'scene/effects'
_RANGE = {'B': (0, 0xFF), 'b': (-0x80, 0x7F), 'H': (0, 0xFFFF),
          'h': (-0x8000, 0x7FFF), 'I': (0, 0xFFFFFFFF),
          'i': (-0x80000000, 0x7FFFFFFF)}


class Table:
    """`rows` records at `address`, `columns` [(name, struct letter)] each,
    one after another; a column named '_' and on is padding, not shown."""
    ext = 'tsv'

    def __init__(self, name, address, columns, rows, what):
        self.name, self.address, self.rows, self.what = \
            name, address, rows, what
        self.fmt = '<' + ''.join(f for _, f in columns)
        self.size = struct.calcsize(self.fmt)
        self.shown = [(i, n, f) for i, (n, f) in enumerate(columns)
                      if not n.startswith('_')]

    def read(self, rom):
        return [tuple(struct.unpack_from(
            self.fmt, rom, self.address - B + self.size * r)[i]
            for i, _, _ in self.shown) for r in range(self.rows)]

    def save(self, rom, path):
        _write(path, self.what, ['row'] + [n for _, n, _ in self.shown],
               [(r,) + row for r, row in enumerate(self.read(rom))])

    def parse(self, path):
        out = []
        for r, row in enumerate(_records(path, self.rows)):
            values = []
            for _, name, letter in self.shown:
                low, high = _RANGE[letter]
                value = int(row[name], 0)
                if not low <= value <= high:
                    raise ValueError('row %d: %s is %d..%d'
                                     % (r, name, low, high))
                values.append(value)
            out.append(tuple(values))
        return out

    def put(self, builder, values):
        for r, row in enumerate(values):
            at = self.address + self.size * r
            record = list(struct.unpack_from(self.fmt, builder.src, at - B))
            for (i, _, _), value in zip(self.shown, row):
                record[i] = value
            builder.write(at, struct.pack(self.fmt, *record))


class Colours:
    """`count` BGR555 colours at `address`."""
    ext = 'tsv'

    def __init__(self, name, address, count, what):
        self.name, self.address, self.count, self.what = \
            name, address, count, what

    def read(self, rom):
        return [v & 0x7FFF for v in struct.unpack_from(
            '<%dH' % self.count, rom, self.address - B)]

    def save(self, rom, path):
        _write(path, self.what, ['row', 'colour'],
               [(i, assets.colour(v)) for i, v in enumerate(self.read(rom))])

    def parse(self, path):
        return [assets.parse_colour(row['colour'])
                for row in _records(path, self.count)]

    def put(self, builder, values):
        for i, (old, new) in enumerate(zip(self.read(builder.src), values)):
            if old != new:
                builder.write(self.address + 2 * i, struct.pack('<H', new))


class Tiles:
    """`count` tiles of `bits` a pixel at `address`, as a PNG eight tiles
    wide whose pixel values are the ones stored.  `packed`: LZ77 there, and
    an edit has to pack no longer than the shipped."""
    ext = 'png'

    def __init__(self, name, address, bits, count, what, packed=False):
        self.name, self.address, self.bits, self.count, self.what = \
            name, address, bits, count, what
        self.packed = packed

    def _data(self, rom):
        size = self.count * 8 * self.bits
        if not self.packed:
            return rom[self.address - B:self.address - B + size], size
        data, used = lz77(rom, self.address - B)
        if len(data) != size:
            raise ValueError('0x%08X unpacks to %d bytes, not %d'
                             % (self.address, len(data), size))
        return data, used

    def read(self, rom):
        return assets.unpack_pixels(self._data(rom)[0], self.bits,
                                    64 * self.count)

    def save(self, rom, path):
        colours = 1 << self.bits
        greys = [(v * 255 // (colours - 1),) * 3 for v in range(colours)]
        write_indexed(path, assets._strip(self.read(rom)), greys,
                      transparent=[0])

    def parse(self, path):
        rows = read_indexed(path)[0]
        wide = min(self.count, assets.ACROSS)
        size = 8 * wide, 8 * ((self.count + wide - 1) // wide)
        if (len(rows[0]), len(rows)) != size or len({len(r) for r in rows}) != 1:
            raise ValueError('keep the size %dx%d' % size)
        if any(v >= 1 << self.bits for r in rows for v in r):
            raise ValueError('pixel values are 0..%d' % ((1 << self.bits) - 1))
        pixels = assets._unstrip(rows, 64 * self.count)
        if assets._strip(pixels) != [list(r) for r in rows]:
            raise ValueError('something is drawn past the last tile')
        return pixels

    def put(self, builder, values):
        data = assets.pack_pixels(values, self.bits)
        if self.packed:
            data = compress(data)
            room = self._data(builder.src)[1]
            if len(data) > room:
                raise ValueError('packs to %d bytes, %d there' % (len(data),
                                                                  room))
        builder.write(self.address, data)


def _write(path, what, header, rows):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# %s\n' % what)
        f.write(''.join('\t'.join(map(str, r)) + '\n'
                        for r in [header, *rows]))


def _records(path, count):
    with open(path, encoding='utf-8-sig') as f:
        lines = [s.rstrip('\r\n') for s in f
                 if s.strip() and not s.startswith('#')]
    header = lines[0].split('\t')
    out = [dict(zip(header, s.split('\t'))) for s in lines[1:]]
    if len(out) != count:
        raise ValueError('%d rows, not %d' % (len(out), count))
    return out


def effects():
    """{name: parts} of MODULES."""
    found = {}
    for module in MODULES:
        module = importlib.import_module(module)
        found[module.NAME] = module.PARTS
    return found


def _file(name, part):
    return '%s/%s/%s.%s' % (FOLDER, name, part.name, part.ext)


def _parse(part, path):
    try:
        return part.parse(path)
    except (ValueError, KeyError, IndexError) as e:
        raise ValueError('%s: %s' % (path, e))


def load(data, name, parts=None):
    """{part: value} of the effect `name` from a scene's data, None when the
    export lacks it."""
    def make():
        declared = parts or effects()[name]
        if not hasattr(data, 'files'):
            return {p.name: p.read(data.rom) for p in declared}
        paths = [data.files.find(_file(name, p)) for p in declared]
        if not all(map(os.path.exists, paths)):
            return None
        return {p.name: _parse(p, path) for p, path in zip(declared, paths)}
    return data._once(('effect files', name), make)


def export(rom, folder, found=None):
    """Write folder/<name>/<part>; returns the number of files."""
    total = 0
    for name, parts in (found or effects()).items():
        os.makedirs(os.path.join(folder, name), exist_ok=True)
        for part in parts:
            part.save(rom, os.path.join(folder, name,
                                        part.name + '.' + part.ext))
            total += 1
    return total


def apply(builder, folder, found=None):
    """Write the parts of folder/ that differ from the ROM; returns how
    many."""
    total = 0
    for name, parts in (found or effects()).items():
        for part in parts:
            path = os.path.join(folder, name, part.name + '.' + part.ext)
            if not os.path.exists(path):
                continue
            try:
                values = _parse(part, path)
                if values == part.read(builder.src):
                    continue
                part.put(builder, values)
            except ValueError as e:
                raise SystemExit('%s: %s' % (path, e))
            total += 1
    return total


def apply_scene(builder, scene):
    """The build's step for scene/: the numbers, data/ and the effects."""
    from ffta.gfx.spells import playfiles       # it reads this module
    numbers.apply(builder, scene)
    playfiles.apply(builder, os.path.join(scene, playfiles.DATA))
    return apply(builder, os.path.join(scene, 'effects'))


# ---- what spells/ holds ------------------------------------------------------

def spell_tiles(data, block):
    """[pixel value] of a loader tile block: spells/tiles/<block>.png of an
    export (its greys are the values), or the ROM."""
    if not hasattr(data, 'files'):
        tile = assets.read_tiles(data.rom)[block]
        return assets.unpack_pixels(assets._stored(data.rom, block, tile)[0],
                                    tile['bits'], tile['pixels'])
    rows = read_indexed(data.files.find('spells/tiles/%08X.png' % block))[0]
    return assets._unstrip(rows, len(rows) * len(rows[0]))


def spell_colours(data, block):
    """[[BGR555] a row] of a loader palette block: spells/palettes.tsv, or
    the ROM."""
    if not hasattr(data, 'files'):
        return assets.read_block(data.rom, block)
    rows = {int(r['row']): r for r in data.files.rows('spells/palettes.tsv',
                                                      ('palette', 'row'))
            if int(r['palette'], 0) == block}
    return [[assets.parse_colour(rows[n]['c%d' % i]) for i in range(16)
             if rows[n].get('c%d' % i)] for n in sorted(rows)]
