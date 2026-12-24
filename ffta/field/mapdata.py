#!/usr/bin/env python3
"""A battle map's own data: export to editable files, import as a new map slot.

    python -m ffta.field.mapdata export <rom> MAP_ID DIR
    python -m ffta.field.mapdata import <rom> OUT.gba DIR... [--encounter N]

`map.json` may hold "sky": [day, night], the two gradients behind the map;
without it the template's (a shipped map: its own) stay.

`export` writes tiles.png (8x8 tiles, 16 a row, colour = value within a palette
bank), palette.txt, layer0/1.tsv, clip0/1.tsv, terrain.tsv and map.json.
`import` adds one map slot for each DIR and, with --encounter, makes encounter
N load the first of them.  Map ids are 1-based, as encounters hold them.

An animated map also gets animK.png (its tiles, as tiles.png) and animK.tsv
(`dest bytes_per_frame`, then `duration first_tile` per frame) for each
animation K; without them the template's animations are used.

Formats: docs/formats/maps.md; what gets written: docs/formats/writing.md.
"""
import json
import os
import struct
import sys


from ffta.field import bglayer
from ffta.core import ffta_lzss
from ffta.core import lz77
from ffta.gfx import screens_gba as gba
from ffta.field import terrain

B = 0x08000000
TABLE, REC, COUNT = 0x08569104, 0x58, 162
# record offsets of the five resources written here
TILES, ARRANGEMENT, CLIPPING, PALETTE, TERRAIN = 0x00, 0x04, 0x08, 0x0C, 0x10
ANIMATION = range(0x14, 0x50, 4)
SKY = 0x54                                  # u8 day, u8 night
SKIES, SKY_TABLE, SKY_LINES = 32, 0x08425104, 160
# (data, graphics, VRAM destination) record offsets of animations 0..4
SLOTS = [(0x14, 0x18, 0x1C)] + [(0x20 + 4 * k, 0x30 + 4 * k, 0x40 + 4 * k)
                                for k in range(4)]
VRAM = 0x06000000
OWN = b'\xFF\xFF\xFF'                       # "no other map's stream under this"
TILE_BUFFER = 0x8000
TILES_PER_ROW = 16


def _record(rom, map_id, table=None, count=None):
    table, count = table or TABLE, count or COUNT
    if not 1 <= map_id <= count:
        raise ValueError('map id %d is outside 1..%d' % (map_id, count))
    o = table - B + (map_id - 1) * REC
    return bytes(rom[o:o + REC])


# ------------------------------------------------------------------ reading

def sky_of(rom, map_id):
    """[day, night] gradient numbers of a shipped map."""
    return list(_record(rom, map_id)[SKY:SKY + 2])


def sky_colours(rom, number):
    """The BGR555 colour of each screen line of sky gradient `number`."""
    if not 0 <= number < SKIES:
        raise ValueError('a sky is 0..%d' % (SKIES - 1))
    o = SKY_TABLE - B
    o += struct.unpack_from('<H', rom, o + 2 * number)[0]
    return list(struct.unpack_from('<%dH' % SKY_LINES, rom, o + 6))

def read_map(rom, map_id, table=None, count=None):
    """Everything this module can write, decoded from a shipped map; `table`
    and `count` are for an image whose table a build moved."""
    rec = _record(rom, map_id, table, count)
    toff = (table or TABLE) - B
    # table + offset wraps at 32 bits: data below a moved table is 'negative'
    off = lambda f: (toff + struct.unpack_from('<I', rec, f)[0]) \
        & 0xFFFFFFFF

    o, base = off(TILES), 0
    if rom[o] == 0x22:                      # loads that far into tile VRAM
        base = (struct.unpack_from('<I', rom, o)[0] >> 8 & 0xFFFF) // 32
        o += 4
    tiles = ffta_lzss.decompress(rom, o + 4)[0]

    o = off(PALETTE)
    if rom[o] == 0x10:
        palette = lz77.lz77(rom, o)[0]
    else:
        palette = bytes(rom[o + 4:o + 4 + (struct.unpack_from('<I', rom, o)[0] >> 8)])

    anims = {}
    for k, (at, graphics, dest) in enumerate(SLOTS):
        if not struct.unpack_from('<I', rec, at)[0]:
            continue
        o = off(at)
        size, count = struct.unpack_from('<2H', rom, o)
        frames = [struct.unpack_from('<2H', rom, o + 4 + 4 * f)
                  for f in range(count)]
        g = off(graphics)
        anims[k] = {'dest': struct.unpack_from('<I', rec, dest)[0],
                    'size': size, 'frames': frames,
                    'tiles': bytes(rom[g:g + max(t for _, t in frames) * 32
                                       + size])}

    return {'anims': anims,
            'template': map_id, 'tile_base': base, 'tiles': tiles,
            'palette': palette,
            'layers': bytes(bglayer.layer_buffer(rom, map_id - 1, toff=toff)),
            'clip': bytes(bglayer.clip_buffer(rom, map_id - 1, toff=toff)),
            'terrain': terrain.grid_of(rom, map_id - 1, toff=toff),
            'sky': list(rec[SKY:SKY + 2]),
            'animation': True}


# ----------------------------------------------------------------- encoding

def _runs(buf, unit):
    """(offset, bytes) for each stretch of `unit`-sized non-zero cells."""
    start = None
    for i in range(0, len(buf) + unit, unit):
        used = any(buf[i:i + unit])
        if used and start is None:
            start = i
        elif not used and start is not None:
            yield start, bytes(buf[start:i])
            start = None


def encode_tiles(tiles, base):
    if len(tiles) % 32:
        raise ValueError('tile data is not a whole number of tiles')
    if base * 32 + len(tiles) > TILE_BUFFER:
        raise ValueError('%d tiles at base %d do not fit: %d is the limit'
                         % (len(tiles) // 32, base,
                            TILE_BUFFER // 32 - base))
    packed = ffta_lzss.compress(tiles)
    head = struct.pack('<I', 0x20 | len(tiles) << 8)
    if base:
        head = struct.pack('<I', 0x22 | (base * 32) << 8) + head
    return head + packed


def encode_palette(palette):
    if not 0 < len(palette) <= 0x800 or len(palette) % 32:
        raise ValueError('a palette is 1..64 banks of 16 colours')
    return lz77.compress(palette)


def encode_arrangement(layers):
    """A table of tile pairs, then runs of u16 indices into it; stored raw."""
    if len(layers) != 0x4000:
        raise ValueError('the two layers are 0x4000 bytes')
    table, seen, runs = [], {}, []
    for offset, chunk in _runs(layers, 4):
        indices = []
        for a, b in struct.iter_unpack('<HH', chunk):
            if (a | b) & 0x8000:
                raise ValueError('this form cannot hold palette banks 8..15')
            if (a, b) not in seen:
                seen[a, b] = len(table)
                # bit 15 says "a pair follows"; without it b is a + 1
                table += [a] if b == a + 1 else [a | 0x8000, b]
            indices.append(seen[a, b])
        for k in range(0, len(indices), 255):
            runs.append((offset + 4 * k, indices[k:k + 255]))
    stream = bytearray()
    for offset, indices in runs or [(0, [])]:
        stream += struct.pack('<HB%dH' % len(indices), offset, len(indices),
                              *indices)
    stream += b'\0\0'
    stream += b'\0' * (len(stream) % 2)
    head = 0xC0000000 | (4 + len(stream))           # table offset; u16 indices
    body = struct.pack('<I', head) + stream + struct.pack('<%dH' % len(table),
                                                          *table)
    body += b'\0' * (-len(body) % 4)
    return b'\x01' + OWN + body


def _records(buf, size):
    """{u16 offset; u16 byte_count; data}..., then a zero offset."""
    if len(buf) != size:
        raise ValueError('expected %d bytes, got %d' % (size, len(buf)))
    out = bytearray()
    for offset, chunk in list(_runs(buf, 4)) or [(0, b'')]:
        out += struct.pack('<HH', offset, len(chunk)) + chunk
    out += b'\0\0\0\0'
    return b'\x11' + OWN + lz77.compress(out)


def encode_clipping(clip):
    return _records(clip, 0x2000)


def encode_terrain(grid):
    return _records(grid, 0x200)


def resources(data):
    """{record field: bytes} for one map."""
    return {TILES: encode_tiles(data['tiles'], data['tile_base']),
            ARRANGEMENT: encode_arrangement(data['layers']),
            CLIPPING: encode_clipping(data['clip']),
            PALETTE: encode_palette(data['palette']),
            TERRAIN: encode_terrain(data['terrain'])}


def encode_animation(anim):
    """The descriptor of one animation, checked against its tiles."""
    size, frames = anim['size'], anim['frames']
    if size % 32 or not size or len(frames) not in (4, 8, 12):
        raise ValueError('an animation has 4, 8 or 12 frames of whole tiles')
    if any(t * 32 + size > len(anim['tiles']) for _, t in frames):
        raise ValueError('an animation frame runs past its tiles')
    if not VRAM + 32 <= anim['dest'] <= VRAM + 0x8000 - size:
        raise ValueError('an animation must land in tile VRAM, past tile 0')
    return struct.pack('<2H', size, len(frames)) + b''.join(
        struct.pack('<2H', *f) for f in frames)


def add_maps(builder, maps):
    """Append one map slot per entry of `maps`; returns the new map ids.

    The data goes to free space, then the whole table moves once with the new
    records on the end.  Each record starts as a copy of its template, which
    supplies the animations (unless data['animation'] is false), sky gradient
    and palette_index.  Call once per builder.
    """
    from ffta.field import mapfields
    from ffta.core.build import MAPS
    first = builder.map_count + 1
    if first + len(maps) - 1 > 0xFF:
        raise ValueError('a map id is one byte')
    records = []
    for data in maps:
        rec = bytearray(_record(builder.src, data['template']))
        for field, blob in resources(data).items():
            struct.pack_into('<I', rec, field, builder.alloc(blob) - MAPS)
        if 'sky' in data:
            rec[SKY:SKY + 2] = bytes(data['sky'])
        own = data.get('anims')
        if not data.get('animation', True) or own:
            for field in ANIMATION:
                struct.pack_into('<I', rec, field, 0)
        for k, anim in (own or {}).items() if data.get('animation', True) \
                else ():
            at, graphics, dest = SLOTS[k]
            for field, blob in ((at, encode_animation(anim)),
                                (graphics, anim['tiles'])):
                struct.pack_into('<I', rec, field,
                                 builder.alloc(blob) - MAPS)
            struct.pack_into('<I', rec, dest, anim['dest'])
        records.append(bytes(rec))
    _, verdicts, _ = mapfields.summary(builder.src)
    builder.relocate_table('maps', extra=records,
                           relative=mapfields.rewrite_set(verdicts))
    return list(range(first, first + len(maps)))


def replace_map(builder, map_id, data):
    """Give shipped map `map_id` the contents of `data`, in its own record.
    Only the resources that differ are stored again.  Returns their number."""
    was = read_map(builder.src, map_id)
    new = {}
    for field, keys, encode in (
            (TILES, ('tiles', 'tile_base'),
             lambda: encode_tiles(data['tiles'], data['tile_base'])),
            (ARRANGEMENT, ('layers',),
             lambda: encode_arrangement(data['layers'])),
            (CLIPPING, ('clip',), lambda: encode_clipping(data['clip'])),
            (PALETTE, ('palette',), lambda: encode_palette(data['palette'])),
            (TERRAIN, ('terrain',), lambda: encode_terrain(data['terrain']))):
        if any(data[k] != was[k] for k in keys):
            new[field] = encode()
    for k, anim in data['anims'].items():
        if anim == was['anims'].get(k):
            continue
        at, graphics, dest = SLOTS[k]
        new[at] = encode_animation(anim)
        new[graphics] = anim['tiles']
        builder.write(TABLE + (map_id - 1) * REC + dest,
                      struct.pack('<I', anim['dest']))
    for field, blob in new.items():
        builder.write(TABLE + (map_id - 1) * REC + field,
                      struct.pack('<I', builder.alloc(blob) - TABLE
                                  & 0xFFFFFFFF))
    sky = data.get('sky', was['sky'])
    if sky != was['sky']:
        builder.write(TABLE + (map_id - 1) * REC + SKY, bytes(sky))
    return len(new) + (sky != was['sky'])


# -------------------------------------------------------------------- files

def _tsv(path, rows):
    with open(path, 'w', newline='\n') as f:
        f.write(''.join('\t'.join(r) + '\n' for r in rows))


def _read_tsv(path, width, height):
    with open(path) as f:
        rows = [line.split() for line in f if line.strip()]
    if len(rows) != height or any(len(r) != width for r in rows):
        raise ValueError('%s: expected %d rows of %d cells'
                         % (path, height, width))
    return rows


def _words(buf, width):
    v = ['%04X' % x for x, in struct.iter_unpack('<H', buf)]
    return [v[i:i + width] for i in range(0, len(v), width)]


def _pack_words(rows):
    v = [int(c, 16) for r in rows for c in r]
    return struct.pack('<%dH' % len(v), *v)


def _write_tiles(path, tiles, palette):
    count = len(tiles) // 32
    rows = [[0] * (TILES_PER_ROW * 8)
            for _ in range(-(-count // TILES_PER_ROW) * 8)]
    for t in range(count):
        for y in range(8):
            for x in range(8):
                byte = tiles[t * 32 + y * 4 + x // 2]
                rows[t // TILES_PER_ROW * 8 + y][t % TILES_PER_ROW * 8 + x] = \
                    byte >> 4 if x & 1 else byte & 15
    gba.write_indexed(path, rows, gba.palette(palette[:32]), transparent=[0])


def _read_tiles(path, count):
    rows, _ = gba.read_indexed(path)
    if len(rows[0]) != TILES_PER_ROW * 8 or len(rows) % 8 \
            or count > len(rows) // 8 * TILES_PER_ROW:
        raise ValueError('%s is %d wide and must hold %d tiles'
                         % (os.path.basename(path), TILES_PER_ROW * 8, count))
    if any(v > 15 for r in rows for v in r):
        raise ValueError('%s may only use colours 0..15'
                         % os.path.basename(path))
    tiles = bytearray()
    for t in range(count):
        for y in range(8):
            line = rows[t // TILES_PER_ROW * 8 + y]
            x0 = t % TILES_PER_ROW * 8
            tiles += bytes(line[x0 + x] | line[x0 + x + 1] << 4
                           for x in range(0, 8, 2))
    return bytes(tiles)


def write_dir(data, path):
    os.makedirs(path, exist_ok=True)
    join = lambda n: os.path.join(path, n)
    count = len(data['tiles']) // 32
    _write_tiles(join('tiles.png'), data['tiles'], data['palette'])
    for k in range(len(SLOTS)):         # an earlier export must not linger
        for name in ('anim%d.png' % k, 'anim%d.tsv' % k):
            if os.path.exists(join(name)):
                os.remove(join(name))
    for k, anim in data.get('anims', {}).items():
        _write_tiles(join('anim%d.png' % k), anim['tiles'], data['palette'])
        _tsv(join('anim%d.tsv' % k),
             [['0x%08X' % anim['dest'], str(anim['size'])]]
             + [[str(d), str(t)] for d, t in anim['frames']])
    _tsv(join('palette.txt'), _words(data['palette'], 16))
    for n in (0, 1):
        _tsv(join('layer%d.tsv' % n),
             _words(data['layers'][n * 0x2000:(n + 1) * 0x2000], 64))
        _tsv(join('clip%d.tsv' % n),
             _words(data['clip'][n * 0x1000:(n + 1) * 0x1000], 32))
    g = data['terrain']
    _tsv(join('terrain.tsv'),
         [['%d/%d' % (g[k * 2], g[k * 2 + 1]) for k in range(y, y + 16)]
          for y in range(0, 256, 16)])
    meta = {'template': data['template'], 'tile_base': data['tile_base'],
            'tile_count': count, 'animation': data['animation']}
    if 'sky' in data:
        meta['sky'] = data['sky']
    write_meta(path, meta)


def write_meta(path, meta):
    with open(os.path.join(path, 'map.json'), 'w', newline='\n') as f:
        json.dump(meta, f, indent=1)


def read_meta(path):
    with open(os.path.join(path, 'map.json')) as f:
        meta = json.load(f)
    sky = meta.get('sky')
    if sky is not None and not (
            isinstance(sky, list) and len(sky) == 2
            and all(type(v) is int and 0 <= v < SKIES for v in sky)):
        raise ValueError('%s: "sky" is [day, night], each 0..%d'
                         % (os.path.join(path, 'map.json'), SKIES - 1))
    return meta


def read_dir(path):
    join = lambda n: os.path.join(path, n)
    meta = read_meta(path)
    count = meta['tile_count']
    tiles = _read_tiles(join('tiles.png'), count)
    anims = {}
    for k in range(len(SLOTS)):
        if not os.path.exists(join('anim%d.tsv' % k)):
            continue
        with open(join('anim%d.tsv' % k)) as f:
            lines = [line.split() for line in f if line.strip()]
        rows, _ = gba.read_indexed(join('anim%d.png' % k))
        head = lines[0]
        anims[k] = {'dest': int(head[0], 0), 'size': int(head[1]),
                    'frames': [(int(d), int(t)) for d, t in lines[1:]]}
        used = max(t for _, t in anims[k]['frames']) * 32 + anims[k]['size']
        anims[k]['tiles'] = _read_tiles(join('anim%d.png' % k), used // 32)
    with open(join('palette.txt')) as f:
        colours = [int(c, 16) for c in f.read().split()]
    grid = bytearray()
    for row in _read_tsv(join('terrain.tsv'), 16, 16):
        for cell in row:
            h, flags = (int(v) for v in cell.split('/'))
            if not (0 <= h <= 31 and 0 <= flags <= 255):
                raise ValueError('terrain cell %s: height 0..31' % cell)
            grid += bytes((h, flags))
    return {**({'sky': meta['sky']} if 'sky' in meta else {}),
            'anims': anims,
            'template': meta['template'], 'tile_base': meta['tile_base'],
            'animation': meta['animation'], 'tiles': bytes(tiles),
            'palette': struct.pack('<%dH' % len(colours), *colours),
            'layers': b''.join(_pack_words(_read_tsv(
                join('layer%d.tsv' % n), 64, 64)) for n in (0, 1)),
            'clip': b''.join(_pack_words(_read_tsv(
                join('clip%d.tsv' % n), 32, 64)) for n in (0, 1)),
            'terrain': bytes(grid)}


def main(argv):
    args = list(argv[1:])
    encounter = None
    if '--encounter' in args:
        i = args.index('--encounter')
        encounter = int(args[i + 1])
        del args[i:i + 2]
    if len(args) < 4 or args[0] not in ('export', 'import'):
        print(__doc__)
        return 2
    with open(args[1], 'rb') as f:
        rom = f.read()
    if args[0] == 'export':
        write_dir(read_map(rom, int(args[2])), args[3])
        print('map %s -> %s' % (args[2], args[3]))
        return 0
    from ffta.core.build import RomBuilder
    out, dirs = args[2], args[3:]
    if os.path.abspath(out) == os.path.abspath(args[1]):
        print('refusing to write over the source ROM')
        return 2
    builder = RomBuilder(rom)
    ids = add_maps(builder, [read_dir(d) for d in dirs])
    if encounter is not None:
        builder.set_map(encounter, ids[0])
    with open(out, 'wb') as f:
        f.write(builder.result())
    for d, i in zip(dirs, ids):
        print('%s -> map id %d' % (d, i))
    print(builder.summary())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
