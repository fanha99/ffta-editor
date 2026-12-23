"""The lines of a window as the game's shapes leave them in its table:
func_080D9F60 (circle), func_080DA074 (ellipse), func_080DA3B8 and
func_080DA598 (a left or right side), func_080DAA10 (diamond) and
func_080DAAC4 (turned square).  A table is [left, right] a screen line,
empty as [0, 0]."""
from math import isqrt

WIDE, HIGH = 240, 160


def empty():
    return [[0, 0] for _ in range(HIGH)]


def _span(table, row, x, half):
    if 0 <= row < HIGH:
        table[row] = [max(0, x - half), min(WIDE, x + half + 1)]


def circle(table, x, y, radius):
    if not radius:
        return
    width, offset, decision = radius, 0, 3 - 2 * radius
    while width >= offset:
        for row, half in ((y + offset, width), (y - offset, width),
                          (y + width, offset), (y - width, offset)):
            _span(table, row, x, half)
        if decision >= 0:
            width -= 1
            decision -= 4 * width
        offset += 1
        decision += 2 + 4 * offset


def ellipse(table, x, y, wide, high):
    """The half widths `wide` and `high`; nothing when one is 0."""
    if not wide or not high:
        return
    if wide == high:
        return circle(table, x, y, wide)
    size = max(wide, high) << 4
    across = 0x100 if wide > high else (high * high << 8) // (wide * wide)
    down = 0x100 if high > wide else (wide * wide << 8) // (high * high)
    root = isqrt(across)
    width, offset = size // root, 0
    vertical = -2 * root * size + across + 2 * down
    horizontal = -4 * root * size + 2 * across + down
    while width > 0:
        _span(table, y + offset, x, width)
        _span(table, y - offset, x, width)
        if vertical < 0:
            offset += 1
            change = (down << 2) * offset
            vertical += change + 2 * down
            horizontal += change
        elif horizontal >= 0:
            width -= 1
            change = (across * width) << 2
            vertical -= change
            horizontal -= change - 2 * across
        else:
            width -= 1
            offset += 1
            change = (down * offset - across * width) << 1
            vertical += (change + down) << 1
            horizontal += (change + across) << 1


def _side(table, x1, y1, x2, y2, right):
    """One edge: the left ends of its lines, or the right ones."""
    def clamp(x):
        return min(max(x, 0), WIDE)

    if y1 == y2:
        if 0 <= y1 < HIGH:
            table[y1] = sorted((clamp(x1), clamp(x2)))
        return
    if y1 > y2:
        x1, y1, x2, y2 = x2, y2, x1, y1
    upper, lower = x1, x2
    height = adjustment = y2 - y1 + 1
    error = height >> 1
    across = abs(x2 - x1)
    step = -1 if x2 < x1 else 1
    top, bottom = y1, y2
    for _ in range((height + 1) >> 1):
        for row, x in ((top, upper), (bottom, lower)):
            if 0 <= row < HIGH:
                table[row][right] = clamp(x) + right
        error -= across
        while error < 0:
            upper += step
            lower -= step
            error += adjustment
        top += 1
        bottom -= 1


def diamond(table, x, y, wide, high):
    if not wide or not high:
        return
    _side(table, x, y - high, x - wide, y, 0)
    _side(table, x, y - high, x + wide, y, 1)
    _side(table, x - wide, y, x, y + high, 0)
    _side(table, x + wide, y, x, y + high, 1)


def polygon(table, points):
    """The outline of a convex polygon, the sides going down by their place
    on the right or the left."""
    edges = list(zip(points, points[1:] + points[:1]))
    turn = sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)
    for (x1, y1), (x2, y2) in edges:
        down = y1 < y2
        _side(table, x1, y1, x2, y2, int(down == (turn > 0)))


def square(table, x, y, radius, angle, sines):
    """A square with its corners `radius` from the centre, `angle` 256ths of
    a turn; `sines` the game's 320 of 256."""
    across = sines[(angle & 0xFF) + 64] * radius >> 8
    down = sines[angle & 0xFF] * radius >> 8
    polygon(table, [(x + dx, y + dy) for dx, dy in
                    ((across, down), (-down, across), (-across, -down),
                     (down, -across))])
