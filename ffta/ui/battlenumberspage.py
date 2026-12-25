"""The page of the battle numbers (stats/battle_numbers.tsv): the numbers the
game holds in instructions, one record each."""
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFormLayout, QVBoxLayout, QWidget

from ffta.core import files
from ffta.gamedata import battlenumbers as bn
from ffta.ui import data
from ffta.ui.i18n import words
from ffta.ui.inputs import SpinBox
from ffta.ui.lawspage import CHANGED
from ffta.ui.pages import _heading, _note

SHEET = 'stats/' + bn.FILE
# the records whose page explains more than its title
NOTED = ('facing_evade_divisor', 'facing_status_resist', 'level_cap',
         'exp_base', 'mission_fee_step', 'half_hp_shift')


def _rows(path):
    """(columns, {name: row}); nothing for a workspace without the sheet."""
    rows = {r['name']: r for r in files.read(path) if r['name'] in bn.NUMBERS}
    return list(bn.COLUMNS), rows


class BattleNumbersPage(data.Table):
    name = 'battle_numbers'
    tr_ = staticmethod(words('en'))     # the window sets its own
    editing = None                      # the record whose value is checked

    def __init__(self, workspace):
        self.fields = {}
        self.path = workspace.at(SHEET)
        self.original_path = workspace.was(SHEET)
        self.original_columns, self.original = _rows(self.original_path)
        self.load()

    def load(self):
        self.stamp = self._stamp()
        self.columns, self.rows = _rows(
            self.path if self.stamp else self.original_path)

    def ids(self):
        return [i for i in bn.NUMBERS if i in self.original]

    def check(self, column, text):
        return bn.text_of(bn.parse(self.editing, text))

    def set(self, i, column, text):
        self.editing = i
        super().set(i, column, text)

    def label(self, i):
        return self.tr_('bn_' + i)

    def searched(self, i):
        return '%s %s' % (i, self.label(i))

    def icon(self, i):
        return QIcon()

    def values(self, i):
        return [int(x, 0) for x in self.get(i, 'value').split()]

    def form(self, window, i):
        self.editing = i
        tr, number = window.tr_, bn.NUMBERS[i]
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(self.label(i) + (
            '   ● ' + tr('modified') if self.modified(i) else '')))
        if i in NOTED:
            column.addWidget(_note(tr('bn_%s_help' % i)))
        column.addWidget(_note(tr('bn_range', number.least, number.most)))
        form = QFormLayout()
        column.addLayout(form)
        values = self.values(i)
        labels = ['bn_' + f for f in bn.FACINGS] \
            if number.count > 1 else ['bn_value']
        for at, label in enumerate(labels):
            box = SpinBox()
            box.setRange(number.least, number.most)
            box.setKeyboardTracking(False)
            box.setValue(values[at])
            box.setMaximumWidth(120)

            def store(value, at=at):
                new = list(values)
                new[at] = value
                window.commit('value', bn.text_of(new))
            box.valueChanged.connect(store)
            box.pending = box.interpretText
            if self.changed(i, 'value'):
                box.setStyleSheet(CHANGED)
            box.setToolTip(tr('restore_tip', self.original[i]['value']))
            window.editors['value%s' % (at or '')] = box
            form.addRow(tr(label), box)
        column.addStretch()
        return page
