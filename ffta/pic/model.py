"""The picture model.  Places and sizes are pixels, tiles are 8x8, and a
drawn picture is colour numbers (palette row * 16 + pixel, 0 clear)."""
from dataclasses import dataclass
from typing import NamedTuple


class Piece(NamedTuple):
    """One object of a frame, or one cell of a tilemap."""
    x: int                  # from the anchor, signed
    y: int
    w: int
    h: int
    tile: int               # OAM: in 32-byte units, at both depths
    row: int = 0            # palette row, 0 for 8bpp
    hflip: bool = False
    vflip: bool = False
    bpp: int = 4
    priority: int = 0       # 0..3


@dataclass
class Tiles:
    pixels: object          # uint8 (n, 8, 8)
    bpp: int
    origin: object          # name or address of the block


@dataclass
class Frame:
    pieces: list            # the first is in front; may be empty
    duration: int = 0       # screen frames
    dx: int = 0             # added after the flips
    dy: int = 0
    flip_x: bool = False    # about the anchor
    flip_y: bool = False


@dataclass
class Set:
    tiles: Tiles
    palettes: dict          # name -> BGR555 words
    frames: list
    animations: dict        # key -> [frame number]
    anchor: tuple           # (x, y)


@dataclass(eq=False)
class Drawn:
    numbers: object         # uint8 (h, w)
    source: object          # int32 (h, w): tile * 64 + pixel, -1 for none
    left: int               # of numbers[0, 0], from the anchor
    top: int
