"""The world map's list menus, drawn from exported files only: the foot menu
(START, 08043468), its System menu (0804393C), the Area List (0803D550) and
a place's Info window (R, 0803BAE8).

    state['menu'] = {'kind': 'foot', 'row': 0, 'tick': 0}
    state['flags'] = {0x303}            # story flags that add items
    world.draw(state)                   # a worldview.World

For 'info' the menu also names the 'place' (a location) and may give 'hand',
the hand's swing 0..8.

What they read: world/menus.tsv (the items), world/titles.tsv and
world/titles/ (the titles), names/ui.tsv and units.tsv, font/, the frame
tiles and obj_small of screens/worldmap.  Window places and sizes are the
game's code, ported here.  docs/formats/graphics.md ("World map menus").
"""
import csv

from ffta.gamedata import names
from ffta.gfx.screens_gba import read_indexed, tile
from ffta.scene import boxtext

# (x, y, width in tiles, title of world/titles.tsv)
WINDOWS = {'foot': (11, 3, 9, 3), 'system': (11, 3, 8, 3),
           'list': (8, 2, 14, 10), 'info': (4, 2, 22, 18),
           'town': (4, 2, 22, 3), 'law': (2, 2, 27, None)}
# 'info' and 'town' (arriving at a town, or A on it) are one window
PLACE_WINDOWS = ('info', 'town')
# the town menu (0803CDAC): world/facilities.tsv column, words.tsv string,
# icon of icons/set2.png; then the Treasure Hunt's line (0803CEF8)
FACILITIES = (('pub', 2, 1), ('shop', 3, 0), ('prison', 4, 2),
              ('card keeper', 5, 4), ('monster bank', 6, 3))
TREASURE = (7, 5)
# the game draws the chest in the icons' second row of colours (BG 14), not
# the one set2.png gives it
TREASURE_ROW = 1
CARD_FLAG = 0x5A8                   # without it there is no card keeper
INFO_FILL = 10                      # BG palette row of this window's inside
ICON_COLOURS = 256                  # icon pixels: after the 256 of BG
# 08043DF4: story flags an item of the foot menu waits for, by its row
FOOT_FLAGS = {1: 0x303, 2: 0x559}
FOOT_ITEMS = ('party', 'clan', 'link', 'area list', 'system')
PLACE_NAMES = 717                   # units.tsv id of location n's name
NAME_BASE = 625                     # and of law n's
LAW_ROWS = 7                        # days the Law window lists
LAW_DAYS = 20                       # days of a calendar set
# the Law window's map entries count from BG tile 0x56; the tiles are
# screens/worldmap/banner_tiles, which starts at tile 0x52
LAW_TILE = 0x56 - 0x52
LIST_ROWS = 6                       # rows of the Area List's window
FRAME, TEXT, PICKED, BULLET = 12, 12, 11, 13        # BG palette rows
# the hand beside the picked row: (tile of obj_small, frames), measured
POINTER = ((5, 20), (6, 9), (7, 6), (6, 5))


def items(world, state):
    """[(what, text)] of the open menu: `what` is the item's number in its
    table, or for the Area List the location."""
    kind = state['menu']['kind']
    if kind == 'law':
        return [(n, law) for n, (_, law, _) in
                enumerate(law_rows(world, state['menu']))]
    if kind in PLACE_WINDOWS:
        location = state['menu']['place']
        words = {int(r['id']): r['text'] for r in _rows(world.at('world',
                                                                 'words.tsv'))}
        town = next((r for r in world.table('facilities')
                     if int(r['location']) == location), None)
        out = [((word, icon), words[word]) for name, word, icon in FACILITIES
               if town and int(town[name]) and (
                   name != 'card keeper'
                   or CARD_FLAG in state.get('flags', ()))]
        if state['places'][location][1] & 5 == 5:
            out.append((TREASURE, words[TREASURE[0]]))
        return out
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


def law_rows(world, menu):
    """The seven days of the Law window (08039424): [(row kind, law,
    recommended)].  menu['set'] is the calendar set, 'day' today 1..20,
    'first' the days scrolled."""
    days = next(r for r in _rows(world.at('laws', 'law_sets.tsv'))
                if int(r['set']) == menu.get('set', 0))
    laws = {int(r['id']): r
            for r in _rows(world.at('laws', 'law_table.tsv'))}
    first = menu.get('first', 0)
    names = world.texts('units')            # law n's name is id 625 + n
    today = menu.get('active', 1)           # days under today's mark
    out = []
    for i in range(LAW_ROWS):
        place = (first + i) % LAW_DAYS
        law = laws[int(days['day%d' % ((menu.get('day', 1) - 1 + place)
                                       % LAW_DAYS + 1)])]
        # 0803920C: 2 is a marked row; +4 and +8 shape the edge below
        kind = 2 if place < today else 0
        after = (place + 1) % LAW_DAYS < today
        if i == LAW_ROWS - 1:
            kind += 4
        elif kind <= 1 and after:
            kind += 8
        elif kind > 1 and not after:
            kind += 4
        other = laws.get(int(law['recommended']))
        named = [names[NAME_BASE + int(x['id'])] if x and int(x['id']) else ''
                 for x in (law, other)]
        out.append((kind, *named))
    return out


def law_maps(world):
    """{(map, kind, line): [map entries]} of world/lawmaps.tsv."""
    return {(r['map'], int(r['kind']), int(r['line'])):
            [int(v, 16) for v in r['tiles'].split()]
            for r in _rows(world.at('world', 'lawmaps.tsv'))}


def law_window(world, menu):
    left, top, width, _ = WINDOWS['law']
    window = Window(world, left, top, width, 3 + 2 * LAW_ROWS, frame=False)
    maps = law_maps(world)
    picked = menu.get('row', 0)
    rows = law_rows(world, menu)
    for line in range(3):
        window.strip(maps['head', 0, line], 0, line if line < 2 else 16)
    for n, (kind, law, other) in enumerate(rows):
        row, shift = 2 + 2 * n, 16 if kind & 2 else 0
        for line in range(2):
            window.strip(maps['left', kind, line], 0, row + line)
        if n == picked:
            name = 'last'
            for line in range(2):
                window.strip(maps[name, kind, line], 12, row + line)
        if n + 1 == picked:
            window.strip(maps['edge', kind, 0], 12, row + 1)
        window.text(law, 8 + shift, row, 8 + shift + 112, 5)
        if n == picked:
            window.text(other, 104 + shift, row, 104 + shift + 112, 9)
    window.hand((0, 1), left * 8 - 16 + menu.get('hand', 0),
                (top + 2 + 2 * picked) * 8 + 4)
    return window.panel, window.fill, window.pointer, []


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


class Window:
    """The pixels of one window: 'panel' is opaque, 'fill' see-through,
    'pointer' the hand; {(x, y): colour number}."""

    def __init__(self, world, left, top, width, height, fill=FRAME,
                 frame=True):
        self.world, self.left, self.top = world, left, top
        self.width, self.height = width, height
        self.panel, self.fill, self.pointer = {}, {}, {}
        self.frame = world.sheet_tiles('worldmap/frame_tiles')
        if not frame:
            return
        # 08016344: the frame
        for row, corner, edge in ((0, 5, 6), (1, 7, 8), (height - 1, 9, 10)):
            self.bar(row, corner, edge)
        # 08016560: the inside, tile 1 of the sheet
        for row in range(2, height - 1):
            for column in range(width):
                self.put(self.fill, self.frame, 1, column, row, fill)

    def put(self, out, data, number, column, row, palette, hflip=False):
        pixels = tile(data, number, 4)
        for j in range(8):
            for i in range(8):
                v = pixels[j][7 - i if hflip else i]
                if v:
                    out[(self.left + column) * 8 + i,
                        (self.top + row) * 8 + j] = palette * 16 + v

    def strip(self, entries, column, row):
        """A line of BG map entries: tile of the frame's sheet, hflip,
        vflip, palette."""
        data = self.world.sheet_tiles('worldmap/banner_tiles')
        for n, e in enumerate(entries):
            pixels = tile(data, (e & 0x3FF) + LAW_TILE, 4)
            for j in range(8):
                for i in range(8):
                    v = pixels[7 - j if e & 0x800 else j][
                        7 - i if e & 0x400 else i]
                    if v:
                        self.panel[(self.left + column + n) * 8 + i,
                                   (self.top + row) * 8 + j] = \
                            (e >> 12) * 16 + v

    def bar(self, row, end, middle):
        for column in range(self.width):
            at_end = column in (0, self.width - 1)
            self.put(self.panel, self.frame, end if at_end else middle,
                     column, row, FRAME, column == self.width - 1)

    def title(self, number):
        for r in self.world.table('titles'):
            if int(r['title']) != number:
                continue
            picture = self.world.png('world', 'titles',
                                     '%02d.png' % int(r['picture']))
            start = 8 * int(r['first'])
            for j in range(8):
                for i in range(8 * int(r['tiles'])):
                    v = picture[j][start + i]
                    if v:
                        self.panel[(self.left + 1) * 8 + i,
                                   (self.top + 1) * 8 + j] = FRAME * 16 + v

    def text(self, text, x, row, room, palette):
        """A line of the font from pixel x of the window, cut at `room`."""
        font, data = self.world.png('font', 'glyphs.png'), Glyphs(self.world)
        across = len(font[0]) // 16
        for at, glyph in boxtext.layout(data, names.encode(text))[0].lines[0]:
            gx, gy = glyph % across * 16, glyph // across * 16
            for j in range(16):
                for i in range(16):
                    v = font[gy + j][gx + i]
                    if v and at + i < room:
                        self.panel[self.left * 8 + x + at + i,
                                   (self.top + row) * 8 + j] = 16 * palette + v

    def icon(self, number, column, row, recolour=None):
        """16 x 16 of icons/set2.png, in the picture's own colours."""
        picture = self.world.png('icons', 'set2.png')
        gx, gy = number % 16 * 16, number // 16 * 16
        for j in range(16):
            for i in range(16):
                v = picture[gy + j][gx + i]
                if v & 15:
                    if recolour is not None:
                        v = 16 * recolour + (v & 15)
                    self.panel[(self.left + column) * 8 + i,
                               (self.top + row) * 8 + j] = ICON_COLOURS + v

    def hand(self, tiles, x, y):
        """obj_small tiles side by side at screen (x, y), OBJ palette 0."""
        data = self.world.sheet_tiles('worldmap/obj_small')
        for n, number in enumerate(tiles):
            pixels = tile(data, number, 4)
            for j in range(8):
                for i in range(8):
                    if pixels[j][i]:
                        self.pointer[x + 8 * n + i, y + j] = pixels[j][i]


def icon_colours(world):
    """The colours of icons/set2.png as the screen's BGR555."""
    colours = read_indexed(world.at('icons', 'set2.png'))[1]
    return [(r >> 3) | (g >> 3) << 5 | (b >> 3) << 10
            for r, g, b, *_ in colours]


def layers(world, state):
    """(panel, fill, pointer, colours) of the open menu.  The first three are
    {(x, y): colour number}: the opaque frame, title and text; the see-through
    inside; the hand.  `colours` are those numbered past the BG palettes."""
    menu = state['menu']
    kind = menu['kind']
    if kind == 'law':
        return law_window(world, menu)
    left, top, width, title = WINDOWS[kind]
    rows = items(world, state)
    picked = menu.get('row', 0)
    first = 0
    if kind in PLACE_WINDOWS:
        height = 14
    elif kind == 'list':
        height = 15 if len(rows) >= LIST_ROWS else 3 + 2 * len(rows)
        first = min(max(menu.get('first', picked - LIST_ROWS + 1), 0), picked)
        rows = rows[first:first + LIST_ROWS]
    else:
        height = 3 + 2 * len(rows)
    window = Window(world, left, top, width, height,
                    INFO_FILL if kind == 'info' else FRAME)
    window.title(title)

    if kind in PLACE_WINDOWS:
        place = world.texts('units')[PLACE_NAMES + menu['place']]
        window.text(place, 24, 2, 8 * (width - 2), TEXT)
        window.bar(4, 0x51, 0x50)
        for n, ((_, icon), text) in enumerate(rows):
            window.icon(icon, 1, 5 + 2 * n,
                        TREASURE_ROW if icon == TREASURE[1] else None)
            window.text(text, 24, 5 + 2 * n, 8 * (width - 2),
                        PICKED if n == picked else TEXT)
        if rows:
            window.hand((0, 1), left * 8 - 16 + menu.get('hand', 0),
                        (top + 5 + 2 * picked) * 8 + 4)
    else:
        for n, (_, text) in enumerate(rows):
            row = 2 + 2 * n
            for k in range(2):              # the dot's column
                window.put(window.panel, window.frame, 11 + k, 0, row + k,
                           BULLET)
            window.text(text, 8, row, 8 * (width - 1),
                        PICKED if first + n == picked else TEXT)
        if rows:
            window.hand((pointer_tile(menu.get('tick', 0)),), left * 8 - 1,
                        (top + 2 + 2 * (picked - first)) * 8 + 5)
    colours = icon_colours(world) if kind in PLACE_WINDOWS else []
    return window.panel, window.fill, window.pointer, colours
