"""The scene player's data, from a mod workspace as its files are now: what a
build would put in the image, without building it.

    data = WsData(ws)       # a workspace.Workspace
    data.scenes             # {name of a new scene: its event number}

Everything is read from .ffta/original; what `ws.project` says the build would
take is then put over it, so a deleted file or row means "unchanged" here as
there.  A file is read and checked when the object is made.  The ROM is not
read: `play_image` is the exported sound with the edited songs in it.
"""
import csv
import json
import os
import re
import shutil
import tempfile
import types

from ffta import campaign, playdata
from ffta.battle import battles, newbattle, unitsheet
from ffta.core.build import ENC_COUNT, EVENT_COUNT, UNIT, RomBuilder
from ffta.field import mapdata
from ffta.gamedata import names
from ffta.gfx import ownpal, sheetimport, sheets, spritewrite
from ffta.gfx import sprites as sp
from ffta.gfx.spells import assets as spells, playfiles
from ffta.gfx.spells import numbers as own
from ffta.gfx.screens_gba import read_indexed
from ffta.scene import assetdata, newscene, romdata, scriptasm
from ffta.sound import midisong
from ffta.strings import dialogue, textcodec

# cache keys of assetdata.AssetData
ENTRIES = ('index', ('battles', 'entries.tsv'))
OFFERS = ('index', ('battles', 'offers.tsv'))
ENCOUNTERS = ('index', ('battles', 'encounters.tsv'))
SPECIALS = ('id', ('stats', 'specials.tsv'))
JOBS = ('id', ('stats', 'jobs.tsv'))
EVENTS = ('event', (assetdata.ENGINE, 'events.tsv'))
NAMES = ('number', (assetdata.ENGINE, 'names.tsv'))
OWN = 1000              # own sprite palettes made here: OWN + the set


def _rows(path):
    """[{column: text}] of a spreadsheet, blank cells left out."""
    with open(path, encoding='utf-8-sig', newline='') as f:
        lines = [x for x in f if not x.startswith('#')]
    return [{k: v.strip() for k, v in row.items() if k and v and v.strip()}
            for row in csv.DictReader(lines, delimiter='\t',
                                      quoting=csv.QUOTE_NONE)]


# files the edits of are applied over, with their own checks (WsData._load)
OVERLAID = ('sprites/', 'maps/', 'portraits/', 'units/', 'dialogue.txt',
            'scripts.txt')


class _Units:
    """The unit lists of unitsheet.py's and newbattle.py's builder, from
    units.tsv."""

    def __init__(self, path, job_end):
        self.job_end = job_end
        self.units_before = {}
        self.lists = {}
        for row in _rows(path):
            record = bytearray(UNIT)
            for column, text in row.items():
                if column not in ('encounter', 'unit'):
                    unitsheet.set_field(record, column, text, 256)
            self.lists.setdefault(int(row['encounter']), []).append(
                bytes(record))
        self.enc_count = max(self.lists)

    def get_units(self, e):
        return list(self.lists.get(e, []))

    def set_units(self, e, units):
        self.lists[e] = list(units)

    def commit_units(self):
        pass

    def _enc(self, e):
        return e << 16

    def u16(self, address):                 # a unit count
        return len(self.lists.get(address >> 16, []))

    def u32(self, address):                 # where a list is
        return address - 4 & ~0xFFFF

    def write(self, address, record):
        self.lists[address >> 16][(address & 0xFFFF) // UNIT] = record

    def listed(self):
        """{encounter: [unit]}, as AssetData keeps it."""
        return {e: [romdata.unit_tuple(u) for u in units]
                for e, units in self.lists.items()}


class WsData(assetdata.AssetData):
    sheets = None           # edited sheets are applied here, not by the view

    def __init__(self, ws):
        with tempfile.TemporaryDirectory() as temp:
            project, status = ws.project(temp)
            super().__init__(ws.path, ws.original)
            self._ws = ws
            self.scenes = {}
            self._paint = {}        # (tile address, high nibble) -> colour
            self._made = {}         # new sprite set -> (actions, pieces)
            self._colours = {}      # own palette number -> 16 colours
            self._own = {}          # special unit -> (set, bank, palette)
            self._faces = {}        # portrait -> its own colours
            self._jobs = {}         # added job -> the job it copies
            self._load(project, status)

    def _load_songs(self, songs, voices):
        image = super().play_image()
        if image is None:
            return
        builder = RomBuilder(image, check_sha1=False)
        for slot, path in songs.items():
            midisong.add_song(builder, path, int(slot),
                              voices=voices.get(str(int(slot))))
        self._cache['play'] = builder.result()

    def effect_image(self):
        return self._cache.get('effects') or super().effect_image()

    def _load_spells(self, changed):
        """Edited colours, tiles and data of spells/ and scene/data/, for the
        effects a scene's clip draws.  An image apart from the sound's: each
        builder wants the free space its own."""
        names = [n for n in changed
                 if n in ('spells/palettes.tsv', 'spells/numbers.tsv')
                  or n.startswith(('spells/tiles/', 'spells/data/',
                                   'scene/data/'))]
        own.use(self._ws.find('spells/player.tsv'))
        if not names or not os.path.exists(self._at(playdata.INDEX)):
            return
        # read anew: the cached one may hold the edited songs already
        builder = RomBuilder(playdata.image(self._engine()),
                             check_sha1=False)
        with tempfile.TemporaryDirectory() as temp:
            # only those: all of them is slow
            for name in playfiles.wanted(names):
                out = os.path.join(temp, name)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                shutil.copyfile(self._ws.at(name), out)
            if any(n.startswith('spells/') for n in names):
                spells.apply(builder, os.path.join(temp, 'spells'))
            playfiles.apply(builder, os.path.join(temp, 'scene',
                                                  playfiles.DATA))
        self._cache['effects'] = builder.result()

    def _load(self, project, status):
        changed = set(status['modified'] + status['added'])
        if 'music' in project:
            self._load_songs(project['music'],
                             project.get('music_voices', {}))
        self._load_spells(changed)
        for name in changed:            # the staff roll's pages
            found = re.match(r'screens/ending/credits_(\d+)\.png$', name)
            if found:
                self._cache[('card', int(found[1]))] = \
                    read_indexed(self._ws.at(name))
        if 'screens/menu/obj_a.png' in changed:
            self._cache['weather tiles'] = assetdata.weather_tiles(
                self._ws.at('screens/menu/obj_a.png'))
        if 'stats' in project:
            self._load_stats(changed)
        if 'names' in project and 'names/characters.tsv' in changed:
            self._load_names()
        if 'dialogue' in project:
            self._load_dialogue(project['dialogue'])
        if 'scripts' in project:
            self._load_scripts(project['scripts'])
        if 'scenes' in project:
            self._load_scenes(project['scenes'])
        self._load_maps(project)
        self._load_battles(project)
        for row in project.get('sprites', []):
            self._new_set(row)
        for number, folder in project.get('sprite_edits', {}).items():
            self._edit_set(int(number), folder)
        if 'sheets' in project:
            self._load_sheets(project['sheets'])
        self._give_colours()
        if 'portraits' in project:
            self._load_portraits(changed)

    def _at(self, *parts):
        """What an overlay of _load applies edits to is the extracted copy;
        every other file is read as the workspace has it."""
        rel = '/'.join(parts)
        if rel.startswith(OVERLAID):
            return self.files.was(rel)
        return super()._at(*parts)

    # ---- spreadsheets --------------------------------------------------------
    def _merged(self, rel, key='index'):
        """{key: row} of the original with the edited cells over it."""
        out = {int(r[key]): r for r in _rows(self.files.was(rel))}
        path = self._ws.at(rel)
        if os.path.isfile(path):
            for row in _rows(path):
                i = int(row[key])
                base = out.get(i)
                if base is None:
                    base = out.get(int(row.get('copy', '-1'), 0), {})
                    if rel == 'stats/jobs.tsv' and 'copy' in row:
                        self._jobs[i] = int(row['copy'], 0)
                out[i] = {**base, **row}
        for row in out.values():
            for column, text in row.items():
                if text.lower().startswith(('0x', '-0x')):
                    row[column] = str(int(text, 0))
        return out

    def _load_stats(self, changed):
        for key, rel in ((SPECIALS, 'stats/specials.tsv'),
                         (JOBS, 'stats/jobs.tsv')):
            if rel in changed:
                self._cache[key] = self._merged(rel, 'id')

    def _load_names(self):
        was = {int(r['id']): r.get('text', '') for r in _rows(
            self.files.was('names/characters.tsv'))}
        table = self._rows('number', assetdata.ENGINE, 'names.tsv')
        for row in _rows(self._ws.at('names/characters.tsv')):
            i = int(row['id'])
            if 'text' in row and row['text'] != was.get(i):
                table[i] = {'bytes': names.encode(row['text']).hex()}

    # ---- text and scripts ----------------------------------------------------
    def _load_dialogue(self, path):
        try:
            lines = dialogue.load(self._at('dialogue.txt'))
            mine = dialogue.load(path)
        except SystemExit as e:
            raise ValueError('dialogue.txt: %s' % e)
        for key, text in mine.items():
            if text != lines.get(key):
                textcodec.loads(text)
                lines[key] = text
        self._cache['dialogue'] = lines

    def _load_scripts(self, path):
        def extents(path):
            with open(path, encoding='utf-8-sig') as f:
                text = f.read()
            heads = list(assetdata.HEAD.finditer(text))
            ends = [m.start() for m in heads[1:]] + [len(text)]
            return {int(m.group(3), 16): ('%s:%s' % m.group(1, 2),
                                          text[m.end():end])
                    for m, end in zip(heads, ends)}

        was, mine = extents(self._at('scripts.txt')), extents(path)
        out = {}
        for address, (source, body) in was.items():
            new = mine.get(address, (None, body))[1]
            if new.strip() != body.strip():
                try:
                    scriptasm.loads(new, self.lens)
                except scriptasm.AsmError as e:
                    raise ValueError('scripts.txt, script %s: %s' % (source, e))
            out[source] = new
        self._cache['scripts'] = out

    def _load_scenes(self, paths):
        called, specs = campaign.scene_specs(paths)
        try:
            lines, scripts = newscene.encode(specs, self.lens)
        except scriptasm.AsmError as e:
            raise ValueError('a new scene: %s' % e)
        # the scripts follow the last one of their group
        first = 1 + max(int(s.split(':')[1]) for s in self._scripts()
                        if s.startswith('%d:' % newscene.GROUP))
        events = self._rows('event', assetdata.ENGINE, 'events.tsv')
        for n, (name, code) in enumerate(zip(called, scripts)):
            event, source = EVENT_COUNT + n, 'new:%d' % n
            events[event] = {'group': newscene.GROUP, 'script': first + n,
                             'bank': newscene.BANK, 'source': source}
            self._cache['script', source] = code
            self.scenes[name] = event
        self._new_lines = lines

    def message(self, kind, bank, index):
        if self.scenes and kind == 'story' and bank == newscene.BANK:
            if not 0 <= index < len(self._new_lines):
                raise KeyError(index)
            return self._new_lines[index]
        return super().message(kind, bank, index)

    # ---- maps ----------------------------------------------------------------
    def _load_maps(self, project):
        for number, folder in project.get('edited_maps', {}).items():
            self._cache['map', int(number)] = mapdata.read_dir(folder)
        self._map_count = mapdata.COUNT
        for folder in project.get('maps', []):
            data = mapdata.read_dir(folder)
            # as add_maps: what the new record takes from its template
            if not data['animation']:
                data['anims'] = {}
            elif not data['anims'] or 'sky' not in data:
                template = mapdata.read_dir(
                    self._at('maps', '%03d' % data['template']))
                data['anims'] = data['anims'] or template['anims']
                data.setdefault('sky', template['sky'])
            data.setdefault('sky', [0, 0])
            self._map_count += 1
            self._cache['map', self._map_count] = data

    # ---- battles -------------------------------------------------------------
    def _load_battles(self, project):
        if 'battles' in project:
            self._cache[ENTRIES] = self._merged('battles/entries.tsv')
            self._cache[OFFERS] = self._merged('battles/offers.tsv')
            table = self._merged('battles/encounters.tsv')
            for row in table.values():
                for column in ('deploy', 'judge_spot'):
                    row[column] = ' '.join(
                        '%d,%d' % t for t in
                        battles.parse_tiles(row.get(column, '')))
            self._cache[ENCOUNTERS] = table
        spec = None
        if 'new_battles' in project:
            with open(project['new_battles'], encoding='utf-8') as f:
                spec = json.load(f)
        units = None
        if 'units' in project or spec:
            jobs = self._rows('id', 'stats', 'jobs.tsv')
            units = _Units(self._at('units', 'units.tsv'), max(jobs) + 1)
            if 'units' in project:
                unitsheet.apply(units, project['units'])
            self._cache['units'] = units.listed()
        for number, map_id in project.get('encounter_maps', {}).items():
            number, map_id = int(number), int(map_id)
            if not 0 <= map_id <= self._map_count:
                raise ValueError('encounter_maps: there is no map %d' % map_id)
            self._cache['encounter', number] = dict(self.encounter(number),
                                                    map=map_id)
        if spec:
            self._add_battles(spec, units)

    def _add_battles(self, spec, units):
        """The entries and encounters newbattle.add makes."""
        entries = self._entries()
        missions = self._merged('stats/missions.tsv', 'id')
        named = {int(m.get('encounter_entry', 0)) for m in missions.values()}
        free = [i for i in newbattle.SPARE_ENTRIES if i not in named
                and not any(int(v) for k, v in entries[i].items()
                            if k != 'index' and not k.startswith('_'))]
        made = []
        for n, s in enumerate(spec.get('battles', [])):
            template = int(s.get('template', newbattle.TEMPLATE))
            old = entries[int(missions[template].get('encounter_entry', 0))]
            if not free or 'entry' in s and s['entry'] not in free:
                raise ValueError('battle %d: no free battle entry' % n)
            slot = s.get('entry', free[0])
            free.remove(slot)

            enc = dict(s.get('encounter', {}))
            base = int(enc.setdefault('template', int(old['encounter'])))
            if 'survive' in s:
                enc.setdefault('objective', 2)
            found = self.encounter(base)
            new = {'map': enc.get('map', found['map']),
                   'objective': enc.get('objective', found['objective']),
                   'deploy': [tuple(t) for t in enc['deploy']]
                   if 'deploy' in enc else found['deploy'],
                   'judge': found['judge'], 'judge_spot': found['judge_spot']}
            if not 1 <= new['map'] <= self._map_count:
                raise ValueError('battle %d: there is no map %d'
                                 % (n, new['map']))
            records = newbattle.plan_units(units, enc, base)
            new['units'] = [romdata.unit_tuple(u) for u in records]
            number = ENC_COUNT + 1 + n
            self._cache['encounter', number] = new

            event = s.get('event', int(old['event']))
            if isinstance(event, str):
                if event not in self.scenes:
                    raise ValueError('new_battles: there is no scene %r'
                                     % event)
                event = self.scenes[event]
            if any(k in s for k in ('survive', 'defeat', 'protect')):
                event = 255         # an ending's own event: never played here
            made.append((slot, dict(
                old, index=str(slot), location=str(s.get('location',
                                                         old['location'])),
                event=str(event), encounter=str(number), roster='0')))
        entries.update(made)

    # ---- who -----------------------------------------------------------------
    def special(self, ident):
        return self._own.get(ident) or super().special(ident)

    def character(self, ident):
        portrait, palette = super().character(ident)
        return portrait, ('own', portrait) if portrait in self._faces \
            else palette

    def job(self, number):
        rows = self._rows('id', 'stats', 'jobs.tsv')
        colours = self._rows('id', assetdata.ENGINE, 'job_colours.tsv')
        row = rows.get(number)
        source = self._jobs.get(number, number)
        if row is None or source not in colours:
            return None
        portrait = int(row['portrait'])
        return {'sprite': int(row['sprite']),
                'bank': int(colours[source]['bank']), 'portrait': portrait,
                'portrait_palette': ('own', portrait)
                if portrait in self._faces
                else int(colours[source]['portrait_palette'])}

    # ---- unit sprites --------------------------------------------------------
    def set_count(self):
        return max([super().set_count(), *(n + 1 for n in self._made)])

    def actions(self, number):
        if number in self._made:
            return self._made[number][0]
        if number >= super().set_count():
            return []
        return super().actions(number)

    def layers(self, number, action):
        if number in self._made or number >= super().set_count():
            return []
        return super().layers(number, action)

    def pieces(self, number, picture):
        if number in self._made:
            return self._made[number][1][picture]
        found = super().pieces(number, picture)
        if not self._paint:
            return found
        return self._once(('painted', number, picture[0]),
                          lambda: self._painted(picture, found))

    def _objects(self, name):
        """[(x, y, w, h, first tile)] of a picture."""
        objects = self._read_json('sprites.json')[name]
        if objects and len(objects[0]) < 5:
            raise ValueError('the workspace was extracted by an older version: '
                             'delete .ffta/original.done')
        return objects

    def _sources(self, name, w, h, tile):
        """(x, y, (tile address, high nibble)) of every pixel of an object."""
        first = int(name[:8], 16) + 32 * tile
        for y in range(h):
            for x in range(w):
                at = first + (y // 8 * (w // 8) + x // 8) * 32
                yield x, y, (at + y % 8 * 4 + x % 8 // 2, x & 1)

    def _painted(self, picture, pieces):
        name = picture[0]
        out = []
        for (x, y, w, h, rows), (*_, tile) in zip(pieces, self._objects(name)):
            rows = [bytearray(r) for r in rows]
            for px, py, source in self._sources(name, w, h, tile):
                v = self._paint.get(source)
                if v is not None:
                    rows[py][px] = v
            out.append((x, y, w, h, rows))
        return out

    def _folder(self, number):
        return self._at('sprites', '%03d' % number)

    def _pictures_of(self, number):
        """The names of the pictures of a shipped set."""
        listed = assetdata.AssetData._listed(self, number)
        return sorted({f[6][0] for frames in listed.values()
                       for f in frames if f[6]})

    def _picture(self, number, name):
        """Rows of colour numbers of a shipped picture, as its PNG has them:
        its pieces from the sheet put back together."""
        objects = self._objects(name)
        left = min(o[0] for o in objects)
        top = min(o[1] for o in objects)
        rows = [bytearray(max(o[0] + o[2] for o in objects) - left)
                for _ in range(max(o[1] + o[3] for o in objects) - top)]
        for x, y, w, h, piece in assetdata.AssetData.pieces(
                self, number, (name, left, top)):
            for n, line in enumerate(piece):
                for column, v in enumerate(line):
                    if v:
                        rows[y - top + n][x - left + column] = v
        return rows

    def _numbered(self, number, sources):
        """{name: rows of colour numbers} of {name: PNG, or such rows in the
        game's palette}; colours of its own are reduced to a palette for set
        `number`, as ownpal.prepare does."""
        shared = [ownpal.rgb(v) for v in self.sprite_palette(False, 0)]
        found = {n: ownpal.exported(p, shared) if isinstance(p, str) else p
                 for n, p in sources.items()}
        if all(rows is not None for rows in found.values()):
            return found
        pictures = [ownpal.load(p) if isinstance(p, str) else
                    [[shared[v] if v else None for v in row] for row in p]
                    for p in sources.values()]
        ownpal._background(pictures)
        colours, numbered = ownpal.quantize(pictures, 15)
        self._colours[OWN + number] = [0, *colours] \
            + [0] * (15 - len(colours))
        return dict(zip(sources, numbered))

    def _give_colours(self):
        """As ownpal._write_units: for every set in colours of its own, in the
        order of their numbers, the special units that draw it."""
        given = 0
        for number in sorted(n - OWN for n in self._colours):
            given = self._give_set(number, given)

    def _give_set(self, number, given):
        """`given` counts the units' sets that needed a bank; the new count."""
        for job, row in self._rows('id', 'stats', 'jobs.tsv').items():
            if job < 116 and int(row['sprite']) == number:
                raise ValueError(
                    'sprite set %d has colours of its own, but job %d draws it '
                    'too: keep the exported palette' % (number, job))
        rows = self._rows('id', 'stats', 'specials.tsv')
        users = [i for i, r in rows.items() if int(r['sprite']) == number]
        if not users:
            raise ValueError(
                'sprite set %d has colours of its own, but no special unit '
                'draws it' % number)
        old = [int(rows[i]['palette_bank']) for i in users
               if int(rows[i]['custom_palette'])]
        bank = old[0] if old else ownpal.BANKS[given % len(ownpal.BANKS)]
        for ident in users:
            self._own[ident] = number, bank, OWN + number + 1
        return given + (not old)

    def sprite_palette(self, own, index):
        if own and index in self._colours:
            return self._colours[index]
        return super().sprite_palette(own, index)

    def _edit_set(self, number, folder):
        """The PNGs of a shipped set, as spritewrite.apply writes them."""
        paths = {n: os.path.join(folder, n) for n in self._pictures_of(number)
                 if os.path.isfile(os.path.join(folder, n))}
        if not paths:
            return
        every = {n: self._picture(number, n)
                 for n in self._pictures_of(number)}
        rows = self._numbered(number, {**every, **paths})
        edits = {}
        for name in paths:
            was = every[name]
            now = rows[name]
            if len(now) != len(was) or len(now[0]) != len(was[0]) \
                    or max(map(max, now)) > 15:
                raise ValueError('sprites/%03d/%s: keep the size and colours '
                                 '0..15' % (number, name))
            if [bytes(r) for r in now] == [bytes(r) for r in was]:
                continue
            objects = self._objects(name)
            left = min(o[0] for o in objects)
            top = min(o[1] for o in objects)
            for x, y, w, h, tile in objects:
                for px, py, source in self._sources(name, w, h, tile):
                    at = x - left + px, y - top + py
                    v = now[at[1]][at[0]]
                    if v != was[at[1]][at[0]]:
                        if edits.setdefault(source, v) != v:
                            raise ValueError('sprites/%03d/%s: a shared tile '
                                             'is edited two ways'
                                             % (number, name))
        self._paint.update(edits)

    def _load_sheets(self, folders):
        """The edited sheets, as sheetimport.py writes them."""
        values, changes, own = {}, [], {}
        for folder in folders:
            number = int(os.path.basename(folder))
            with open(os.path.join(self._folder(number), sheets.META)) as f:
                meta = json.load(f)
            was = read_indexed(os.path.join(self._folder(number),
                                            sheets.SHEET))[0]
            path = os.path.join(folder, sheets.SHEET)
            now, colours = sheets.read(path, meta)
            if colours is not None:
                if number in ownpal.SHARED_TILES:
                    raise ValueError(
                        'set %d shares its tiles with set %d: keep the exported '
                        'palette' % (number, ownpal.SHARED_TILES[number]))
                own[number] = colours
            width, height = meta['cell']
            ax, ay = meta['anchor']
            listed = assetdata.AssetData._listed(self, number)
            frames = {}             # cell -> the frame it shows
            for row in meta['rows']:
                shown = [f for f in listed[row['action']] if f[0] != sp.EVENT]
                for frame, cell in zip(shown, row['frames']):
                    if cell['cell']:
                        frames[tuple(cell['cell'])] = frame
            for y, line in enumerate(now):
                if any(v and (x // width, y // height) not in frames
                       for x, v in enumerate(line)):
                    raise ValueError('%s: drawn in a cell that has no picture'
                                     % path)
            for (column, row), frame in sorted(frames.items(),
                                               key=lambda c: c[0][::-1]):
                differ = [(x, y) for y in range(height) for x in range(width)
                          if was[row * height + y][column * width + x]
                          != now[row * height + y][column * width + x]]
                if not differ:
                    continue
                places = self._layers(number, frame, values)
                for x, y in differ:
                    old = was[row * height + y][column * width + x]
                    v = now[row * height + y][column * width + x]
                    sources = places.get((x - ax, y - ay))
                    if sources is None:
                        raise ValueError(
                            '%s: row %d, column %d, pixel %d,%d: no object of '
                            'the frame covers it' % (path, row, column, x, y))
                    changes.append(('%s: row %d, column %d'
                                    % (path, row, column), x, y, sources,
                                    old, v))
        self._paint.update(sheetimport.resolve(values.__getitem__, changes))
        for number, colours in own.items():
            self._colours[OWN + number] = [0, *colours] \
                + [0] * (15 - len(colours))

    def _layers(self, number, frame, values):
        """sheetimport.layers of a frame; `values` gets what each tile pixel
        holds."""
        _, _, dx, dy, mirror, flip, picture = frame
        name = picture[0]
        out = {}
        pieces = assetdata.AssetData.pieces(self, number, picture)
        for (x, y, w, h, rows), (*_, tile) in zip(pieces, self._objects(name)):
            sources = {}
            for px, py, source in self._sources(name, w, h, tile):
                sources[px, py] = source
                values[source] = rows[py][px]
            x, y = x + dx, y + dy
            if mirror:
                x = -x - w
            for row in range(h):
                for column in range(w):
                    px = w - 1 - column if mirror else column
                    py = h - 1 - row if flip else row
                    out.setdefault((x + column, y + row), []).append(
                        sources[px, py])
        return out

    def _new_set(self, row):
        """A set of mod.json "sprites": spritewrite's clone, build or four."""
        number, donor = int(row['set']), int(row['donor'])
        folder = self._ws.at(row['dir'])
        if not os.path.isdir(folder):
            raise ValueError('%s does not exist' % folder)
        if not 0 <= donor < assetdata.AssetData.set_count(self):
            raise ValueError('sprites: there is no set %d' % donor)
        given = assetdata.AssetData.actions(self, donor)
        pieces, actions = {}, [None] * len(given)
        if row.get('four'):
            paths = {n: os.path.join(folder, '%d.png' % n) for n in range(4)}
            for path in paths.values():
                if not os.path.isfile(path):
                    raise ValueError('%s is missing' % path)
            for n, rows in self._numbered(number, paths).items():
                spritewrite.tiles_of(rows)          # checks the size
                pieces[n] = [(-8, -32, 16, 32, rows)]
            for a, frames in enumerate(given):
                if frames is not None:
                    actions[a] = [
                        (*f[:6], None if f[6] is None else
                         a % 2 + (2 if i % 4 in (1, 2) and len(frames) > 1
                                  else 0))
                        for i, f in enumerate(frames)]
        elif row.get('build'):
            found = spritewrite._sheet(folder)
            used = {a for a, frames in enumerate(given) if frames is not None}
            if set(found) != used:
                raise ValueError('%s: frames.tsv must have the donor\'s '
                                 'actions' % folder)
            paths = {n: os.path.join(folder, n) for n in os.listdir(folder)
                     if n.endswith('.png')}
            drawn = self._numbered(number, paths)
            for a, lines in found.items():
                actions[a], shown = [], None
                for r in lines:
                    if r['command'] == spritewrite.SHOW:
                        shown = r['picture'], r['x'], r['y']
                        if shown not in pieces:
                            rows = drawn[r['picture']]
                            spritewrite.split(rows)         # checks the size
                            pieces[shown] = [(r['x'], r['y'], len(rows[0]),
                                              len(rows), rows)]
                    picture = None if r['command'] in (sp.BLANK, sp.EVENT) \
                        else shown
                    actions[a].append((r['command'], r['duration'], r['dx'],
                                       r['dy'], bool(r['flip_x']),
                                       bool(r['flip_y']), picture))
        else:
            names_ = self._pictures_of(donor)
            paths = {n: os.path.join(folder, n)
                     if os.path.isfile(os.path.join(folder, n))
                     else self._picture(donor, n)
                     for n in names_}
            drawn = self._numbered(number, paths)
            for a, frames in enumerate(given):
                if frames is None:
                    continue
                actions[a] = frames
                for f in frames:
                    picture = f[6]
                    if picture is None or picture in pieces:
                        continue
                    name, left, top = picture
                    rows = drawn[name]
                    pieces[picture] = [
                        (x, y, w, h, [bytes(line[x - left:x - left + w])
                                      for line in rows[y - top:y - top + h]])
                        for x, y, w, h, _ in self._objects(name)]
        self._made[number] = actions, pieces

    # ---- portraits -----------------------------------------------------------
    def _load_portraits(self, changed):
        for rel in sorted(changed):
            head, _, name = rel.partition('/')
            if head != 'portraits' or not (name.startswith('portrait')
                                           and name.endswith('.png')):
                continue
            number = int(name[8:-4])
            was, palette = read_indexed(self._at('portraits', name))
            path = self._ws.at(rel)
            rows = ownpal.exported(path, palette)
            if rows is None:            # colours of its own
                notes = types.SimpleNamespace(own_portraits={})
                covered = {(x, y) for y in range(len(was))
                           for x in range(len(was[0]))}
                rows = ownpal.portrait(notes, number, path,
                                       (len(was[0]), len(was)), covered)
                colours = notes.own_portraits[number]
                self._faces[number] = [        # as A7Archive.colors
                    ((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3)
                    for v in [0, *colours, *[0] * (47 - len(colours))]]
            elif (len(rows), len(rows[0])) != (len(was), len(was[0])):
                raise ValueError('portrait %d is %dx%d'
                                 % (number, len(was[0]), len(was)))
            left, top = self._read_json('portraits.json')['places'][number]
            self._cache['portrait', number] = rows, left, top

    def portrait_colours(self, entry):
        if isinstance(entry, tuple):
            return self._faces[entry[1]]
        return super().portrait_colours(entry)
