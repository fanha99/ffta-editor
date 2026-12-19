"""The demo's own art, drawn here so that it can be regenerated: two small
robots, Bip and Na, and a garden.  demo/make.py writes it out as PNGs that can
be edited or replaced.
"""

# unit palette 0: k outline, w white, n rust, o orange, y yellow, b blue,
# g dark green, G green, l lime
UNIT = {'.': 0, 'k': 1, 'w': 3, 'n': 5, 'o': 6, 'y': 7, 'b': 8, 'g': 13,
        'G': 14, 'l': 15}

BIP = {
    'front': ['.......yy.......', '.......yy.......', '.......kk.......',
              '..kkkkkkkkkkkk..', '..koooooooooonk.', '..kowwwwwwwwonk.',
              '..kowkkwwkkwonk.', '..kowkbwwbkwonk.', '..kowwwwwwwwonk.',
              '..kowwnnnnwwonk.', '..kooooooooonnk.', '...kkkkkkkkkkk..',
              '.....koooonk....', '...kkowwwwoonkk.', '..kookwyywoknnk.',
              '..kook wwwwknnk.', '...kk.koonk.kk..', '......kkkk......',
              '.....knkknk.....', '....knnk.knnk...', '....kkkk.kkkk...'],
    'back': ['.......yy.......', '.......yy.......', '.......kk.......',
             '..kkkkkkkkkkkk..', '..koooooooooonk.', '..koooooooooonk.',
             '..koonnnnnnoonk.', '..koooooooooonk.', '..koonnnnnnoonk.',
             '..koooooooooonk.', '..kooooooooonnk.', '...kkkkkkkkkkk..',
             '.....koooonk....', '...kkooookoonkk.', '..kookoyyooknnk.',
             '..kookoooooknnk.', '...kk.koonk.kk..', '......kkkk......',
             '.....knkknk.....', '....knnk.knnk...', '....kkkk.kkkk...'],
}

NA = {
    'front': ['...ll......ll...', '...lGk....kGl...', '....kGk..kGk....',
              '.....kk..kk.....', '....kkkkkkkk....', '..kkGGGGGGGGkk..',
              '.kGGwwGGGGwwGGk.', '.kGwkkwGGwkkwGk.', '.kGwkkwGGwkkwGk.',
              '.kGGwwGyyGwwGGk.', '.kgGGGGGGGGGGgk.', '..kgGGwwwwGGgk..',
              '...kggGGGGggk...', '....kkkkkkkk....', '....kyk..kyk....',
              '...kyyk..kyyk...', '...kkkk..kkkk...'],
    'back': ['...ll......ll...', '...lGk....kGl...', '....kGk..kGk....',
             '.....kk..kk.....', '....kkkkkkkk....', '..kkGGGGGGGGkk..',
             '.kGGGGGGGGGGGGk.', '.kGGGgggggGGGGk.', '.kGGgGGGGGgGGGk.',
             '.kGGGgggggGGGGk.', '.kgGGGGGGGGGGgk.', '..kgGGGGGGGGgk..',
             '...kggGGGGggk...', '....kkkkkkkk....', '....kyk..kyk....',
             '...kyyk..kyyk...', '...kkkk..kkkk...'],
}


def sprite(lines, lift):
    """16x32 values, standing on the bottom row, `lift` pixels higher."""
    rows = [[UNIT.get(c, 0) for c in line[:16].ljust(16, '.')]
            for line in lines]
    empty = [0] * 16
    top = 32 - len(rows) - lift
    return [empty] * top + rows + [empty] * lift


def sprites(design):
    """[front, back, front again, back again]: the second pair bobs up."""
    return [sprite(design[v], lift) for lift in (0, 1)
            for v in ('front', 'back')]


# ---- portraits: shapes on a canvas of the game portrait's own size

FACE = {'k': (24, 24, 24), 'w': (248, 248, 240), 'o': (240, 144, 32),
        'n': (184, 88, 24), 'y': (248, 224, 48), 'b': (56, 112, 208),
        'g': (32, 112, 56), 'G': (72, 184, 72), 'l': (152, 232, 96),
        's': (176, 184, 192)}


def _canvas(w, h):
    return [[None] * w for _ in range(h)]


def _box(c, x0, y0, x1, y1, col, edge='k', r=4):
    """A rounded rectangle with a one pixel outline."""
    def inside(x, y, a, b, d, e, rad):
        if not (a <= x < d and b <= y < e):
            return False
        dx = max(a + rad - x - 0.5, x + 0.5 - (d - rad), 0)
        dy = max(b + rad - y - 0.5, y + 0.5 - (e - rad), 0)
        return dx * dx + dy * dy <= rad * rad
    for y in range(len(c)):
        for x in range(len(c[0])):
            if inside(x, y, x0, y0, x1, y1, r):
                c[y][x] = col if inside(x, y, x0 + 1, y0 + 1, x1 - 1, y1 - 1,
                                        max(r - 1, 0)) else edge


def bip_face(w, h):
    c, m = _canvas(w, h), w // 2
    _box(c, m - 2, h - 80, m + 2, h - 66, 's', r=0)
    _box(c, m - 5, h - 86, m + 5, h - 76, 'y', r=5)
    _box(c, m - 26, h - 68, m + 26, h - 20, 'o', r=10)
    _box(c, m - 20, h - 61, m + 20, h - 27, 'w', r=8)
    for side in (-1, 1):
        x = m + side * 9
        _box(c, x - 5, h - 54, x + 5, h - 42, 'k', r=4)
        _box(c, x - 2, h - 52, x + 2, h - 47, 'b', 'b', r=1)
    _box(c, m - 9, h - 37, m + 9, h - 31, 'n', r=3)
    _box(c, m - 18, h - 20, m + 18, h + 6, 'o', r=8)
    _box(c, m - 9, h - 14, m + 9, h + 4, 'w', r=5)
    _box(c, m - 3, h - 10, m + 3, h - 4, 'y', r=3)
    return c


def na_face(w, h):
    c, m = _canvas(w, h), w // 2
    for side in (-1, 1):
        x = m + side * 14
        _box(c, x - 2, h - 62, x + 2, h - 46, 'g', r=1)
        _box(c, x - 8 + side * 4, h - 76, x + 8 + side * 4, h - 60, 'l', 'g',
             r=8)
    _box(c, m - 28, h - 52, m + 28, h + 8, 'G', r=24)
    for side in (-1, 1):
        x = m + side * 12
        _box(c, x - 9, h - 40, x + 9, h - 20, 'w', r=9)
        _box(c, x - 4, h - 36, x + 4, h - 25, 'k', r=4)
        _box(c, x - 2, h - 35, x + 1, h - 32, 'w', 'w', r=1)
    _box(c, m - 5, h - 20, m + 5, h - 13, 'y', r=3)
    _box(c, m - 14, h - 9, m + 14, h + 8, 'w', 'g', r=8)
    return c


# ---- the map picture: 512x512, on the grid of ffta/field/picmap.py

GARDEN = [None,                                                  # 0 empty
          (88, 160, 72), (104, 176, 80), (64, 128, 56),          # 1-3 grass
          (200, 176, 128), (176, 152, 104),                      # 4-5 path
          (128, 88, 48), (88, 56, 32),                           # 6-7 wood
          (232, 216, 184), (192, 168, 136),                      # 8-9 wall
          (232, 128, 40), (176, 80, 32),                         # 10-11 roof
          (40, 96, 48), (64, 144, 64),                           # 12-13 leaves
          (248, 232, 88), (232, 96, 120), (248, 248, 248),       # 14-16
          (32, 32, 32), (88, 144, 208)]                          # 17-18
AREA = (3, 3, 12, 12)


def garden():
    """512x512 colour numbers into GARDEN."""
    c = [[0] * 512 for _ in range(512)]

    def put(x, y, v):
        if 0 <= x < 512 and 0 <= y < 512:
            c[y][x] = v

    def diamond(tx, ty, fill, edge):
        cx, cy = 256 + 16 * (tx - ty), 244 + 8 * (tx + ty)
        for dy in range(-8, 8):
            half = 16 - 2 * abs(dy + 0.5)
            for dx in range(int(-half), int(half)):
                noise = (dx * 7 + dy * 13 + tx * 5 + ty * 3) % 11
                colour = fill[0] if noise else fill[1]
                if dy >= 0 and abs(dx + 0.5) + 2 * abs(dy + 0.5) > 14:
                    colour = edge
                put(cx + dx, cy + dy, colour)

    def side(x, y, w, depth, colour, shade):
        """The earth under the two front edges of the ground."""
        for dx in range(w):
            for d in range(depth):
                put(x + dx, y + dx // 2 + d, colour if d > 2 else shade)

    for ty in range(1, 15):
        for tx in range(1, 15):
            path = tx in (7, 8) or (ty == 9 and 3 <= tx <= 12)
            diamond(tx, ty, (4, 5) if path else
                    ((1, 3) if (tx + ty) % 2 else (2, 3)), 5 if path else 3)
    for k in range(1, 15):              # front edges
        x, y = 256 + 16 * (k - 14) - 16, 244 + 8 * (k + 14)
        side(x, y, 16, 20, 6, 7)
        x, y = 256 + 16 * (14 - k), 244 + 8 * (14 + k) + 8
        for dx in range(16):
            for d in range(20):
                put(x + dx, y - dx // 2 + d, 7)

    def box(x0, y0, x1, y1, colour):
        for y in range(y0, y1):
            for x in range(x0, x1):
                put(x, y, colour)

    # a fence along the two back edges
    for k in range(1, 15):
        for tx, ty in ((k, 1), (1, k)):
            x, y = 256 + 16 * (tx - ty), 244 + 8 * (tx + ty) - 8
            box(x - 2, y - 14, x + 2, y + 2, 6)
            box(x - 2, y - 16, x + 2, y - 14, 17)
    # the workshop, behind the fence on the left
    box(150, 250, 214, 296, 8)
    box(194, 250, 214, 296, 9)
    for row in range(30):               # roof
        box(142 + row, 250 - row, 222 - row, 251 - row,
            10 if row % 6 else 11)
    box(170, 266, 188, 296, 6)
    box(172, 268, 186, 296, 7)
    box(182, 282, 184, 284, 14)
    box(196, 262, 208, 274, 18)
    box(201, 262, 203, 274, 16)
    # a tree on the right
    box(344, 262, 354, 298, 6)
    box(350, 262, 354, 298, 7)
    for cx, cy, rad in ((348, 238, 26), (330, 256, 18), (368, 254, 20),
                        (350, 218, 18)):
        for y in range(cy - rad, cy + rad):
            for x in range(cx - rad, cx + rad):
                if (x - cx) ** 2 + (y - cy) ** 2 < rad * rad:
                    put(x, y, 13 if (x - cx) + 2 * (y - cy) < 0
                        and (x * 3 + y * 5) % 7 else 12)
    # flowers on the grass
    for tx, ty, colour in ((4, 3, 14), (11, 4, 15), (3, 11, 16), (12, 12, 14),
                           (5, 12, 15), (10, 11, 14), (3, 5, 15), (12, 6, 16)):
        x, y = 256 + 16 * (tx - ty), 244 + 8 * (tx + ty)
        for ox, oy in ((-6, -1), (3, 2), (6, -3)):
            box(x + ox, y + oy, x + ox + 2, y + oy + 2, colour)
            put(x + ox, y + oy + 2, 12)
    return c
