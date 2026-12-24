"""Writing an edited picture back into its tiles: what lies under each dot,
and the tile pixels to change (for bankimport and sheetimport)."""
from dataclasses import dataclass

import numpy as np

from ffta.pic.draw import bounds, clipped


@dataclass
class Places:
    """under: {(x, y): [(key, palette row), ...]}, bottom first, x and y in
    the picture's array.  values: {key: the pixel it holds now}."""
    under: dict
    values: dict
    bpp: int = 4


def places(tiles, pieces, box=None, key=None):
    """The Places of `pieces` over a model.Tiles, in the picture compose()
    draws with the same box.  `key` names tile pixel number i (tile * 64 +
    pixel) so that pictures of one block meet, or gives None for one that is
    not stored; (tiles.origin, i) without it."""
    pieces = list(pieces)
    left, top, width, height = bounds(pieces, box)
    flat = tiles.pixels.reshape(-1).tolist()
    found = Places({}, {}, tiles.bpp)
    for p in reversed(pieces):
        inside = clipped(p, left, top, width, height)
        if not inside:
            continue
        (down, across), dots = inside
        row = p.row if tiles.bpp == 4 else 0
        for y, line in zip(range(down.start, down.stop), dots.tolist()):
            for x, i in zip(range(across.start, across.stop), line):
                if not 0 <= i < len(flat):
                    continue
                name = key(i) if key else (tiles.origin, i)
                if name is None:
                    continue
                found.under.setdefault((x, y), []).append((name, row))
                found.values[name] = flat[i]
    return found


def changes(pictures, already=None, uncovered='no piece covers it',
            overlapping='overlapping pieces'):
    """{key: pixel} to write for `pictures`, [(name, Places, old numbers, new
    numbers)], which may share tile pixels.  `already` is what is changed
    elsewhere, {key: (pixel, where)}.  ValueError, naming the picture and the
    dot, for what cannot be stored; `uncovered` and `overlapping` are what
    it says in the caller's words."""
    values, edits = {}, []
    wanted = dict(already or {})        # key -> (pixel, where)
    for name, found, old, new in pictures:
        values.update(found.values)
        was, now = (np.asarray(a, np.uint8) for a in (old, new))
        if was.shape != now.shape:
            raise ValueError('%s: the picture must keep its size' % name)
        if found.bpp == 4:              # pixel 0 of any row is clear
            was, now = (np.where(a & 15, a, 0) for a in (was, now))
        for y, x in zip(*(a.tolist() for a in np.nonzero(was != now))):
            if (x, y) not in found.under:
                raise ValueError('%s, pixel %d,%d: %s, it cannot be stored'
                                 % (name, x, y, uncovered))
            edits.append(('%s, pixel %d,%d' % (name, x, y), found.bpp,
                          found.under[x, y], int(was[y, x]), int(now[y, x])))

    def shown(under, bpp):
        """(number, key) that show, with the edits in `wanted` made."""
        for key, row in reversed(under):
            v = wanted[key][0] if key in wanted else values[key]
            if v:
                return v + 16 * row if bpp == 4 else v, key
        return 0, None

    def want(key, v, where):
        first = wanted.setdefault(key, (v, where))
        if first[0] != v:
            raise ValueError('one tile pixel is changed two ways: %s (colour '
                             '%d) and %s (colour %d)'
                             % (first[1], first[0], where, v))

    def wrong(where, v):
        return ValueError('%s: colour %d is not of the palette bank of the '
                          'piece there' % (where, v))

    later = []                          # drawn where nothing showed
    for where, bpp, under, old, v in edits:
        pixel = v & 15 if bpp == 4 else v
        if not v:                       # clear all that lies there
            for key, _ in under:
                want(key, 0, where)
        elif old:                       # the piece that shows
            key = next((k for k, _ in reversed(under) if values[k]),
                       under[-1][0])
            if bpp == 4 and v >> 4 != next(r for k, r in reversed(under)
                                           if k == key):
                raise wrong(where, v)
            want(key, pixel, where)
        else:
            later.append((where, bpp, under, v, pixel))
    for where, bpp, under, v, pixel in later:
        fit = [k for k, row in under if bpp == 8 or row == v >> 4]
        if not fit:
            raise wrong(where, v)
        # several empty pieces may lie there: one that has the colour, else
        # the top one
        best = next((k for k in reversed(fit)
                     if k in wanted and wanted[k][0] == pixel), fit[-1])
        want(best, pixel, where)
    for where, bpp, under, _, v in edits:
        got, key = shown(under, bpp)
        if got != v:
            raise ValueError(
                '%s are changed two ways: %s (colour %d) and %s (colour %d)'
                % (overlapping,
                   wanted[key][1] if key in wanted else 'what lies over it',
                   got, where, v))
    return {k: w[0] for k, w in wanted.items() if w[0] != values.get(k)}
