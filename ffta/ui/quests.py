"""The workspace's new missions, `new_battles.json` (a newbattle.py spec), and
what a form needs to fill one in.  No Qt here.

A battle made here states its whole encounter (map, deployment tiles, units),
so that what the window shows is what the build writes.  Keys the window does
not know are kept."""
import csv
import json
import os
import struct

from ffta.battle import encounters, newbattle, unitsheet
from ffta.field import terrain
from ffta.strings import textcodec as tc
from ffta.ui import mapsdata

FILE = 'new_battles.json'
KINDS = {'battles': 'b', 'dispatches': 'd'}
MARCHE = newbattle.endings.MARCHE


def _rows(workspace, rel):
    path = workspace.at(rel)
    if not os.path.isfile(path):
        path = os.path.join(workspace.original, *rel.split('/'))
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def rom_units(rom):
    """{(encounter, unit): cells} of every unit, as unitsheet names them."""
    base, out = encounters.table_base(rom), {}
    for e in range(1, encounters.COUNT + 1):
        at = base + e * encounters.REC - encounters.B
        count, address = struct.unpack_from('<H2xI', rom, at)
        for k in range(count):
            start = address - encounters.B + k * encounters.UNIT
            out[e, k] = {c: str(v) for c, v in unitsheet.fields(
                rom[start:start + encounters.UNIT]).items()}
    return out


def tiles_of(text):
    return [[int(v) for v in t.split(',')] for t in text.split()]


class Game:
    """What a new mission is made from: shipped missions, their encounters and
    the units on them, as the workspace has them."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.load()

    def load(self):
        ws = self.workspace
        missions = {int(r['id']): r for r in _rows(ws, 'stats/missions.tsv')}
        entries = {int(r['index']): r
                   for r in _rows(ws, 'battles/entries.tsv')}
        self.encounters = {int(r['index']): r
                           for r in _rows(ws, 'battles/encounters.tsv')}
        self.units, self.unit_cells = {}, rom_units(ws.rom)
        for r in _rows(ws, 'units/units.tsv'):
            e, k = int(r['encounter']), int(r['unit'])
            cells = self.unit_cells.get((e, k)) \
                or self.unit_cells.get((e, k - 1), {})
            cells = dict(cells, **{c: v for c, v in r.items() if v})
            self.unit_cells[e, k] = cells
            if cells['kind'] != unitsheet.GONE:
                self.units.setdefault(e, []).append(cells)
        self.most_units = max(len(u) for u in self.units.values())
        self.missions = missions
        self.places, maps = {}, {}
        for e in entries.values():
            if e['_place']:
                self.places.setdefault(int(e['location']), e['_place'])
                enc = self.encounters.get(int(e['encounter']))
                if enc:
                    maps.setdefault(int(enc['map']), e['_place'])
        self.map_places = maps
        # battle missions that can be copied: {id: (encounter, location)}
        self.templates = {}
        for i, m in missions.items():
            if int(m['type']) != newbattle.BATTLE:
                continue
            e = entries.get(int(m['encounter_entry']))
            if e and self.units.get(int(e['encounter'])):
                self.templates[i] = int(e['encounter']), int(e['location'])
        self.dispatches = [i for i, m in missions.items()
                           if int(m['type']) == newbattle.DISPATCH
                           and m['name'] not in ('', '-')]

    def terrain(self, map_id):
        """16 rows of 16 (height, flags), or None for a map not known."""
        folder = mapsdata.folder_of(self.workspace, map_id)
        path = folder and os.path.join(folder, 'terrain.tsv')
        if path and os.path.isfile(path):
            with open(path, encoding='utf-8-sig') as f:
                rows = [line.split() for line in f if line.strip()]
            return [[tuple(int(v) for v in c.split('/')) for c in row[:16]]
                    for row in rows[:16]]
        if not 1 <= map_id <= terrain.COUNT:
            return None
        grid = terrain.grid_of(self.workspace.rom, map_id - 1)
        return [[(grid[2 * (16 * y + x)], grid[2 * (16 * y + x) + 1])
                 for x in range(16)] for y in range(16)]

    def encounter(self, template):
        """The `encounter` of a new battle copied from mission `template`."""
        e = self.templates[template][0]
        record = self.encounters[e]
        deploy = tiles_of(record['deploy'])
        units = [{'copy': [e, int(u['unit'])], 'job': int(u['job']),
                  'level': int(u['level']), 'x': int(u['x']),
                  'y': int(u['y']), 'facing': int(u['facing'])}
                 for u in self.units[e]]
        return {'template': e, 'map': int(record['map']), 'deploy': deploy,
                'deploy_limit': max(1, min(int(record['deploy_limit']),
                                           len(deploy))),
                'units': units}

    def identity(self, unit):
        """The special unit id of a spec's unit (1 is a generic one)."""
        if 'id' in unit:
            return unit['id']
        kind = self.copied(unit).get('kind', '1')
        return 1 if kind == unitsheet.GONE else int(kind)

    def copied(self, unit):
        """The cells of the unit a spec's unit is copied from, or {}."""
        return self.unit_cells.get(tuple(unit.get('copy', ())), {})


class Quests:
    """The spec, stored whole on each change."""

    def __init__(self, workspace):
        self.path = workspace.at(FILE)
        self.game = Game(workspace)
        self.load()

    def _stamp(self):
        try:
            s = os.stat(self.path)
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def load(self):
        self.stamp = self._stamp()
        self.error = ''
        spec = {}
        if self.stamp is not None:
            try:
                with open(self.path, encoding='utf-8-sig') as f:
                    spec = json.load(f)
                if not isinstance(spec, dict):
                    raise ValueError('not an object')
            except ValueError as e:     # a hand edit: say so, never overwrite
                self.error, spec = '%s: %s' % (FILE, e), {}
        self.spec = spec

    def reload_if_changed(self):
        changed = self._stamp() != self.stamp
        if changed:
            self.load()
            self.game.load()
        return changed

    def text(self):
        return json.dumps(self.spec, ensure_ascii=False, indent=1)

    def store(self, text):
        """Replace the whole spec; an empty one removes the file."""
        if self.error:
            raise ValueError(self.error)
        spec = json.loads(text)
        if not any(spec.values()):
            if os.path.exists(self.path):
                os.remove(self.path)
        else:
            temp = self.path + '.tmp'
            with open(temp, 'w', encoding='utf-8', newline='') as f:
                f.write(json.dumps(spec, ensure_ascii=False, indent=1) + '\n')
            os.replace(temp, self.path)
        self.spec = spec
        self.stamp = self._stamp()

    # ---- records, keyed 'b0', 'd1' ------------------------------------------
    def keys(self):
        return [letter + str(n) for kind, letter in KINDS.items()
                for n in range(len(self.spec.get(kind, [])))]

    @staticmethod
    def where(key):
        kind = next(k for k, v in KINDS.items() if v == key[0])
        return kind, int(key[1:])

    def record(self, key):
        kind, n = self.where(key)
        return self.spec[kind][n]

    def changed_copy(self):
        return json.loads(self.text())

    def added(self, kind, record):
        """(spec text with `record` at the end of `kind`, its key)."""
        spec = self.changed_copy()
        spec.setdefault(kind, []).append(record)
        return (json.dumps(spec, ensure_ascii=False, indent=1),
                KINDS[kind] + str(len(spec[kind]) - 1))

    def removed(self, key):
        spec = self.changed_copy()
        kind, n = self.where(key)
        del spec[kind][n]
        if not spec[kind]:
            del spec[kind]
        return json.dumps(spec, ensure_ascii=False, indent=1)

    def with_record(self, key, record):
        spec = self.changed_copy()
        kind, n = self.where(key)
        spec[kind][n] = record
        return json.dumps(spec, ensure_ascii=False, indent=1)

    def uses_map(self, map_id):
        """Whether a new battle is fought on map `map_id`."""
        return any(self.record(k).get('encounter', {}).get('map') == map_id
                   for k in self.keys())

    def new_battle(self, name, template=newbattle.TEMPLATE):
        if template not in self.game.templates:
            template = next(iter(self.game.templates))
        return {'name': name, 'description': '', 'template': template,
                'location': self.game.templates[template][1], 'mission': {},
                'encounter': self.game.encounter(template)}

    def new_dispatch(self, name):
        return {'name': name, 'description': '',
                'template': newbattle.DISPATCH_TEMPLATE, 'mission': {}}

    @staticmethod
    def check_text(text):
        """Refuse what the game's font cannot write."""
        try:
            tc.loads(text + '@0')
        except tc.TextError as e:
            raise ValueError(e)
        return text
