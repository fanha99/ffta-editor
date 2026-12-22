"""Effects of a Stage (ffta/scene/stage.py), for ffta/ui/stageview.py: the
colour changes of `actor_palette` and the window of `mission_banner`.

    tinted(stage, actor, image)     an actor's sprite piece as it is coloured now
    banner(screen, stage)           the banner on the 240x160 picture

Both read what the scene has run (`stage.seen`) and `stage.frame`.

`actor_palette actor from to frames` (func_0812682C) goes from the colours at
`from` percent to those at `to`: 0 black, 100 as they are, 200 white.
`actor_palette_set actor 1 delay` takes OBJ palette 15.  `mission_banner kind`
(func_0812803C) is two backgrounds, unfolded and faded over about 170 frames.
"""
import functools
from array import array

from PySide6.QtGui import QImage

from ffta.scene import boxtext, cards

# ---- the banner's data --------------------------------------------------------
FIRST = 0xE0                    # the tile number the banner's tiles start at
ICON = {0: 6, 1: 15}            # with no mission taken, as in a preview

# the window's tilemap, rows 6..13 from column 5: tile - 0xE0, 'h' and 'v' flips
_TITLE = {0: (('25 26 27 28 29 2a 2b 2c 2d 2e 2f 30 31 32'.split(), 8),
              ('33 34 35 36 37 38 39 3a 3b 3c 3d 3e 3f 40'.split(), 8)),
          1: (('08 09 0a 0b 0c 0d 0e 0f 10 11 12 13 14 15 16'.split(), 7),
              ('17 18 19 1a 1b 1c 1d 1e 1f 20 21 22 23 24'.split(), 8))}
_SWOOSH = ('41 42 43 44 45 46 47 48 49 4a 4b 4c'.split(),
           '4d 4e 4f 50 51 52'.split())

# frames after the instruction -> how opaque (of 16) each third row is, from
# screen row 54 to 105; read off the game's screen
_SHAPE = (
    (6, (0,) * 18),
    (14, (5, 7, 7, 9, 7, 5, 5, 10, 14, 14, 9, 7, 3, 3, 5, 4, 3, 0)),
    (20, (4, 6, 6, 9, 4, 6, 9, 13, 15, 15, 13, 11, 5, 3, 3, 3, 3, 1)),
    (26, (2, 2, 2, 4, 6, 8, 10, 12, 15, 15, 15, 12, 11, 7, 4, 2, 0, 0)),
    (32, (1, 4, 6, 9, 10, 12, 14, 16, 16, 16, 16, 14, 12, 9, 7, 4, 2, 0)),
    (38, (5, 8, 10, 13, 14, 16, 16, 16, 16, 16, 16, 16, 16, 14, 12, 9, 8, 4)),
    (44, (10, 12, 14, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 14, 12,
          10)),
    (50, (16,) * 18),
    (136, (16,) * 18),
    (142, (1, 3, 6, 8, 11, 14, 16, 16, 16, 16, 16, 16, 16, 14, 12, 9, 7, 4)),
    (150, (0, 0, 0, 3, 6, 7, 10, 12, 15, 16, 15, 13, 10, 8, 5, 2, 0, 0)),
    (158, (0, 0, 0, 1, 2, 0, 5, 10, 14, 15, 12, 8, 5, 1, 0, 0, 0, 0)),
    (164, (0, 0, 0, 0, 0, 0, 0, 0, 12, 14, 8, 2, 0, 0, 0, 0, 0, 0)),
    (170, (0,) * 18),
)
SHAPE_TOP = 54
NAME_IN, NAME_OUT, NAME_FADE = 54, 108, 13      # frames after the instruction
# the blue one starts 3 frames later and leaves 19 frames later
LATE, STAYS = {0: 0, 1: 3}, {0: 0, 1: 19}


def _colours(data, name):
    return [(v & 31) << 19 | (v >> 5 & 31) << 11 | (v >> 10 & 31) << 3
            for v in data.palette(name)]


def _cells(kind):
    """[(column, row, tile - 0xE0, hflip, vflip)]"""
    rows = [
        '00 01h ' + '02 ' * 16 + '01 00h',
        '03 04 ' + '05 ' * 16 + '04h 03h',
    ]
    cells = []

    def put(column, row, word):
        cells.append((column, row, int(word.rstrip('hv'), 16), 'h' in word,
                      'v' in word))

    for r, line in enumerate(rows):
        for c, word in enumerate(line.split()):
            put(5 + c, 6 + r, word)
    for r, (words, start) in enumerate(_TITLE[kind]):
        row = 8 + r
        put(6, row, ('06', '07')[r])
        for c in range(7, 23):
            put(c, row, words[c - start] if 0 <= c - start < len(words)
                else '05')
        put(23, row, ('06h', '07h')[r])
    for row, left, swoosh in ((10, '07v', ()), (11, '06v', _SWOOSH[0]),
                              (12, '04v', _SWOOSH[1])):
        put(6, row, left)
        put(23, row, left + 'h')
        for c in range(7, 23):
            put(c, row, swoosh[c - 11] if 0 <= c - 11 < len(swoosh) else '05')
    put(5, 12, '03v')
    put(24, 12, '03vh')
    for c, word in [(5, '00v'), (6, '01vh'), *((c, '02v') for c in range(7, 23)),
                    (23, '01v'), (24, '00vh')]:
        put(c, 13, word)
    return cells


def _draw(pixels, column, row, data, palette, hflip=False, vflip=False):
    """One 4bpp tile into a 240x160 list of pixels."""
    for y in range(8):
        for x in range(8):
            v = data[y * 4 + x // 2] >> 4 * (x & 1) & 15
            if v:
                px = column * 8 + (7 - x if hflip else x)
                py = row * 8 + (7 - y if vflip else y)
                pixels[py * 240 + px] = 0xFF000000 | palette[v]


@functools.lru_cache(maxsize=8)
def _window(data, kind):
    tiles = data.tiles('banner')
    palette = _colours(data, 'banner%d' % kind)
    pixels = array('I', [0]) * (240 * 160)
    for column, row, tile, hflip, vflip in _cells(kind):
        _draw(pixels, column, row, tiles[tile * 32:tile * 32 + 32], palette,
              hflip, vflip)
    return pixels


def _name_data(stage, kind):
    """The text under the title: the clan met, or the mission (none here)."""
    if kind == 0 and stage.battle is not None:
        return stage.data.offer_name(stage.data.battle(stage.battle)['offer'])
    return stage.data.mission_name()


def _name(stage, kind):
    """The icon and the name, a 240x160 list of pixels."""
    data = stage.data
    pixels = array('I', [0]) * (240 * 160)
    icon = data.tiles('icon%d' % ICON[kind])
    colours = _colours(data, 'icon')
    for n in range(4):
        _draw(pixels, 8 + n % 2, 10 + n // 2, icon[n * 32:n * 32 + 32],
              colours)
    colours = _colours(data, 'banner%d' % kind)
    page = boxtext.layout(data, _name_data(stage, kind))[0]
    for x, glyph in page.lines[0]:
        for y, values in enumerate(data.glyph(glyph)):
            for dx, v in enumerate(values):
                if v and 88 + x + dx < 240:
                    pixels[(80 + y) * 240 + 88 + x + dx] = 0xFF000000 \
                        | colours[v]
    return pixels


def _shape(k):
    """Opacity of 16 for each screen row, k frames after the instruction."""
    out = [0] * 160
    for (a, low), (b, high) in zip(_SHAPE, _SHAPE[1:]):
        if a <= k < b:
            found = [(x * (b - k) + y * (k - a)) / (b - a)
                     for x, y in zip(low, high)]
            for y in range(48, 112):
                at = min(max((y - SHAPE_TOP) / 3, 0), len(found) - 1)
                i = int(at)
                j = min(i + 1, len(found) - 1)
                out[y] = round(found[i] + (found[j] - found[i]) * (at - i))
            break
    return out


def _blend(screen, pixels, alpha):
    """Mix `pixels` into `screen`; `alpha` of 16 for each row."""
    for y in range(160):
        a = alpha[y]
        if not a:
            continue
        for x in range(240):
            top = pixels[y * 240 + x]
            if not top:
                continue
            under = screen.pixel(x, y)
            out = 0xFF000000
            for s in (0, 8, 16):
                c = under >> s & 255
                out |= (c + ((top >> s & 255) - c) * a // 16 & 0xF8) << s
            screen.setPixel(x, y, out)


def card_shown(stage):
    """Sixteenths of the `picture` card on screen now, or None."""
    if stage.card is None:
        return None
    begin, _, times = stage.card
    return cards.eva(stage.frame - begin, *times)


def card(screen, stage, eva):
    """Blend the card over `screen`, as BG3 over all of it: `eva` sixteenths
    of the card and the rest of what is under, 5 bits each."""
    found = stage.data.ending_card(stage.card[1])
    if not eva or found is None:
        return
    rows, palette = found
    for y, row in enumerate(rows):
        for x, number in enumerate(row):
            if not number:
                continue
            under, out = screen.pixel(x, y), 0xFF000000
            for s, over in zip((16, 8, 0), palette[number]):
                c = min(31, ((over >> 3) * eva
                             + (under >> s + 3 & 31) * (16 - eva)) >> 4)
                out |= (c << 3) << s
            screen.setPixel(x, y, out)


def _last(stage, *names):
    """[(frame, name, operands)] of the instructions of `names` since the map
    was loaded, newest first."""
    out = []
    for line in reversed(stage.seen):
        if line[2] == 'setmap':
            break
        if line[2] in names:
            out.append((line[0], line[2], line[3]))
    return out


def banner(screen, stage):
    """Paint the banner, if one is showing, on `screen`."""
    found = _last(stage, 'mission_banner')
    if not found:
        return screen
    frame, _, args = found[0]
    kind = args[0]
    if kind not in ICON:
        return screen
    k = stage.frame - frame - LATE[kind]
    if k > 100:                             # held, then on its way out
        k = max(100, stage.frame - frame - STAYS[kind])
    if not _SHAPE[0][0] < k < _SHAPE[-1][0]:
        return screen
    _blend(screen, _window(stage.data, kind), _shape(k))
    a = min(16 * (k - NAME_IN) // NAME_FADE,
            16 * (NAME_OUT + NAME_FADE - k) // NAME_FADE, 16)
    if a > 0:
        _blend(screen, _name(stage, kind), [a] * 160)
    return screen


# ---- actor colours -------------------------------------------------------------
def tint(stage, actor):
    """(from, to, step, steps) of the actor's colours now, or None.  `from`
    and `to` are percentages, or 'stone'."""
    for frame, name, args in _last(stage, 'actor_palette',
                                   'actor_palette_set', 'reset_palette'):
        if stage.find(args[0]) is not actor or frame < actor.since:
            continue
        if name == 'reset_palette':
            return None
        k = stage.frame - frame - 1
        if name == 'actor_palette':
            steps = max(args[3], 1)
            return args[1], args[2], min(max(k, 0), steps), steps
        if args[1] == 1 and k >= args[2]:
            return 'stone', 'stone', 1, 1
        return None
    return None


def _scaled(c, percent):
    """A 5-bit channel at `percent` of its colour."""
    if percent == 200:
        return 31
    return min(31, c * percent // 100)


def _between(a, b, k, n):
    """`k` of `n` steps from `a` to `b`, to the nearest, halves toward `a`."""
    step = (abs(b - a) * k * 2 + n - 1) // (2 * n)
    return a + step if b >= a else a - step


def tinted(stage, actor, image):
    """`image`, one of the actor's sprite pieces (or its shadow), in the
    colours the actor has on this frame."""
    how = tint(stage, actor)
    if how is None:
        return image
    start, end, k, steps = how
    if start == 'stone':
        return _stone(stage.data, image)
    if start == end == 100:
        return image
    table = bytearray(256)
    for value in range(256):
        c = value >> 3
        a, b = _scaled(c, start), _scaled(c, end)
        table[value] = _between(a, b, k, steps) << 3
    out = image.convertToFormat(QImage.Format_ARGB32)
    data = bytearray(bytes(out.constBits()))
    alpha = data[3::4]
    data = data.translate(bytes(table))
    data[3::4] = alpha
    return QImage(bytes(data), out.width(), out.height(), out.bytesPerLine(),
                  QImage.Format_ARGB32).copy()


def _stone(data, image):
    """Each colour replaced by one of palette 15 as light as it is (the game
    swaps the palette by index, which a finished picture no longer has)."""
    greys = sorted((c for c in _colours(data, 'stone')[1:]),
                   key=lambda c: (c >> 16) + (c >> 8 & 255) + (c & 255))
    out = image.convertToFormat(QImage.Format_ARGB32)
    for y in range(out.height()):
        for x in range(out.width()):
            p = out.pixel(x, y)
            if p >> 24:
                light = (p >> 16 & 255) + (p >> 8 & 255) + (p & 255)
                out.setPixel(x, y, 0xFF000000
                             | greys[min(light * len(greys) // 745,
                                         len(greys) - 1)])
    return out


# ---- weather, shake, see-through actors ---------------------------------------
RAIN, SNOW = 1, 2
DROPS = {RAIN: 14, SNOW: 24}        # how many, as seen on screen


def weather(screen, stage):
    """Rain or snow over the 240x160 picture.  What falls and where is ours:
    only its look is the game's."""
    found = _last(stage, 'weather')
    if not found:
        return screen
    frame, _, args = found[0]
    kind = args[0]
    if kind not in DROPS:
        return screen
    age = stage.frame - frame
    for i in range(DROPS[kind]):
        seed = i * 2654435761 & 0xFFFFFFFF      # spreads the drops
        if kind == RAIN:
            y = ((seed >> 8) + age * 5) % 180 - 10
            x = ((seed >> 20) - age * 2) % 250 - 5
            dots = [(x - k // 2, y + k) for k in range(8)]
        else:
            y = ((seed >> 8) + age // (2 + (seed & 1))) % 170 - 5
            x = ((seed >> 20) + (age // 16 + i) % 3) % 244 - 2
            dots = [(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)]
        for px, py in dots:
            if 0 <= px < screen.width() and 0 <= py < screen.height():
                screen.setPixel(px, py, 0xFFE8F0F8)
    return screen


def shake(stage):
    """(dx, dy) to add to the camera: `shake axis size period jitter` moves it
    to -size and +size by turns every `period` frames (func_0801DE88); the
    random jitter is left out."""
    offset = [0, 0]
    for frame, name, args in reversed(_last(stage, 'shake', 'shake_off')):
        if name == 'shake_off':
            offset = [0, 0]
            continue
        axes, size, period = args[0], args[1], max(args[2], 1)
        turns = (stage.frame - frame) // period
        value = 0 if not turns else -size if turns % 2 else size
        for axis in (0, 1):
            if axes >> axis & 1:
                offset[axis] = value
    return tuple(offset)


def opacity(stage, actor):
    """How solid an actor is, 0..1: an `actor_blend` actor shows as the last
    `fade_alpha from to frames` has it, in sixteenths."""
    if not actor.blend:
        return 1.0
    found = _last(stage, 'fade_alpha')
    if not found:
        return 1.0
    frame, _, args = found[0]
    start, end, frames = args[0], args[1], max(args[2], 1)
    k = min(stage.frame - frame, frames)
    return (start + (end - start) * k / frames) / 16
