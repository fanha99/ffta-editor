"""The page of new missions: battles and dispatches the pub offers.

It asks of the window what pages.py's pages ask.  Every change stores the whole
spec as one undo step."""
import copy

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from shiboken6 import isValid
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QTabWidget, QVBoxLayout,
                               QWidget)

from ffta.ui import mapsdata, unitform
from ffta.ui.inputs import ComboBox, SpinBox
from ffta.ui.mapview import MapView, map_motion, map_picture
from ffta.ui.pages import Editor, _heading, _note
from ffta.ui.quests import MARCHE, Quests

ENDINGS = ('survive', 'defeat', 'protect')
GENERIC = 1


class QuestPage(Quests):
    name = 'quests'
    columns = ['spec']
    restorable = False

    def __init__(self, workspace):
        super().__init__(workspace)
        self.original, self.rows = {}, set()
        self.unit, self.tiles_mode = 0, False
        self.area, self.shown = None, None      # the map's scroll box

    # ---- what data.Table answers --------------------------------------------
    def ids(self):
        return self.keys()

    def get(self, i, column='spec'):
        return self.text()

    def changed(self, i, column='spec'):
        return False

    def modified(self, i):
        return False

    def check(self, column, text):
        return text

    def set(self, i, column, text):
        self.store(text)

    def label(self, key):
        return ('⚔  ' if key[0] == 'b' else '✉  ') + self.record(key)['name']

    def searched(self, key):
        return self.record(key)['name']

    def icon(self, key):
        return QIcon()

    # ---- changes ------------------------------------------------------------
    def put(self, window, key, record):
        if record != self.record(key):
            window.store_quests(self.with_record(key, record), key, key)

    def edit(self, window, key, change):
        """Run `change` on a copy of the record and store it."""
        record = copy.deepcopy(self.record(key))
        change(record)
        self.put(window, key, record)

    def add(self, window, kind):
        tr = window.tr_
        n = len(self.spec.get(kind, [])) + 1
        if kind == 'battles':
            record = self.new_battle('%s %d' % (tr('new_battle_name'), n))
        else:
            record = self.new_dispatch('%s %d' % (tr('new_job_name'), n))
        text, key = self.added(kind, record)
        window.store_quests(text, window.current, key)

    def duplicate(self, window, key):
        record = copy.deepcopy(self.record(key))
        record.pop('id', None)          # its own slot, not the copied one
        record.pop('entry', None)
        text, new = self.added(self.where(key)[0], record)
        window.store_quests(text, key, new)

    def delete(self, window, key):
        window.store_quests(self.removed(key), key, None)

    # ---- the form -----------------------------------------------------------
    def form(self, window, key):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        battle = key[0] == 'b'
        record = self.record(key)
        column.addWidget(_heading(record['name']))
        tabs = QTabWidget()
        tabs.addTab(self.scrolled(self.general(window, key)), tr('general'))
        if battle:
            tabs.addTab(self.field_tab(window, key), tr('field'))
            tabs.addTab(self.scrolled(self.ending(window, key)), tr('ending'))
        tabs.setCurrentIndex(min(window.tab, tabs.count() - 1))
        column.addWidget(tabs)
        buttons = QHBoxLayout()
        buttons.addStretch()
        button = QPushButton(tr('delete'))
        button.clicked.connect(lambda *_: self.delete(window, key))
        buttons.addWidget(button)
        window.editors['delete'] = button
        column.addLayout(buttons)
        return page

    @staticmethod
    def scrolled(body):
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(body)
        return scroll

    def combo(self, window, name, choices, value, done):
        """A drop-down of (value, label[, icon]) calling done(value)."""
        box = ComboBox()
        box.setMinimumWidth(220)
        box.setMaxVisibleItems(16)
        for choice in choices:
            if len(choice) > 2 and not choice[2].isNull():
                box.addItem(choice[2], choice[1], choice[0])
            else:
                box.addItem(choice[1], choice[0])
        if box.findData(value) < 0:
            box.addItem(str(value), value)
        box.setCurrentIndex(box.findData(value))
        box.activated.connect(lambda *_: done(box.currentData()))
        window.editors[name] = box
        return box

    def spin(self, window, name, low, high, value, done, step=1):
        box = SpinBox()
        box.setRange(low, high)
        box.setSingleStep(step)
        box.setKeyboardTracking(False)
        box.setValue(value)
        box.setMaximumWidth(120)
        box.valueChanged.connect(lambda v: done(v - v % step))
        box.pending = box.interpretText
        window.editors[name] = box
        return box

    def general(self, window, key):
        tr = window.tr_
        record = self.record(key)
        battle = key[0] == 'b'
        body = QWidget()
        form = QFormLayout(body)

        def put(field, value):
            self.edit(window, key, lambda r: r.__setitem__(field, value))

        name = QLineEdit(record['name'])
        name.setMaxLength(30)

        def rename():
            text = name.text().strip()
            if text == self.record(key)['name']:
                return
            try:
                if not text:
                    raise ValueError(tr('needs_name'))
                self.check_text(text)
            except ValueError as e:
                window.refused(name, 'name', e)
                return
            put('name', text)

        name.editingFinished.connect(rename)
        name.pending = rename
        window.editors['name'] = name
        form.addRow(tr('quest_name'), name)

        box = Editor(record.get('description', '').replace('@n', '\n'), None)

        def describe():
            text = box.toPlainText().replace('\n', '@n')
            if text == self.record(key).get('description', ''):
                return
            try:
                self.check_text(text)
            except ValueError as e:
                window.refused(box, 'description', e)
                return
            put('description', text)

        box.done = box.pending = describe
        box.setFixedHeight(90)
        window.editors['description'] = box
        form.addRow(tr('description'), box)
        form.addRow(_note(tr('text_help')))

        game = self.game
        missions = window.tables['missions']
        ids = game.templates if battle else game.dispatches
        template = record.get('template', 41 if battle else 123)

        def retemplate(value):
            def change(r):
                r['template'] = value
                if battle:          # the script and the field go together
                    r['location'] = game.templates[value][1]
                    r['encounter'] = game.encounter(value)
                    for k in ENDINGS:
                        r.pop(k, None)
            self.unit = 0
            self.edit(window, key, change)

        if battle:
            names = window.tables['scenes'].names()

            def scene(value):
                def change(r):
                    r.pop('event', None)
                    if value:
                        r['event'] = value
                        for k in ENDINGS:   # both set the battle's event
                            r.pop(k, None)
                self.edit(window, key, change)

            form.addRow(tr('opening_scene'), self.combo(
                window, 'scene',
                [('', tr('scene_none'))] + [(n, n) for n in names],
                record.get('event', ''), scene))
        form.addRow(tr('copied_from'), self.combo(
            window, 'template',
            [(i, '%d · %s' % (i, game.missions[i]['name']))
             for i in sorted(ids)], template, retemplate))
        form.addRow(_note(tr('copied_battle' if battle else 'copied_job')))
        if battle:
            form.addRow(tr('place'), self.combo(
                window, 'location',
                [(i, game.places.get(i, str(i))) for i in range(1, 31)],
                record.get('location'), lambda v: put('location', v)))

        shipped = game.missions.get(template, {})

        def reward(field, value):
            self.edit(window, key,
                      lambda r: r.setdefault('mission', {}).__setitem__(
                          field, value))

        for field in ('rank', 'gil', 'fee', 'reward_item1', 'reward_item2'):
            value = record.get('mission', {}).get(
                field, int(shipped.get(field) or 0))
            done = lambda v, f=field: reward(f, v)
            if field.startswith('reward_item'):
                choices = [(i, window.name_of('items', i) if i
                            else tr('none'), window.item_icon(i))
                           for i in window.tables['items'].ids()]
                if value not in [c[0] for c in choices]:
                    choices.append((value, tr('reward_code', value)))
                widget = self.combo(window, field, choices, value, done)
            else:
                rule = missions.fields[field]
                widget = self.spin(window, field, rule[4], rule[5], value,
                                   done, rule[6])
            form.addRow(tr(field), widget)
        return body

    # ---- the map and the units ----------------------------------------------
    def field_tab(self, window, key):
        tr = window.tr_
        record = self.record(key)
        game = self.game
        enc = record.get('encounter', {})
        body = QWidget()
        column = QVBoxLayout(body)
        if 'units' not in enc or 'deploy' not in enc or 'map' not in enc:
            column.addWidget(_note(tr('by_hand')))      # a hand-written spec
            column.addStretch()
            return body
        units = enc['units']
        self.unit = max(0, min(self.unit, len(units) - 1))

        def change(call):
            self.edit(window, key, lambda r: call(r['encounter']))

        maps = [(i, '%d · %s' % (i, game.map_places.get(i, '')))
                for i in range(1, 163)]
        maps += [(163 + k, '%d · %s' % (163 + k, n))
                 for k, n in enumerate(mapsdata.new_maps(game.workspace))]
        top = QHBoxLayout()
        top.addWidget(QLabel(tr('map')))
        top.addWidget(self.combo(
            window, 'map', maps, enc['map'],
            lambda v: change(lambda e: e.__setitem__('map', v))))
        tiles = QCheckBox(tr('edit_tiles'))
        tiles.setChecked(self.tiles_mode)
        window.editors['edit_tiles'] = tiles
        top.addWidget(tiles)
        top.addStretch()
        column.addLayout(top)
        hint = _note('')

        def mode(on):
            self.tiles_mode = bool(on)
            hint.setText(tr('start_tiles_help' if on else 'units_help'))

        tiles.toggled.connect(mode)
        mode(self.tiles_mode)
        column.addWidget(hint)

        # the selected unit
        specials = window.tables['specials']
        jobs = [(i, window.name_of('jobs', i))
                for i in window.tables['jobs'].ids()]
        who = [(GENERIC, tr('generic'))] + [
            (i, '%d · %s' % (i, specials.get(i, 'name')))
            for i in specials.ids() if i > MARCHE]

        def label(n, u):
            identity = game.identity(u)
            name = window.name_of('jobs', u.get('job', 0))
            if identity != GENERIC:
                name += ' — %s' % specials.get(identity, 'name')
            return '%d · %s · Lv %d' % (n + 1, name, u.get('level', 1))

        def pick(n):
            self.unit = n
            window.show_form()

        row = QHBoxLayout()
        row.addWidget(QLabel(tr('unit')))
        row.addWidget(self.combo(
            window, 'unit', [(n, label(n, u)) for n, u in enumerate(units)],
            self.unit, pick))

        def values_of(u):
            """Everything the build will write for a spec's unit."""
            out = unitform.numbers(game.copied(u))
            out.update((c, v) for c, v in u.items() if c in out)
            out['kind'] = game.identity(u)
            return out

        def stored(u, values):
            """`u` with the form's values, saying no more than it has to."""
            base = unitform.numbers(game.copied(u))
            base['kind'] = game.identity({k: v for k, v in u.items()
                                          if k != 'id'})
            new = dict(u)
            for c, v in values.items():
                key = 'id' if c == 'kind' else c
                if v != base[c] or c in ('job', 'level', 'x', 'y', 'facing'):
                    new[key] = v
                else:
                    new.pop(key, None)
            return new

        def open_form(title, start, done):
            unitform.ask(window, game.workspace, tr(title), start, who, done)

        def another():
            source = units[self.unit]
            start = values_of(source)
            taken = {(u.get('x'), u.get('y')) for u in units}
            grid = game.terrain(enc['map'])
            free = [(x, y) for y in range(16) for x in range(16)
                    if grid and grid[y][x][0] and not grid[y][x][1]
                    and (x, y) not in taken]
            if free:
                start['x'], start['y'] = min(
                    free, key=lambda t: abs(t[0] - start['x'])
                    + abs(t[1] - start['y']))

            def done(values):
                new = stored(source, values)
                self.unit = len(units)
                change(lambda e: e['units'].append(new))
            open_form('add_unit_title', start, done)

        def amend():
            old = units[self.unit]
            before = values_of(old)

            def done(values):
                if values != before:
                    new = stored(old, values)
                    change(lambda e: e['units'].__setitem__(self.unit, new))
            open_form('edit_unit_title', before, done)

        def drop():
            gone = self.unit
            self.unit = max(0, gone - 1)
            change(lambda e: e['units'].pop(gone))

        for name, call, on in (('add_unit', another,
                                len(units) < game.most_units),
                               ('edit_unit', amend, True),
                               ('remove_unit', drop, len(units) > 1)):
            button = QPushButton(tr(name))
            button.setEnabled(on)
            button.clicked.connect(lambda *_, call=call: call())
            window.editors[name] = button
            row.addWidget(button)
        row.addStretch()
        column.addLayout(row)

        u = units[self.unit]

        def unit_field(field, value):
            change(lambda e: e['units'][self.unit].__setitem__(field, value))

        details = QHBoxLayout()
        for name, widget in (
                ('who', self.combo(window, 'who', who, game.identity(u),
                                   lambda v: unit_field('id', v))),
                ('job', self.combo(window, 'job', jobs, u.get('job', 0),
                                   lambda v: unit_field('job', v))),
                ('level', self.spin(window, 'level', 1, 99, u.get('level', 1),
                                    lambda v: unit_field('level', v))),
                ('facing', self.spin(window, 'facing', 0, 3,
                                     u.get('facing', 0),
                                     lambda v: unit_field('facing', v)))):
            side = QVBoxLayout()
            side.addWidget(QLabel(tr(name)))
            side.addWidget(widget)
            details.addLayout(side)
        window.editors['who'].setMinimumWidth(130)
        window.editors['job'].setMinimumWidth(150)
        details.addStretch()
        column.addLayout(details)

        grid = game.terrain(enc['map'])
        if grid is None:
            column.addWidget(_note(tr('no_map')))
            column.addStretch()
            return body
        view = MapView(map_picture(game.workspace, enc['map']), grid,
                       [dict(o, picture=window.looks.on_map(
                           window.tables, o.get('job', 0), game.identity(o),
                           o.get('facing', 0)))
                        for o in units], enc['deploy'], self.unit)
        view.animate(map_motion(game.workspace, enc['map']))
        view.pick_units = not self.tiles_mode
        tiles.toggled.connect(
            lambda on: setattr(view, 'pick_units', not on))

        def click(x, y):
            if self.tiles_mode:
                def call(e):
                    if [x, y] in e['deploy']:
                        if len(e['deploy']) > 1:
                            e['deploy'].remove([x, y])
                    else:
                        e['deploy'].append([x, y])
                    e['deploy_limit'] = min(
                        e.get('deploy_limit', 1), len(e['deploy']))
                change(call)
                return
            there = [n for n, o in enumerate(units)
                     if (o.get('x'), o.get('y')) == (x, y)]
            if there:
                pick(there[0])
            else:
                change(lambda e: e['units'][self.unit].update(x=x, y=y))

        view.clicked.connect(click)
        window.editors['map_view'] = view
        # stay where the player scrolled to, unless the map is another one
        kept = None
        if self.shown == (key, enc['map']) and isValid(self.area):
            kept = (self.area.horizontalScrollBar().value(),
                    self.area.verticalScrollBar().value())
        area = QScrollArea()
        area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        area.setMinimumHeight(220)
        area.setWidget(view)
        area.setAlignment(Qt.AlignCenter)
        column.addWidget(area, 1)
        self.area, self.shown = area, (key, enc['map'])
        spot = view.spot(u.get('x', 0), u.get('y', 0))

        def place():
            if kept:
                area.horizontalScrollBar().setValue(kept[0])
                area.verticalScrollBar().setValue(kept[1])
            else:
                area.ensureVisible(int(spot.x()), int(spot.y()), 200, 100)

        QTimer.singleShot(30, area, place)

        limit = QHBoxLayout()
        limit.addWidget(QLabel(tr('deploy_limit', len(enc['deploy']))))
        limit.addWidget(self.spin(
            window, 'deploy_limit', 1, len(enc['deploy']),
            enc.get('deploy_limit', 1),
            lambda v: change(lambda e: e.__setitem__('deploy_limit', v))))
        limit.addStretch()
        column.addLayout(limit)
        return body

    # ---- how it ends --------------------------------------------------------
    def ending(self, window, key):
        tr = window.tr_
        record = self.record(key)
        game = self.game
        body = QWidget()
        form = QFormLayout(body)
        now = next((k for k in ENDINGS if k in record), '')
        units = record.get('encounter', {}).get('units', [])
        specials = window.tables['specials']
        here = [i for i in dict.fromkeys(map(game.identity, units))
                if i > MARCHE]
        anyone = [i for i in specials.ids() if i > MARCHE]

        def named(ids):
            return [(i, '%d · %s' % (i, specials.get(i, 'name')))
                    for i in ids]

        def kind(value):
            if value == 'defeat' and not here:
                window.statusBar().showMessage(tr('no_target'))
                window.show_form()
                return

            def change(r):
                for k in ENDINGS:
                    r.pop(k, None)
                if value:       # an ending has its own event
                    r.pop('event', None)
                if value == 'survive':
                    r[value] = {'turns': 10}
                elif value == 'defeat':
                    r[value] = here[0]
                elif value == 'protect':
                    r[value] = (here or anyone)[0]
            self.edit(window, key, change)

        def put(name, value):
            self.edit(window, key, lambda r: r.__setitem__(name, value))

        form.addRow(tr('ending'), self.combo(
            window, 'ending',
            [(k, tr('end_' + (k or 'normal'))) for k in ('',) + ENDINGS], now,
            kind))
        if now == 'survive':
            rule = record['survive']
            form.addRow(tr('turns'), self.spin(
                window, 'turns', 1, 254, rule.get('turns', 10),
                lambda v: put('survive', dict(record['survive'], turns=v))))
            marche = QCheckBox(tr('marche_turns'))
            marche.setChecked(rule.get('unit') == MARCHE)
            marche.toggled.connect(lambda on: put('survive', dict(
                turns=rule.get('turns', 10), **({'unit': MARCHE} if on
                                                else {}))))
            window.editors['marche_turns'] = marche
            form.addRow(marche)
        elif now == 'defeat':
            rule = record['defeat']
            rule = rule if isinstance(rule, dict) else {'unit': rule}

            def defeat(unit, hp):
                put('defeat', {'unit': unit, 'hp': hp} if hp else unit)

            form.addRow(tr('target'), self.combo(
                window, 'target', named(here), rule['unit'],
                lambda v: defeat(v, rule.get('hp'))))
            hp = self.spin(window, 'hp_below', 0, 100, rule.get('hp', 0),
                           lambda v: defeat(rule['unit'],
                                            max(v, 10) if v else 0))
            hp.setSpecialValueText(tr('to_the_end'))
            form.addRow(tr('hp_below'), hp)
        elif now == 'protect' and not isinstance(record['protect'], list):
            form.addRow(tr('target'), self.combo(
                window, 'target', named(anyone), record['protect'],
                lambda v: put('protect', v)))
            form.addRow(_note(tr('protect_help')))
        form.addRow(_note(tr('ending_help')))
        return body
