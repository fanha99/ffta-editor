"""`spell.Spell.compose` done with numpy, fast enough to draw each frame as it
is shown.  Same pixels (tests/spells_test.py compares them).

    fast = Painter(played, ground)      # ground: one 0..0x7FFF colour, or None
    rgb_bytes = fast.draw(frame)        # 240x160x3
"""
import numpy as np

from ffta.gfx.spell import BLANK, _colour

_ALL = np.arange(0x8000)
_CHANNELS = np.stack([_ALL & 31, _ALL >> 5 & 31, _ALL >> 10 & 31], 1)
_RGB = ((_CHANNELS << 3) | (_CHANNELS >> 2)).astype(np.uint8)
_ROWS = np.arange(160)
_COLS = np.arange(240)


def _join(channels):
    c = np.clip(channels, 0, 31)
    return c[..., 0] | c[..., 1] << 5 | c[..., 2] << 10


class Painter:
    def __init__(self, spell, ground=(32, 40, 56)):
        self.spell = spell
        colour = _colour([c >> 3 for c in ground or (0, 0, 0)])
        self.under = np.full((160, 240), colour, np.int32)
        data = np.frombuffer(bytes(spell.vram[0x8000:0x10000]), np.uint8)
        self.tiles = np.stack([data & 15, data >> 4], 1).reshape(1024, 8, 8)
        self._maps, self._objects = {}, {}

    def _window(self, pixels):
        window = np.zeros(160 * 240, bool)
        window[list(pixels)] = True
        return window

    def _map(self, entries):
        """256x256 palette numbers of a 32x32 map, 0 where clear."""
        key = tuple(entries)
        found = self._maps.get(key)
        if found is None:
            e = np.array(entries, np.int32)
            cells = self.tiles[e & 0x3FF].astype(np.int32)
            h, v = (e & 0x400) != 0, (e & 0x800) != 0
            cells[h] = cells[h][:, :, ::-1]
            cells[v] = cells[v][:, ::-1, :]
            cells = np.where(cells, cells + (e >> 12)[:, None, None] * 16, 0)
            cells[(e & 0x3FF) == BLANK] = 0
            found = self._maps[key] = cells.reshape(32, 32, 8, 8).transpose(
                0, 2, 1, 3).reshape(256, 256)
        lines = getattr(entries, 'lines', None)
        return found if lines is None else self._sheared(
            found, entries.vofs, lines)

    def _sheared(self, image, vofs, lines):
        """The map with each screen line taken from a row of its own, moved
        sideways (`lines`, {row, dx} of each screen line)."""
        rows, moved = np.array(lines).T
        out = np.zeros_like(image)
        out[(np.arange(len(rows)) + vofs) % 256] = image[
            rows[:, None], (np.arange(256) + moved[:, None]) % 256]
        return out

    def _affine(self, entries, matrix):
        """160x240 palette numbers of a rotated background."""
        key = 'affine', tuple(entries)
        image = self._maps.get(key)
        if image is None:
            image = self._maps[key] = np.array(
                [list(row) for row in self.spell.affine_map(entries)],
                np.int32)
        pa, pb, pc, pd, left, top = matrix
        x, y = _COLS[None, :], _ROWS[:, None]
        u = (left + pa * x + pb * y) >> 8
        v = (top + pc * x + pd * y) >> 8
        size = len(image)
        inside = (u >= 0) & (u < size) & (v >= 0) & (v < size)
        return np.where(inside, image[v % size, u % size], 0)

    def _object(self, a0, a1, number, matrix):
        """(x, y, colour number) arrays of an object at 0, 0."""
        affine = a0 & 0x100
        key = (a0 & 0xC300, a1 & (0xC000 if affine else 0xF000), number,
               matrix if affine else None)
        found = self._objects.get(key)
        if found is None:
            dots = list(self.spell._object_pixels(a0, a1, number, 0, 0,
                                                  matrix))
            found = self._objects[key] = np.array(
                dots, np.int32).reshape(-1, 3).T
        return found

    def _units(self, flat, pictures):
        for picture in pictures:
            for (x, y), colour in picture.items():
                if 0 <= x < 240 and 0 <= y < 160:
                    flat[y * 240 + x] = colour

    def draw(self, frame):
        base = self.spell.bg_base
        if any(base[1:96]):
            table = _ALL.copy()
            table[base[1:96]] = frame.bg_palette[1:96]
            screen = table[self.under]
        else:
            screen = _join(_CHANNELS[self.under] + np.array(frame.flash))
        screen = screen.astype(np.int32)
        flat = screen.reshape(-1)
        eva, evb = frame.blend[1] & 31, frame.blend[1] >> 8 & 31
        palette = np.array(frame.bg_palette, np.int32)
        mask = np.zeros(160 * 240, bool)
        obj = np.array(frame.obj_palette, np.int32)
        order = list(reversed(frame.objects))
        split = -1
        if frame.units:
            order.sort(key=lambda o: o[2] >> 10 & 3 != 3)
            split = sum(o[2] >> 10 & 3 == 3 for o in order)
        for i, (a0, a1, a2) in enumerate(order + [(None, 0, 0)]):
            if i == split:
                self._units(flat, frame.units)
            if a0 is None:
                break
            x0, y0 = a1 & 0x1FF, a0 & 0xFF
            x0, y0 = x0 - 512 * (x0 >= 256), y0 - 256 * (y0 >= 160)
            x, y, p = self._object(a0, a1, a2 & 0x3FF, frame.matrix)
            x, y = x + x0, y + y0
            seen = (x >= 0) & (x < 240) & (y >= 0) & (y < 160)
            at = y[seen] * 240 + x[seen]
            if a0 & 0xC00 == 0x800:
                mask[at] = True
            else:
                flat[at] = obj[(a2 >> 12) * 16 + p[seen]]

        layers = []
        if frame.frost and mask.any():
            layers.append((frame.frost, (0, 0), mask, 1))
        for entries, inside, *scroll in frame.windows:
            layers.append((entries, scroll[0] if scroll else (0, 0),
                           self._window(inside), 1))
        if frame.bg3:
            entries, scroll, inside, _ = frame.bg3
            layers.append((entries, scroll, self._window(
                range(240 * 160) if inside is None else inside), 1))
        if frame.bg_map:
            clip = None if frame.clip is None else self._window(frame.clip)
            layers.append((frame.bg_map, frame.scroll, clip, frame.stretch))
        if frame.affine:
            layers.append((None, (0, 0), None, 1))
        under, has = np.zeros_like(screen), np.zeros(screen.shape, bool)
        for entries, (hofs, vofs), inside, tall in layers:
            if entries is None:
                numbers = self._affine(*frame.affine)
            else:
                cols = _COLS + hofs
                if frame.wave and entries is frame.bg_map:
                    cols = cols + np.array(frame.wave)[:, None]
                else:
                    cols = cols[None, :]
                numbers = self._map(entries)[
                    (_ROWS[:, None] // tall + vofs) % 256, cols % 256]
            sel = numbers != 0
            if inside is not None:
                sel &= inside.reshape(160, 240)
            top = palette[numbers[sel]]
            if frame.bg3 and frame.bg3[3] and entries is frame.bg3[0]:
                screen[sel] = under[sel] = top
                has[sel] = True
                continue
            below = np.where(has, under, screen)[sel]
            screen[sel] = _join((_CHANNELS[top] * eva
                                 + _CHANNELS[below] * evb) >> 4)
            if inside is not None and entries is not frame.bg_map:
                under[sel], has[sel] = top, True
        if frame.bright:
            channels = _CHANNELS[screen]
            screen = _join(channels + ((31 - channels) * frame.bright >> 4))
        return _RGB[screen].tobytes()
