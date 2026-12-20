"""The pages of the laws, the calendar and the yellow-card penalties."""
from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QVBoxLayout,
                               QWidget)

from ffta.battle import laws
from ffta.ui import lawdata
from ffta.ui.art import ZOOM
from ffta.ui.i18n import words
from ffta.ui.pages import _heading, _note

CHANGED = 'background: #ffe9c7; color: black'
COMMANDS, ELEMENT, WEAPON, STATUS, RACE = (1, 20), 2, 10, 15, 17
NUMBER = (5, 12, 13, 14)        # p1 is a percentage or an amount


class LawsPage(lawdata.Laws):
    tr_ = staticmethod(words('en'))     # the window sets its own

    def __init__(self, workspace, section):
        super().__init__(workspace, section)
        rom = workspace.rom
        ui = laws.strings(rom, laws.UI_NAMES)
        sets = max(rom[laws.JOB - laws.B + laws.JOB_STRIDE * j + 0x10]
                   for j in range(laws.JOB_COUNT))
        self.commands = [ui[laws.u16(rom, laws.COMMAND + 4 * p)[0]]
                         for p in range(sets + 1)]
        self.penalty_names = {k: ui[716 + k] for k in laws.PENALTIES}

    def law_name(self, n):
        return self.sheets['law'].get(n, 'name')

    # ---- the list -----------------------------------------------------------
    def title(self, i, tr):
        sheet, n = self.at(i)
        if sheet is self.sheets['set']:
            return tr('law_set', n + 1)
        if sheet is self.sheets['fine']:
            return tr('law_tier', n + 1)
        return '%2d  %s' % (n, self.law_name(n))

    def label(self, i):
        return self.title(i, self.tr_)

    def searched(self, i):
        return self.label(i)

    def icon(self, i):
        return QIcon()

    # ---- the choices --------------------------------------------------------
    def targets(self, type_, tr):
        """[(value, label)] for a parameter of a test type, or None."""
        none = [(0, tr('none'))]
        if type_ in COMMANDS:
            return none + [(p, name) for p, name in enumerate(self.commands)
                           if p]
        if type_ == ELEMENT:
            return none + [(p + 1, tr('resist_' + e))
                           for p, e in enumerate(laws.ELEMENTS)]
        if type_ == WEAPON:     # 0 is an empty slot, or bare hands on its own
            return [(0, tr('none') + ' / ' + laws.ITEM_TYPES[0])] + [
                (p, name) for p, name in enumerate(laws.ITEM_TYPES) if p]
        if type_ == STATUS:
            return none + [(p, laws.STATUS_BITS.get(p, 'status %d' % p))
                           for p in range(1, laws.STATUS_BIT_COUNT)]
        if type_ == RACE:
            return none + [(p, name.title())
                           for p, name in laws.RACES.items() if p]
        return None

    def law_choices(self, tr):
        return [(0, tr('none'))] + [
            (n, '%2d  %s' % (n, self.law_name(n)))
            for n in range(1, laws.COUNT)]

    # ---- the form -----------------------------------------------------------
    def mark(self, window, i, column, box):
        if self.changed(i, column):
            box.setStyleSheet(CHANGED)
        box.setToolTip(window.tr_('restore_tip',
                                  self.original[i].get(column, '')))

    def combo(self, window, choices, value):
        box = QComboBox()
        box.setMinimumWidth(220)
        box.setMaxVisibleItems(16)
        for choice in choices:
            box.addItem(*reversed(choice[:2]))
        if box.findData(value) < 0:
            box.addItem(str(value), value)
        box.setCurrentIndex(box.findData(value))
        return box

    def pick(self, window, i, column, choices, call=None):
        box = self.combo(window, choices, int(self.get(i, column), 0))
        call = call or (lambda v: window.commit(column, str(v)))
        box.activated.connect(lambda *_: call(box.currentData()))
        self.mark(window, i, column, box)
        window.editors[column] = box
        return box

    def number(self, window, i, column):
        box = QLineEdit(self.get(i, column))
        box.setMaximumWidth(140)
        box.editingFinished.connect(
            lambda: window.commit(column, box.text()))
        self.mark(window, i, column, box)
        window.editors[column] = box
        return box

    def check_box(self, window, i, column):
        box = QCheckBox(window.tr_(column))
        box.setChecked(self.get(i, column) != '0')

        def clicked(on):
            text = str(int(on))
            if self.strands_card(i, column, text):
                box.setChecked(True)
                window.refused(box, column, window.tr_('card_sold'))
            else:
                window.commit(column, text)
        box.clicked.connect(clicked)
        self.mark(window, i, column, box)
        window.editors[column] = box
        return box

    def set_type(self, window, i, value):
        """A parameter means something else under another test: start anew."""
        if str(value) == self.get(i, 'type'):
            return
        original = self.original[i]
        back = str(value) == original['type']
        window.undo.beginMacro(window.tr_('type'))
        window.commit('type', str(value))
        for k in range(1, 8):
            window.commit('p%d' % k, original['p%d' % k] if back else '0')
        window.undo.endMacro()

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(self.title(i, tr).strip() + (
            '   ● ' + tr('modified') if self.modified(i) else '')))
        kind = i.split()[0]
        {'law': self.law_form, 'set': self.set_form,
         'fine': self.fine_form}[kind](window, i, column)
        column.addStretch()
        return page

    def law_form(self, window, i, column):
        tr = window.tr_
        form = QFormLayout()
        column.addLayout(form)
        type_ = int(self.get(i, 'type'), 0)
        form.addRow(tr('law_test'), self.pick(
            window, i, 'type', [(0, tr('none'))] + [
                (k, tr('test_%d' % k)) for k in laws.TYPES],
            lambda v: self.set_type(window, i, v)))
        choices = self.targets(type_, tr)
        if choices:
            for k in range(1, 8):
                form.addRow(tr('p%d' % k),
                            self.pick(window, i, 'p%d' % k, choices))
        elif type_ in NUMBER:
            form.addRow(tr('law_amount'), self.number(window, i, 'p1'))
        form.addRow(tr('penalty'), self.pick(
            window, i, 'penalty',
            [(k, '%s — %s' % (v, tr('penalty_%d' % k)))
             for k, v in self.penalty_names.items()] + [(9, tr('none'))]))
        form.addRow(tr('escalation'), self.pick(
            window, i, 'escalation',
            [(k, tr('escalation_%d' % k)) for k in (0, 1, 3)]))
        form.addRow(tr('rank'), self.number(window, i, 'rank'))
        form.addRow(tr('recommended'), self.pick(
            window, i, 'recommended', self.law_choices(tr)))
        for name in lawdata.CARDS:
            form.addRow(self.check_box(window, i, name))
        form.addRow(tr('market_category'),
                    self.number(window, i, 'market_category'))
        column.addWidget(_note(tr('law_help')))

    def set_form(self, window, i, column):
        tr = window.tr_
        column.addWidget(_note(tr('law_set_help')))
        grid = QGridLayout()
        column.addLayout(grid)
        choices = self.law_choices(tr)
        half = laws.SET_LEN // 2
        for d in range(laws.SET_LEN):
            at = 2 * (d // half)
            grid.addWidget(QLabel(tr('day', d + 1)), d % half, at)
            box = self.pick(window, i, 'day%d' % (d + 1), choices)
            box.setMinimumWidth(170)
            grid.addWidget(box, d % half, at + 1)
        grid.setColumnStretch(4, 1)

    def fine_form(self, window, i, column):
        tr = window.tr_
        column.addWidget(_note(tr('law_tier_help')))
        form = QFormLayout()
        column.addLayout(form)
        form.addRow(tr('stat_divisor'),
                    self.number(window, i, 'stat_divisor'))
        divisor = max(1, int(self.get(i, 'stat_divisor'), 0))
        form.addRow('', QLabel(tr('gil_fine', laws.GIL_FINE // divisor,
                                  divisor)))
        form.addRow(tr('cards_taken'), self.number(window, i, 'cards_taken'))
        items = self.get(i, 'items').split()
        choices = [(n, window.name_of('items', n))
                   for n in window.tables['items'].ids() if n]
        boxes = []
        for k, value in enumerate(items):
            box = self.combo(window, choices, int(value))
            box.setIconSize(QSize(16, 16) * ZOOM)
            for at in range(box.count()):
                box.setItemIcon(at, window.item_icon(box.itemData(at)))
            box.activated.connect(lambda *_: window.commit(
                'items', ' '.join(str(b.currentData()) for b in boxes)))
            self.mark(window, i, 'items', box)
            row = QHBoxLayout()
            row.addWidget(box)
            row.addStretch()
            form.addRow(tr('items') if not k else '', row)
            boxes.append(box)
            window.editors['item%d' % k] = box
        window.editors['items'] = boxes[0]
