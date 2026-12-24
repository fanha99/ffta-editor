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
import random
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


def _shape(k, n):
    """Opacity of 16 for each screen row, k frames after the instruction."""
    out = [0] * 160
    for (a, low), (b, high) in zip(n.banner, n.banner[1:]):
        if a <= k < b:
            found = [(x * (b - k) + y * (k - a)) / (b - a)
                     for x, y in zip(low, high)]
            for y in range(48, 112):
                at = min(max((y - n.banner_top) / 3, 0), len(found) - 1)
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
    n = stage.n
    k = stage.frame - frame - n.banner_late[kind]
    if k > 100:             # held until its count ends, then on its way out
        k = max(100, k - stage.banner_out + n.banner_leave)
    if not n.banner[0][0] < k < n.banner[-1][0]:
        return screen
    _blend(screen, _window(stage.data, kind), _shape(k, n))
    fade = n.banner_name_fade
    a = min(16 * (k - n.banner_name_in) // fade,
            16 * (n.banner_name_out + fade - k) // fade, 16)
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


@functools.lru_cache(maxsize=256)
def _table(start, end, k, steps):
    """The byte of an 8-bit channel -> the byte `tinted` puts for it."""
    table = bytearray(256)
    for value in range(256):
        c = value >> 3
        a, b = _scaled(c, start), _scaled(c, end)
        table[value] = _between(a, b, k, steps) << 3
    return bytes(table)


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
    table = _table(start, end, k, steps)
    out = image.convertToFormat(QImage.Format_ARGB32)
    data = bytearray(bytes(out.constBits()))
    alpha = data[3::4]
    data = data.translate(table)
    data[3::4] = alpha
    return QImage(bytes(data), out.width(), out.height(), out.bytesPerLine(),
                  QImage.Format_ARGB32).copy()


def _stone(data, image):
    """Each colour replaced by one of palette 15 as light as it is (the game
    swaps the palette by index, which a finished picture no longer has)."""
    greys = sorted((c for c in _colours(data, 'stone')[1:]),
                   key=lambda c: (c >> 16) + (c >> 8 & 255) + (c & 255))
    out = image.convertToFormat(QImage.Format_ARGB32)
    found = {}                      # colour -> its grey
    for y in range(out.height()):
        for x in range(out.width()):
            p = out.pixel(x, y)
            if p >> 24:
                grey = found.get(p)
                if grey is None:
                    light = (p >> 16 & 255) + (p >> 8 & 255) + (p & 255)
                    grey = found[p] = 0xFF000000 | greys[
                        min(light * len(greys) // 745, len(greys) - 1)]
                out.setPixel(x, y, grey)
    return out


# ---- weather, shake, see-through actors ---------------------------------------
RAIN, SNOW = 1, 2
DROPS = 16                      # the task's entries


def _fall(state, kind, spawn, n, rand):
    """One frame of the game's rain (func_080BCB2C) or snow (func_080BCC70):
    x, y, dx, dy in 1/256 pixel."""
    drops = state['drops']
    for d in drops:
        if kind == RAIN:
            d[0] += d[2]
            d[1] += d[3]
            d[2] -= n.rain_slow
            d[3] += n.rain_fall
        else:
            d[2] += -n.snow_swing if state['left'] else n.snow_swing
            if state['left'] and d[2] <= -n.snow_most:
                state['left'] = False
            elif not state['left'] and d[2] >= n.snow_most:
                state['left'] = True
            d[3] += n.snow_fall
            d[0] += d[2]
            d[1] += d[3]
    if kind == RAIN:
        drops[:] = [d for d in drops
                    if d[0] >= 0 and d[1] >> 8 <= n.rain_bottom]
    else:
        drops[:] = [d for d in drops
                    if -n.snow_edge <= d[0] >> 8 <= 239 + n.snow_edge
                    and d[1] >> 8 <= n.snow_bottom]
    if not spawn:
        return
    if state['wait'] > 0:
        state['wait'] -= 1
        return
    state['wait'] = n.rain_every if kind == RAIN else n.snow_every
    if len(drops) >= DROPS:
        return
    # the places are the game's generator's; ours are another's
    if kind == RAIN:
        drops.append([rand.randrange(n.rain_across) << 8, 0,
                      -(rand.randrange(n.rain_dx_range) + n.rain_dx),
                      rand.randrange(n.rain_dy_range) + n.rain_dy])
    else:
        drops.append([rand.randrange(n.snow_across) << 8, 0,
                      n.snow_dx - rand.randrange(n.snow_dx_range),
                      n.snow_dy - rand.randrange(n.snow_dy_range)])


def _sky(stage):
    """(kind, drops) falling now; the task of 0x080BCDF8 run frame by frame
    from the first `weather`, carried on from the last picture drawn."""
    asked = [(frame, args[0])
             for frame, _, args in reversed(_last(stage, 'weather'))]
    if not asked:
        return 0, ()
    state = getattr(stage, 'falling', None)
    if state is None or state['frame'] > stage.frame:
        state = stage.falling = {
            'frame': asked[0][0], 'kind': 0, 'drops': [], 'wait': 0,
            'left': False, 'rand': random.Random(1)}
    while state['frame'] < stage.frame:
        state['frame'] += 1
        want = next((k for f, k in reversed(asked) if f < state['frame']), 0)
        kind = state['kind']
        if not kind:
            if want in (RAIN, SNOW):
                state['kind'] = want
            continue
        _fall(state, kind, kind == want, stage.n, state['rand'])
        if kind != want and not state['drops']:
            state.update(kind=0, wait=0)
    return state['kind'], state['drops']


def weather(screen, stage):
    """Rain or snow over the 240x160 picture: an 8x8 object a drop, its
    corner 4 pixels up and left of the drop (table 0x08394650)."""
    kind, drops = _sky(stage)
    if not drops:
        return screen
    tile = stage.data.weather_tiles()[kind - RAIN]
    colours = _colours(stage.data, 'cursor')
    for d in drops:
        left, top = (d[0] >> 8) - 4, (d[1] >> 8) - 4
        for y in range(8):
            for x in range(8):
                if (tile[y][x] and 0 <= left + x < screen.width()
                        and 0 <= top + y < screen.height()):
                    screen.setPixel(left + x, top + y,
                                    0xFF000000 | colours[tile[y][x]])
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
