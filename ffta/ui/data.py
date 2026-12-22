"""The spreadsheets of a workspace as tables the window can edit.  No Qt here.

A cell is written straight to the workspace's TSV, in the layout `dump` gives,
so a table put back to the ROM's values is the extracted file again.

The window reads the game's data from the workspace's files, never from the
ROM: a file that can be edited through `Workspace.find`, the game's own values
from .ffta/original."""
import csv
import json
import os

from ffta.gamedata import newitems, stats
from ffta.gamedata.specials import END as NEW_FIRST, MAX_INDEX as NEW_LAST

# table -> the workspace file
FILES = {t: 'stats/%s.tsv' % t
         for t in ('jobs', 'abilities', 'items', 'specials', 'missions')}


def reference(workspace, name):
    """[{column: text}] of engine/editor/`name`.tsv: what the game has that no
    file to edit says (ffta/export_assets.editor_data)."""
    path = os.path.join(workspace.original, 'engine', 'editor', name + '.tsv')
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f, delimiter='\t',
                                   quoting=csv.QUOTE_NONE))


def engine(workspace, name):
    """The rows of engine/`name`.tsv, as ffta/scene/assetdata.py writes it."""
    path = os.path.join(workspace.original, 'engine', name + '.tsv')
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f, delimiter='\t',
                                   quoting=csv.QUOTE_NONE))


def script_lengths(workspace):
    """[bytes] of each script opcode."""
    return [int(r['length']) for r in engine(workspace, 'opcodes')]


def name_texts(workspace, table):
    """{string number: text} of names/`table`.tsv, as the workspace has it."""
    path = workspace.find('names/%s.tsv' % table)
    with open(path, encoding='utf-8-sig') as f:
        lines = f.read().split('\n')[1:]
    return {int(i): text for i, _, text in
            (line.partition('\t') for line in lines if line)}


def _read(path, key='id', number=int):
    with open(path, encoding='utf-8-sig', newline='') as f:
        r = csv.DictReader(f, delimiter='\t')
        return list(r.fieldnames or []), {number(row[key]): row for row in r}


# table -> (first and last id of a record the build can add, ids a copy may name)
GROWS = {
    'jobs': (stats.JOB_COUNT, stats.MAX_JOB, range(stats.JOB_COUNT)),
    'abilities': (stats.ABILITY_COUNT, stats.MAX_ABILITY,
                  range(1, stats.ABILITY_COUNT)),
    'items': (newitems.FIRST, newitems.FIRST + len(newitems.IDS) - 1,
              range(1, stats.ITEM_COUNT)),
    'specials': (NEW_FIRST, NEW_LAST, None),     # whole rows, nothing copied
}


class Table:
    key = 'id'          # the column that numbers the rows
    text_of = {}        # column -> {value: the 'name' of an added row with it}
    upto = None         # gives the last job id a job column may hold

    def __init__(self, workspace, name):
        self.name = name
        self.path = workspace.at(FILES[name])
        self.original_path = os.path.join(workspace.original,
                                          *FILES[name].split('/'))
        self.fields = {f[0]: f for f in stats.TABLES[name][3]}
        self.name_ids = {
            int(r['id']): r['name_id']
            for r in reference(workspace, 'name_ids') if r['table'] == name}
        self.original_columns, self.original = _read(self.original_path, self.key)
        self.load()

    def _stamp(self):
        try:
            s = os.stat(self.path)
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def load(self):
        self.stamp = self._stamp()
        if self.stamp is None:              # a deleted file means "no change"
            self.columns, self.rows = list(self.original_columns), {}
        else:
            self.columns, self.rows = _read(self.path, self.key)

    def reload_if_changed(self):
        """True if another program wrote the file since it was read."""
        if self._stamp() == self.stamp:
            return False
        self.load()
        return True

    def ids(self):
        return sorted(set(self.original) | set(self.rows))

    def get(self, i, column):
        for rows in (self.rows, self.original):
            value = rows.get(i, {}).get(column)
            if value is not None:
                return value
        return ''

    def added(self, i):
        """A record the game does not have."""
        return i not in self.original

    def next_id(self):
        """The id a record added now would get; None when the table is full."""
        if self.name not in GROWS:
            return None
        first, last, _ = GROWS[self.name]
        return next((i for i in range(first, last + 1) if i not in self.rows),
                    None)

    def source_of(self, i):
        """The record of the game that `i` is, or was copied from."""
        if not self.added(i):
            return i
        try:
            return int(self.rows.get(i, {}).get('copy') or '', 0)
        except ValueError:
            return None

    def copy_of(self, template):
        """A whole row for the next id, with the values of `template`."""
        i = self.next_id()
        if i is None:
            raise ValueError('%d..%d' % GROWS[self.name][:2])
        row = {c: self.get(template, c) for c in self.columns}
        row[self.key] = str(i)
        sources = GROWS[self.name][2]
        if sources is not None:
            source = self.source_of(template)
            if source not in sources:
                raise ValueError('copy: %s' % template)
            row['copy'] = str(source)
            row['name_id'] = self.get(template, 'name_id') \
                or self.name_ids[source]
            row['name'] = self.get(template, 'name')
        return i, row

    def removable(self, i):
        """Only the last added record: the ids run without a gap."""
        return self.added(i) and i == max(self.rows)

    def put(self, i, row):
        """Store a whole added row, or with None take it away."""
        self.reload_if_changed()
        if row is None:
            self.rows.pop(i, None)
        else:
            self.rows[i] = dict(row)
            self.columns += [c for c in row if c not in self.columns]
        for column in ('copy', 'name_id'):     # ours, gone with the last row
            if column not in self.original_columns and not any(
                    r.get(column) for r in self.rows.values()):
                self.columns = [c for c in self.columns if c != column]
        self.save()

    def changed(self, i, column):
        return not _same(self.get(i, column),
                         self.original.get(i, {}).get(column, ''))

    def modified(self, i):
        return i not in self.original or any(
            self.changed(i, c) for c in self.rows.get(i, {}) if c != 'name')

    def check(self, column, text):
        """`text` as it is to be stored; ValueError if the build would refuse."""
        field = self.fields.get(column)
        if field is None:
            return text.strip()
        value = int(text.strip(), 0)
        lo, hi, scale = field[4], field[5], field[6]
        if self.upto and column in ('job', 'start_job', 'second_job'):
            hi = self.upto()
        if not lo <= value <= hi:
            raise ValueError('%d..%d' % (lo, hi))
        if value % scale:
            raise ValueError('x%d' % scale)
        return str(value)

    def set(self, i, column, text):
        """Store one cell and write the file."""
        self.reload_if_changed()
        if _same(self.get(i, column), text):
            return
        # a value the ROM holds is taken back even outside the known range
        original = self.original.get(i, {}).get(column)
        value = original if _same(original, text) else self.check(column, text)
        if column not in self.columns:
            self.columns.append(column)
        row = self.rows.get(i)
        if row is None:
            row = self.rows[i] = dict(self.original[i])
        row[column] = value
        if self.added(i) and column in self.text_of:
            row['name'] = self.text_of[column].get(int(value, 0), row['name'])
        self.save()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        order = [i for i in self.original if i in self.rows]
        order += sorted(set(self.rows) - set(self.original))
        temp = self.path + '.tmp'
        with open(temp, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, self.columns, delimiter='\t', restval='',
                               lineterminator='\n', extrasaction='ignore')
            w.writeheader()
            w.writerows(self.rows[i] for i in order)
        os.replace(temp, self.path)
        self.stamp = self._stamp()

    def id_at_line(self, line):
        """The id of the row on a line of the file, as a build error names it."""
        ids = list(self.rows)
        return ids[line - 2] if 0 <= line - 2 < len(ids) else None


def users(workspace, table, i):
    """The workspace files that name record `i` of a growing table."""
    found = []
    number = str(i)

    def named(node):
        if isinstance(node, list):
            return any(map(named, node))
        if not isinstance(node, dict):
            return False
        if table == 'specials':
            here = (any(node.get(k) == i for k in ('id', 'actor', 'other'))
                    and ('job' in node or 'op' in node or 'copy' in node))
        elif table == 'jobs':
            here = i in (node.get('job'), node.get('job2'))
        else:
            here = table == 'items' and any(
                v == i or isinstance(v, list) and i in v
                for k, v in node.items()
                if k.startswith(('equip', 'item', 'reward_item',
                                 'hidden_item')))
        return here or any(map(named, node.values()))

    scenes = workspace.at('scenes')
    paths = ['new_battles.json'] + ['scenes/' + n for n in (
        sorted(os.listdir(scenes)) if os.path.isdir(scenes) else ())]
    for rel in paths:
        path = workspace.at(rel)
        if rel.endswith('.json') and os.path.isfile(path):
            with open(path, encoding='utf-8-sig') as f:
                try:
                    spec = json.load(f)
                except ValueError:
                    continue        # the build reports it
            if named(spec):
                found.append(rel)
    # file -> the columns that hold an id of this table
    sheets = {
        'specials': {'units/units.tsv': ('kind',)},
        'jobs': {'units/units.tsv': ('job', 'job2'),
                 'stats/specials.tsv': ('job', 'start_job', 'second_job')},
        'items': {'units/units.tsv': tuple('equip%d' % n for n in range(5))
                  + ('hidden_item',),
                  'stats/missions.tsv': ('reward_item1', 'reward_item2'),
                  'stats/clan_gifts.tsv': ('item',)},
        'abilities': {'learn.tsv': ('ref',)},
    }[table]
    for rel, columns in sheets.items():
        path = workspace.at(rel)
        if os.path.isfile(path):
            with open(path, encoding='utf-8-sig', newline='') as f:
                if any((r.get(c) or '').strip() == number
                       for r in csv.DictReader(f, delimiter='\t')
                       for c in columns):
                    found.append(rel)
    return found


def _same(a, b):
    try:
        return int(a, 0) == int(b, 0)
    except (TypeError, ValueError):
        return a == b
