"""The shipped battles: who stands where in an encounter.  No Qt here.

One record is an encounter, edited as a single cell 'state' holding the JSON of
its map, start tiles, deploy limit and units.  It is stored in the workspace's
units/units.tsv and battles/encounters.tsv, in the layout `dump` gives."""
import csv
import json
import os

from ffta.battle import battles, unitsheet
from ffta.ui.data import reference
from ffta.ui.quests import Game, shipped_units

UNITS, ENCOUNTERS = 'units/units.tsv', 'battles/encounters.tsv'
FIELDS = unitsheet.COLUMNS[2:]      # a unit's cells, without its key
ENC_FIELDS = ('map', 'deploy', 'deploy_limit')


def _same(a, b):
    try:
        return int(a, 0) == int(b, 0)
    except (TypeError, ValueError):
        return a == b


class _Sheet:
    """One TSV: the extracted rows under the workspace's own."""

    def __init__(self, workspace, rel, key, quoting):
        self.path = workspace.at(rel)
        self.was = workspace.was(rel)
        self.key, self.quoting = key, quoting
        self.columns, self.original, _ = self._read(self.was)
        self.extracted = list(self.columns)     # what the extraction wrote
        self.load()

    def _stamp(self):
        try:
            s = os.stat(self.path)
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def _dialect(self):
        return dict(delimiter='\t', quoting=self.quoting,
                    escapechar='\\' if self.quoting == csv.QUOTE_NONE else None)

    def _read(self, path):
        with open(path, encoding='utf-8-sig', newline='') as f:
            lines = f.readlines()
        notes = [x for x in lines if x.startswith('#')]
        r = csv.DictReader([x for x in lines if not x.startswith('#')],
                           **self._dialect())
        rows = {self.key(row): row for row in r}
        return list(r.fieldnames or []), rows, notes

    def load(self):
        self.stamp = self._stamp()
        # no file means "no change": the first edit writes the whole sheet
        columns, self.rows, self.notes = self._read(
            self.path if self.stamp else self.was)
        self.columns = columns + [c for c in self.columns if c not in columns]
        self.file_columns = columns

    def fill(self, rows):
        """Give the original rows the columns an older extraction lacks."""
        for key, row in self.original.items():
            for c, v in rows.get(key, {}).items():
                if c not in row:
                    row[c] = v
                    if c not in self.columns:
                        self.columns.append(c)

    def _written(self):
        """The columns to save: one the file never had only if it says
        something new."""
        def says(c):
            return any(row.get(c) and not _same(
                row[c], self.original.get(key, {}).get(c))
                for key, row in self.rows.items())
        return [c for c in self.columns
                if c in self.extracted or c in self.file_columns or says(c)]

    def stale(self):
        return self._stamp() != self.stamp

    def row(self, key):
        """A row as the build will see it, or None."""
        if key not in self.rows and key not in self.original:
            return None
        row = dict(self.original.get(key, {}))
        row.update((c, v) for c, v in self.rows.get(key, {}).items()
                   if v is not None)
        return row

    def put(self, key, cells):
        """Store a row's cells; a row the file lacks and leaves alone stays
        out of it."""
        now = self.row(key)
        if now is None:
            now = dict(cells)
        else:
            new = {c: v for c, v in cells.items()
                   if not _same(now.get(c), v)}
            if not new:
                return False
            was = self.original.get(key, {})
            for c, v in new.items():        # back as it was, to the letter
                now[c] = was[c] if c in was and _same(was[c], v) else v
        self.rows[key] = now
        return True

    def save(self, order):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        temp = self.path + '.tmp'
        with open(temp, 'w', encoding='utf-8', newline='') as f:
            f.writelines(self.notes)
            columns = self._written()
            w = csv.DictWriter(f, columns, lineterminator='\n',
                               restval='', extrasaction='ignore',
                               **self._dialect())
            w.writeheader()
            w.writerows(self.rows[k] for k in order(self.rows))
        os.replace(temp, self.path)
        self.file_columns = columns
        self.stamp = self._stamp()


# Runs of encounters the missions lead to, first and last index, and the key of
# their name in ffta/ui/i18n.py (docs/formats/battles.md, "Groups").
GROUPS = ((30, 58, 'group_story'), (235, 326, 'group_mission'),
          (398, 420, 'group_help'))


def group_of(encounter):
    """The key of the group of an encounter, None outside the known ones."""
    return next((name for first, last, name in GROUPS
                 if first <= encounter <= last), None)


class Shipped:
    name = 'shipped'
    columns = ['state']

    def __init__(self, workspace):
        self.workspace = workspace
        self.units = _Sheet(workspace, UNITS,
                            lambda r: (int(r['encounter']), int(r['unit'])),
                            csv.QUOTE_MINIMAL)
        self.encounters = _Sheet(workspace, ENCOUNTERS,
                                 lambda r: int(r['index']), csv.QUOTE_NONE)
        self.game = Game(workspace)
        self.units.fill(shipped_units(workspace))
        self.shipped_units = {}
        for e, k in self.units.original:
            self.shipped_units[e] = max(self.shipped_units.get(e, 0), k + 1)
        self.original = {e: {'state': self._state(e, self.units.original,
                                                  self.encounters.original)}
                         for e in sorted(self.shipped_units)
                         if e in self.encounters.original}
        self.overrides = {
            int(r['encounter']): (set(map(int, r['actors'].split())),
                                  set(map(int, r['maps'].split())))
            for r in reference(workspace, 'scene_overrides')}
        self._names()
        self._compare()

    def _names(self):
        """What a battle is called: the mission that leads to it, if any."""
        missions = {int(m.get('encounter_entry') or 0): m['name']
                    for m in self.game.missions.values()
                    if m['name'] not in ('', '-', 'dummy')}
        path = self.workspace.find('battles/entries.tsv')
        self.called, self.where, self.entries = {}, {}, {}
        for entry in battles.read_tsv(path):
            e = int(entry['encounter'])
            self.entries[int(entry['index'])] = e
            name = missions.get(int(entry['index']))
            if name and name not in self.called.setdefault(e, []):
                self.called[e].append(name)
            if entry.get('_place'):
                self.where.setdefault(e, entry['_place'])

    def _state(self, e, units, encounters):
        """The JSON of encounter `e` as `units` and `encounters` have it."""
        enc = encounters[e]
        found, k = [], 0
        while (e, k) in units:
            row = dict(self.units.original.get((e, k), {}), **units[e, k])
            found.append({c: row.get(c) or '' for c in FIELDS})
            k += 1
        return json.dumps({
            'map': int(enc['map']),
            'deploy': [list(t) for t in battles.parse_tiles(enc['deploy'])],
            'limit': int(enc['deploy_limit']), 'units': found}, sort_keys=True)

    def _current(self, e):
        units = {}
        k = 0
        while self.units.row((e, k)) is not None:
            units[e, k] = self.units.row((e, k))
            k += 1
        return self._state(e, units, {e: self.encounters.row(e)})

    def _compare(self):
        self.rows = set()           # the encounters that differ
        touched = {e for e, _ in self.units.rows} | set(self.encounters.rows)
        for e in touched & set(self.original):
            try:
                if self._current(e) != self.original[e]['state']:
                    self.rows.add(e)
            except (ValueError, KeyError, TypeError):
                self.rows.add(e)    # the build reports what is wrong

    # ---- what data.Table answers --------------------------------------------
    def reload_if_changed(self):
        if not (self.units.stale() or self.encounters.stale()):
            return False
        self.units.load()
        self.encounters.load()
        self._compare()
        return True

    def ids(self):
        return sorted(self.original)

    def get(self, i, column='state'):
        return self._current(i)

    def scene_units(self, i):
        """The units (0-based) the battle's scene puts on a tile itself.  A
        unit added here is not one: it stands where its record says."""
        ids = self.overrides.get(i, ((), ()))[0]
        return [k for k in range(self.shipped_units[i])
                if int(self.units.original[i, k]['kind'], 0) in ids]

    def scene_maps(self, i):
        """The maps the battle's scene loads in place of the record's."""
        return sorted(self.overrides.get(i, ((), ()))[1])

    def state(self, i):
        return json.loads(self._current(i))

    def changed(self, i, column='state'):
        return self._current(i) != self.original[i]['state']

    def modified(self, i):
        return i in self.rows

    def added(self, i):
        return False

    def check(self, column, text):
        return text

    def room(self, i):
        """How many start tiles encounter `i` has place for."""
        return len(json.loads(self.original[i]['state'])['deploy'])

    def set(self, i, column, text):
        """Store a whole state and write the files that change."""
        self.reload_if_changed()
        state = json.loads(text)
        if len(state['deploy']) > self.room(i) \
                or self.room(i) and not state['deploy']:
            raise ValueError('1..%d' % self.room(i))
        units = False
        for k, unit in enumerate(state['units']):
            cells = {c: str(unit[c]) for c in FIELDS if str(unit[c])}
            cells.update(encounter=str(i), unit=str(k))
            units |= self.units.put((i, k), cells)
        k = len(state['units'])             # added units taken away again
        while k < self.shipped_units[i] or (i, k) in self.units.rows:
            if k >= self.shipped_units[i]:
                del self.units.rows[i, k]
                units = True
            k += 1
        old = self.encounters.row(i)
        cells = {'map': str(state['map']),
                 'deploy_limit': str(state['limit'])}
        tiles = [tuple(t) for t in state['deploy']]
        if tiles != battles.parse_tiles(old['deploy']):
            cells['deploy'] = battles.format_tiles(tiles)
        elsewhere = self.encounters.put(i, cells)
        if units:
            self.units.save(sorted)
        if elsewhere:
            self.encounters.save(sorted)
        if self.changed(i):
            self.rows.add(i)
        else:
            self.rows.discard(i)

    def battle_of(self, entry):
        """The battle listed here that a mission's `encounter_entry` leads to,
        or None."""
        e = self.entries.get(entry) if entry else None
        return e if e in self.original else None

    def on_map(self, map_id):
        """The shipped battles fought on map `map_id`."""
        return [e for e in self.ids()
                if int(self.encounters.row(e)['map']) == map_id]

    def id_at_line(self, sheet, line):
        """The encounter of a line of one of the two files."""
        rows = (self.units if sheet == 'units' else self.encounters).rows
        keys = sorted(rows)
        if not 0 <= line - 2 < len(keys):
            return None
        e = keys[line - 2]
        e = e[0] if sheet == 'units' else e
        return e if e in self.original else None
