"""The form of one unit of a battle: everything its encounter record holds.

A unit here is {column: value} with unitsheet.py's columns: numbers, and
`abilities` as hex."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox,
                               QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton,
                               QSpinBox, QVBoxLayout)

from ffta.battle import unitsheet
from ffta.ui.inputs import ComboBox, SpinBox
from ffta.ui.pages import _note
from ffta.ui.quests import _rows

# learn-list entry types; 2 is a reaction, 3 a support
TYPES = {1: 'A', 2: 'R', 3: 'S', 4: 'A', 5: 'C'}
REACTION, SUPPORT = 2, 3
# unit flags whose meaning is known, and the other two the game's units carry
FLAGS = ((0x8000, 'flag_enemy'), (0x0800, 'flag_undead'),
         (0x1000, 'flag_judge'), (0x4000, None), (0x2000, None))


def numbers(cells):
    """A unit of numbers from unitsheet's cells."""
    unit = {c: int(cells.get(c) or 0, 0) for c in unitsheet.AT}
    unit['abilities'] = cells.get('abilities') or '00' * 20
    return unit


def _table(workspace, rel):
    try:
        return _rows(workspace, rel)
    except OSError:                     # a mod the step could not read
        return []


class UnitForm(QDialog):
    def __init__(self, window, workspace, title, unit, who):
        """`who` is [(special id, label)]; `unit` the values to start from."""
        super().__init__(window)
        tr = window.tr_
        self.window_, self.unit = window, dict(unit)
        self.setWindowTitle(title)
        self.widgets = {}
        self.lists = {}
        for row in _table(workspace, 'learn.tsv'):
            self.lists.setdefault(int(row['race']), []).append(row)
        # mastered, reaction and support as chosen, per race
        self.chosen = {}

        jobs = [(j, window.name_of('jobs', j))
                for j in window.tables['jobs'].ids()]
        items = [(0, tr('none'))] + [
            (i, window.name_of('items', i), window.item_icon(i))
            for i in window.tables['items'].ids() if i]

        def names(rel, none):
            return [(0, none)] + [(int(r['id']), '%s · %s' % (r['id'], r['text']))
                                  for r in _table(workspace, rel)
                                  if int(r['id'])]

        outer = QVBoxLayout(self)
        columns = QHBoxLayout()
        outer.addLayout(columns)

        def group(name, into):
            box = QGroupBox(tr(name))
            into.addWidget(box)
            return QFormLayout(box)

        left, middle, right = QVBoxLayout(), QVBoxLayout(), QVBoxLayout()
        for side in (left, middle, right):
            columns.addLayout(side)

        self.preview = QLabel(alignment=Qt.AlignCenter)
        self.preview.setMinimumSize(96, 96)
        self.preview.setFrameShape(QLabel.StyledPanel)
        left.addWidget(self.preview)
        form = group('unit_identity', left)
        self.combo(form, 'kind', 'who', who)
        self.combo(form, 'job', 'job', jobs)
        self.combo(form, 'job2', 'job2',
                   [(0, tr('none'))] + [j for j in jobs if j[0]])
        self.combo(form, 'name_id', 'name_override',
                   names('names/characters.tsv', tr('as_usual')))
        self.combo(form, 'title_id', 'title_override',
                   [c for c in names('names/units.tsv', tr('as_usual'))
                    if c[0] <= 255])

        form = group('unit_placing', left)
        self.spin(form, 'level', 'level', 99, tr('level_auto'))
        self.spin(form, 'level_random', 'level_random', 99)
        self.spin(form, 'x', 'x', 15)
        self.spin(form, 'y', 'y', 15)
        self.spin(form, 'facing', 'facing', 3)
        left.addStretch()

        form = group('unit_gear', middle)
        for n in range(5):
            self.combo(form, 'equip%d' % n, ('equipment', n + 1), items)
        self.combo(form, 'hidden_item', 'hidden_item', items)
        form = group('unit_passive', middle)
        self.combo(form, 'reaction', 'reaction', [])
        self.combo(form, 'support', 'support', [])
        middle.addStretch()

        box = QGroupBox(tr('mastered'))
        inside = QVBoxLayout(box)
        self.abilities = QListWidget()
        self.abilities.setMinimumWidth(220)
        inside.addWidget(self.abilities)
        both = QHBoxLayout()
        for name, state in (('tick_all', Qt.Checked),
                            ('tick_none', Qt.Unchecked)):
            button = QPushButton(tr(name))
            button.setAutoDefault(False)
            button.clicked.connect(lambda *_, state=state: self.tick(state))
            both.addWidget(button)
        inside.addLayout(both)
        right.addWidget(box, 2)

        box = QGroupBox(tr('unit_flags'))
        inside = QVBoxLayout(box)
        self.flags = QListWidget()
        self.flags.setMinimumHeight(130)
        for bit, name in FLAGS:
            item = QListWidgetItem(tr(name) if name
                                   else tr('flag_unknown', bit))
            item.setData(Qt.UserRole, bit)
            item.setCheckState(Qt.Checked if self.unit['flags'] & bit
                               else Qt.Unchecked)
            self.flags.addItem(item)
        inside.addWidget(self.flags)
        right.addWidget(box, 1)

        outer.addWidget(_note(tr('unit_form_help')))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok
                                   | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText(tr('cancel'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.race = None
        self.fill_race()
        for column in ('kind', 'job'):
            self.widgets[column].currentIndexChanged.connect(
                lambda *_: self.show_sprite())
        self.widgets['facing'].valueChanged.connect(
            lambda *_: self.show_sprite())
        self.show_sprite()
        self.widgets['job'].currentIndexChanged.connect(
            lambda *_: self.fill_race())

    def show_sprite(self):
        """The standing picture of the unit as chosen: a special unit's own
        look, or the job's in enemy colours; facing as set."""
        w = self.widgets
        picture = self.window_.looks.on_map(
            self.window_.tables, w['job'].currentData() or 0,
            w['kind'].currentData() or 0, w['facing'].value())
        if picture is None:
            self.preview.setPixmap(QPixmap())
            self.preview.setText(self.window_.tr_('none'))
            return
        self.preview.setPixmap(QPixmap.fromImage(picture).scaled(
            picture.width() * 2, picture.height() * 2,
            Qt.KeepAspectRatio, Qt.FastTransformation))

    # ---- widgets ------------------------------------------------------------
    def label(self, key):
        tr = self.window_.tr_
        return tr(*key) if isinstance(key, tuple) else tr(key)

    @staticmethod
    def fill(box, choices, value):
        box.clear()
        for choice in choices:
            if len(choice) > 2 and not choice[2].isNull():
                box.addItem(choice[2], choice[1], choice[0])
            else:
                box.addItem(choice[1], choice[0])
        if box.findData(value) < 0:     # a value the lists do not know stays
            box.addItem(str(value), value)
        box.setCurrentIndex(box.findData(value))

    def combo(self, form, column, label, choices):
        box = ComboBox()
        box.setMinimumWidth(180)
        box.setMaxVisibleItems(16)
        self.fill(box, choices, self.unit[column])
        self.widgets[column] = box
        form.addRow(self.label(label), box)

    def spin(self, form, column, label, top, zero=None):
        box = SpinBox()
        box.setRange(0, max(top, self.unit[column]))
        if zero:
            box.setSpecialValueText(zero)
        box.setValue(self.unit[column])
        self.widgets[column] = box
        form.addRow(self.label(label), box)

    # ---- what the job's race can learn --------------------------------------
    def mask(self):
        """The mastered bits as the list shows them, others kept."""
        bits = int.from_bytes(bytes.fromhex(self.chosen[self.race][0]),
                              'little')
        for n in range(self.abilities.count()):
            item = self.abilities.item(n)
            bit = 1 << (item.data(Qt.UserRole) - 1)
            bits = bits | bit if item.checkState() == Qt.Checked \
                else bits & ~bit
        return bits.to_bytes(20, 'little').hex()

    def keep(self):
        if self.race is not None:
            self.chosen[self.race] = (self.mask(),
                                      self.widgets['reaction'].currentData(),
                                      self.widgets['support'].currentData())

    def fill_race(self):
        """Show the list of the chosen job's race.  A mask means other
        abilities for another race, so a change of race starts empty."""
        race = self.window_.race_of(self.widgets['job'].currentData())
        if race == self.race:
            return
        self.keep()
        if not self.chosen:
            start = (self.unit['abilities'], self.unit['reaction'],
                     self.unit['support'])
        else:
            start = self.chosen.get(race, ('00' * 20, 0, 0))
        self.chosen[race] = start
        self.race = race
        entries = [r for r in self.lists.get(race, []) if int(r['entry'])]
        bits = int.from_bytes(bytes.fromhex(start[0]), 'little')

        def named(row):
            return '%s [%s]' % (row['name'], TYPES.get(int(row['type']), '?'))

        self.abilities.clear()
        for row in entries:
            n = int(row['entry'])
            if n > 160:
                break
            item = QListWidgetItem(named(row))
            item.setData(Qt.UserRole, n)
            item.setCheckState(Qt.Checked if bits >> (n - 1) & 1
                               else Qt.Unchecked)
            self.abilities.addItem(item)
        for column, kind, value in (('reaction', REACTION, start[1]),
                                    ('support', SUPPORT, start[2])):
            self.fill(self.widgets[column],
                      [(0, self.window_.tr_('none'))]
                      + [(int(r['entry']), r['name']) for r in entries
                         if int(r['type']) == kind], value)

    def tick(self, state):
        for n in range(self.abilities.count()):
            self.abilities.item(n).setCheckState(state)

    # ---- the answer ---------------------------------------------------------
    def values(self):
        for box in self.widgets.values():
            if isinstance(box, QSpinBox):
                box.interpretText()
        self.keep()
        out = {c: w.value() if isinstance(w, QSpinBox) else w.currentData()
               for c, w in self.widgets.items()}
        out['abilities'] = self.chosen[self.race][0]
        flags = self.unit['flags']
        for n in range(self.flags.count()):
            item = self.flags.item(n)
            bit = item.data(Qt.UserRole)
            flags = flags | bit if item.checkState() == Qt.Checked \
                else flags & ~bit
        out['flags'] = flags
        return out


def ask(window, workspace, title, unit, who, done):
    """Open the form; OK calls done(values)."""
    form = UnitForm(window, workspace, title, unit, who)
    form.accepted.connect(lambda: done(form.values()))
    form.finished.connect(lambda *_: form.deleteLater())
    window.editors['unit_form'] = form
    form.open()
    return form


def confirm(window, text):
    return QMessageBox.question(window, 'FFTA Editor', text) == QMessageBox.Yes
