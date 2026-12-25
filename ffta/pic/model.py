"""The picture model.  Places and sizes are pixels, tiles are 8x8, and a
drawn picture is colour numbers (palette row * 16 + pixel, 0 clear)."""
from dataclasses import dataclass
from typing import NamedTuple


class Piece(NamedTuple):
    """One object of a frame, or one cell of a tilemap."""
    x: int
    y: int
    w: int
    h: int
    tile: int
    row: int = 0
    hflip: bool = False
    vflip: bool = False
    bpp: int = 4
    priority: int = 0


@dataclass
class Tiles:
    pixels: object
    bpp: int
    origin: object


@dataclass
class Frame:
    pieces: list
    duration: int = 0
    dx: int = 0
    dy: int = 0
    flip_x: bool = False
    flip_y: bool = False


@dataclass
class Set:
    tiles: Tiles
    palettes: dict
    frames: list
    animations: dict
    anchor: tuple


@dataclass(eq=False)
class Drawn:
    numbers: object
    source: object
    left: int
    top: int
