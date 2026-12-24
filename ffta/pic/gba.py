"""The GBA's own forms: tile bytes, OAM attributes, piece lists, tilemap
entries and BGR555 words."""
import struct

import numpy as np

from ffta.pic.model import Piece

# (width, height) in pixels, [shape][size]; shape 3 is not a shape
SHAPES = (((8, 8), (16, 16), (32, 32), (64, 64)),
          ((16, 8), (32, 8), (32, 16), (64, 32)),
          ((8, 16), (8, 32), (16, 32), (32, 64)))
_SHAPE_OF = {size: (shape, n) for shape, sizes in enumerate(SHAPES)
             for n, size in enumerate(sizes)}


def tiles(data, bpp):
    """uint8 (n, 8, 8) of the whole tiles in data; 4bpp low nibble first."""
    a = np.frombuffer(bytes(data), np.uint8)
    a = a[:len(a) // (8 * bpp) * (8 * bpp)]
    if bpp == 8:
        return a.reshape(-1, 8, 8).copy()
    out = np.empty(2 * len(a), np.uint8)
    out[::2], out[1::2] = a & 15, a >> 4
    return out.reshape(-1, 8, 8)


def untiles(pixels, bpp):
    """The tile bytes of uint8 (n, 8, 8)."""
    a = np.asarray(pixels, np.uint8).reshape(-1)
    if bpp == 8:
        return a.tobytes()
    return (a[::2] & 15 | (a[1::2] & 15) << 4).tobytes()


def piece(a0, a1, a2):
    """The Piece of an object's three OAM attributes."""
    if a0 >> 14 == 3:
        raise ValueError('an object of shape 3')
    w, h = SHAPES[a0 >> 14][a1 >> 14]
    x, y = a1 & 511, a0 & 255
    flips = 0 if a0 & 0x100 else a1      # affine: those bits pick a matrix
    bpp = 8 if a0 & 0x2000 else 4
    return Piece(x - 512 if x >= 256 else x, y - 256 if y >= 128 else y,
                 w, h, a2 & 1023, 0 if bpp == 8 else a2 >> 12,
                 bool(flips & 0x1000), bool(flips & 0x2000), bpp,
                 a2 >> 10 & 3)


def attributes(p):
    """(a0, a1, a2) of a Piece; the bits it does not hold are 0."""
    shape, size = _SHAPE_OF[p.w, p.h]
    return (p.y & 255 | (0x2000 if p.bpp == 8 else 0) | shape << 14,
            p.x & 511 | p.hflip << 12 | p.vflip << 13 | size << 14,
            p.tile | p.priority << 10 | p.row << 12)


def piece_list(data, at):
    """The pieces at offset `at`: a u16 count, then 6 bytes each."""
    count = struct.unpack_from('<H', data, at)[0]
    return [piece(*struct.unpack_from('<3H', data, at + 2 + 6 * k))
            for k in range(count)]


def map_pieces(entries, width, add=0, bpp=4):
    """A tilemap `width` tiles wide as 8x8 pieces.  `add` is what the code
    adds to every entry.  An 8bpp entry counts 64-byte tiles, a piece does
    not, so its number is doubled."""
    out = []
    for i in range(len(entries) // width * width):
        e = entries[i] + add
        out.append(Piece(i % width * 8, i // width * 8, 8, 8,
                         (e & 1023) * (bpp // 4),
                         0 if bpp == 8 else e >> 12 & 15,
                         bool(e & 0x400), bool(e & 0x800), bpp))
    return out


def rgb(word):
    """(r, g, b) of 0..255 from a BGR555 word."""
    return tuple(c << 3 | c >> 2
                 for c in (word & 31, word >> 5 & 31, word >> 10 & 31))


def word(colour):
    """The BGR555 word of an (r, g, b)."""
    r, g, b = colour[:3]
    return r >> 3 | g >> 3 << 5 | b >> 3 << 10
