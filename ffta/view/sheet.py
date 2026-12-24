"""The tile view: the blocks of a picture as rows of tiles, and what a dot of
a frame is.  No Qt."""
from typing import NamedTuple

import numpy as np

from ffta.pic import draw, gba
from ffta.pic.model import Piece
from ffta.view import kinds

COLUMNS = 16
B = kinds.B


class Dot(NamedTuple):
    """What lies under one dot of a drawn frame."""
    number: int             # colour number, 0 clear
    piece: int
    tile: int               # as the frame numbers it
    x: int                  # in the tile
    y: int
    block: object           # kinds.Block, or None
    offset: int             # of the tile's byte that holds the dot
    keys: list              # names of the tile (kinds.tile_keys)

    @property
    def address(self):
        """The ROM address of that byte; None in a packed block."""
        if self.block is None or self.block.codec != 'raw':
            return None
        return self.block.address + self.offset


def dot(shot, drawn, x, y):
    """The Dot at column x, row y of `drawn` = shot.draw(box), or None where
    no piece lies.  Where nothing shows it is that of the piece in front."""
    if not (0 <= y < drawn.numbers.shape[0] and 0 <= x < drawn.numbers.shape[1]):
        return None
    source = int(drawn.source[y, x])
    for n, p in enumerate(shot.pieces):
        found = draw.clipped(p, drawn.left + x, drawn.top + y, 1, 1)
        if not found:
            continue
        at = int(found[1][0, 0])
        if source < 0 or at == source:
            break
    else:
        return None
    tile, px, py = at // 64, at % 8, at % 64 // 8
    block, offset, keys = None, 0, []
    where = shot.locate(tile)
    if where:
        block, start = where
        offset = start + py * shot.bpp + px * shot.bpp // 8
        keys = kinds.tile_keys(block, start, shot.bpp)
    return Dot(int(drawn.numbers[y, x]), n, tile, px, py, block, offset, keys)


class Area(NamedTuple):
    """One block in the tile view."""
    block: kinds.Block      # of its first tile
    top: int                # pixels down the view
    count: int              # tiles


def tile_view(reader, loaded):
    """(Shot of every block's tiles, [Area]): 16 tiles a row, a row left
    between blocks."""
    spans = {}                      # (address, codec, bpp) -> [start, end]
    rows = {}                       # tile key -> palette row of a piece
    for shot in loaded.shots:
        for b in shot.blocks:
            span = spans.setdefault((b.address, b.codec, b.bpp),
                                    [b.offset, b.offset + b.length])
            span[0] = min(span[0], b.offset)
            span[1] = max(span[1], b.offset + b.length)
        for p in shot.pieces:
            first = p.tile // (p.bpp // 4)
            for tile in range(first, first + p.w * p.h // 64):
                found = shot.locate(tile)
                if found:
                    for key in kinds.tile_keys(*found, shot.bpp):
                        rows.setdefault(key, p.row)
    # raw frames of one block of tiles share it: merge what overlaps
    merged = []
    for (address, codec, bpp), (start, end) in sorted(spans.items()):
        if codec == 'raw':
            start, end = address + start, address + end
            last = merged[-1] if merged else None
            if last and last[1] == 'raw' and last[2] == bpp \
                    and start <= last[4]:
                last[4] = max(last[4], end)
                continue
            merged.append([start, codec, bpp, start, end])
        else:
            merged.append([address, codec, bpp, start, end])
    pieces, pixels, blocks, areas = [], [], [], []
    top = count = 0
    depth = merged[0][2] if merged else 4
    for address, codec, bpp, start, end in merged:
        if bpp != depth:
            continue                # no shipped picture has two depths
        if codec == 'raw':
            data = reader.rom[start - B:end - B]
            start, end = 0, end - start
        else:
            data = reader.store.get(address, codec).data[start:end]
        found = gba.tiles(data, bpp)
        if not len(found):
            continue
        if loaded.shift:
            found = np.where(found != 0, found - np.uint8(loaded.shift),
                             0).astype(np.uint8)
        block = kinds.Block(address, codec, bpp, count * (bpp // 4), start,
                            len(found) * 8 * bpp)
        areas.append(Area(block, top, len(found)))
        blocks.append(block)
        pixels.append(found)
        for i in range(len(found)):
            keys = kinds.tile_keys(block, start + i * 8 * bpp, bpp)
            pieces.append(Piece(
                i % COLUMNS * 8, top + i // COLUMNS * 8, 8, 8,
                (count + i) * (bpp // 4),
                0 if bpp == 8 else rows.get(keys[0], 0), bpp=bpp))
        count += len(found)
        top += ((len(found) + COLUMNS - 1) // COLUMNS + 1) * 8
    pixels = np.concatenate(pixels) if pixels else gba.tiles(b'', depth)
    return kinds.Shot(pieces, pixels, depth, blocks, name='tiles'), areas
