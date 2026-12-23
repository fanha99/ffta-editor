"""The world map screen drawn from exported files only: no ROM, no build.

    python -m ffta.gamedata.worldview ASSETS OUT.png [--cursor X,Y]
        [--scroll N] [--place LOC:SLOT] [--party SLOT] [--day M:D] [--funds N]

ASSETS is an extracted folder or a workspace: screens/ (pictures, sheets and
banks/) and world/ (tables and names).  The layout and the screen's constants
are the game's code, ported here; routines are named beside them.  The list
menus are worldmenu.py's; the other windows are not drawn.  docs/formats/graphics.md ("World map screen").
"""
import argparse
import csv
import functools
import json
import os
import random
import sys

from ffta.gamedata import worldmenu
from ffta.gamedata import worldscreen as ws
from ffta.gfx import screens_assets as A
from ffta.gfx.screens_export import sheet_layout
from ffta.gfx.screens_gba import put_tile, read_indexed, tile, write_indexed

W, H = 240, 160
OBJ_VRAM = 0x06010000
# the fade that brings the screen up leaves OBJ colours one step short of
# the palette: the last step (0804BDDC) is copied over for BG only (08035174)
OBJ_LEVEL = 31
# OBJ tiles the code loads words into: banner, month, day
BANNER_TILE, MONTH_TILE, DAY_TILE = 76, 94, 110
# icon effects (0803701C): the frames of each are in world/rules.tsv.  'drop' after
# a place is put down, 'shake' a place whose treasure hunt opens ('pick': the
# Area List's choice), 'blink' until a menu ends it; no writer of 'cycle' found
# BG tile of the first tile of each sheet in char block 2 (08031348)
HUD_SHEETS = (('worldmap/frame_tiles', 0), ('worldmap/banner_tiles', 82))


def _tsv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


class World:
    """The exported files the screen is made of."""

    def __init__(self, folder):
        self.folder = folder
        self.pieces = {(r['list'], int(r['picture'])): ws.parse(r['pieces'])
                       for r in self.table('pieces')}
        self.anims = {}
        for r in self.table('anims'):
            self.anims.setdefault((r['sprite'], int(r['animation'])), []).append(
                (int(r['picture']), int(r['frames'])))
        self.slots = {int(r['slot']): (int(r['x']), int(r['y']))
                      for r in self.table('slots')}
        self.kinds = {int(r['location']): int(r['type'])
                      for r in self.table('locations')}
        self.hud = {r['panel']: [int(t) for t in r['tiles'].split()]
                    for r in self.table('hud')}
        palettes = {(int(r['mode']), r['layer'], int(r['row'])):
                    [int(c, 16) for c in r['colours'].split()]
                    for r in self.table('palettes')}
        self.palette = {layer: [c for row in range(16)
                                for c in palettes[0, layer, row]]
                        for layer in ('bg', 'obj')}
        with open(self.at('screens', 'index.json'), encoding='utf-8') as f:
            index = json.load(f)
        self.sheet_of = {int(t.split()[0], 16): e['name'] for e in index
                         if e['kind'] == 'sheet' for t in e['tiles']}
        self.sheets = {s.name: s for s in A.SHEETS}
        # the numbers of the code (written back) and of the drawer alone
        self.rules = {r['rule']: int(r['value'])
                      for r in _tsv(self.find('world', 'rules.tsv'))}
        with open(self.find('world', 'screen.tsv'), encoding='utf-8-sig',
                  newline='') as f:
            rows = csv.DictReader((s for s in f if not s.startswith('#')),
                                  delimiter='\t')
            self.screen = {r['name']: [int(v) for v in r['values'].split()]
                           for r in rows}
        self.effect_frames = {
            'drop': self.rules['drop_frames'] + 1,
            'shake': self.rules['shake_frames'] + 1,
            'pick': self.rules['pick_frames'] + 1,
            'blink': None, 'cycle': None}
        self._tiles, self._pngs = {}, {}
        self.banks = {}
        root = self.at('screens', 'banks', 'worldmap')
        for name in os.listdir(root):
            with open(os.path.join(root, name, 'bank.json')) as f:
                self.banks[name] = json.load(f)

    def at(self, *parts):
        return os.path.join(self.folder, *parts)

    def find(self, *parts):
        """As Workspace.find: the folder's file, else the one extracted."""
        path = self.at(*parts)
        return path if os.path.exists(path) else self.at('.ffta', 'original',
                                                         *parts)

    def table(self, name):
        return _tsv(self.at('world', name + '.tsv'))

    def texts(self, table):
        """{id: text} of names/<table>.tsv."""
        with open(self.at('names', table + '.tsv'), encoding='utf-8-sig',
                  newline='') as f:
            return {int(r['id']): r['text'] for r in csv.DictReader(
                f, delimiter='\t', quoting=csv.QUOTE_NONE)}

    def png(self, *parts):
        """The rows of a picture, read once: a World is the files as they
        were; make another to see them edited."""
        if parts not in self._pngs:
            self._pngs[parts] = read_indexed(self.at(*parts))[0]
        return self._pngs[parts]

    def sheet_tiles(self, name):
        """The tile bytes of a sheet, as they are edited in its PNG."""
        if name not in self._tiles:
            rows = self.png('screens', *(name + '.png').split('/'))
            sheet = self.sheets[name]
            cells = len(rows) * len(rows[0]) // 64
            places = sheet_layout(sheet, cells)[0]
            data = bytearray(len(places) * 32)
            for n, (x, y, _) in enumerate(places):
                if y * 8 < len(rows) and x * 8 < len(rows[0]):
                    put_tile(data, n, 4,
                             [[p & 15 for p in rows[y * 8 + j][x * 8:x * 8 + 8]]
                              for j in range(8)])
            self._tiles[name] = bytes(data)
        return self._tiles[name]

    def picture(self, rel, pieces, first, vram):
        """Cut a word picture into OBJ tiles as its piece list lays it out."""
        rows = self.png(*rel.split('/'))
        low = min(p[4] for p in pieces)
        left = min(p[0] for p in pieces)
        for x, y, w, h, number, *_ in pieces:
            for n in range(w * h // 64):
                px = x - left + n % (w // 8) * 8
                py = y + n // (w // 8) * 8
                put_tile(vram, first + number - low + n, 4,
                         [list(rows[py + j][px:px + 8]) for j in range(8)])

    def obj_vram(self, state, banner):
        vram = bytearray(0x8000)
        for bank in self.banks.values():
            for t in bank['tiles']:
                data = self.sheet_tiles(self.sheet_of[int(t['source'], 16)])
                data = data[:t['length']]
                at = int(t['vram'], 16) - OBJ_VRAM
                vram[at:at + len(data)] = data
        if banner:
            location, pieces = banner
            self.picture('world/banners/%02d.png' % location, pieces,
                         BANNER_TILE, vram)
        month = state['month']
        self.picture('world/months/%d.png' % month,
                     self.pieces['month', 0], MONTH_TILE, vram)
        self.day_tiles(state['day'], vram)
        return vram

    def day_tiles(self, day, vram):
        """08035D00: two glyphs drawn side by side into a 16x16 tile block of
        four columns; a single digit loses its "0" and sits one line higher."""
        rows = self.png('world', 'digits.png')
        widths = {int(r['digit']): int(r['width'])
                  for r in self.table('digits')}
        canvas = [bytearray(32) for _ in range(16)]
        x = 0
        for d in (day // 10, day % 10):
            for j in range(16):
                for i, p in enumerate(rows[j][16 * d:16 * d + 16]):
                    if p:
                        canvas[j][x + i] = p
            x += widths[d]
        # as the game holds it: 8x8 tiles down each column
        data = bytearray(128)
        for n in range(4):
            put_tile(data, n, 4, [list(canvas[8 * (n % 2) + j]
                                       [8 * (n // 2):8 * (n // 2) + 8])
                                  for j in range(8)])
        if day < 10:
            data[:64] = bytes(64)
            data = data[4:] + bytes(4)
        for n, number in enumerate((0, 2, 1, 3)):
            at = (DAY_TILE + number) * 32
            vram[at:at + 32] = data[32 * n:32 * n + 32]

    def drop(self):
        """Lines a new place's icon sits off its spot, one a frame
        (effect 1 of 0803701C); the last of them brings it to rest."""
        return [int(v) for v in self.table('motion')[0]['y'].split()]

    def icon(self, state, location, flags):
        """0803701C: the icon animation of a place.  The walking screen
        ('walk') has one; the map another screen shows ('view', task
        08035174) picks by the place record's flags (2 freed) and its byte
        +2 ('cleared' names those where it is 0)."""
        base = self.kinds[location] - 1
        if state.get('icons', 'walk') == 'walk' or (
                flags & 2 and location in state.get('cleared', ())):
            return base + 2
        return base + (18 if flags & 2 else 10)

    def effect(self, state, location, animation):
        """(dx, dy, animation, priority) of an icon under
        state['effect'] = (name, location, frame[, (dx, dy)])."""
        name, target, tick, *jitter = state.get('effect') or (None, None, 0)
        if location != target:
            return 0, 0, animation, 2
        if name == 'drop':            # in front of everything else
            lines = self.drop()
            return ((0, lines[tick], animation, 0) if tick < len(lines)
                    else (0, 0, animation, 2))
        if name in ('shake', 'pick'):     # rand() % 6 - 3 each way
            if jitter:
                dx, dy = jitter[0]
            else:
                rng = random.Random(tick)
                dx, dy = rng.randrange(6) - 3, rng.randrange(6) - 3
            return dx, dy, animation, 2
        if name == 'blink':           # 21 frames shown, 8 not
            return 0, 240 if tick % 29 > 20 else 0, animation, 2
        if name == 'cycle':
            walk = self.kinds[location] + 1
            return 0, 0, walk + 8 * (((tick & 255) >> 3) % 3), 2
        return 0, 0, animation, 2

    def step(self, sprite, animation, tick, loop=True):
        """The picture an animation shows `tick` frames after it was set."""
        steps = self.anims.get((sprite, animation))
        if not steps:
            return 0
        if loop:
            tick %= sum(n for _, n in steps) or 1
        for picture, frames in steps:
            if tick < frames:
                break
            tick -= frames
        return picture

    def slot_under(self, x, y):
        """0803616C: the slot the cursor is over, 0 if none."""
        for slot, (sx, sy) in sorted(self.slots.items()):
            if sx - 4 <= x <= sx + 20 and sy - 8 <= y <= sy + 16:
                return slot
        return 0

    def sprites(self, state):
        """([(pieces, x, y, tile base, priority add, palette add)] in OAM
        order, banner (location, pieces) or None)."""
        scroll, ticks = state['scroll'], state.get('ticks', {})
        front, back, banner = [], [], None

        def add(out, name, picture, x, y, base=0, pri=0, pal=0):
            out.append((self.pieces[name, picture], x, y, base, pri, pal))

        def base(bank):
            return self.banks[bank]['tile_add']

        cx, cy = state['cursor']
        shown = state.get('cursor_shown', True)     # not while walking
        if shown:
            anim = state.get('cursor_anim', 0)
            add(front, 'feathers', self.step('feathers', anim,
                                             ticks.get('cursor', 0)),
                cx, (cy - scroll) & 255, base('feathers'))
        if state.get('panels', True):
            add(front, 'month', 0, *self.screen['month_at'])      # 0804C044
            add(front, 'day', 0, *self.screen['day_at'])

        under = self.slot_under(cx, cy) if shown else 0
        for location, (slot, _) in sorted(state['places'].items()):
            if slot != under:
                continue
            width = len(self.png('world', 'banners',
                                 '%02d.png' % location)[0]) // 8 - 5
            sx, sy = self.slots[slot]
            x = max(sx - (width * 4 + 12), 0)             # 0803687C
            if x + width * 8 + 40 > W:
                x = 200 - width * 8
            y = sy * 1 + 10 - scroll
            if 0 <= y <= 189:
                banner = location, self.pieces['name_w%d' % (5 + width), 0]
                back.append((banner[1], x, min(y, 144), 0, 3, 0))

        # 24 when out; they slide up and off while the party walks
        law_x, info_x, out_y = self.screen['buttons_at']
        law, info = state.get('buttons', (out_y, out_y))
        add(back, 'buttons', 0, law_x, law, base('button_law'))
        add(back, 'buttons', 0, info_x, info, base('button_info'))

        for f in state['figures']:                        # 08036D44
            if f.get('hidden'):
                continue
            y = f['y'] - scroll + 11
            y = 240 if not 0 <= y <= 190 else y
            kind = f.get('kind', 0)                       # 0 the party
            name = ('walker_party', 'walker_red', 'walker_blue',
                    'walker_red')[kind]
            facing = f.get('facing', 0)
            picture = self.step(name, facing,
                                f.get('tick', ticks.get(name, 0)))
            add(back, name, picture, f['x'] + 8, y, base(name),
                f.get('priority', 2), 11 if kind == 3 else 0)

        for location, (slot, flags) in sorted(state['places'].items()):
            sx, sy = self.slots[slot]                     # 0803701C
            raw = sy - scroll
            if not -16 <= raw <= 172:
                continue
            dx, dy, animation, priority = self.effect(
                state, location, self.icon(state, location, flags))
            picture = self.step('location_icons', animation, 0, False)
            if dy != 240:                 # a blink's dark frames
                add(back, 'location_icons', picture, sx + dx, raw + 17 + dy,
                    base('location_icons'), priority)
        menu = state.get('menu') or {}
        if menu.get('kind') in worldmenu.PLACE_WINDOWS:     # 080372FC
            location = menu['place']
            add(front, 'location_icons', self.step(
                'location_icons', self.kinds[location] + 25, 0, False),
                *self.screen['place_icon_at'], base('location_icons'))
        return front + back, banner

    def backgrounds(self, state):
        """(parchment, island) rows of palette indices, 256 x 512."""
        under = self.png('screens', 'worldmap', 'background.png')
        over = [bytearray(r) for r in
                self.png('screens', 'worldmap', 'island.png')]
        for bit, name, (x, y) in (
                (1, 'patch_slot9', self.screen['patch_slot9_at']),
                (2, 'patch_slot28', self.screen['patch_slot28_at'])):
            if state.get('open', 0) & bit:
                patch = self.png('screens', 'worldmap', name + '.png')
                for j, row in enumerate(patch):
                    over[8 * y + j][8 * x:8 * x + len(row)] = row
        return under, over

    def panels(self, state):
        """{(x, y) on screen: palette index} of BG3, the two panels."""
        if not state.get('panels', True):       # the Law window takes BG3
            return {}
        vram = bytearray(1024 * 32)
        for name, first in HUD_SHEETS:
            data = self.sheet_tiles(name)
            vram[32 * first:32 * first + len(data)] = data
        cells = {}
        funds_at = self.screen['funds_at']
        for panel, (left, top), width in (
                ('funds_plus_132', funds_at, 10),
                ('date_plus_149', self.screen['date_at'], 11)):
            add = int(panel.rsplit('_', 1)[1])
            for n, entry in enumerate(self.hud[panel]):
                cells[left + n % width, top + n // width] = entry + add
        funds = str(state['funds'])[-8:]                  # 08035BD4
        for k in range(8):
            d = k - (8 - len(funds))
            tile_number = 0xA9 + int(funds[d]) if d >= 0 else 0xB3
            cells[1 + k, funds_at[1] + 1] = 0xD000 + tile_number
        out = {}
        for (cx, cy), entry in cells.items():
            rows = tile(vram, entry & 1023, 4)
            for j in range(8):
                for i in range(8):
                    p = rows[7 - j if entry & 0x800 else j][
                        7 - i if entry & 0x400 else i]
                    if p:
                        out[cx * 8 + i, cy * 8 + j] = p + 16 * (entry >> 12)
        return out

    def _blend(self, top, under):
        eva, evb = self.screen['blend']
        return sum(min(31, ((top >> s & 31) * eva + (under >> s & 31) * evb)
                       >> 4) << s for s in (0, 5, 10))

    def draw(self, state):
        """The screen as 160 rows of 240 BGR555 colours."""
        menu = None
        if state.get('menu'):
            # a window is up: no cursor, no banner, the buttons slid off
            # the R button stays beside a place's Info window, L by Law
            kind = state['menu']['kind']
            state = worldmenu.point(self, dict(
                state, cursor_shown=False, panels=kind != 'law',
                buttons={'info': (0, self.screen['buttons_at'][2]),
                         'law': (self.screen['buttons_at'][2], 0)}.get(
                             kind, (0, 0))))
            menu = worldmenu.layers(self, state)
        sprites, banner = self.sprites(state)
        vram = self.obj_vram(state, banner)
        obj = {}                        # (x, y): (priority, palette index)
        for pieces, x, y, base, pri_add, pal_add in sprites:
            for px, py, w, h, number, pal, hf, vf, pri in pieces:
                left = (x + px) & 511
                top = (y + py) & 255
                left -= 512 if left >= 240 else 0
                top -= 256 if top >= 160 else 0
                priority = (pri + pri_add) & 3
                row_add = 16 * ((pal + pal_add) & 15)
                for n in range(w * h // 64):
                    column, row = n % (w // 8), n // (w // 8)
                    column = w // 8 - 1 - column if hf else column
                    row = h // 8 - 1 - row if vf else row
                    rows = tile(vram, (number + base + n) & 1023, 4)
                    for j in range(8):
                        for i in range(8):
                            v = rows[7 - j if vf else j][7 - i if hf else i]
                            where = left + 8 * column + i, top + 8 * row + j
                            if v and (where not in obj
                                      or priority < obj[where][0]):
                                obj[where] = priority, v + row_add
        under, over = self.backgrounds(state)
        panel = self.panels(state)
        bg = self.palette['bg'] + (menu[3] if menu else [])
        obj_colours = [_level(c, OBJ_LEVEL) for c in self.palette['obj']]
        out = []
        for y in range(H):
            line = (y + state['scroll']) % 512
            row = []
            for x in range(W):
                o = obj.get((x, y))
                if menu:
                    front, fill, pointer, _ = menu
                    if (x, y) in pointer:
                        row.append(obj_colours[pointer[x, y]])
                        continue
                    if (x, y) in front:
                        row.append(bg[front[x, y]])
                        continue
                    if (x, y) in fill and not (o and o[0] <= 1):
                        # see-through over what lies on top below it
                        under_it = (obj_colours[o[1]] if o and o[0] <= 2
                                    else bg[over[line][x]] if over[line][x]
                                    else bg[under[line][x]])
                        row.append(self._blend(bg[fill[x, y]], under_it))
                        continue
                if (x, y) in panel and not (o and o[0] == 0):
                    row.append(bg[panel[x, y]])
                elif o and o[0] <= 2:
                    row.append(obj_colours[o[1]])
                elif over[line][x]:
                    second = (bg[under[line][x]] if under[line][x]
                              else obj_colours[o[1]] if o else None)
                    top = bg[over[line][x]]
                    row.append(top if second is None else self._blend(top, second))
                elif o:
                    row.append(obj_colours[o[1]])
                else:
                    row.append(bg[under[line][x]])
            out.append(row)
        return out


def _level(colour, level):
    return sum(((colour >> s & 31) * level // 32) << s for s in (0, 5, 10))


@functools.lru_cache(maxsize=None)
def new_state():
    """A new game's map: what `savefile.py newgame` then loads."""
    return {'cursor': (120, 216), 'scroll': 116, 'month': 1, 'day': 1,
            'funds': 5000, 'open': 0,
            'places': {2: (18, 1), 3: (19, 1), 8: (20, 1)},
            'figures': [{'x': 112, 'y': 208}]}


def write_png(path, rows):
    colours = sorted({c for row in rows for c in row})
    number = {c: i for i, c in enumerate(colours)}
    def rgb(c):
        return tuple((c >> s & 31) * 8 + (c >> s & 31) // 4 for s in (0, 5, 10))
    if len(colours) > 256:
        raise ValueError('%d colours' % len(colours))
    write_indexed(path, [bytes(number[c] for c in row) for row in rows],
                  [rgb(c) for c in colours])


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('assets')
    ap.add_argument('out')
    ap.add_argument('--cursor')
    ap.add_argument('--scroll', type=int)
    ap.add_argument('--place', action='append', metavar='LOC:SLOT')
    ap.add_argument('--party', type=int)
    ap.add_argument('--day', metavar='M:D')
    ap.add_argument('--funds', type=int)
    args = ap.parse_args(argv)
    world, state = World(args.assets), new_state()
    if args.place:
        state['places'] = {int(l): (int(s), 1) for l, s in
                           (p.split(':') for p in args.place)}
    if args.party:
        x, y = world.slots[args.party]
        state['figures'], state['cursor'] = [{'x': x, 'y': y}], (x + 8, y + 8)
        state['scroll'] = max(0, min(192, y + 8 - 100))
    if args.cursor:
        state['cursor'] = tuple(int(v) for v in args.cursor.split(','))
    if args.scroll is not None:
        state['scroll'] = args.scroll
    if args.day:
        state['month'], state['day'] = (int(v) for v in args.day.split(':'))
    if args.funds is not None:
        state['funds'] = args.funds
    write_png(args.out, world.draw(state))
    print(args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
