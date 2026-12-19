"""The spreadsheets of a workspace as tables the window can edit.  No Qt here.

A cell is written straight to the workspace's TSV, in the layout `dump` gives,
so a table put back to the ROM's values is the extracted file again."""
import csv
import os

from ffta.gamedata import stats

# table -> the workspace file
FILES = {t: 'stats/%s.tsv' % t
         for t in ('jobs', 'abilities', 'items', 'specials', 'missions')}


def _read(path, key='id', number=int):
    with open(path, encoding='utf-8-sig', newline='') as f:
        r = csv.DictReader(f, delimiter='\t')
        return list(r.fieldnames or []), {number(row[key]): row for row in r}


class Table:
    key = 'id'          # the column that numbers the rows

    def __init__(self, workspace, name):
        self.name = name
        self.path = workspace.at(FILES[name])
        self.original_path = os.path.join(workspace.original,
                                          *FILES[name].split('/'))
        self.fields = {f[0]: f for f in stats.TABLES[name][3]}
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


def _same(a, b):
    try:
        return int(a, 0) == int(b, 0)
    except (TypeError, ValueError):
        return a == b
