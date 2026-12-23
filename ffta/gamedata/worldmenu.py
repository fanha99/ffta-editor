"""The world map's list menus, drawn from exported files only: the foot menu
(START, 08043468), its System menu (0804393C) and the Area List (0803D550).

    state['menu'] = {'kind': 'foot', 'row': 0, 'tick': 0}
    state['flags'] = {0x303}            # story flags that add items
    world.draw(state)                   # a worldview.World

What they read: world/menus.tsv (the items), world/titles.tsv and
world/titles/ (the titles), names/ui.tsv and units.tsv, font/, the frame
tiles and obj_small of screens/worldmap.  Window places and sizes are the
game's code, ported here.  docs/formats/graphics.md ("World map menus").
"""
import csv

from ffta.gamedata import names
from ffta.gfx.screens_gba import tile
from ffta.scene import boxtext

# (x, y, width in tiles, title of world/titles.tsv)
WINDOWS = {'foot': (11, 3, 9, 3), 'system': (11, 3, 8, 3),
           'list': (8, 2, 14, 10)}
# 08043DF4: story flags an item of the foot menu waits for, by its row
FOOT_FLAGS = {1: 0x303, 2: 0x559}
FOOT_ITEMS = ('party', 'clan', 'link', 'area list', 'system')
PLACE_NAMES = 717                   # units.tsv id of location n's name
LIST_ROWS = 6                       # rows of the Area List's window
FRAME, TEXT, PICKED, BULLET = 12, 12, 11, 13        # BG palette rows
# the hand beside the picked row: (tile of obj_small, frames), measured
POINTER = ((5, 20), (6, 9), (7, 6), (6, 5))


def items(world, state):
    """[(what, text)] of the open menu: `what` is the item's number in its
    table, or for the Area List the location."""
    kind = state['menu']['kind']
    if kind == 'list':
        units = world.texts('units')
        return [(n, units[PLACE_NAMES + n]) for n in sorted(state['places'])]
    ui = world.texts('ui')
    flags = state.get('flags', ())
    out = []
    for r in world.table('menus'):
        row = int(r['row'])
        if r['menu'] != kind or (kind == 'foot' and row in FOOT_FLAGS
                                 and FOOT_FLAGS[row] not in flags):
            continue
        out.append((row, ui[int(r['ui'])]))
    return out


def point(world, state):
    """The state with the map following the Area List's row: the cursor on
    the place, scrolled into lines 38..124, and the place blinking."""
    rows = items(world, state)
    if state['menu']['kind'] != 'list' or not rows:
        return state
    location = rows[state['menu'].get('row', 0)][0]
    x, y = world.slots[state['places'][location][0]]
    x, y = x + 6, y + 4
    scroll = max(0, min(192, min(max(state['scroll'], y - 124), y - 38)))
    effect = state.get('effect') or ('blink', location,
                                     state['menu'].get('tick', 0))
    return dict(state, cursor=(x, y), scroll=scroll, effect=effect)


class Glyphs:
    """What boxtext.layout asks of the font."""

    def __init__(self, world):
        self.widths = {int(r['glyph'], 16): int(r['width'])
                       for r in _rows(world.at('font', 'widths.tsv'))}

    def width(self, number):
        return self.widths[number]


def _rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE))


def pointer_tile(tick):
    tick %= sum(n for _, n in POINTER)
    for number, frames in POINTER:
        if tick < frames:
            return number
        tick -= frames


def layers(world, state):
    """(panel, fill, pointer) of the open menu, each {(x, y): colour number}:
    the opaque frame, title and text; the see-through inside; the hand."""
    menu = state['menu']
    left, top, width, title = WINDOWS[menu['kind']]
    rows = items(world, state)
    picked = menu.get('row', 0)
    first = 0
    if menu['kind'] == 'list':
        height = 15 if len(rows) >= LIST_ROWS else 3 + 2 * len(rows)
        first = min(max(menu.get('first', picked - LIST_ROWS + 1), 0), picked)
        rows = rows[first:first + LIST_ROWS]
    else:
        height = 3 + 2 * len(rows)

    frame = world.sheet_tiles('worldmap/frame_tiles')
    panel, fill = {}, {}

    def put(out, data, number, column, row, palette, hflip=False, dy=0):
        pixels = tile(data, number, 4)
        for j in range(8):
            for i in range(8):
                v = pixels[j][7 - i if hflip else i]
                if v:
                    out[(left + column) * 8 + i,
                        (top + row) * 8 + j + dy] = palette * 16 + v

    # 08016344: the frame
    for row, corner, edge in ((0, 5, 6), (1, 7, 8), (height - 1, 9, 10)):
        for column in range(width):
            end = column in (0, width - 1)
            put(panel, frame, corner if end else edge, column, row, FRAME,
                column == width - 1)
    # 08016560: the inside, tile 1 of the sheet
    for row in range(2, height - 1):
        for column in range(width):
            put(fill, frame, 1, column, row, FRAME)

    for r in world.table('titles'):
        if int(r['title']) == title:
            picture = world.png('world', 'titles',
                                '%02d.png' % int(r['picture']))
            start = 8 * int(r['first'])
            for j in range(8):
                for i in range(8 * int(r['tiles'])):
                    v = picture[j][start + i]
                    if v:
                        panel[(left + 1) * 8 + i,
                              (top + 1) * 8 + j] = FRAME * 16 + v

    font, data = world.png('font', 'glyphs.png'), Glyphs(world)
    across = len(font[0]) // 16
    room = 8 * (width - 2)
    for n, (_, text) in enumerate(rows):
        row = 2 + 2 * n
        for k in range(2):                  # the dot's column
            put(panel, frame, 11 + k, 0, row + k, BULLET)
        colour = 16 * (PICKED if first + n == picked else TEXT)
        for x, glyph in boxtext.layout(data, names.encode(text))[0].lines[0]:
            gx, gy = glyph % across * 16, glyph // across * 16
            for j in range(16):
                for i in range(16):
                    v = font[gy + j][gx + i]
                    if v and x + i < room:
                        panel[(left + 1) * 8 + x + i,
                              (top + row) * 8 + j] = colour + v

    pointer = {}
    if rows:
        hand = world.sheet_tiles('worldmap/obj_small')
        put(pointer, hand, pointer_tile(menu.get('tick', 0)), 0,
            2 + 2 * (picked - first), 0, dy=5)
        pointer = {(x - 1, y): v for (x, y), v in pointer.items()}
    return panel, fill, pointer
