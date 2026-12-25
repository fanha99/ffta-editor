"""Putting tiles together: pieces or a tilemap to colour numbers."""
import numpy as np

from ffta.pic.model import Drawn

_DOTS = np.arange(64).reshape(8, 8)
# a tile's pixel numbers as drawn: plain, hflip, vflip, both
_FLIPPED = np.stack([_DOTS, _DOTS[:, ::-1], _DOTS[::-1], _DOTS[::-1, ::-1]])


def _put(numbers, source, flat, dots, rows):
    """Draw the pixels `dots` (tile * 64 + pixel) over numbers and source,
    where they are inside the tiles and not clear."""
    inside = (dots >= 0) & (dots < flat.size)
    if not inside.any():
        return
    values = np.where(inside, flat[np.where(inside, dots, 0)], 0)
    shown = values != 0
    numbers[shown] = (values + rows)[shown]
    source[shown] = dots[shown]


def clipped(p, left, top, width, height):
    """(area, dots) of a piece in a picture at (left, top) of that size: the
    slices of the picture it lies on and the tile pixel (tile * 64 + pixel)
    at each dot of them, outside the tiles too; None if it lies outside."""
    wide, high = p.w // 8, p.h // 8
    first = p.tile // (p.bpp // 4)      # an 8bpp tile takes two numbers
    cells = first + np.arange(wide * high).reshape(high, 1, wide, 1)
    dots = (cells * 64 + _DOTS.reshape(1, 8, 1, 8)).reshape(p.h, p.w)
    if p.hflip:
        dots = dots[:, ::-1]
    if p.vflip:
        dots = dots[::-1]
    x, y = p.x - left, p.y - top
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + p.w, width), min(y + p.h, height)
    if x0 >= x1 or y0 >= y1:
        return None
    return ((slice(y0, y1), slice(x0, x1)),
            dots[y0 - y:y1 - y, x0 - x:x1 - x])


def bounds(pieces, box=None):
    """(left, top, width, height) of the picture of `pieces`, or `box`."""
    if box:
        return box
    if not pieces:
        return 0, 0, 0, 0
    left = min(p.x for p in pieces)
    top = min(p.y for p in pieces)
    return (left, top, max(p.x + p.w for p in pieces) - left,
            max(p.y + p.h for p in pieces) - top)


def compose(tiles, pieces, box=None):
    """A Drawn of `pieces`, the first in front, from uint8 (n, 8, 8) `tiles`
    decoded at their depth.  A tile outside them shows nothing.  It is as
    large as the pieces, or `box` (left, top, width, height), which clips."""
    pieces = list(pieces)
    if len({p.bpp for p in pieces}) > 1:
        raise ValueError('pieces of two depths need two tile arrays')
    left, top, width, height = bounds(pieces, box)
    numbers = np.zeros((height, width), np.uint8)
    source = np.full((height, width), -1, np.int32)
    flat = tiles.reshape(-1)
    for p in reversed(pieces):
        found = clipped(p, left, top, width, height)
        if found:
            area, dots = found
            _put(numbers[area], source[area], flat, dots,
                 16 * p.row if p.bpp == 4 else 0)
    return Drawn(numbers, source, left, top)


def text_map(tiles, entries, width, add=0, bpp=4):
    """compose(tiles, map_pieces(entries, width, add, bpp)), all at once."""
    high = len(entries) // width
    e = np.asarray(entries, np.int64)[:high * width] + add
    dots = (e & 1023).reshape(-1, 1, 1) * 64 + _FLIPPED[e >> 10 & 3]
    rows = (e >> 12 & 15).reshape(-1, 1, 1) * (16 if bpp == 4 else 0)

    def whole(a):
        a = np.broadcast_to(a, dots.shape).reshape(high, width, 8, 8)
        return a.swapaxes(1, 2).reshape(high * 8, width * 8)

    numbers = np.zeros((high * 8, width * 8), np.uint8)
    source = np.full(numbers.shape, -1, np.int32)
    _put(numbers, source, tiles.reshape(-1), whole(dots), whole(rows))
    return Drawn(numbers, source, 0, 0)


def text_cells(tiles, entries, add=0, bpp=4):
    """uint8 (n, 8, 8) numbers of n tilemap entries, each on its own: to draw
    some cells of a map again."""
    return text_map(tiles, entries, 1, add, bpp).numbers.reshape(-1, 8, 8)


def cells_of(numbers):
    """The (rows, columns, 8, 8) cells of a picture of whole tiles, a view:
    what is written to it is written to `numbers`."""
    high, width = numbers.shape
    return numbers.reshape(high // 8, 8, width // 8, 8).swapaxes(1, 2)


def sheet(tiles, across, rows=0):
    """uint8 numbers of all uint8 (n, h, w) `tiles`, `across` a row and at
    least one row of them: tile t in palette row rows[t], or all in `rows`."""
    count, tall, wide = tiles.shape
    out = np.zeros((max(1, -(-count // across)) * across, tall, wide),
                   np.uint8)
    rows = np.broadcast_to(np.asarray(rows, np.uint8), count).reshape(-1, 1, 1)
    out[:count] = np.where(tiles, tiles + rows * 16, 0)
    high = len(out) // across
    return out.reshape(high, across, tall, wide).swapaxes(1, 2).reshape(
        high * tall, across * wide)


def placed(frame):
    """The pieces of a Frame where they show: its flips turn each about the
    anchor, then its offset is added."""
    out = []
    for p in frame.pieces:
        x, y, hflip, vflip = p.x, p.y, p.hflip, p.vflip
        if frame.flip_x:
            x, hflip = -x - p.w, not hflip
        if frame.flip_y:
            y, vflip = -y - p.h, not vflip
        out.append(p._replace(x=x + frame.dx, y=y + frame.dy,
                              hflip=hflip, vflip=vflip))
    return out
