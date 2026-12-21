"""The tile sets maps are drawn with, and an empty map that uses one.

A shipped tile set is one tile resource of the map table (maps share them); it
comes with one or more palettes.  An added one is a picture, whose 8x8 tiles
keep their places: tile number 32 + row * 32 + column.
"""
import collections
import functools
import struct

from ffta.field import mapdata, picmap

ACROSS = 32                 # tiles a row, as tmx.py lays them out
WIDE, HIGH = 256, 248       # pixels of an added picture, at most


@functools.lru_cache(maxsize=2)
def shipped(rom):
    """[[maps of each palette]] of each tile set; set N is item N - 1."""
    sets = {}
    for m in range(1, mapdata.COUNT + 1):
        rec = mapdata._record(rom, m)
        tiles, palette = (rec[f:f + 4]
                          for f in (mapdata.TILES, mapdata.PALETTE))
        sets.setdefault(tiles, {}).setdefault(palette, []).append(m)
    return [list(v.values()) for v in sets.values()]


def usual_banks(rom, maps):
    """{tile number: the palette the layers of `maps` most often give it}."""
    seen = collections.defaultdict(collections.Counter)
    for m in maps:
        layers = mapdata.read_map(rom, m)['layers']
        for word, in struct.iter_unpack('<H', layers):
            if word:
                seen[word & 0x3FF][word >> 12] += 1
    return {n: c.most_common(1)[0][0] for n, c in seen.items()}


def _sized(rows):
    wide, high = len(rows[0]), len(rows)
    if wide % 8 or high % 8 or wide > WIDE or high > HIGH:
        raise ValueError('a picture of tiles is at most %dx%d, both sides '
                         'multiples of 8; this one is %dx%d'
                         % (WIDE, HIGH, wide, high))


def from_picture(rows):
    """(tiles, palette, {tile number: palette bank}) of rows of pixels."""
    _sized(rows)
    cells, banks = picmap.quantise([rows])
    lists = [sorted(b) for b in banks]
    tiles = bytearray(32 * ACROSS * (1 + len(rows) // 8))
    used = {}
    for k, cell in enumerate(cells):
        colours = {c for c in cell if c is not None}
        if not colours:
            continue
        bank = next(i for i, b in enumerate(banks) if colours <= b)
        y, x = divmod(k, len(rows[0]) // 8)
        number = ACROSS * (1 + y) + x
        px = [0 if c is None else lists[bank].index(c) + 1 for c in cell]
        tiles[32 * number:32 * number + 32] = bytes(
            px[i] | px[i + 1] << 4 for i in range(0, 64, 2))
        used[number] = bank
    return bytes(tiles), picmap.palette_bytes(lists), used


def _empty(data, area):
    """`data` with nothing drawn and units standing on `area`."""
    ground, grid = picmap.standing(picmap.flat(area))
    return dict(data, layers=bytes(0x4000), terrain=grid,
                clip=struct.pack('<4096H', *[0] * 2048, *ground))


def map_of_shipped(rom, number, palette, area):
    """An empty map with tile set `number` in its palette `palette`."""
    maps = shipped(rom)[number - 1][palette]
    return _empty(mapdata.read_map(rom, maps[0]), area)


def map_of_picture(rows, area):
    tiles, palette, _ = from_picture(rows)
    return _empty({'template': picmap.TEMPLATE, 'tile_base': 0,
                   'tiles': tiles, 'palette': palette, 'animation': False},
                  area)
