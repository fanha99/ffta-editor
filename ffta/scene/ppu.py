"""The GBA's layers put together, for an effect that needs more of the screen
than the spell player draws (ffta.gfx.spell): several backgrounds with their
priorities, windows, objects in every mode, blending and brightness.

A layer is (priority, BLDCNT bit, colours): `colours` a 160x240 array of BGR555,
-1 where the layer is clear.  `compose` puts them over the picture behind, which
counts as the backdrop.
"""
import numpy as np

from ffta.gfx.screens_gba import SIZES

WIDE, HIGH = 240, 160
OBJ, BACKDROP = 0x10, 0x20          # BLDCNT target bits; BG n is 1 << n
EVERY = 0x3F                        # window bits: every layer and effects
EFFECTS = 0x20
_Y, _X = np.mgrid[0:HIGH, 0:WIDE]


def under(picture):
    """BGR555 of a picture given as rows of (r, g, b)."""
    a = np.asarray(picture, dtype=np.int32)[..., :3] >> 3
    return a[..., 0] | a[..., 1] << 5 | a[..., 2] << 10


def tiles(vram, bits):
    """Every tile of `vram` as an array (tiles, 8, 8) of colour numbers."""
    a = np.frombuffer(bytes(vram), dtype=np.uint8)
    if bits == 8:
        return a[:len(a) // 64 * 64].reshape(-1, 8, 8)
    a = a[:len(a) // 32 * 32]
    out = np.empty(2 * len(a), dtype=np.uint8)
    out[::2], out[1::2] = a & 15, a >> 4
    return out.reshape(-1, 8, 8)


def text_map(entries, wide, chars):
    """The colour numbers (bank * 16 + pixel, 0 clear) of a 4bpp map of
    `entries`, `wide` tiles a row, over the tiles `chars`."""
    e = np.asarray(entries, dtype=np.int32)
    number = e & 0x3FF
    number[number >= len(chars)] = 0
    t = chars[number]
    t = np.where((e & 0x400 != 0)[:, None, None], t[:, :, ::-1], t)
    t = np.where((e & 0x800 != 0)[:, None, None], t[:, ::-1, :], t)
    t = np.where(t != 0, t + (e >> 12)[:, None, None] * 16, 0)
    high = len(e) // wide
    return t.reshape(high, wide, 8, 8).swapaxes(1, 2).reshape(8 * high,
                                                              8 * wide)


def byte_map(entries, wide, chars):
    """The colour numbers of an affine layer: a tile number a byte, `wide`
    tiles a row, over the 8bpp tiles `chars`."""
    t = chars[np.asarray(entries, dtype=np.int32)]
    high = len(entries) // wide
    return t.reshape(high, wide, 8, 8).swapaxes(1, 2).reshape(8 * high,
                                                              8 * wide)


def scrolled(picture, hofs, vofs):
    """The screen's part of a layer's picture scrolled by its registers."""
    high, wide = picture.shape
    return picture[(_Y + vofs) % high, (_X + hofs) % wide]


def affine(picture, pa, pb, pc, pd, x, y, wrap=False):
    """The screen's part of a rotated or scaled layer: the registers in
    256ths."""
    high, wide = picture.shape
    u = x + pa * _X + pb * _Y >> 8
    v = y + pc * _X + pd * _Y >> 8
    if wrap:
        return picture[v % high, u % wide]
    inside = (u >= 0) & (u < wide) & (v >= 0) & (v < high)
    return np.where(inside, picture[np.clip(v, 0, high - 1),
                                    np.clip(u, 0, wide - 1)], 0)


def coloured(numbers, palette):
    """A layer's colours from its colour numbers."""
    return np.where(numbers != 0,
                    np.asarray(palette, dtype=np.int32)[numbers], -1)


def objects(entries, chars, palette, scales=None):
    """([(priority, semi, colours)], window) of OAM entries (attr0, attr1,
    attr2), the first in front; `chars` the 4bpp object tiles.  `scales`
    {entry number: (sx, sy)} of the affine ones, 256ths of the screen's
    pixel in the picture's."""
    layers = {}
    window = np.zeros((HIGH, WIDE), dtype=bool)
    for i in range(len(entries) - 1, -1, -1):
        a0, a1, a2 = entries[i]
        w, h = SIZES[a0 >> 14, a1 >> 14]
        scaled = bool(a0 & 0x100)
        x0, y0 = a1 & 0x1FF, a0 & 0xFF
        x0, y0 = x0 - 512 * (x0 >= 256), y0 - 256 * (y0 >= 160)
        step = np.arange((w // 8) * (h // 8)).reshape(h // 8, w // 8)
        number = (a2 & 0x3FF) + step
        image = chars[number % 1024].swapaxes(1, 2).reshape(h, w)
        if not scaled:
            if a1 & 0x1000:
                image = image[:, ::-1]
            if a1 & 0x2000:
                image = image[::-1]
        else:
            sx, sy = (scales or {}).get(i, (256, 256))
            wide, high = (2 * w, 2 * h) if a0 & 0x200 else (w, h)
            u = (sx * (np.arange(wide) - wide // 2) >> 8) + w // 2
            v = (sy * (np.arange(high) - high // 2) >> 8) + h // 2
            inside = ((v >= 0) & (v < h))[:, None] & ((u >= 0) & (u < w))[None]
            image = np.where(inside, image[np.clip(v, 0, h - 1)[:, None],
                                           np.clip(u, 0, w - 1)[None]], 0)
        high, wide = image.shape
        left, right = max(x0, 0), min(x0 + wide, WIDE)
        top, bottom = max(y0, 0), min(y0 + high, HIGH)
        if left >= right or top >= bottom:
            continue
        part = image[top - y0:bottom - y0, left - x0:right - x0]
        seen = part != 0
        mode, priority = a0 >> 10 & 3, a2 >> 10 & 3
        if mode == 2:
            window[top:bottom, left:right] |= seen
            continue
        colours, semi = layers.setdefault(priority, (
            np.full((HIGH, WIDE), -1, dtype=np.int32),
            np.zeros((HIGH, WIDE), dtype=bool)))
        bank = 256 + (a2 >> 12) * 16
        colours[top:bottom, left:right][seen] = \
            np.asarray(palette, dtype=np.int32)[bank - 256 + part[seen]]
        semi[top:bottom, left:right][seen] = mode == 1
    return [(p, s, c) for p, (c, s) in layers.items()], window


def lines(rows):
    """The pixels of a window whose sides a table gives a line, (left, right)
    each of the 160."""
    a = np.asarray(rows, dtype=np.int32)
    left, right = a[:, 0:1], a[:, 1:2]
    right = np.where((left > right) | (right > WIDE), WIDE, right)
    return (_X >= left) & (_X < right)


def animate(out, born, steps, pieces, base, where):
    """Put into out[frame] the OAM entries of an object made on frame `born`:
    `steps` [(cell, frames)], `pieces` {cell: [(attr0, attr1, tile)]} from the
    object, `base` what its tile numbers count from, `where` (k) its (x, y)
    `k` frames after `born`."""
    k = 0
    for i, (cell, held) in enumerate(steps):
        # it is taken down a frame after its last picture
        for _ in range(held + (i == len(steps) - 1)):
            x, y = where(k)
            out.setdefault(born + k, []).extend(
                ((a0 & 0xFF00) | (y + a0) & 0xFF,
                 (a1 & 0xFE00) | (x + a1) & 0x1FF, (tile + base) & 0xFFFF)
                for a0, a1, tile in pieces.get(cell, ()))
            k += 1


def inside(left, right, top, bottom):
    """The pixels of a rectangle window."""
    return (_X >= left) & (_X < right) & (_Y >= top) & (_Y < bottom)


def channels(colours):
    return np.stack((colours & 31, colours >> 5 & 31, colours >> 10 & 31), -1)


def compose(behind, backgrounds, objs=(), enable=None, control=0, eva=0,
            evb=0, evy=0):
    """The screen as 240x160 RGB bytes.  `backgrounds` [(priority, bg number,
    colours)], `objs` of objects(), `enable` the window bits of each pixel."""
    if enable is None:
        enable = np.full((HIGH, WIDE), EVERY, dtype=np.int32)
    # back to front: a lower priority in front, objects before a background of
    # theirs, BG0 before BG1
    stack = [((p, n + 1), 1 << n, c, None) for p, n, c in backgrounds]
    stack += [((p, 0), OBJ, c, s) for p, s, c in objs]
    stack.sort(key=lambda layer: layer[0], reverse=True)
    top = behind.astype(np.int32).copy()
    bit = np.full((HIGH, WIDE), BACKDROP, dtype=np.int32)
    second, second_bit = top.copy(), np.zeros_like(bit)
    see_through = np.zeros((HIGH, WIDE), dtype=bool)
    for _, target, colours, semi in stack:
        shown = (colours >= 0) & (enable & target != 0)
        second = np.where(shown, top, second)
        second_bit = np.where(shown, bit, second_bit)
        top = np.where(shown, colours, top)
        bit = np.where(shown, target, bit)
        see_through = np.where(shown, False if semi is None else semi,
                               see_through)
    a, b = channels(top), channels(second)
    out = a.copy()
    under_it = second_bit & (control >> 8) != 0
    first = (bit & control != 0) & (enable & EFFECTS != 0)
    mode = control >> 6 & 3
    blend = under_it & (see_through | first & (mode == 1))
    mixed = np.minimum(31, a * min(eva, 16) + b * min(evb, 16) >> 4)
    out = np.where(blend[..., None], mixed, out)
    if mode >= 2:
        lit = (first & ~blend)[..., None]
        evy = min(evy, 16)
        made = a + ((31 - a) * evy >> 4) if mode == 2 else a - (a * evy >> 4)
        out = np.where(lit, made, out)
    out = out.astype(np.uint8)
    return (out << 3 | out >> 2).tobytes()
