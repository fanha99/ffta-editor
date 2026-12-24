#!/usr/bin/env python3
"""The dialogue box of a Stage (ffta/scene/stage.py), painted on the picture
ffta/ui/stageview.py draws: `message`, `message_centered`, `notice`.

    paint(screen, stage)

The box is window tiles on a background, its text a background over it, the
portrait sprites over both.  Its size comes from the whole message: the widest
line in tiles, plus 8 with a portrait (27 at most), and six rows of tiles or
two a line.  Read in func_08125A5C, func_0801174C, func_08011CD0,
func_08011D9C and func_080120F0.

Not drawn: letters appearing one by one, the box opening, the arrow bobbing,
`@g` icons.
"""
from PySide6.QtGui import QColor, QImage, QPainter

from ffta.gfx import portraits
from ffta.scene import boxtext

LINE = 15                       # pixels from a line to the next in a box
BLACK, WHITE = 0xFF000000, 0xFFFFFFFF


# ---- where it goes -----------------------------------------------------------
def corner_of(stage):
    """(x, y): 0 left or top, 1 the middle, 2 right or bottom."""
    _, speaker, corner = stage.message
    x, y = corner & 7, (corner >> 3) & 7
    actor = stage.find(speaker)
    if x >= 3 and y >= 3 and actor is not None:
        x, y = {0: (2, 0), 1: (2, 2), 2: (0, 2), 3: (0, 0)}[actor.facing & 3]
    return (x if x < 3 else 0), (y if y < 3 else 0)


def face_of(stage):
    """(portrait, palette entry) of the speaker, or None.  A speaker of 128
    and up is unit `speaker - 128` of the encounter."""
    speaker = stage.message[1]
    actor = stage.find(speaker)
    job = actor.job if actor is not None else None
    if job is None:
        job = stage.unit_job(speaker)
    if portraits.CHAR_FIRST <= speaker <= portraits.CHAR_LAST:
        return stage.data.character(speaker)
    if job is None:
        return None
    record = stage.data.job(job)
    # the enemy's colours, as stageview draws a job's sprite
    return record['portrait'], record['portrait_palette']


# ---- painting ----------------------------------------------------------------
def _colour(value):
    r, g, b = (value & 31, value >> 5 & 31, value >> 10 & 31)
    return 0xFF000000 | (r << 3 | r >> 2) << 16 | (g << 3 | g >> 2) << 8 \
        | (b << 3 | b >> 2)


def _palette(data, name):
    return [_colour(v) for v in data.palette(name)]


def _set(screen, x, y, colour):
    if 0 <= x < screen.width() and 0 <= y < screen.height():
        screen.setPixel(x, y, colour)


def _tile(screen, tiles, number, palette, x, y, hflip=False, vflip=False):
    for row in range(8):
        for column in range(8):
            v = tiles[number * 32 + row * 4 + column // 2] >> 4 * (column & 1)
            if v & 15:
                _set(screen, x + (7 - column if hflip else column),
                     y + (7 - row if vflip else row), palette[v & 15])


def _cell(k, r, rows):
    """(tile, vflip) of the box's cell `k` columns from a rounded end's outer
    edge (k = 0), in row `r`.  The tiles are those of a right end."""
    flip = r >= rows - 4
    q = rows - 1 - r if flip else r
    if q < 4:
        end = ({2: 0x16}, {1: 0x19, 2: 0x18, 3: 0x17},
               {0: 0x1B, 1: 0x1A}, {0: 0x1C})[q]
        if k in end:
            return end[k], flip
        if q < 2 and k < (2, 1)[q]:
            return None, False
    if r == 0 or r == rows - 1:
        return 0x15, flip
    return 0x04, False


def _box(screen, data, column, row, cells, rows, left_round, right_round):
    tiles, palette = data.tiles('window'), _palette(data, 'box')
    for c in range(cells):
        for r in range(rows):
            x, y = (column + c) * 8, (row + r) * 8
            if right_round and cells - 1 - c <= 3:
                number, vflip = _cell(cells - 1 - c, r, rows)
                hflip = False
            elif left_round and c <= 3:
                number, vflip = _cell(c, r, rows)
                hflip = True
            else:
                number, vflip = _cell(99, r, rows)
                hflip = False
            if number is not None:
                _tile(screen, tiles, number, palette, x, y, hflip, vflip)


def _notice(screen, data, column, row, cells, rows):
    tiles, palette = data.tiles('window'), _palette(data, 'box')
    for c in range(cells):
        for r in range(rows):
            across = 0 if c == 0 else 2 if c == cells - 1 else 1
            down = 0 if r == 0 else 2 if r == rows - 1 else 1
            number = ((0x0D, 0x13, 0x0E), (0x11, 0x03, 0x12),
                      (0x0F, 0x14, 0x10))[down][across]
            if r == 0 and 1 <= c <= 4:
                number = 0x49 + c               # the NOTICE label
            _tile(screen, tiles, number, palette,
                  (column + c) * 8, (row + r) * 8)


def _text(screen, data, page, x, y, colours, pitch=16):
    """`colours` for the font's levels 1..3."""
    for line, glyphs in enumerate(page.lines):
        for at, glyph in glyphs:
            for dy, values in enumerate(data.glyph(glyph)):
                for dx, v in enumerate(values):
                    if v:
                        _set(screen, x + at + dx, y + pitch * line + dy,
                             colours[v - 1])


def _portrait(screen, data, face, window_y, right):
    number, entry = face
    rows, x0, y0 = data.portrait(number)
    colours = data.portrait_colours(entry)
    for dy, values in enumerate(rows):
        for dx, v in enumerate(values):
            if v and v < len(colours):
                x = 240 + x0 + dx if right else -(x0 + dx) - 1
                _set(screen, x, window_y + y0 + dy,
                     QColor(*colours[v]).rgba())


_kept = [None, None, None]      # data, what the box depends on, its picture


def paint(screen, stage):
    """Paint the box of `stage.message`, if it has one, on `screen` (240x160,
    a 32-bit QImage).  It is drawn once and kept while it stays the same."""
    if not stage.message or stage.event is None:
        return screen
    key = (stage.message, stage.event, stage.page, corner_of(stage),
           face_of(stage))
    if _kept[0] is not stage.data or _kept[1] != key:
        box = QImage(240, 160, QImage.Format_ARGB32)
        box.fill(0)
        _kept[:] = stage.data, key, _drawn(box, stage)
    painter = QPainter(screen)
    painter.drawImage(0, 0, _kept[2])
    painter.end()
    return screen


def _drawn(screen, stage):
    """The box of `stage.message` drawn on `screen`."""
    data = stage.data
    kind = boxtext.source(data, stage.message, stage.event)[3]
    pages = boxtext.pages(data, stage.message, stage.event)
    if not pages:
        return screen
    page = pages[min(stage.page, len(pages) - 1)]
    tiles = (max(w for p in pages for w in p.widths) + 7) // 8
    lines = max(len(p.lines) for p in pages)
    if kind == 'centred':
        height = max(6, 2 * lines)
        x, y = (30 - tiles) // 2 * 8, (20 - height) // 2 * 8
        _text(screen, data, page, x, y, (BLACK, BLACK, WHITE))
        return screen
    box = _palette(data, 'box')
    ink = (box[4], box[5], box[6])
    if kind == 'notice':
        height = max(4, 2 * lines)
        _notice(screen, data, 2, 2, 26, height + 2)
        _text(screen, data, page, 24, 24, ink)
        _cursor(screen, data, page, 24, 24)
        return screen
    across, down = corner_of(stage)
    face = face_of(stage)
    height = max(6, 2 * lines)
    rows = height + 2
    # the portrait's side widens the box: 2 tiles for being on the right
    # (func_080132B8, called with no portrait too), 6 more with a portrait
    width = tiles + (2 if across == 2 else 0)
    if face:
        width = min(tiles + 8, 27)
    row = (1, (20 - rows) // 2, 20 - rows)[down]
    column = (0, (30 - width - 2) // 2, 30 - width - 2)[across]
    cells = 30 - column if across == 2 else width + 3
    _box(screen, data, column, row, cells, rows,
         left_round=across != 0, right_round=across != 2)
    text_column = column + (8 if face and across == 0 else 3)
    x, y = text_column * 8, (row + 1) * 8 + 1
    _text(screen, data, page, x, y, ink, LINE)
    _cursor(screen, data, page, x, y, LINE)
    if face:
        _portrait(screen, data, face, row * 8 + 56, across == 2)
    if page.arrow and not page.dots:
        _arrow(screen, data, column * 8 + (width + 2) * 4 - 4,
               (row + height - 1) * 8 + 10)
    return screen


def _arrow(screen, data, x, y):
    tiles, palette = data.tiles('pointer'), _palette(data, 'arrow')
    _tile(screen, tiles, 2, palette, x, y)
    _tile(screen, tiles, 3, palette, x, y + 8)


def _cursor(screen, data, page, x, y, pitch=16):
    """The cursor of a choice, on the second answer."""
    if page.dots:
        at, line = page.dots[-1]
        _tile(screen, data.tiles('pointer'), 6, _palette(data, 'cursor'),
              x + at + 1, y + pitch * line + 4)
