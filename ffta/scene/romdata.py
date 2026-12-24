"""What the scene player asks of the game, read from a ROM image.

The player (stage.py and ffta/ui/stage*.py) takes all its data through the
methods of `RomData`; `assetdata.AssetData` has the same ones over an exported
folder.  `of(x)` takes either a ROM image or such an object.

Colours are BGR555 words unless a method says otherwise; `tiles` are GBA 4bpp
bytes.
"""
import struct

from ffta.battle import actors, encounters
from ffta.core.arcfmt import A7Archive, OffsetArchive
from ffta.core.build import B, DEF_REC, DEFS, ENC_REC, UNIT
from ffta.core.ffta_lzss import decompress
from ffta.field import mapdata, terrain
from ffta.gfx import portraits, screens_assets, screens_export, sprites
from ffta.scene import cutscenes as cs
from ffta.scene import preview, scriptasm
from ffta.strings import dlgarc, font, textbanks
from ffta.strings.messages import entry_slots, expand_format1

SPECIALS_AT = 0x080CB74C        # literal: the special units' records
PATHS = 0x08A19D18              # offsets to the paths `path_move` names
SINES_AT = 0x08149568           # s16 sines, 256 steps a turn and 64 more
TEXT_TABLE = 0x0836D678         # slot 1 notices with a choice, 2 the others
NAMES = 0x085516D0              # what @r inserts
CLANS, MISSIONS = 0x08565F14, 0x0855A64C
ENTRIES, OFFERS, OFFER = 0x08563A70, 0x08564670, 27
ICONS = 0x083D3D64              # archive of 16x16 icons
BANNER_ICONS = (6, 15)          # the icons the mission banner shows
# name -> address of the archive of tiles, or of the FFTA LZSS stream
TILE_ARCHIVES = {'window': 0x083A94CC, 'pointer': 0x083A93AC}
BANNER_TILES = 0x083C11BC
WEATHER_TILES = 0x083BBC7C      # the screens export's menu/obj_a
PALETTES = {
    'box': 0x0841A0C0, 'arrow': 0x08419DA0, 'cursor': 0x08419D60,
    'banner0': 0x0841A280, 'banner1': 0x0841A260, 'icon': 0x08419D60,
    'stone': 0x08419D60 + 15 * 32,
}


def unit_tuple(u):
    """(kind, job, x, y, facing, side) of a unit record; `side` is its u16 at
    +0x2A, the flags `units_pose` groups units by."""
    return u[0], u[1], u[5], u[6], u[7], u[0x2A] | u[0x2B] << 8


def of(source):
    """`source` if it answers for the game itself, else the ROM image's."""
    return RomData(source) if isinstance(source, (bytes, bytearray)) else source


class RomData:
    def __init__(self, rom):
        self.rom = bytes(rom)
        self.lens = scriptasm.lengths(self.rom)
        # what a build can move (built.py has other values)
        self.places = {'portraits': portraits.PORTRAITS,
                       'portrait colours': portraits.PAL_ARCHIVES[0],
                       'maps': mapdata.TABLE, 'jobs': portraits.JOBS,
                       'weather': WEATHER_TILES}
        self.job_count, self.map_count = portraits.JOB_COUNT, mapdata.COUNT
        self._cache = {}

    def play_image(self):
        """The bytes the sound is read from: the ROM itself."""
        return self.rom

    def ending_card(self, number):
        """(rows of colour numbers, palette) of a staff roll page, or
        None."""
        def make():
            found = screens_assets.ending(self.rom)
            if not 0 <= number < len(found):
                return None
            page = found[number]
            return (screens_export.render_picture(
                        screens_export.Store(self.rom), page),
                    screens_export.colours(self.rom, page.pal))
        return self._once(('card', number), make)

    def effect_image(self):
        """The bytes a scene's battle effects are drawn from."""
        return self.rom

    def _once(self, key, make):
        if key not in self._cache:
            self._cache[key] = make()
        return self._cache[key]

    def _u16(self, at):
        return struct.unpack_from('<H', self.rom, at)[0]

    def _u32(self, address):
        return struct.unpack_from('<I', self.rom, address - B)[0]

    def _words(self, address, count):
        return list(struct.unpack_from('<%dH' % count, self.rom, address - B))

    # ---- scripts and events --------------------------------------------------
    def entry(self, event):
        """(group, script, message bank) of an event."""
        return preview.entry_of(self.rom, event)

    def shared_bank(self):
        return self.rom[cs.events_base(self.rom) - B + cs.SHARED_EVENT * 4 + 2]

    def script_address(self, event):
        group, script, _ = self.entry(event)
        table = cs.groups(self.rom, cs.archive_base(self.rom))[group - 1]
        return table + self._u32(table + script * 4)

    def script(self, event):
        """The bytes of an event's script; none for an empty slot."""
        address = self.script_address(event)
        # an empty slot has the address of the group table that follows it
        base = cs.archive_base(self.rom)
        if address in cs.groups(self.rom, base):
            return b''
        # not preview.script_bytes: after the last script of the archive it
        # takes what follows as more of it
        ends = self._once('ends', lambda: cs.extent_ends(self.rom, base))
        return self.rom[address - B:ends[address] - B]

    # ---- battles -------------------------------------------------------------
    def battle_entries(self):
        """[(entry, event, encounter whose units are loaded)]"""
        return self._once('entries',
                          lambda: list(actors.battle_entries(self.rom)))

    def battle_events(self):
        return preview.battle_events(self.rom)

    def battle(self, entry):
        at = DEFS - B + entry * DEF_REC
        return {'encounter': self._u16(at + 2), 'offer': self.rom[at + 6],
                'flags': self.rom[at + 8]}

    def encounter(self, number):
        at = encounters.table_base(self.rom) - B + number * ENC_REC

        def make():
            count = self._u16(at)
            units = struct.unpack_from('<I', self.rom, at + 4)[0] - B
            spots = struct.unpack_from('<I', self.rom, at + 0x10)[0]
            deploy = []
            if spots:
                deploy = [(self.rom[spots - B + 2 * k],
                           self.rom[spots - B + 2 * k + 1])
                          for k in range(self.rom[at + 0x0C])]
            listed = []
            for k in range(count):
                u = self.rom[units + k * UNIT:units + (k + 1) * UNIT]
                listed.append(unit_tuple(u))
            spot = struct.unpack_from('<I', self.rom, at + 0x1C)[0]
            judge_spot = []
            if spot:
                judge_spot = [(self.rom[spot - B + 2 * k],
                               self.rom[spot - B + 2 * k + 1])
                              for k in range(self.rom[at + 0x0F])]
            return {'map': self.rom[at + 2], 'objective': self.rom[at + 0x22],
                    'units': listed, 'deploy': deploy,
                    'judge': self.rom[at + 0x21], 'judge_spot': judge_spot}
        return self._once(('encounter', number), make)

    def offer_name(self, offer):
        """The name of the clan an offer meets."""
        at = self._u32(CLANS + 4 * self.rom[OFFERS - B + offer * OFFER])
        return self.rom[at - B:at - B + 64]

    def mission_name(self):
        """What a banner names when no mission is taken."""
        at = self._u32(MISSIONS)
        return self.rom[at - B:at - B + 64]

    # ---- who -----------------------------------------------------------------
    def special(self, ident):
        """(sprite set, palette bank, own palette) of a special unit."""
        at = self._u32(SPECIALS_AT) - B + ident * sprites.UNIT_REC
        number, word = struct.unpack_from('<H2xH', self.rom, at + 4)
        return number, word & 15, word >> 4 & 0xFF

    def character(self, ident):
        """(portrait, portrait palette) of a speaker."""
        at = self._u32(SPECIALS_AT) - B + ident * portraits.CHAR_REC
        return self.rom[at + 0x0B], self.rom[at + 0x0C]

    def job_records(self):
        return self._once('jobs', lambda: portraits.job_records(
            self.rom, self.places['jobs'], self.job_count))

    def job(self, number):
        """Of a job, in the enemy's colours: sprite set, sprite palette,
        portrait and portrait palette; None past the last."""
        jobs = self.job_records()
        if number >= len(jobs):
            return None
        record = jobs[number]
        return {'sprite': record['sprite'],
                'bank': record['sprite_palette'] >> 4,
                'portrait': record['portrait'],
                'portrait_palette': record['palette_b']}

    # ---- unit sprites --------------------------------------------------------
    def _bases(self):
        return self._once('bases', lambda: sprites.bases(self.rom))

    def _sets(self):
        return self._once('sets', lambda: sprites.sprite_sets(self.rom,
                                                              self._bases()))

    def set_count(self):
        return len(self._sets())

    def actions(self, number):
        """For each action of a sprite set None or its frames, (command,
        duration, dx, dy, flip x, flip y, picture or None)."""
        def make():
            return [None if anim is None else self._frames(anim)
                    for anim in self._sets()[number]['actions']]
        return self._once(('actions', number), make)

    def layers(self, number, action):
        """[frames] of the layers drawn over an action of a sprite set."""
        def make():
            return {key: self._frames(anim) for key, anim
                    in sprites.every(self.rom, self._bases(), number)
                    if key >= sprites.LAYER}
        found = self._once(('layers', number), make)
        return [found[key] for key in (action + sprites.LAYER,
                                       action + 2 * sprites.LAYER)
                if key in found]

    def _frames(self, anim):
        frames = []
        for f in range(sprites.u16(self.rom, anim)):
            at = anim - B + 4 + sprites.FRAME_REC * f
            duration, command = self.rom[at + 8], self.rom[at + 9]
            dx, dy = struct.unpack_from('<2h', self.rom, at + 0x0C)
            picture = None
            if command not in (sprites.BLANK, sprites.EVENT) \
                    and not sprites.empty(self.rom, anim + 4
                                          + sprites.FRAME_REC * f):
                picture = struct.unpack_from('<2I', self.rom, at)
            frames.append((command, duration, dx, dy,
                           bool(self.rom[at + 0x11]),
                           bool(self.rom[at + 0x12]), picture))
        return frames

    def pieces(self, number, picture):
        """[(x, y, w, h, rows of colour numbers)], a piece an OAM object."""
        def make():
            tiles, oam = picture
            tiles += self._bases()['tiles'] - B
            out = []
            for x, y, w, h, tile in sprites.frame_sprites(
                    self.rom, self._bases()['oam'] + oam):
                y = y - 256 if y >= 128 else y
                rows = [bytearray(w) for _ in range(h)]
                for k in range(w // 8 * (h // 8)):
                    at = tiles + (tile + k) * 32
                    left, top = k % (w // 8) * 8, k // (w // 8) * 8
                    for n in range(64):
                        rows[top + n // 8][left + n % 8] = \
                            self.rom[at + n // 2] >> 4 * (n & 1) & 15
                out.append((x, y, w, h, rows))
            return out
        return self._once(('pieces', picture), make)

    def object_tiles(self, picture):
        """The first tile of every OAM object of a picture."""
        return [s[4] for s in sprites.frame_sprites(
            self.rom, self._bases()['oam'] + picture[1])]

    def sprite_palette(self, own, index):
        base = self._bases()['special_palettes' if own else 'palettes']
        return self._words(base + 32 * index, 16)

    # ---- maps ----------------------------------------------------------------
    def map_data(self, number):
        """As mapdata.read_map gives it."""
        return mapdata.read_map(self.rom, number, self.places['maps'],
                                self.map_count)

    def terrain(self, number):
        return self._once(('terrain', number),
                          lambda: terrain.grid_of(
                              self.rom, number - 1,
                              toff=self.places['maps'] - B))

    def sky(self, number):
        return mapdata.sky_colours(self.rom, number)

    def path(self, number):
        table = PATHS - B
        at = table + self._u32(PATHS + 4 * number)
        return [(self.rom[at + 2 + 2 * k], self.rom[at + 3 + 2 * k])
                for k in range(self._u16(at))]

    def sines(self):
        return struct.unpack_from('<320h', self.rom, SINES_AT - B)

    # ---- text ----------------------------------------------------------------
    def message(self, kind, bank, index):
        """The bytes of a message, format 1 expanded; KeyError when the bank
        has no such entry.  `kind` is 'story' or 'table'."""
        if kind == 'table':
            base = self._u32(TEXT_TABLE + 4 * bank)
        else:
            base = dlgarc.archive_base(self.rom)
            base += dlgarc.bank_offsets(self.rom, base)[bank]
        offset = dict(entry_slots(self.rom, base))[index]
        flags, payload, _ = textbanks._read(self.rom, base + offset)
        return expand_format1(payload) if flags & 1 else payload

    def name(self, number):
        at = self._u32(NAMES + 4 * number) - B
        return self.rom[at:self.rom.index(0, at) + 1]

    def glyph(self, number):
        return font.glyph(self.rom, number)

    def width(self, number):
        return font.width(self.rom, number)

    # ---- portraits -----------------------------------------------------------
    def portrait(self, number):
        """(rows of colour numbers, left, top from the portrait's place)"""
        def make():
            rows = portraits.numbers(self.rom, number,
                                     self.places['portraits'])
            offset = OffsetArchive(self.rom, portraits.FRAMES)
            found = portraits.frame(self.rom, offset.entry_offset(number))
            return (rows, min(s['x'] for s in found),
                    min(s['y'] for s in found))
        return self._once(('portrait', number), make)

    def portrait_colours(self, entry):
        """RGB triples of a portrait palette."""
        archive = A7Archive(self.rom, self.places['portrait colours'])
        return self._once(('portrait colours', entry),
                          lambda: archive.colors(entry))

    # ---- the box and the banner ----------------------------------------------
    def tiles(self, name):
        """'window', 'pointer', 'banner' or 'icon6' and 'icon15'."""
        def make():
            if name == 'banner':
                return bytes(decompress(self.rom, BANNER_TILES - B)[0])
            if name.startswith('icon'):
                return bytes(A7Archive(self.rom, ICONS).decode(int(name[4:])))
            arc = A7Archive(self.rom, TILE_ARCHIVES[name])
            return b''.join(bytes(arc.decode(i)) for i in range(arc.count))
        return self._once(('tiles', name), make)

    def weather_tiles(self):
        """The 8x8 pictures of a rain drop and a snow flake, rows of colour
        numbers: tiles 129 and 130 of the menu's object block."""
        def make():
            block = decompress(self.rom, self.places['weather'] - B)[0]
            return [[[block[t * 32 + y * 4 + x // 2] >> (x & 1) * 4 & 15
                      for x in range(8)] for y in range(8)]
                    for t in (129, 130)]
        return self._once('weather tiles', make)

    def palette(self, name):
        return self._words(PALETTES[name], 16)
