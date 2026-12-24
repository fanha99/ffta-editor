"""The list of every unit of every shipped battle, with the unit's form.

It is a view on the Battles page's data (shipped.py): a unit's key here is
`encounter * 100 + n`, and a change is stored as the whole state of its
encounter, so the two pages always agree.  No file of its own."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from ffta.battle import unitsheet
from ffta.ui import unitform
from ffta.ui.pages import _heading, _note
from ffta.ui.questpage import GENERIC
from ffta.ui.quests import MARCHE
from ffta.ui.shipped import FIELDS, _same

STEP = 100


def key(e, n):
    return e * STEP + n


def split(i):
    return divmod(i, STEP)


def _number(unit, field):
    return int(unit[field] or 0, 0)


class BattleUnits:
    name = 'battle_units'
    columns = ['state']
    restorable = False              # undo, or the Battles page's own list

    def __init__(self, battles):
        self.battles = battles
        self.tr_ = battles.tr_
        self.window = None

    # ---- what data.Table answers --------------------------------------------
    def reload_if_changed(self):
        return self.battles.reload_if_changed()

    def _row(self, e, n):
        return self.battles.units.row((e, n))

    def ids(self):
        s = self.battles
        keys = set(s.units.original) | set(s.units.rows)
        return sorted(key(e, n) for e, n in keys
                      if e in s.original
                      and (self._row(e, n) or {}).get('kind')
                      != unitsheet.GONE)

    @property
    def rows(self):
        return self.ids()

    @property
    def original(self):
        return {i: {'state': self.get(i)} for i in self.ids()}

    def get(self, i, column='state'):
        return self.battles.get(split(i)[0])

    def set(self, i, column, text):
        self.battles.set(split(i)[0], column, text)

    def check(self, column, text):
        return text

    def changed(self, i, column='state'):
        return self.modified(i)

    def modified(self, i):
        e, n = split(i)
        if n >= self.battles.shipped_units.get(e, 0):
            return True             # added on the Battles page
        was = self.battles.units.original.get((e, n), {})
        now = self._row(e, n) or {}
        return any(not _same(now.get(c), was.get(c)) for c in FIELDS)

    def added(self, i):
        return False

    # ---- the list -----------------------------------------------------------
    def who(self, e, n):
        """'Job — Name' of unit n of encounter e."""
        u = self._row(e, n)
        window = self.window
        name = window.name_of('jobs', _number(u, 'job'))
        kind = _number(u, 'kind')
        if kind != GENERIC:
            name += ' — %s' % window.tables['specials'].get(kind, 'name')
        return name

    def label(self, i):
        e, n = split(i)
        u = self._row(e, n)
        return '%3d · %d  %s · Lv %d' % (e, n + 1, self.who(e, n),
                                         _number(u, 'level'))

    def searched(self, i):
        e, _ = split(i)
        return '%s %s' % (self.label(i), self.battles.searched(e))

    def icon(self, i):
        e, n = split(i)
        u = self._row(e, n)
        picture = self.window.looks.on_map(
            self.window.tables, _number(u, 'job'), _number(u, 'kind'),
            _number(u, 'facing'))
        return QIcon(QPixmap.fromImage(picture)) if picture else QIcon()

    # ---- the form -----------------------------------------------------------
    def form(self, window, i):
        tr = window.tr_
        e, n = split(i)
        battles = self.battles
        state = battles.state(e)
        u = state['units'][n]
        page = QWidget()
        column = QVBoxLayout(page)
        heading = '%s · %d' % (battles.label(e).strip(), n + 1)
        if self.modified(i):
            heading += '   ● ' + tr('modified')
        column.addWidget(_heading(heading))

        top = QHBoxLayout()
        picture = window.looks.on_map(
            window.tables, _number(u, 'job'), _number(u, 'kind'),
            _number(u, 'facing'))
        shown = QLabel(alignment=Qt.AlignCenter)
        shown.setMinimumSize(110, 110)
        shown.setFrameShape(QLabel.StyledPanel)
        if picture:
            shown.setPixmap(QPixmap.fromImage(picture).scaled(
                picture.width() * 3, picture.height() * 3,
                Qt.KeepAspectRatio, Qt.FastTransformation))
        else:
            shown.setText(tr('none'))
        top.addWidget(shown)
        info = QFormLayout()
        info.addRow(tr('job'), QLabel(self.who(e, n)))
        for name in ('level', 'x', 'y', 'facing'):
            info.addRow(tr(name), QLabel(str(_number(u, name))))
        top.addLayout(info)
        top.addStretch()
        column.addLayout(top)

        tiles = ' '.join('(%d,%d)' % tuple(t) for t in state['deploy'])
        column.addWidget(_note(tr('unit_start_tiles', tiles or '-')))

        specials = window.tables['specials']
        who = [(GENERIC, tr('generic'))] + [
            (s, '%d · %s' % (s, specials.get(s, 'name')))
            for s in specials.ids() if s >= MARCHE]

        def change(call):
            battles.change(window, e, call)

        def amend():
            old = unitform.numbers(u)

            def done(values):
                cells = {c: str(v) for c, v in values.items() if v != old[c]}
                if cells:
                    change(lambda s: s['units'][n].update(cells))
            unitform.ask(window, battles.workspace, tr('edit_unit_title'),
                         old, who, done)

        def drop():
            if n in battles.scene_units(e) and not unitform.confirm(
                    window, tr('delete_scene_unit', n + 1)):
                return

            def call(s):
                if n < battles.shipped_units[e]:
                    s['units'][n]['kind'] = unitsheet.GONE
                else:
                    s['units'].pop(n)
            change(call)

        alive = [k for k, o in enumerate(state['units'])
                 if o['kind'] != unitsheet.GONE]
        row = QHBoxLayout()
        for name, call, on in (
                ('edit_unit', amend, True),
                ('remove_unit', drop,
                 len(alive) > 1 and e != unitsheet.JUDGES),
                ('open_its_battle', lambda: window.show_table('shipped', e),
                 True)):
            button = QPushButton(tr(name))
            button.setEnabled(on)
            button.clicked.connect(lambda *_, call=call: call())
            window.editors[name] = button
            row.addWidget(button)
        row.addStretch()
        column.addLayout(row)
        column.addStretch()
        return page
