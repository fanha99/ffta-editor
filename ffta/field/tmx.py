#!/usr/bin/env python3
"""A map folder's picture as a Tiled map, and a Tiled map back into a folder.

    python -m ffta.field.tmx export MAPDIR TILEDDIR
    python -m ffta.field.tmx import TILEDDIR/map.tmx MAPDIR

MAPDIR is a map folder of a workspace (maps/001, maps/new01) or of `mapdata
export`.  `export` writes tileset.png (every tile in each of the 8 palettes) and
map.tmx (tile layers `ground` and `props`, object layers `hide_ground`,
`hide_props` and `terrain`).  `import` writes the layers back, with any new tiles and
palettes; a MAPDIR that does not exist starts as a copy of the exported one.
Animations are not in the Tiled map and stay as the folder has them.

`terrain` has one diamond per terrain cell, where the picture shows it, named
by its height, or height/flags.  Only a name changed in Tiled is read back, so
that a cell changed in the folder since the export is kept.

A rectangle of a `hide_` layer says that the picture under it belongs to the
terrain tile named `x,y,height`: that is what draws it over units behind.  Each
16x8 cell whose middle is in a rectangle takes its name, the last one winning.
A rectangle moved or pasted elsewhere by whole tiles takes the name of the tile
it lands on (same height), unless its name was changed by hand.

Tiles of other tilesets (another exported map, or 8x8 art of your own) are
converted by their pixels.  A map holds 8 palettes of 15 colours, most of them
taken: a tile that fits none takes the nearest colours, and `import` says so.
"""
import base64
import gzip
import os
import shutil
import struct
import sys
import zlib
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

from ffta.field import mapdata, picmap
from ffta.gfx import screens_gba as gba

SIDE = 64                   # cells each way, 8x8 pixels
BANKS, RAW = 8, 1024        # palettes, tile numbers
COLUMNS = 32
LAYERS = (('ground', 1), ('props', 0))      # bottom first, as Tiled lists them
# object layers: clipping plane, colour in Tiled
HIDING = {'hide_ground': (1, '#3070ff'), 'hide_props': (0, '#ff4040')}
CW, CH, ACROSS = 16, 8, 32  # a clipping cell in pixels, cells across
OUTSIDE = (31, 31, 31)      # shipped maps mark cells of no tile so
FLIP_X, FLIP_Y, OTHER = 0x80000000, 0x40000000, 0x30000000
EMPTY = (None,) * 64
SHEET = 'sheet.png'


# ------------------------------------------------------------------ tile pixels

def _values(tiles, at):
    """64 colour numbers of the tile at byte `at`."""
    return [v for b in tiles[at:at + 32] for v in (b & 15, b >> 4)]


def _animated(data):
    """{tile number: colour numbers of an animation's first frame}."""
    out = {}
    for anim in data['anims'].values():
        first = (anim['dest'] & 0xFFFF) // 32
        for k in range(anim['size'] // 32):
            out[first + k] = _values(anim['tiles'],
                                     32 * (anim['frames'][0][1] + k))
    return out


def _tile(data, moving, raw):
    at = (raw - data['tile_base']) * 32
    if 0 <= at < len(data['tiles']):
        return _values(data['tiles'], at)
    return moving.get(raw)


def _colours(data):
    return [v for v, in struct.iter_unpack('<H', data['palette'])]


def _look(colours, values, bank):
    """64 pixels, BGR555 or None where nothing shows."""
    if values is None:
        return EMPTY
    return tuple(colours[bank * 16 + v] & 0x7FFF
                 if v and bank * 16 + v < len(colours) else None
                 for v in values)


def _turn(cell, x, y):
    return tuple(cell[(7 - j if y else j) * 8 + (7 - i if x else i)]
                 for j in range(8) for i in range(8))


def render(data):
    """{layer number: [64 pixels of each cell]}: what a map's layers show."""
    moving, colours = _animated(data), _colours(data)
    words = struct.unpack('<8192H', data['layers'])
    seen = {0: EMPTY}
    for e in set(words) - {0}:
        look = _look(colours, _tile(data, moving, e & 0x3FF), e >> 12)
        seen[e] = _turn(look, e >> 10 & 1, e >> 11 & 1)
    return {n: [seen[e] for e in words[n * 4096:(n + 1) * 4096]]
            for n in (0, 1)}


# ---------------------------------------------------------------------- hiding

def _plane(data, n):
    return list(struct.unpack_from('<2048H', data['clip'], n * 0x1000))


def _named(word):
    return word & 31, word >> 10 & 31, word >> 5 & 31


def _rectangles(words):
    """(column, row, width, height, word) covering the used cells once."""
    left = list(words)
    for k, word in enumerate(left):
        if not word:
            continue
        x, y = k % ACROSS, k // ACROSS
        w = 1
        while x + w < ACROSS and left[k + w] == word:
            w += 1
        h = 1
        while k + h * ACROSS < len(left) and all(
                left[k + h * ACROSS + i] == word for i in range(w)):
            h += 1
        for j in range(h):
            left[k + j * ACROSS:k + j * ACROSS + w] = [0] * w
        yield x, y, w, h, word


def _object_layers(data, layer_id):
    """XML lines of the `hide_` layers; hidden until asked for."""
    xml, number = [], 1
    for name, (n, colour) in HIDING.items():
        xml.append(' <objectgroup id="%d" name="%s" color="%s" opacity="0.5" '
                   'visible="0">' % (layer_id, name, colour))
        layer_id += 1
        for x, y, w, h, word in _rectangles(_plane(data, n)):
            tile = '%d,%d,%d' % _named(word)
            left, top = x * CW, y * CH
            xml += ['  <object id="%d" name="%s" x="%d" y="%d" width="%d" '
                    'height="%d">' % (number, tile, left, top, w * CW, h * CH),
                    '   <properties>',
                    '    <property name="home" value="%d,%d,%s"/>'
                    % (left, top, tile),
                    '   </properties>',
                    '  </object>']
            number += 1
        xml.append(' </objectgroup>')
    return xml, number


def _word(item):
    """The clipping word a rectangle stands for."""
    name = item.get('name', '')
    try:
        x, y, height = (int(v) for v in name.split(','))
    except ValueError:
        raise ValueError('a hiding rectangle is named x,y,height, not %r' % name)
    home = next((p.get('value') for p in item.findall('properties/property')
                 if p.get('name') == 'home'), None)
    if home:
        was = home.split(',')
        dx = float(item.get('x')) - int(was[0])
        dy = float(item.get('y')) - int(was[1])
        if (dx or dy) and was[2:] == name.split(',') \
                and (x, y, height) != OUTSIDE:
            across, down = dx / CW, dy / CH      # tile x - y, tile x + y
            if across % 1 or down % 1 or (across + down) % 2:
                raise ValueError(
                    'the rectangle %s moved by %g,%g pixels, which is no whole '
                    'number of tiles; move it back or rename it'
                    % (name, dx, dy))
            x += int(across + down) // 2
            y += int(down - across) // 2
    if not all(0 <= v <= 31 for v in (x, y, height)):
        raise ValueError('the rectangle %s lands on %d,%d,%d; each is 0..31'
                         % (name, x, y, height))
    return x | height << 5 | y << 10


def _hiding(group):
    """2048 clipping words from one `hide_` layer."""
    words = [0] * 2048
    ox, oy = (float(group.get(k, 0)) for k in ('offsetx', 'offsety'))
    for item in group.findall('object'):
        if item.get('gid') or item.get('template') or float(
                item.get('rotation', 0)) or any(
                c.tag != 'properties' for c in item):
            raise ValueError('layer %s holds plain rectangles only'
                             % group.get('name'))
        word = _word(item)
        left, top = float(item.get('x')) + ox, float(item.get('y')) + oy
        right = left + float(item.get('width', 0))
        bottom = top + float(item.get('height', 0))
        covered = [y * ACROSS + x
                   for y in range(64) if top <= y * CH + CH / 2 < bottom
                   for x in range(ACROSS) if left <= x * CW + CW / 2 < right]
        if not covered:
            raise ValueError('the rectangle %s covers no cell of %dx%d'
                             % (item.get('name'), CW, CH))
        for k in covered:
            words[k] = word
    return words


# ----------------------------------------------------------------------- terrain

def _cell_text(height, flags):
    return '%d/%d' % (height, flags) if flags else str(height)


def _terrain_layer(data, layer_id, number):
    """XML lines of the `terrain` layer, back to front, cells without a tile
    first so that the others are picked over them."""
    grid = data['terrain']
    cells = sorted(((x, y) for y in range(16) for x in range(16)),
                   key=lambda c: (grid[(c[1] * 16 + c[0]) * 2] > 0, sum(c), c[0]))
    xml = [' <objectgroup id="%d" name="terrain" color="#ffe000" '
           'draworder="index" visible="0">' % layer_id]
    for x, y in cells:
        height, flags = grid[(y * 16 + x) * 2:(y * 16 + x) * 2 + 2]
        text = _cell_text(height, flags)
        xml += ['  <object id="%d" name="%s" x="%d" y="%d">'
                % (number, text, 256 + 16 * (x - y),
                   244 + 8 * (x + y) - 8 * ((height or 2) - 2) - 8),
                '   <properties>',
                '    <property name="cell" value="%d,%d"/>' % (x, y),
                '    <property name="home" value="%s"/>' % text,
                '   </properties>',
                '   <polygon points="0,0 16,8 0,16 -16,8"/>',
                '  </object>']
        number += 1
    xml.append(' </objectgroup>')
    return xml, number


def _terrain(group):
    """{cell number: (height, flags)} of the diamonds renamed in Tiled."""
    seen, out = {}, {}
    for item in group.findall('object'):
        values = {p.get('name'): p.get('value')
                  for p in item.findall('properties/property')}
        name = item.get('name', '')
        try:
            x, y = (int(v) for v in values['cell'].split(','))
            parts = [int(v) for v in name.split('/')]
            height, flags = parts + [0] * (2 - len(parts))
            if not (0 <= x < 16 and 0 <= y < 16):
                raise ValueError
        except (KeyError, ValueError):
            raise ValueError('a diamond of `terrain` keeps its `cell` and is '
                             'named height or height/flags, not %r' % name)
        if not (0 <= height <= 31 and 0 <= flags <= 255):
            raise ValueError('terrain %s: height 0..31, flags 0..255' % name)
        if seen.setdefault((x, y), name) != name:
            raise ValueError('two diamonds are of the cell %d,%d' % (x, y))
        if name != values.get('home'):
            out[y * 16 + x] = height, flags
    return out


# ------------------------------------------------------------------------ export

def export(folder, out):
    data = mapdata.read_dir(folder)
    moving, colours = _animated(data), _colours(data)
    os.makedirs(out, exist_ok=True)
    rows = [[0] * (COLUMNS * 8) for _ in range(BANKS * RAW // COLUMNS * 8)]
    for raw in range(RAW):
        values = _tile(data, moving, raw)
        if values is None:
            continue
        for bank in range(BANKS):
            n = bank * RAW + raw
            top, left = n // COLUMNS * 8, n % COLUMNS * 8
            for k, v in enumerate(values):
                if v and bank * 16 + v < len(colours):
                    rows[top + k // 8][left + k % 8] = bank * 16 + v
    palette = gba.palette(data['palette'][:BANKS * 32])
    gba.write_indexed(os.path.join(out, 'tileset.png'), rows, palette,
                      transparent=range(0, BANKS * 16, 16))

    name = 'ffta_' + os.path.basename(os.path.abspath(folder))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<map version="1.8" orientation="orthogonal" renderorder='
           '"right-down" width="64" height="64" tilewidth="8" tileheight="8" '
           'infinite="0" nextlayerid="3" nextobjectid="1">',
           ' <properties>',
           '  <property name="source" value=%s/>'
           % quoteattr(os.path.abspath(folder)),
           ' </properties>',
           ' <tileset firstgid="1" name=%s tilewidth="8" tileheight="8" '
           'tilecount="%d" columns="%d">' % (quoteattr(name), BANKS * RAW,
                                             COLUMNS),
           '  <image source="tileset.png" width="%d" height="%d"/>'
           % (COLUMNS * 8, len(rows)),
           ' </tileset>']
    sheet = os.path.join(folder, SHEET)
    if os.path.exists(sheet):       # the picture an added tile set was made from
        rows = picmap.read_png(sheet)
        wide, high = len(rows[0]), len(rows)
        shutil.copyfile(sheet, os.path.join(out, SHEET))
        xml += [' <tileset firstgid="%d" name="sheet" tilewidth="8" '
                'tileheight="8" tilecount="%d" columns="%d">'
                % (1 + BANKS * RAW, wide // 8 * (high // 8), wide // 8),
                '  <image source="%s" width="%d" height="%d"/>'
                % (SHEET, wide, high),
                ' </tileset>']
    objects, after = _object_layers(data, len(LAYERS) + 1)
    floor, after = _terrain_layer(data, len(LAYERS) + len(HIDING) + 1, after)
    objects += floor
    xml[1] = xml[1].replace('nextlayerid="3" nextobjectid="1"',
                            'nextlayerid="%d" nextobjectid="%d"'
                            % (len(LAYERS) + len(HIDING) + 2, after))
    words = struct.unpack('<8192H', data['layers'])
    for k, (layer, n) in enumerate(LAYERS):
        gids = [0 if not e else
                1 + (e >> 12) * RAW + (e & 0x3FF)
                | (FLIP_X if e & 0x400 else 0) | (FLIP_Y if e & 0x800 else 0)
                for e in words[n * 4096:(n + 1) * 4096]]
        lines = ',\n'.join(','.join(map(str, gids[y:y + SIDE]))
                           for y in range(0, 4096, SIDE))
        xml += [' <layer id="%d" name="%s" width="64" height="64">'
                % (k + 1, layer),
                '  <data encoding="csv">', lines, '</data>', ' </layer>']
    xml += objects
    xml.append('</map>')
    with open(os.path.join(out, 'map.tmx'), 'w', encoding='utf-8',
              newline='\n') as f:
        f.write('\n'.join(xml) + '\n')


# ------------------------------------------------------------------------ import

class _Tileset:
    def __init__(self, element, folder):
        home = os.path.abspath(folder)
        self.first = int(element.get('firstgid'))
        source = element.get('source')
        if source:
            path = os.path.join(folder, source)
            element, folder = ET.parse(path).getroot(), os.path.dirname(path)
        self.name = element.get('name', '')
        image = element.find('image')
        if image is None:
            raise ValueError('tileset %s: a collection of pictures is not '
                             'read; use one picture' % self.name)
        if (element.get('tilewidth'), element.get('tileheight')) != ('8', '8'):
            raise ValueError('tileset %s: tiles must be 8x8' % self.name)
        self.path = os.path.join(folder, image.get('source'))
        self.margin = int(element.get('margin', 0))
        self.step = 8 + int(element.get('spacing', 0))
        self.columns = int(element.get('columns'))
        self.count = int(element.get('tilecount'))
        # the one `export` put beside the map: its tile numbers are the map's
        self.ours = os.path.normcase(os.path.abspath(self.path)) \
            == os.path.normcase(os.path.join(home, 'tileset.png')) \
            and (self.columns, self.count, self.step, self.margin) \
            == (COLUMNS, BANKS * RAW, 8, 0)
        self.rows = None

    def pixels(self, n):
        if self.rows is None:
            self.rows = [[None if p is None else
                          p[0] >> 3 | p[1] >> 3 << 5 | p[2] >> 3 << 10
                          for p in row] for row in picmap.read_png(self.path)]
        left = self.margin + n % self.columns * self.step
        top = self.margin + n // self.columns * self.step
        if top + 8 > len(self.rows) or left + 8 > len(self.rows[0]):
            raise ValueError('tileset %s: its picture is smaller than it says'
                             % self.name)
        return tuple(p for row in self.rows[top:top + 8]
                     for p in row[left:left + 8])


def _gids(element):
    data = element.find('data')
    encoding, packed = data.get('encoding'), data.get('compression')
    if encoding == 'csv':
        return [int(v) for v in data.text.replace('\n', '').split(',') if v]
    if encoding is None:
        return [int(t.get('gid', 0)) for t in data.findall('tile')]
    unpack = {None: bytes, 'zlib': zlib.decompress, 'gzip': gzip.decompress}
    if encoding != 'base64' or packed not in unpack:
        raise ValueError('save the map with its layers as CSV')
    raw = unpack[packed](base64.b64decode(data.text.strip()))
    return list(struct.unpack('<%dI' % (len(raw) // 4), raw))


def read_tmx(path):
    """(tilesets, {layer number: 4096 gids}, {plane: 2048 clipping words},
    {terrain cell: (height, flags)})."""
    root = ET.parse(path).getroot()
    size = tuple(root.get(k) for k in ('width', 'height', 'tilewidth',
                                       'tileheight', 'orientation'))
    if size != ('64', '64', '8', '8', 'orthogonal') \
            or root.get('infinite', '0') != '0':
        raise ValueError('%s: the map must stay orthogonal, 64x64 tiles of '
                         '8x8, not infinite' % path)
    folder = os.path.dirname(os.path.abspath(path))
    sets = [_Tileset(e, folder) for e in root.findall('tileset')]
    names = dict(LAYERS)
    layers = {}
    for element in root.iter('layer'):
        name = element.get('name')
        if name not in names or names[name] in layers:
            raise ValueError('the map has one layer `ground` and one `props`, '
                             'not a layer %r' % name)
        layers[names[name]] = gids = _gids(element)
        if len(gids) != 4096:
            raise ValueError('layer %s does not have 4096 cells' % name)
    if len(layers) != 2:
        raise ValueError('the map needs both layers, `ground` and `props`')
    planes, floor = {}, None
    for group in root.iter('objectgroup'):
        name = group.get('name')
        if name == 'terrain' and floor is None:
            floor = _terrain(group)
            continue
        if name not in HIDING or HIDING[name][0] in planes:
            raise ValueError('the object layers are one `hide_ground`, one '
                             '`hide_props` and one `terrain`, not %r' % name)
        planes[HIDING[name][0]] = _hiding(group)
    return sets, layers, planes, floor or {}


def _cell(sets, data, moving, colours, gid):
    """One gid as a layer entry (int), or as the pixels of a tile to make."""
    if not gid:
        return 0
    if gid & OTHER:
        raise ValueError('a tile may be flipped but not rotated')
    number = gid & 0x0FFFFFFF
    tileset = max((s for s in sets if s.first <= number),
                  key=lambda s: s.first, default=None)
    if tileset is None or number - tileset.first >= tileset.count:
        raise ValueError('tile %d is in no tileset' % number)
    n = number - tileset.first
    pixels = tileset.pixels(n)
    x, y = bool(gid & FLIP_X), bool(gid & FLIP_Y)
    if tileset.ours:
        bank, raw = divmod(n, RAW)
        if pixels == _look(colours, _tile(data, moving, raw), bank):
            return raw | x << 10 | y << 11 | bank << 12
    return _turn(pixels, x, y)


def _palettes(data, wanted):
    """Add banks, while there is room, for colour sets no bank of the map
    holds."""
    colours = _colours(data)[:BANKS * 16]
    have = [set(c & 0x7FFF for c in colours[i + 1:i + 16])
            for i in range(0, len(colours), 16)]
    if any(len(s) > 15 for s in wanted):
        raise ValueError('an 8x8 tile has more than 15 colours')
    new = []
    for s in sorted(wanted, key=lambda s: (-len(s), sorted(s))):
        if any(s <= b for b in have + new):
            continue
        fits = [b for b in new if len(b | s) <= 15]
        if fits:
            min(fits, key=lambda b: len(s - b)).update(s)
        elif len(have) + len(new) < BANKS:
            new.append(set(s))
    for bank in new:
        row = [0] + sorted(bank) + [0] * (15 - len(bank))
        data['palette'] += struct.pack('<16H', *row)


def _far(a, b):
    return sum(((a >> s & 31) - (b >> s & 31)) ** 2 for s in (0, 5, 10))


class _Store:
    """The map's tiles, with new ones put after them."""

    def __init__(self, data, moving):
        self.data = data
        # numbers new tiles may not take: an animation is copied over its own,
        # and some cells of a map name a tile it does not have, to show nothing
        self.kept = set(moving) | {e & 0x3FF for e, in struct.iter_unpack(
            '<H', data['layers'])}
        self.tiles = bytearray(data['tiles'])
        self.seen = {}
        for k in range(len(self.tiles) // 32):
            self.seen.setdefault(tuple(_values(self.tiles, 32 * k)),
                                 data['tile_base'] + k)
        self.added = 0
        self.recoloured = set()     # pixels of the tiles whose colours changed

    def _bank(self, pixels):
        """(bank, colour number of each colour), the nearest the map has."""
        colours = _colours(self.data)
        used = sorted({p for p in pixels if p is not None})
        best = None
        for bank in range(min(BANKS, len(colours) // 16)):
            row = [c & 0x7FFF for c in colours[bank * 16:bank * 16 + 16]]
            index = {p: min(range(1, 16), key=lambda v: _far(row[v], p))
                     for p in used}
            error = sum(_far(row[index[p]], p)
                        for p in pixels if p is not None)
            if best is None or error < best[0]:
                best = error, bank, index
            if not error:
                break
        if best[0]:
            self.recoloured.add(pixels)
        return best[1], best[2]

    def entry(self, pixels):
        if pixels == EMPTY:
            return 0
        bank, index = self._bank(pixels)
        values = tuple(0 if p is None else index[p] for p in pixels)
        for flip in range(4):
            raw = self.seen.get(_turn(values, flip & 1, flip >> 1))
            if raw is not None:
                return raw | flip << 10 | bank << 12
        return self._add(values) | bank << 12

    def _add(self, values):
        base = self.data['tile_base']
        while base + len(self.tiles) // 32 in self.kept:
            self.tiles += bytes(32)
        raw = base + len(self.tiles) // 32
        if raw >= RAW:
            raise ValueError('too many different tiles: a map holds %d'
                             % (RAW - base))
        self.tiles += bytes(values[i] | values[i + 1] << 4
                            for i in range(0, 64, 2))
        self.seen[values] = raw
        self.added += 1
        return raw


def source_of(tmx):
    root = ET.parse(tmx).getroot()
    for p in root.findall('properties/property'):
        if p.get('name') == 'source':
            return p.get('value')
    return None


def load(tmx, folder):
    """(the data `folder` gets from the Tiled map, tiles added, tiles that
    could not keep their colours)."""
    data = mapdata.read_dir(folder)
    sets, layers, planes, floor = read_tmx(tmx)
    grid = bytearray(data['terrain'])
    for k, cell in floor.items():
        grid[k * 2:k * 2 + 2] = cell
    data['terrain'] = bytes(grid)
    if planes:                          # a layer that is not there stays
        data['clip'] = struct.pack('<4096H', *(
            planes.get(0, _plane(data, 0)) + planes.get(1, _plane(data, 1))))
    moving, colours = _animated(data), _colours(data)
    known = {}
    cells = {}
    for n in (0, 1):
        cells[n] = []
        for gid in layers[n]:
            if gid not in known:
                known[gid] = _cell(sets, data, moving, colours, gid)
            cells[n].append(known[gid])
    _palettes(data, [{p for p in c if p is not None} for c in known.values()
                     if isinstance(c, tuple) and c != EMPTY])
    store = _Store(data, moving)
    words = []
    made = {}
    for n in (0, 1):
        for c in cells[n]:
            if isinstance(c, tuple):
                if c not in made:
                    made[c] = store.entry(c)
                c = made[c]
            words.append(c)
    data['layers'] = struct.pack('<8192H', *words)
    data['tiles'] = bytes(store.tiles)
    mapdata.encode_tiles(data['tiles'], data['tile_base'])      # must fit
    return data, store.added, len(store.recoloured)


def import_(tmx, folder):
    """Write the Tiled map into `folder`; returns the (tiles added, tiles recoloured)."""
    new = not os.path.isfile(os.path.join(folder, 'map.json'))
    source = folder
    if new:
        source = source_of(tmx)
        if not source or not os.path.isfile(os.path.join(source, 'map.json')):
            raise ValueError('%s does not exist and the Tiled map names no map '
                             'folder to copy' % folder)
    data, added, recoloured = load(tmx, source)     # refuse before writing
    if new:
        shutil.copytree(source, folder)
    mapdata.write_dir(data, folder)
    return added, recoloured


def main(argv):
    if len(argv) != 4 or argv[1] not in ('export', 'import'):
        print(__doc__)
        return 2
    try:
        if argv[1] == 'export':
            export(argv[2], argv[3])
            print('%s -> %s' % (argv[2], os.path.join(argv[3], 'map.tmx')))
        else:
            added, recoloured = import_(argv[2], argv[3])
            print('%s -> %s (%d new tiles)' % (argv[2], argv[3], added))
            if recoloured:
                print('warning: %d tiles took the nearest colours: the map has '
                      'no palette left for theirs' % recoloured)
    except (ValueError, OSError, ET.ParseError) as e:
        raise SystemExit(str(e))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
