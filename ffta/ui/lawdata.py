"""The law spreadsheets of a workspace as the Laws page edits them.  No Qt.

A page each for the laws ('law 1', law_table), the calendar ('set 0',
law_sets) and the penalty tiers ('fine 0', law_fines).  Card stock, antilaw card ranks, the status
list and the judges are left to the files."""
import os

from ffta.battle import laws
from ffta.ui import data

# what `check` allows, as laws.apply does
RANGES = {'rank': (1, 7), 'recommended': (0, laws.COUNT - 1),
          'law_card': (0, 1), 'antilaw_card': (0, 1), 'type': (0, 20),
          'escalation': (0, 3), 'penalty': (1, 9), 'market_category': (1, 9),
          'stat_divisor': (1, 255), 'cards_taken': (0, 20)}
RANGES.update(('p%d' % k, (0, 255)) for k in range(1, 8))
RANGES.update(('day%d' % k, (0, laws.COUNT - 1))
              for k in range(1, laws.SET_LEN + 1))
CARDS = ('law_card', 'antilaw_card')
# a page of the window -> the kind of record it lists
SECTIONS = {'laws': 'law', 'lawsets': 'set', 'fines': 'fine'}


class Sheet(data.Table):
    def __init__(self, workspace, name, key):
        self.name, self.key, self.fields = name, key, {}
        self.path = workspace.at('laws/%s.tsv' % name)
        self.original_path = os.path.join(workspace.original, 'laws',
                                          name + '.tsv')
        self.original_columns, self.original = data._read(self.original_path,
                                                          key)
        self.load()

    def check(self, column, text):
        if column == 'items':
            values = [int(v, 0) for v in text.split()]
            if not all(0 < v < laws.ITEM_COUNT for v in values):
                raise ValueError('1..%d' % (laws.ITEM_COUNT - 1))
            return ' '.join(map(str, values))
        value = int(text.strip(), 0)
        lo, hi = RANGES[column]
        if not lo <= value <= hi:
            raise ValueError('%d..%d' % (lo, hi))
        return str(value)


class Laws:
    def __init__(self, workspace, section):
        self.name = section
        self.sheets = {'set': Sheet(workspace, 'law_sets', 'set'),
                       'fine': Sheet(workspace, 'law_fines', 'tier'),
                       'law': Sheet(workspace, 'law_table', 'id')}
        self.stock = Sheet(workspace, 'law_stock', 'row')
        self.original = {'%s %d' % (kind, n): row
                         for kind, sheet in self.sheets.items()
                         if kind == SECTIONS[section]
                         for n, row in sheet.original.items()}
        self.columns = list(RANGES) + ['items']

    def at(self, i):
        kind, n = i.split()
        return self.sheets[kind], int(n)

    def ids(self):
        return list(self.original)

    @property
    def rows(self):
        return [i for i in self.original if self.modified(i)]

    def get(self, i, column):
        sheet, n = self.at(i)
        return sheet.get(n, column)

    def changed(self, i, column):
        sheet, n = self.at(i)
        return column in sheet.original[n] and sheet.changed(n, column)

    def modified(self, i):
        sheet, n = self.at(i)
        return sheet.modified(n)

    def check(self, column, text):
        kind = 'law' if column in self.sheets['law'].original_columns else \
            'set' if column.startswith('day') else 'fine'
        return self.sheets[kind].check(column, text)

    def in_stock(self, law):
        """True if the card keeper can draw this law."""
        self.stock.reload_if_changed()
        return any(self.stock.get(row, 'c%d' % c) == str(law)
                   for row in self.stock.ids() for c in range(45))

    def strands_card(self, i, column, text):
        """True if this takes the last card from a law the card keeper sells:
        no build refuses that when the stock itself is not edited."""
        if column not in CARDS or text != '0':
            return False
        other = CARDS[1 - CARDS.index(column)]
        return self.get(i, other) == '0' and self.in_stock(self.at(i)[1])

    def set(self, i, column, text):
        sheet, n = self.at(i)
        sheet.set(n, column, text)

    def id_at(self, file, line):
        for kind, sheet in self.sheets.items():
            if sheet.name == file and kind == SECTIONS[self.name]:
                n = sheet.id_at_line(line)
                return None if n is None else '%s %d' % (kind, n)
        return None

    def reload_if_changed(self):
        return any([s.reload_if_changed() for s in self.sheets.values()])
