"""The world map's list menus, drawn from exported files only: the foot menu
(START, 08043468), its System menu (0804393C), the Area List (0803D550) and
a place's Info window (R, 0803BAE8).

    state['menu'] = {'kind': 'foot', 'row': 0, 'tick': 0}
    state['flags'] = {0x303}            # story flags that add items
    world.draw(state)                   # a worldview.World

For 'info' the menu also names the 'place' (a location) and may give 'hand',
the hand's swing 0..8.  Both windows of a place also list the missions held
there (080D1218), from state['held'], [(mission id, status, days left)], or
the walk's state['missions'] and ['days'].

What they read: world/menus.tsv (the items), world/titles.tsv and
world/titles/ (the titles), names/ui.tsv and units.tsv, font/, the frame
tiles and obj_small of screens/worldmap.  Window places and sizes are the
game's code, ported here.  docs/formats/graphics.md ("World map menus").
"""
import csv
import json

from ffta.field import mapdata
from ffta.gamedata import names, worldmission
from ffta.gfx.screens_gba import read_indexed, tile
from ffta.scene import boxtext
from ffta.strings import dialogue, textcodec

# window places, sizes, titles and palette rows: world/rules.tsv, screen.tsv
PLACE_WINDOWS = ('info', 'town')
# the town menu (0803CDAC): world/facilities.tsv columns, in the list's order
FACILITIES = ('pub', 'shop', 'prison', 'card keeper', 'monster bank')
ICON_COLOURS = 256                  # icon pixels: after the 256 of BG
# 08043DF4: the rule an item of the foot menu waits for, by its row
FOOT_RULES = {1: 'clan_menu_flag', 2: 'link_menu_flag'}
FOOT_ITEMS = ('party', 'clan', 'link', 'area list', 'system')
PLACE_NAMES = 717                   # units.tsv id of location n's name
NAME_BASE = 625                     # and of law n's
PLACE_ROWS = 4                      # rows of a place's window in view
LAW_ROWS = 7                        # days the Law window lists
LAW_DAYS = 20                       # days of a calendar set
# the Law window's map entries count from BG tile 0x56; the tiles are
# screens/worldmap/banner_tiles, which starts at tile 0x52
LAW_TILE = 0x56 - 0x52


def held(state):
    """[(mission id, status, days left)]: state['held'], or the walk's
    'missions' with their 'days'."""
    if 'held' in state:
        return state['held']
    days = state.get('days', {})
    return [(i, status, days.get(i, worldmission.NO_LIMIT))
            for i, status in state.get('missions', ())]


def number(value):
    """080142DC with two places: the digit glyphs, 0x8118 on."""
    return b''.join(bytes((0x81, 0x18 + int(d))) for d in '%02d' % value) \
        + b'\0'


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
        has = [name for name in FACILITIES
               if town and int(town[name]) and (
                   name != 'card keeper' or world.rules['card_keeper_flag']
                   in state.get('flags', ()))]
        out = []
        for name in has:
            key = name.replace(' ', '_')
            word = world.rules[key + '_word']
            icon, = world.screen['facility_' + key]
            out.append(((word, icon, name), words[word]))
        for m, days in worldmission.at_place(world, held(state), location):
            icon = world.rules.get('mission_icon_%s' % m['icon'],
                                   world.screen['facility_treasure'][0])
            out.append(((days, icon, 'mission'), m['name']))
        if state['places'][location][1] & 5 == 5:
            word = world.rules['treasure_word']
            icon, = world.screen['facility_treasure']
            out.append(((word, icon, 'treasure'), words[word]))
        return out
    if kind == 'list':
        units = world.texts('units')
        return [(n, units[PLACE_NAMES + n]) for n in sorted(state['places'])]
    ui = world.texts('ui')
    flags = state.get('flags', ())
    out = []
    for r in world.table('menus'):
        row = int(r['row'])
        if r['menu'] != kind or (kind == 'foot' and row in FOOT_RULES
                                 and world.rules[FOOT_RULES[row]]
                                 not in flags):
            continue
        out.append((row, ui[int(r['ui'])]))
    return out


def law_days(world, menu):
    """[(law record, recommended law record or None)] of the window's rows."""
    days = next(r for r in _rows(world.at('laws', 'law_sets.tsv'))
                if int(r['set']) == menu.get('set', 0))
    laws = {int(r['id']): r
            for r in _rows(world.at('laws', 'law_table.tsv'))}
    first = menu.get('first', 0)
    out = []
    for i in range(LAW_ROWS):
        place = (first + i) % LAW_DAYS
        law = laws[int(days['day%d' % ((menu.get('day', 1) - 1 + place)
                                       % LAW_DAYS + 1)])]
        out.append((law, laws.get(int(law['recommended']))))
    return out


def law_rows(world, menu):
    """The seven days of the Law window (08039424): [(row kind, law,
    recommended)].  menu['set'] is the calendar set, 'day' today 1..20,
    'first' the days scrolled."""
    first = menu.get('first', 0)
    names = world.texts('units')            # law n's name is id 625 + n
    today = menu.get('active', 1)           # days under today's mark
    out = []
    for i, (law, other) in enumerate(law_days(world, menu)):
        place = (first + i) % LAW_DAYS
        # 0803920C: 2 is a marked row; +4 and +8 shape the edge below
        kind = 2 if place < today else 0
        after = (place + 1) % LAW_DAYS < today
        if i == LAW_ROWS - 1:
            kind += 4
        elif kind <= 1 and after:
            kind += 8
        elif kind > 1 and not after:
            kind += 4
        named = [names[NAME_BASE + int(x['id'])] if x and int(x['id']) else ''
                 for x in (law, other)]
        out.append((kind, *named))
    return out


def law_maps(world):
    """{(map, kind, line): [map entries]} of world/lawmaps.tsv."""
    return {(r['map'], int(r['kind']), int(r['line'])):
            [int(v, 16) for v in r['tiles'].split()]
            for r in _rows(world.at('world', 'lawmaps.tsv'))}


def geometry(world, kind):
    """(left, top, width, title, frame row) of a list window: rules.tsv,
    and screen.tsv for what a build cannot write."""
    out = []
    for part in ('x', 'y', 'width', 'title', 'palette'):
        name = kind + '_' + part
        out.append(world.rules[name] if name in world.rules
                   else world.screen[name][0])
    return out


def law_window(world, menu):
    left = top = world.screen['law_at'][0]
    width, = world.screen['law_width']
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
    window.hand((0, 1), left * 8 - 16 + menu.get('hand', 0)
                + world.screen['law_hand_column'][0] * menu.get('column', 0),
                (top + 2 + 2 * picked) * 8 + 4)
    return window.panel, window.fill, window.pointer, []


def law_message(world, menu):
    """The message of the law under the Law window's hand."""
    column = menu.get('column', 0)
    law = law_days(world, menu)[menu['row']][0]      # also for column 1
    return world.rules['law_recommend_help' if column
                       else 'law_help'] + int(law['id'])


def place_message(world, location):
    return next((int(r['message']) for r in world.table('place_help')
                 if int(r['location']) == location), None)


def help_pages(world, message):
    """The pages of message number `message`, none when no bank has it."""
    bank = next((r for r in world.table('message_banks')
                 if int(r['first']) <= message <= int(r['last'])), None)
    if bank is None or not int(bank['last']):
        return []
    if not hasattr(world, 'messages'):
        world.messages = dialogue.load(world.at('dialogue.txt'))
    key = 'table', int(bank['bank']), message - int(bank['first'])
    if key not in world.messages:
        return []
    return boxtext.layout(Glyphs(world),
                          textcodec.loads(world.messages[key]))


def box_frame(world, window, left, row, width, height, title=None):
    """The beige box of a HELP or a NOTICE, `title` its label."""
    box = world.screen['help_palettes'][0]
    tiles = mapdata._read_tiles(
        world.at('engine', 'tiles', 'window.png'),
        json.load(open(world.at('engine', 'tiles', 'count.json')))['window'])
    window.left, window.top = left, row
    for c in range(width):
        for r in range(height):
            across = 0 if c == 0 else 2 if c == width - 1 else 1
            down = 0 if r == 0 else 2 if r == height - 1 else 1
            number = ((0x0D, 0x13, 0x0E), (0x11, 0x03, 0x12),
                      (0x0F, 0x14, 0x10))[down][across]
            window.put(window.panel, tiles, number, c, r, box)
    if title is None:
        return
    title = next(r for r in world.table('titles') if int(r['title']) == title)
    picture = world.png('world', 'titles', '%02d.png' % int(title['picture']))
    for j in range(8):
        for i in range(8 * int(title['tiles'])):
            v = picture[j][8 * int(title['first']) + i]
            if v:
                window.panel[(left + 1) * 8 + i, row * 8 + j] = 16 * box + v


def box_text(world, window, lines, left, row):
    """The lines of a page in the box at tile (left, row)."""
    box = world.screen['help_palettes'][0]
    font = world.png('font', 'glyphs.png')
    across = len(font[0]) // 16
    for line, glyphs in enumerate(lines):
        for at, glyph in glyphs:
            gx, gy = glyph % across * 16, glyph // across * 16
            for j in range(16):
                for i in range(16):
                    v = font[gy + j][gx + i]
                    if v:           # levels 1..3 are colours 4..6
                        window.panel[(left + 1) * 8 + at + i,
                                     (row + 1) * 8 + 16 * line + j] = \
                            16 * box + 3 + v


def help_box(world, window, message, page, row):
    """0801174C: the HELP box at tile `row`, over `window`'s pixels."""
    pages = help_pages(world, message)
    left, width = world.screen['help_box']
    box, arrows = world.screen['help_palettes']
    height = max(4, 2 * max((len(p.lines) for p in pages), default=2)) + 2
    number, = world.screen['help_title']
    box_frame(world, window, left, row, width, height, number)
    if not pages:
        return window.panel, window.fill, window.pointer, []
    page = min(page, len(pages) - 1)
    box_text(world, window, pages[page].lines, left, row)
    if page + 1 < len(pages):
        x, lift = world.screen['help_arrow']
        arrow = mapdata._read_tiles(
            world.at('engine', 'tiles', 'pointer.png'),
            json.load(open(world.at('engine', 'tiles',
                                    'count.json')))['pointer'])
        y = (row + height - 1) * 8 + lift
        for half in range(2):
            pixels = tile(arrow, 2 + half, 4)
            for j in range(8):
                for i in range(8):
                    if pixels[j][i]:
                        window.pointer[x + i, y + 8 * half + j] = \
                            16 * arrows + pixels[j][i]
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
        self.world = world
        self.widths = {int(r['glyph'], 16): int(r['width'])
                       for r in _rows(world.at('font', 'widths.tsv'))}

    def width(self, number):
        return self.widths[number]

    def name(self, number):                 # @r(NN) of a message
        row = next(r for r in _rows(self.world.at('engine', 'names.tsv'))
                   if int(r['number']) == number)
        return bytes.fromhex(row['bytes'])


def _rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE))


def pointer_tile(script, tick):
    """`script` is screen.tsv's hand_swing: tile, frames, ..."""
    steps = list(zip(script[::2], script[1::2]))
    tick %= sum(n for _, n in steps)
    for number, frames in steps:
        if tick < frames:
            return number
        tick -= frames


class Window:
    """The pixels of one window: 'panel' is opaque, 'fill' see-through,
    'pointer' the hand; {(x, y): colour number}."""

    def __init__(self, world, left, top, width, height, colour=0, fill=None,
                 frame=True):
        self.world, self.left, self.top = world, left, top
        self.width, self.height = width, height
        self.panel, self.fill, self.pointer = {}, {}, {}
        self.colour = colour
        self.text_colour, = world.screen['text_palette']
        fill = self.colour if fill is None else fill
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

    def bar(self, row, end, middle, palette=None):
        for column in range(self.width):
            at_end = column in (0, self.width - 1)
            self.put(self.panel, self.frame, end if at_end else middle,
                     column, row,
                     self.colour if palette is None else palette,
                     column == self.width - 1)

    def title(self, number, column=1):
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
                        self.panel[(self.left + column) * 8 + i,
                                   (self.top + 1) * 8 + j] = self.text_colour * 16 + v

    def text(self, text, x, row, room, palette):
        """A line of the font from pixel x of the window, cut at `room`."""
        self.write(names.encode(text), x, row, room, palette)

    def write(self, data_bytes, x, row, room, palette):
        """The same of the game's bytes."""
        line = boxtext.layout(Glyphs(self.world), data_bytes)[0].lines[0]
        self.glyphs(line, x, row, room, palette)

    def glyphs(self, line, x, row, room, palette):
        """A line of a boxtext page, [(x, glyph)], from pixel x."""
        font = self.world.png('font', 'glyphs.png')
        across = len(font[0]) // 16
        for at, glyph in line:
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
    if kind == 'help':
        window = Window(world, 0, 0, 0, 0, frame=False)
        return help_box(world, window, menu['message'], menu.get('page', 0),
                        world.screen['place_help_row'][0])
    if kind == 'law':
        panel, fill, pointer, colours = law_window(world, menu)
        if menu.get('help') is None:
            return panel, fill, pointer, colours
        window = Window(world, 0, 0, 0, 0, frame=False)
        window.panel, window.pointer = panel, pointer
        row = world.rules['law_help_bottom' if menu['row']
                          <= world.rules['law_help_low_rows']
                          else 'law_help_top']
        help_box(world, window, law_message(world, menu), menu['help'], row)
        return (panel, {k: v for k, v in fill.items() if k not in panel},
                pointer, colours)
    left, top, width, title, colour = geometry(world, kind)
    text_row, = world.screen['text_palette']
    dot_row, = world.screen['dot_palette']
    picked_row = world.rules['picked_palette']
    list_rows = world.rules['list_rows']
    rows = items(world, state)
    picked = menu.get('row', 0)
    first = 0
    if kind in PLACE_WINDOWS:
        height = 14
    elif kind == 'list':
        height = 3 + 2 * min(len(rows), list_rows)
        first = min(max(menu.get('first', picked - list_rows + 1), 0), picked)
        rows = rows[first:first + list_rows]
    else:
        height = 3 + 2 * len(rows)
    window = Window(world, left, top, width, height, colour,
                    world.rules['info_inner_palette']
                    if kind == 'info' else None)
    window.title(title)

    if kind in PLACE_WINDOWS:
        place = world.texts('units')[PLACE_NAMES + menu['place']]
        window.text(place, 24, 2, 8 * (width - 2), text_row)
        window.bar(4, 0x51, 0x50, window.text_colour)  # tile 0xC050
        first = max(0, picked - PLACE_ROWS + 1)
        shown = rows[first:first + PLACE_ROWS]
        if any(w[2] == 'mission' for w, _ in rows):
            window.title(world.rules['days_title'],
                         world.rules['days_column'])
        for n, ((value, icon, name), text) in enumerate(shown):
            row = 5 + 2 * n
            colour = picked_row if first + n == picked else text_row
            window.icon(icon, 1, row,
                        world.screen['treasure_icon_row'][0]
                        if name == 'treasure' else
                        None)
            if name != 'mission':
                window.text(text, 24, row, 8 * (width - 2), colour)
                continue
            window.text(text, 24, row, 120, colour)     # 12 tiles
            days = (names.encode(world.texts('ui')[0]) if value == worldmission.NO_LIMIT
                    else number(value))
            window.write(days, 136, row, 152, colour)
            small = world.sheet_tiles('worldmap/banner_tiles')
            for k in range(2):          # the small DAYS after the number
                window.put(window.panel, small, k, 19 + k, row + 1,
                           window.colour)
        if rows:
            window.hand((0, 1), left * 8 - 16 + menu.get('hand', 0),
                        (top + 5 + 2 * (picked - first)) * 8 + 4)
    else:
        for n, (_, text) in enumerate(rows):
            row = 2 + 2 * n
            for k in range(2):              # the dot's column
                window.put(window.panel, window.frame, 11 + k, 0, row + k,
                           dot_row)
            window.text(text, 8, row, 8 * (width - 2),
                        picked_row if first + n == picked else text_row)
        if rows:
            window.hand((pointer_tile(world.screen['hand_swing'],
                                      menu.get('tick', 0)),), left * 8 - 1,
                        (top + 2 + 2 * (picked - first)) * 8 + 5)
    colours = icon_colours(world) if kind in PLACE_WINDOWS else []
    return window.panel, window.fill, window.pointer, colours
