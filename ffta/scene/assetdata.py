"""The scene player's data, from an exported folder instead of a ROM.

    python -m ffta.scene.assetdata OUTDIR [--rom ROM]       (OUTDIR: assets)

`AssetData(folder)` has the methods of `romdata.RomData`.  It reads what the
other exporters wrote (scripts.txt, dialogue.txt, maps/, sprites/, portraits/,
font/, stats/, battles/, units/), so an edit to one of those files shows.
`export(rom, folder)` writes the rest to folder/engine/:

    opcodes.tsv, events.tsv         instruction lengths; which script and
                                    message bank an event has
    messages.tsv                    what dialogue.txt has no line for
    names.tsv, clan_names.tsv       names a message or the banner puts in
    job_colours.tsv                 the palettes a job is drawn in
    sprite_palettes.tsv             the palettes of the unit sprites
    sprites.json                    the OAM objects of every sprite picture
                                    and the first tile of each
    portraits.json                  where a portrait sits; portrait palettes
    skies.tsv, paths.tsv, sines.tsv
    palettes.tsv, tiles/*.png       the dialogue box and the mission banner

The pixels of a unit's picture are cut out of sprites/NNN/sheet.png, where
sprite.json and frames.tsv say a frame shows it.
"""
import json
import os
import re
import struct
import sys

from ffta.core import files
from ffta import playdata
from ffta.core.rompath import take_rom
from ffta.field import mapdata
from ffta.gfx import screens_assets, screens_export, sprites
from ffta.gfx import sheets as sheetfile
from ffta.gfx import spritewrite
from ffta.gfx.screens_gba import read_indexed
from ffta.scene import cutscenes as cs
from ffta.scene import romdata, scriptasm
from ffta.strings import dialogue, dlgarc, font, textcodec
from ffta.strings.messages import entry_slots

ENGINE = 'engine'
EVENTS = 234                    # entries of the event directory
NOTICE_SLOTS = (1, 2)           # slots of the text table the notices use
TILE_PALETTES = {'window': 'box', 'pointer': 'arrow', 'banner': 'banner0',
                 'icon6': 'icon', 'icon15': 'icon'}
HEAD = re.compile(scriptasm.HEAD.pattern, re.M)


def _write(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(''.join('\t'.join(map(str, r)) + '\n'
                        for r in [header, *rows]))


def _offset(text):
    """A dx or dy of frames.tsv, which keeps the 16 bits unsigned."""
    return (int(text) + 0x8000 & 0xFFFF) - 0x8000


def _table(path):
    """[{column: text}] of a TSV file."""
    with open(path, encoding='utf-8') as f:
        lines = f.read().split('\n')
    header = lines[0].split('\t')
    return [dict(zip(header, line.split('\t'))) for line in lines[1:] if line]


def _json(path, value):
    with open(path, 'w', newline='\n') as f:
        json.dump(value, f, separators=(',', ':'))


def _words(values):
    return ' '.join('%04X' % v for v in values)


def _unwords(text):
    return [int(w, 16) for w in text.split()]


# ---------------------------------------------------------------- export

def _events(data, out):
    base = cs.archive_base(data.rom)
    header = {}             # address -> the script of scripts.txt that has it
    for s in cs.raw_scripts(data.rom):
        header.setdefault(s['addr'], '%d:%d' % (s['group'], s['script']))
    rows = []
    for event in range(1, EVENTS):
        try:
            group, script, bank = data.entry(event)
            address = data.script_address(event)
        except (ValueError, IndexError):
            continue
        empty = address in cs.groups(data.rom, base)
        rows.append((event, group, script, bank,
                     '-' if empty else header[address]))
    _write(os.path.join(out, 'events.tsv'),
           ('event', 'group', 'script', 'bank', 'source'), rows)


def _messages(data, out):
    rom = data.rom
    dumped = {(e['archive'], e['bank'], e['index']): e['addr']
              for e in dialogue.editable(rom) if not e.get('empty')}
    story = dlgarc.archive_base(rom)
    banks = [('story', i, story + at) for i, at in
             enumerate(dlgarc.bank_offsets(rom, story))]
    banks += [('table', slot, data._u32(romdata.TEXT_TABLE + 4 * slot))
              for slot in NOTICE_SLOTS]
    rows = []
    for kind, bank, base in banks:
        lines = {addr: key[2] for key, addr in dumped.items()
                 if key[:2] == (kind, bank)}
        for index, offset in entry_slots(rom, base):
            if (kind, bank, index) in dumped:
                continue
            if base + offset in lines:          # slots that share a message
                rows.append((kind, bank, index, 'same', lines[base + offset]))
                continue
            try:
                found = data.message(kind, bank, index)
            except Exception:                   # not a message
                continue
            rows.append((kind, bank, index, 'bytes', found.hex()))
    _write(os.path.join(out, 'messages.tsv'),
           ('kind', 'bank', 'index', 'as', 'value'), rows)


def _names(data, out):
    rows = []
    for number in range(256):
        try:
            found = data.name(number)
        except (ValueError, IndexError, struct.error):
            continue
        if len(found) <= 64:
            rows.append((number, found.hex()))
    _write(os.path.join(out, 'names.tsv'), ('number', 'bytes'), rows)
    rows = []
    offers = {data.rom[romdata.OFFERS - romdata.B + i * romdata.OFFER]: i
              for i in range(256)}
    for name_index, offer in sorted(offers.items()):
        try:
            rows.append((name_index, data.offer_name(offer).hex()))
        except struct.error:
            continue
    rows.append(('mission', data.mission_name().hex()))
    _write(os.path.join(out, 'clan_names.tsv'), ('name_index', 'bytes'), rows)


def _sprites(data, out):
    pictures = {}
    for number in range(data.set_count()):
        folder = []
        every = [(a, frames) for a, frames in enumerate(data.actions(number))
                 if frames is not None]
        for k in (0, 1):
            every += [(a + sprites.LAYER * (k + 1), data.layers(number, a)[k])
                      for a, _ in every[:] if a < sprites.LAYER
                      and len(data.layers(number, a)) > k]
        for action, frames in every:
            listed = []
            for command, duration, dx, dy, flip_x, flip_y, picture in frames:
                entry = [command, duration]
                if picture is not None:
                    name = spritewrite._name(
                        picture[0] + data._bases()['tiles'],
                        picture[1] + data._bases()['oam'])
                    if name not in pictures:
                        # x, y, w, h and the first tile, which tells which
                        # pictures share pixels
                        tiles = data.object_tiles(picture)
                        pictures[name] = [[*p[:4], t] for p, t in zip(
                            data.pieces(number, picture), tiles)]
                    # frames.tsv names the picture of a SHOW frame only
                    if command != spritewrite.SHOW:
                        entry.append([name,
                                      min(p[0] for p in pictures[name]),
                                      min(p[1] for p in pictures[name])])
                listed.append(entry)
            folder.append((action, listed))
        pictures.setdefault('sets', []).append(
            {'actions': len(data.actions(number)), 'present': folder})
    _json(os.path.join(out, 'sprites.json'), pictures)


def _sprite_colours(data, out):
    own = 0
    for ident in range(128):
        own = max(own, data.special(ident)[2])
    rows = [('shared', i, _words(data.sprite_palette(False, i)))
            for i in range(3)]
    rows += [('own', i, _words(data.sprite_palette(True, i)))
             for i in range(own)]
    _write(os.path.join(out, 'sprite_palettes.tsv'),
           ('table', 'index', 'colours'), rows)


def _job_colours(data, out):
    rows = []
    number = 0
    while data.job(number) is not None:
        job = data.job(number)
        rows.append((number, job['bank'], job['portrait_palette']))
        number += 1
    _write(os.path.join(out, 'job_colours.tsv'),
           ('id', 'bank', 'portrait_palette'), rows)


def _portraits(data, out):
    places = []
    number = 0
    while True:
        try:
            _, left, top = data.portrait(number)
        except (ValueError, IndexError, struct.error):
            break
        places.append([left, top])
        number += 1
    colours = []
    while True:
        try:
            found = data.portrait_colours(len(colours))
        except (ValueError, IndexError, struct.error):
            break
        if found is None:
            break
        colours.append(found)
    _json(os.path.join(out, 'portraits.json'),
          {'places': places, 'colours': colours})


def _pictures(data, out):
    _write(os.path.join(out, 'skies.tsv'), ('sky', 'lines'),
           [(n, _words(data.sky(n))) for n in range(mapdata.SKIES)])
    first = data._u32(romdata.PATHS) // 4
    _write(os.path.join(out, 'paths.tsv'), ('path', 'tiles'),
           [(n, ' '.join('%d,%d' % t for t in data.path(n)))
            for n in range(first)])
    _write(os.path.join(out, 'sines.tsv'), ('sine',),
           [(v,) for v in data.sines()])
    _write(os.path.join(out, 'palettes.tsv'), ('name', 'colours'),
           [(name, _words(data.palette(name))) for name in romdata.PALETTES])
    counts = {}
    os.makedirs(os.path.join(out, 'tiles'), exist_ok=True)
    for name, palette in TILE_PALETTES.items():
        tiles = data.tiles(name)
        counts[name] = len(tiles) // 32
        mapdata._write_tiles(
            os.path.join(out, 'tiles', name + '.png'), tiles,
            struct.pack('<16H', *data.palette(palette)))
    _json(os.path.join(out, 'tiles', 'count.json'), counts)


def export(rom, outdir, only=None):
    """Write outdir/engine/; `only` names some of its steps, () none but the
    opcodes."""
    data = romdata.RomData(rom)
    out = os.path.join(outdir, ENGINE)
    os.makedirs(out, exist_ok=True)
    _write(os.path.join(out, 'opcodes.tsv'), ('opcode', 'length'),
           list(enumerate(data.lens)))
    for step in (_events, _messages, _names, _sprites, _sprite_colours,
                 _job_colours, _portraits, _pictures):
        if only is None or step in only:
            step(data, out)


# ---------------------------------------------------------------- reading

class AssetData:
    def __init__(self, folder, base=None):
        """A file `folder` lacks is read from the folder `base`; one a
        workspace lacks, from the ROM."""
        self.files = files.Files(folder, base) if base else files.of(folder)
        self.folder, self.base = folder, self.files.original
        self._cache = {}
        self.lens = [int(r['length'])
                     for r in _table(self._engine('opcodes.tsv'))]

    def _at(self, *parts):
        return self.files.find('/'.join(parts))

    def _engine(self, *parts):
        return self._at(ENGINE, *parts)

    def play_image(self):
        """The bytes the sound is read from (ffta.playdata); None for a folder
        exported without them."""
        if not os.path.exists(self._at(playdata.INDEX)):
            return None
        return self._once('play', lambda: playdata.image(self._at(ENGINE)))

    def ending_card(self, number):
        """(rows of colour numbers, palette) of a staff roll page, None
        when the export has no such picture."""
        def make():
            path = self._at('screens', 'ending', 'credits_%02d.png' % number)
            return read_indexed(path) if os.path.exists(path) else None
        return self._once(('card', number), make)

    def effect_image(self):
        """The bytes a scene's battle effects are drawn from."""
        return self.play_image()

    def _once(self, key, make):
        if key not in self._cache:
            self._cache[key] = make()
        return self._cache[key]

    def _rows(self, key, *parts):
        """{int of column `key`: row} of a TSV file."""
        return self._once((key, parts), lambda: {
            int(r[key]): r
            for r in (self.files.rows('/'.join(parts), (key,))
                      if self.files.original or self.files.shipped else _table(self._at(*parts)))
            if r[key].isdigit()})

    def _by(self, name, make):
        return self._once(('engine', name),
                          lambda: make(_table(self._engine(name))))

    def _read_json(self, *parts):
        def make():
            with open(self._engine(*parts)) as f:
                return json.load(f)
        return self._once(('json', parts), make)

    # ---- scripts and events --------------------------------------------------
    def _event(self, event):
        found = self._rows('event', ENGINE, 'events.tsv').get(event)
        if found is None:
            raise ValueError('there is no event %d' % event)
        return found

    def entry(self, event):
        found = self._event(event)
        return int(found['group']), int(found['script']), int(found['bank'])

    def shared_bank(self):
        return self.entry(cs.SHARED_EVENT)[2]

    def _scripts(self):
        def make():
            with open(self._at('scripts.txt'), encoding='utf-8') as f:
                text = f.read()
            heads = list(HEAD.finditer(text))
            ends = [m.start() for m in heads[1:]] + [len(text)]
            return {'%s:%s' % m.group(1, 2): text[m.end():end]
                    for m, end in zip(heads, ends)}
        return self._once('scripts', make)

    def script(self, event):
        source = self._event(event)['source']
        if source == '-':
            return b''
        return self._once(('script', source), lambda: scriptasm.loads(
            self._scripts()[source], self.lens))

    # ---- battles -------------------------------------------------------------
    def _entries(self):
        return self._rows('index', 'battles', 'entries.tsv')

    def battle_entries(self):
        return [(i, int(r['event']),
                 int(r['roster']) or int(r['encounter']))
                for i, r in sorted(self._entries().items())
                if i and int(r['event']) and int(r['encounter'])]

    def battle_events(self):
        return {int(r['event']) for r in self._entries().values()
                if int(r['event']) and int(r['encounter'])}

    def battle(self, entry):
        row = self._entries()[entry]
        return {'encounter': int(row['encounter']), 'offer': int(row['offer']),
                'flags': int(row['flags']) & 0xFF}

    def encounter(self, number):
        def make():
            row = self._rows('index', 'battles', 'encounters.tsv')[number]
            units = self._once('units', self._units)
            deploy, judge_spot = [
                [tuple(map(int, spot.split(',')))
                 for spot in row[column].split()]
                for column in ('deploy', 'judge_spot')]
            return {'map': int(row['map']),
                    'objective': int(row['objective']),
                    'units': units.get(number, []), 'deploy': deploy,
                    'judge': int(row['judge']), 'judge_spot': judge_spot}
        return self._once(('encounter', number), make)

    def _units(self):
        out = {}
        for r in _table(self._at('units', 'units.tsv')):
            if r['kind'] == '-':                # a deleted unit
                continue
            out.setdefault(int(r['encounter']), []).append(tuple(
                int(r[c]) for c in ('kind', 'job', 'x', 'y', 'facing'))
                + (int(r.get('flags') or '0', 0),))
        return out

    def offer_name(self, offer):
        row = self._rows('index', 'battles', 'offers.tsv')[offer]
        names = self._rows('name_index', ENGINE, 'clan_names.tsv')
        return bytes.fromhex(names[int(row['name_index'])]['bytes'])

    def mission_name(self):
        return self._by('clan_names.tsv', lambda rows: next(
            bytes.fromhex(r['bytes']) for r in rows
            if r['name_index'] == 'mission'))

    # ---- who -----------------------------------------------------------------
    def _special(self, ident):
        return self._rows('id', 'stats', 'specials.tsv').get(ident)

    def special(self, ident):
        row = self._special(ident)
        if row is None:
            return 0xFFFF, 0, 0
        return (int(row['sprite']), int(row['palette_bank']),
                int(row['custom_palette']))

    def character(self, ident):
        row = self._special(ident)
        if row is None:
            return 0, 0
        return int(row['portrait']), int(row['portrait_palette'])

    def job(self, number):
        colours = self._rows('id', ENGINE, 'job_colours.tsv').get(number)
        row = self._rows('id', 'stats', 'jobs.tsv').get(number)
        if row is None or colours is None:
            return None
        return {'sprite': int(row['sprite']), 'bank': int(colours['bank']),
                'portrait': int(row['portrait']),
                'portrait_palette': int(colours['portrait_palette'])}

    # ---- unit sprites --------------------------------------------------------
    def set_count(self):
        return len(self._read_json('sprites.json')['sets'])

    def actions(self, number):
        count = self._read_json('sprites.json')['sets'][number]['actions']
        found = self._listed(number)
        return [found.get(a) for a in range(count)]

    def layers(self, number, action):
        """[frames] of the layers drawn over an action of a sprite set; none
        in an export made before them."""
        found = self._listed(number)
        return [found[key] for key in (action + sprites.LAYER,
                                       action + 2 * sprites.LAYER)
                if key in found]

    def _listed(self, number):
        """{action or layer key: frames} of a sprite set."""
        def make():
            found = self._read_json('sprites.json')['sets'][number]
            drawn = {}              # (action, frame) -> the line of frames.tsv
            path = self._at('sprites', '%03d' % number, spritewrite.SHEET)
            if os.path.exists(path):
                for r in _table(path):
                    drawn[int(r['action']), int(r['frame'])] = r
            out = {}
            for action, listed in found['present']:
                frames = []
                for f, (command, duration, *shared) in enumerate(listed):
                    row = drawn.get((action, f))
                    if row is None:     # a set with no picture at all
                        frames.append((command, duration, 0, 0, False, False,
                                       None))
                        continue
                    picture = tuple(shared[0]) if shared else None
                    if row['picture'] != '-':
                        picture = row['picture'], int(row['x']), int(row['y'])
                    frames.append((int(row['command']), int(row['duration']),
                                   _offset(row['dx']),
                                   _offset(row['dy']),
                                   bool(int(row['flip_x'])),
                                   bool(int(row['flip_y'])), picture))
                out[action] = frames
            return out
        return self._once(('listed', number), make)

    @property
    def sheets(self):
        """Where a view looks for edited sheets: these sprite sets."""
        return os.path.join(self.folder, 'sprites')

    def _sheet(self, number):
        """(anchor, cell size, rows of sheet.png, {picture name: (cell or
        None, dx, dy, flip_x, flip_y) of a frame that shows it})."""
        def make():
            path = self._at('sprites', '%03d' % number, sheetfile.SHEET)
            with open(self._at('sprites', '%03d' % number,
                               sheetfile.META)) as f:
                meta = json.load(f)
            rows, _ = sheetfile.read(path, meta)
            width, height = meta['cell']
            listed = AssetData._listed(self, number)
            told = {r['action']: r['frames'] for r in meta['rows']}
            found = {}
            for action, frames in listed.items():
                shown = [f for f in frames if f[0] != sprites.EVENT]
                if action not in told:
                    if any(f[6] for f in shown):
                        raise ValueError(
                            '%s lacks action %d: it was extracted by an older '
                            'version' % (path, action))
                    continue
                for f, cell in zip(shown, told[action]):
                    if f[6] and not found.get(f[6][0], (None,))[0]:
                        found[f[6][0]] = (cell['cell'], *f[2:6])
            return meta['anchor'], (width, height), rows, found
        return self._once(('sheet', number), make)

    def pieces(self, number, picture):
        """As romdata.RomData.pieces, cut out of the set's sheet: a cell
        shows its picture with the frame's flips and offset."""
        name = picture[0]

        def make():
            (ax, ay), (width, height), rows, found = self._sheet(number)
            cell, dx, dy, flip_x, flip_y = found[name]
            out = []
            for x, y, w, h, *_ in self._read_json('sprites.json')[name]:
                piece = [bytearray(w) for _ in range(h)]
                if cell:            # None: nothing of it shows
                    column, row = cell
                    left = (-x - w if flip_x else x) + dx + ax
                    top = (-y - h if flip_y else y) + dy + ay
                    first, last = max(left, 0), min(left + w, width)
                    for n in range(max(top, 0), min(top + h, height)):
                        at = column * width
                        piece[n - top][first - left:last - left] = \
                            rows[row * height + n][at + first:at + last]
                    if flip_x:
                        piece = [line[::-1] for line in piece]
                    if flip_y:
                        piece.reverse()
                out.append((x, y, w, h, [bytes(line) for line in piece]))
            return out
        return self._once(('pieces', number, name), make)

    def sprite_palette(self, own, index):
        table = self._by('sprite_palettes.tsv', lambda rows: {
            (r['table'], int(r['index'])): _unwords(r['colours'])
            for r in rows})
        return table['own' if own else 'shared', index]

    # ---- maps ----------------------------------------------------------------
    def map_data(self, number):
        return self._once(('map', number), lambda: mapdata.read_dir(
            self._at('maps', '%03d' % number)))

    def terrain(self, number):
        return self.map_data(number)['terrain']

    def sky(self, number):
        rows = self._rows('sky', ENGINE, 'skies.tsv')
        return _unwords(rows[number]['lines'])

    def path(self, number):
        rows = self._rows('path', ENGINE, 'paths.tsv')
        return [tuple(map(int, t.split(',')))
                for t in rows[number]['tiles'].split()]

    def sines(self):
        return self._by('sines.tsv',
                        lambda rows: [int(r['sine']) for r in rows])

    # ---- text ----------------------------------------------------------------
    def message(self, kind, bank, index):
        lines = self._once('dialogue', lambda: dialogue.load(
            self._at('dialogue.txt')))
        rest = self._by('messages.tsv', lambda rows: {
            (r['kind'], int(r['bank']), int(r['index'])): (r['as'], r['value'])
            for r in rows})
        key = kind, bank, index
        how, value = rest.get(key, (None, None))
        if how == 'same':
            key = kind, bank, int(value)
        elif how == 'bytes':
            return bytes.fromhex(value)
        return textcodec.loads(lines[key])

    def name(self, number):
        rows = self._rows('number', ENGINE, 'names.tsv')
        return bytes.fromhex(rows[number]['bytes'])

    def glyph(self, number):
        def make():
            rows, _ = read_indexed(self._at('font', 'glyphs.png'))
            return rows, len(rows[0]) // font.W
        if not 0 <= number < font.COUNT:
            raise IndexError('glyph 0x%X' % number)
        rows, across = self._once('font', make)
        x, y = number % across * font.W, number // across * font.H
        return [rows[y + k][x:x + font.W] for k in range(font.H)]

    def width(self, number):
        rows = self._once('widths', lambda: [
            int(r['width']) for r in _table(self._at('font', 'widths.tsv'))])
        return rows[number]

    # ---- portraits -----------------------------------------------------------
    def portrait(self, number):
        def make():
            rows, _ = read_indexed(self._at('portraits',
                                            'portrait%03d.png' % number))
            left, top = self._read_json('portraits.json')['places'][number]
            return rows, left, top
        return self._once(('portrait', number), make)

    def portrait_colours(self, entry):
        return self._read_json('portraits.json')['colours'][entry]

    # ---- the box and the banner ----------------------------------------------
    def tiles(self, name):
        return self._once(('tiles', name), lambda: mapdata._read_tiles(
            self._engine('tiles', name + '.png'),
            self._read_json('tiles', 'count.json')[name]))

    def weather_tiles(self):
        def make():
            return weather_tiles(self._at('screens', 'menu', 'obj_a.png'))
        return self._once('weather tiles', make)

    def palette(self, name):
        table = self._by('palettes.tsv', lambda rows: {
            r['name']: _unwords(r['colours']) for r in rows})
        return table[name]


def weather_tiles(path):
    """The drop's and the flake's pictures out of the screens export's
    menu/obj_a."""
    sheet = next(s for s in screens_assets.SHEETS if s.name == 'menu/obj_a')
    rows = read_indexed(path)[0]
    places = screens_export.sheet_layout(sheet, 136)[0]
    return [[[v & 15 for v in rows[y * 8 + j][x * 8:x * 8 + 8]]
             for j in range(8)]
            for x, y, _ in (places[129], places[130])]


def take_source(argv):
    """(what the player reads, the other arguments): the folder `--assets`
    names, or the workspace there with its edits; else the ROM image."""
    if '--assets' in argv:
        at = argv.index('--assets')
        folder, argv = argv[at + 1], argv[:at] + argv[at + 2:]
        if os.path.isfile(os.path.join(folder, 'mod.json')):
            from ffta.scene import built
            from ffta.workspace import Workspace
            return built.of(Workspace(folder)), argv
        return AssetData(folder), argv
    path, argv = take_rom(argv)
    with open(path, 'rb') as f:
        return f.read(), argv


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    export(rom, argv[0])
    print('-> %s' % os.path.join(argv[0], ENGINE))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
