"""The AI sheets of a workspace as the AI page edits them.  No Qt.

One record per effect rule.  Besides `judged_like` it shows the dice rolls and
status tests of the rule it is judged like; these belong to that routine, so
every rule judged like it sees the same value."""
import os

from ffta.battle import ai
from ffta.ui import data


class Sheet(data.Table):
    def __init__(self, workspace, name, key):
        self.name, self.key, self.fields = name, key, {}
        self.path = workspace.at('ai/%s.tsv' % name)
        self.original_path = os.path.join(workspace.original, 'ai',
                                          name + '.tsv')
        self.original_columns, self.original = data._read(
            self.original_path, key, lambda text: int(text, 0))
        self.load()

    def load(self):
        self.stamp = self._stamp()
        if self.stamp is None:
            self.columns, self.rows = list(self.original_columns), {}
        else:
            self.columns, self.rows = data._read(
                self.path, self.key, lambda text: int(text, 0))

    def check(self, column, text):
        return text                     # Ai.check has done it


class Ai:
    name = 'ai'
    shared = True               # one edit can mark several records

    def __init__(self, workspace):
        self.sheets = {'rule': Sheet(workspace, 'ai_rules', 'rule'),
                       'gate': Sheet(workspace, 'ai_gates', 'gate'),
                       'check': Sheet(workspace, 'ai_checks', 'check')}
        rules, gates, checks = (self.sheets[k].original
                                for k in ('rule', 'gate', 'check'))
        self.statuses = [r['status']
                         for r in data.reference(workspace, 'statuses')]
        self.owners = {('gate', a): _numbers(r['rules'])
                       for a, r in gates.items()}
        self.owners.update((('check', a), _numbers(r['rules']))
                           for a, r in checks.items())
        self.columns = ['judged_like'] + [_column(*k) for k in self.owners]
        every = {_column('gate', a): r['chance'] for a, r in gates.items()}
        every.update((_column('check', a), r['status'])
                     for a, r in checks.items())
        self.original = {n: dict(every, judged_like=r['judged_like'])
                         for n, r in rules.items()}

    def ids(self):
        return list(self.original)

    @property
    def rows(self):
        return [i for i in self.original if self.modified(i)]

    def where(self, i, column):
        """(sheet, row, column) of one cell."""
        if column == 'judged_like':
            return self.sheets['rule'], i, column
        kind, address = column.split()
        return (self.sheets[kind], int(address, 0),
                'chance' if kind == 'gate' else 'status')

    def get(self, i, column):
        sheet, row, column = self.where(i, column)
        return sheet.get(row, column)

    def changed(self, i, column):
        sheet, row, column = self.where(i, column)
        return sheet.changed(row, column)

    def body(self, n):
        """The routine, named by its first rule, that rule n is judged by."""
        rules = self.sheets['rule']
        like = data_int(rules.get(n, 'judged_like'))
        if like not in rules.original:
            return n
        return int(rules.original[like]['judged_like'])

    def parts(self, i, kind):
        """The columns of the rolls or tests that decide record i."""
        body = self.body(i)
        return [_column(k, a) for (k, a), rules in self.owners.items()
                if k == kind and body in rules]

    def sharers(self, i, column):
        """The other records that show this cell."""
        kind, address = column.split()
        rules = self.owners[kind, int(address, 0)]
        return [n for n in self.original if n != i and self.body(n) in rules]

    def modified(self, i):
        return self.changed(i, 'judged_like') or any(
            self.changed(i, c)
            for c in self.parts(i, 'gate') + self.parts(i, 'check'))

    def check(self, column, text):
        text = text.strip()
        if column.startswith('check '):
            if text not in self.statuses:
                raise ValueError('?')
            return text
        value = int(text, 0)
        hi = ai.RULES if column == 'judged_like' else 101
        if not 1 <= value <= hi:
            raise ValueError('1..%d' % hi)
        return str(value)

    def set(self, i, column, text):
        sheet, row, column = self.where(i, column)
        sheet.set(row, column, text)

    def id_at(self, file, line):
        """The record to show for a line of one of the files, or None."""
        for kind, sheet in self.sheets.items():
            if sheet.name != file:
                continue
            row = sheet.id_at_line(line)
            if row is None or kind == 'rule':
                return row if row in self.original else None
            return next((n for n in self.original
                         if self.body(n) in self.owners.get((kind, row), ())),
                        None)
        return None

    def reload_if_changed(self):
        return any([s.reload_if_changed() for s in self.sheets.values()])


def data_int(text):
    try:
        return int(text, 0)
    except ValueError:
        return None


def _column(kind, address):
    return '%s 0x%08X' % (kind, address)


def _numbers(text):
    return [int(n) for n in text.split()]
