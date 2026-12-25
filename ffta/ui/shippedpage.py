"""The page of the shipped battles: their units and start tiles on the map."""
import json

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from shiboken6 import isValid
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ffta.battle import unitsheet
from ffta.ui import mapsdata, shipped, unitform
from ffta.ui.i18n import words
from ffta.ui.mapview import MapView, map_motion, map_picture
from ffta.ui.pages import _heading, _note
from ffta.ui.questpage import GENERIC, QuestPage
from ffta.ui.quests import MARCHE


def _number(unit, field):
    return int(unit[field] or 0, 0)


class ShippedPage(shipped.Shipped):
    tr_ = staticmethod(words('en'))     # the window sets its own
    combo, spin = QuestPage.combo, QuestPage.spin

    def __init__(self, workspace):
        super().__init__(workspace)
        self.unit, self.tiles_mode = 0, False
        self.area, self.shown = None, None      # the map's scroll box

    # ---- the list -----------------------------------------------------------
    def label(self, i):
        map_id = int(self.encounters.row(i)['map'])
        name = (', '.join(self.called.get(i, ())) or self.where.get(i)
                or self.game.map_places.get(map_id, ''))
        text = '%3d  %s · %s %d' % (i, name, self.tr_('map').lower(), map_id)
        group = shipped.group_of(i)
        return text + (' · ' + self.tr_(group) if group else '')

    def searched(self, i):
        return '%s %s %s' % (self.label(i), self.where.get(i, ''),
                             self.game.map_places.get(
                                 int(self.encounters.row(i)['map']), ''))

    def icon(self, i):
        return QIcon()

    # ---- the form -----------------------------------------------------------
    def change(self, window, i, call):
        """Run `call` on the state of encounter `i` and store it, as one step."""
        state = self.state(i)
        call(state)
        window.commit('state', json.dumps(state, sort_keys=True))

    def form(self, window, i):
        tr = window.tr_
        state = self.state(i)
        units = state['units']
        # deleted units keep their place in the list; the form hides them
        alive = [n for n, u in enumerate(units)
                 if u['kind'] != unitsheet.GONE]
        self.unit = max(0, min(self.unit, len(units) - 1))
        if self.unit not in alive:
            self.unit = next((n for n in alive if n > self.unit), alive[-1])
        page = QWidget()
        column = QVBoxLayout(page)
        heading = self.label(i).strip()
        if self.modified(i):
            heading += '   ● ' + tr('modified')
        column.addWidget(_heading(heading))

        def change(call):
            self.change(window, i, call)

        maps = [(m, '%d · %s' % (m, self.game.map_places.get(m, '')))
                for m in range(1, 163)]
        maps += [(163 + k, '%d · %s' % (163 + k, n))
                 for k, n in enumerate(mapsdata.new_maps(self.workspace))]
        top = QHBoxLayout()
        top.addWidget(QLabel(tr('map')))
        top.addWidget(self.combo(
            window, 'map', maps, state['map'],
            lambda v: change(lambda s: s.__setitem__('map', v))))
        tiles = QCheckBox(tr('edit_tiles'))
        tiles.setEnabled(self.room(i) > 0)
        tiles.setChecked(self.tiles_mode and self.room(i) > 0)
        window.editors['edit_tiles'] = tiles
        top.addWidget(tiles)
        top.addStretch()
        column.addLayout(top)
        hint = _note('')

        def mode(on):
            self.tiles_mode = bool(on)
            hint.setText(tr('shipped_tiles_help', self.room(i)) if on
                         else tr('shipped_help'))

        tiles.toggled.connect(mode)
        hint.setText(tr('shipped_tiles_help', self.room(i))
                     if tiles.isChecked() else tr('shipped_help'))
        column.addWidget(hint)
        warnings = []
        if self.scene_units(i):
            warnings.append(tr('shipped_scene_units', ', '.join(
                str(k + 1) for k in self.scene_units(i))))
        if self.scene_maps(i):
            warnings.append(tr('shipped_scene_map', ', '.join(
                map(str, self.scene_maps(i)))))
        if warnings:
            warning = _note('\n'.join('⚠ ' + w for w in warnings))
            warning.setStyleSheet('color: #b35c00;')
            window.editors['scene_warning'] = warning
            column.addWidget(warning)

        specials = window.tables['specials']
        jobs = [(j, window.name_of('jobs', j))
                for j in window.tables['jobs'].ids()]
        who = [(GENERIC, tr('generic'))] + [
            (s, '%d · %s' % (s, specials.get(s, 'name')))
            for s in specials.ids() if s >= MARCHE]

        def label(n, u):
            kind = _number(u, 'kind')
            name = window.name_of('jobs', _number(u, 'job'))
            if kind != GENERIC:
                name += ' — %s' % specials.get(kind, 'name')
            return '%d · %s · Lv %d' % (n + 1, name, _number(u, 'level'))

        def pick(n):
            self.unit = n
            window.show_form()

        row = QHBoxLayout()
        row.addWidget(QLabel(tr('any_unit')))
        row.addWidget(self.combo(
            window, 'unit', [(n, label(n, units[n])) for n in alive],
            self.unit, pick))
        view_grid = self.game.terrain(state['map'])

        def free_tile(new, others):
            taken = {(_number(o, 'x'), _number(o, 'y')) for o in others}
            free = [(x, y) for y in range(16) for x in range(16)
                    if view_grid and view_grid[y][x][0]
                    and not view_grid[y][x][1] and (x, y) not in taken]
            if free:
                near = min(free, key=lambda t: abs(t[0] - new['x'])
                           + abs(t[1] - new['y']))
                new['x'], new['y'] = near

        def open_form(title, start, done):
            unitform.ask(window, self.workspace, tr(title), start, who, done)

        def another():
            new = unitform.numbers(units[self.unit])
            free_tile(new, [units[n] for n in alive])

            def done(values):
                def call(s):
                    s['units'].append(dict(s['units'][self.unit], **{
                        c: str(v) for c, v in values.items()}))
                    self.unit = len(s['units']) - 1
                change(call)
            open_form('add_unit_title', new, done)

        def amend():
            old = unitform.numbers(units[self.unit])

            def done(values):
                cells = {c: str(v) for c, v in values.items()
                         if v != old[c]}
                if cells:
                    change(lambda s: s['units'][self.unit].update(cells))
            open_form('edit_unit_title', old, done)

        def drop():
            gone = self.unit
            if gone in self.scene_units(i) and not unitform.confirm(
                    window, tr('delete_scene_unit', gone + 1)):
                return

            def call(s):
                if gone < self.shipped_units[i]:
                    s['units'][gone]['kind'] = unitsheet.GONE
                else:
                    s['units'].pop(gone)
            change(call)

        for name, call, on in (
                ('add_unit', another, len(alive) < self.game.most_units),
                ('edit_unit', amend, True),
                ('remove_unit', drop,
                 len(alive) > 1 and i != unitsheet.JUDGES)):
            button = QPushButton(tr(name))
            button.setEnabled(on)
            button.clicked.connect(lambda *_, call=call: call())
            window.editors[name] = button
            row.addWidget(button)
        if i == unitsheet.JUDGES:
            window.editors['remove_unit'].setToolTip(tr('judges_kept'))
        row.addStretch()
        column.addLayout(row)

        u = units[self.unit]

        def unit_field(field, value):
            change(lambda s: s['units'][self.unit].__setitem__(field,
                                                               str(value)))

        details = QHBoxLayout()
        for name, widget in (
                ('who', self.combo(window, 'who', who, _number(u, 'kind'),
                                   lambda v: unit_field('kind', v))),
                ('job', self.combo(window, 'job', jobs, _number(u, 'job'),
                                   lambda v: unit_field('job', v))),
                ('level', self.spin(window, 'level', 0, 255,
                                    _number(u, 'level'),
                                    lambda v: unit_field('level', v))),
                ('facing', self.spin(window, 'facing', 0, 3,
                                     _number(u, 'facing'),
                                     lambda v: unit_field('facing', v)))):
            side = QVBoxLayout()
            side.addWidget(QLabel(tr(name)))
            side.addWidget(widget)
            details.addLayout(side)
        window.editors['who'].setMinimumWidth(130)
        window.editors['job'].setMinimumWidth(150)
        details.addStretch()
        column.addLayout(details)

        if view_grid is None:
            column.addWidget(_note(tr('no_map')))
            column.addStretch()
            return page
        shown = [{'x': _number(o, 'x'), 'y': _number(o, 'y'),
                  'picture': window.looks.on_map(
                      window.tables, _number(o, 'job'), _number(o, 'kind'),
                      _number(o, 'facing'))}
                 for o in (units[n] for n in alive)]
        view = MapView(map_picture(self.workspace, state['map']), view_grid,
                       shown, state['deploy'], alive.index(self.unit))

        view.animate(map_motion(self.workspace, state['map']))
        view.pick_units = not tiles.isChecked()
        tiles.toggled.connect(
            lambda on: setattr(view, 'pick_units', not on))

        def click(x, y):
            if tiles.isChecked():
                def call(s):
                    if [x, y] in s['deploy']:
                        if len(s['deploy']) == 1:
                            return
                        s['deploy'].remove([x, y])
                        s['limit'] = min(s['limit'], len(s['deploy']))
                    elif len(s['deploy']) < self.room(i):
                        s['deploy'].append([x, y])
                    else:
                        window.statusBar().showMessage(
                            tr('shipped_tiles_full', self.room(i)))
                change(call)
                return
            there = [n for n, o in zip(alive, shown)
                     if (o['x'], o['y']) == (x, y)]
            if there:
                pick(there[0])
            else:
                change(lambda s: s['units'][self.unit].update(x=str(x),
                                                              y=str(y)))

        view.clicked.connect(click)
        window.editors['map_view'] = view
        # stay where the player scrolled to, unless the map is another one
        kept = None
        if self.shown == (i, state['map']) and isValid(self.area):
            kept = (self.area.horizontalScrollBar().value(),
                    self.area.verticalScrollBar().value())
        area = QScrollArea()
        area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        area.setMinimumHeight(220)
        area.setWidget(view)
        area.setAlignment(Qt.AlignCenter)
        column.addWidget(area, 1)
        self.area, self.shown = area, (i, state['map'])
        x, y = _number(u, 'x'), _number(u, 'y')
        spot = view.spot(x, y) if x < 16 and y < 16 else None

        def place():
            if kept:
                area.horizontalScrollBar().setValue(kept[0])
                area.verticalScrollBar().setValue(kept[1])
            elif spot:
                area.ensureVisible(int(spot.x()), int(spot.y()), 200, 100)

        QTimer.singleShot(30, area, place)

        if state['deploy']:
            limit = QHBoxLayout()
            limit.addWidget(QLabel(tr('deploy_limit', len(state['deploy']))))
            limit.addWidget(self.spin(
                window, 'deploy_limit', 1,
                max(len(state['deploy']), state['limit']), state['limit'],
                lambda v: change(lambda s: s.__setitem__('limit', v))))
            limit.addStretch()
            column.addLayout(limit)
        return page
