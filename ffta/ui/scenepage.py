"""The Scenes page: what is said and done before a new battle.

It asks of the window what pages.py's pages ask.  Each change is one undo step
over the scene's file and, when a mission names the scene, new_battles.json."""
import json

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from ffta.ui import scenedata
from ffta.ui.commands import BOX, FACING
from ffta.ui.mapview import MapView, map_motion, map_picture
from ffta.ui.pages import Editor, _heading, _note, join, split
from ffta.ui.questpage import QuestPage

MARCHE = 2
# what the "add" drop-down offers, in its order
ADDABLE = ('say', 'place', 'walk', 'turn', 'look', 'gesture', 'pose', 'stand',
           'remove', 'camera', 'wait', 'join', 'music', 'other')


class ScenePage(scenedata.Scenes):
    name = 'scenes'
    columns = ['spec']
    restorable = False
    # the widgets QuestPage builds the same way
    combo, spin = QuestPage.combo, QuestPage.spin

    def __init__(self, workspace, quests):
        super().__init__(workspace)
        self.quests = quests
        self.original, self.rows = {}, set()
        self.step, self.adding = 0, 'say'

    # ---- what data.Table answers --------------------------------------------
    def ids(self):
        return list(self.files)

    def get(self, i, column='spec'):
        return self.text_of(i)

    def changed(self, i, column='spec'):
        return False

    def modified(self, i):
        return False

    def reload_if_changed(self):
        return self.reload_scenes()

    def label(self, key):
        return self.files[key]['name']

    searched = label

    def icon(self, key):
        return QIcon()

    @property
    def error(self):
        return '\n'.join(self.errors)

    # ---- the missions that play a scene -------------------------------------
    def users(self, name):
        return [r for r in self.quests.spec.get('battles', [])
                if r.get('event') == name]

    def on_map(self, map_id):
        """The new scenes that are played on map `map_id`: by a `map` step,
        or as the map of the battle that opens with them."""
        found = []
        for key in self.ids():
            steps = self.steps(key)
            maps = [s['map'] for s in steps if s['op'] == 'map']
            if not steps or steps[0]['op'] != 'map':
                maps.append(scenedata.SCENE_MAP)
            if scenedata.SCENE_MAP in maps:
                maps += [r.get('encounter', {}).get('map')
                         for r in self.users(self.files[key]['name'])]
            if map_id in maps:
                found.append(key)
        return found

    def quests_with(self, was, now):
        """new_battles.json with scene `was` renamed to `now` (None: dropped),
        or None when no mission names it."""
        if not self.users(was):
            return None
        spec = self.quests.changed_copy()
        for r in spec['battles']:
            if r.get('event') == was:
                if now is None:
                    del r['event']
                else:
                    r['event'] = now
        return json.dumps(spec, ensure_ascii=False, indent=1)

    # ---- changes ------------------------------------------------------------
    def put_steps(self, window, key, steps, widget=None, field='step'):
        try:
            text = self.with_steps(key, steps)
        except ValueError as e:
            if widget is not None:
                window.refused(widget, field, e)
            return
        if text != self.text_of(key):
            window.store_scene(key, text, None, key, key)

    def add(self, window, actor=MARCHE):
        tr = window.tr_
        taken, n = set(self.names()), 1
        while '%s %d' % (tr('new_scene_name'), n) in taken:
            n += 1
        key, text = self.new_file('%s %d' % (tr('new_scene_name'), n), actor,
                                  tr('new_line'))
        self.step = 0
        window.store_scene(key, text, None, window.current, key)

    def duplicate(self, window, key):
        spec = dict(self.files[key])
        name, n = spec['name'], 2
        while '%s (%d)' % (name, n) in self.names():
            n += 1
        new, _ = self.new_file('', MARCHE, '')
        spec['name'] = '%s (%d)' % (name, n)
        window.store_scene(
            new, json.dumps(spec, ensure_ascii=False, indent=1) + '\n', None,
            key, new)

    def delete(self, window, key):
        window.store_scene(key, None,
                           self.quests_with(self.files[key]['name'], None),
                           key, None)

    def rename(self, window, key, box):
        name = box.text().strip()
        was = self.files[key]['name']
        if name == was:
            return
        if not name or name in self.names():
            window.refused(box, 'name', window.tr_('name_taken'))
            return
        spec = dict(self.files[key], name=name)
        window.store_scene(
            key, json.dumps(spec, ensure_ascii=False, indent=1) + '\n',
            self.quests_with(was, name), key, key)

    # ---- words --------------------------------------------------------------
    def actor_name(self, window, i):
        specials = window.tables['specials']
        return specials.get(i, 'name') if i in specials.ids() else str(i)

    def describe(self, window, step):
        line = self._describe(window, step)
        return window.tr_('line_side', line) if step.get('side') else line

    @staticmethod
    def facings(window):
        at = 2 if window.language == 'vi' else 1
        return [(row[0], row[at]) for row in FACING]

    def _describe(self, window, step):
        tr = window.tr_
        op = step['op']
        who = 'actor' in step and self.actor_name(window, step['actor'])
        if op == 'say':
            line = split(step['text'])[0].replace('\n', ' ')
            return '%s: “%s”' % (who, line)
        if op in ('place', 'walk'):
            return tr('line_' + op, who, step['x'], step['y'])
        if op in ('remove', 'camera', 'stand'):
            return tr('line_' + op, who)
        if op == 'turn':
            return tr('line_turn', who,
                      dict(self.facings(window))[step['facing']])
        if op == 'gesture':
            return tr('line_gesture_loop' if step['mode'] else 'line_gesture',
                      who, step['anim'])
        if op == 'pose':
            return tr('line_pose', who, step['anim'], step['picture'])
        if op == 'look':
            return tr('line_look', who, self.actor_name(window, step['other']))
        if op == 'wait':
            return tr('line_wait', step['frames'])
        if op == 'music':
            return tr('line_music', step['song'])
        if op == 'map':
            own = step['map'] == scenedata.SCENE_MAP
            return tr('line_map', tr('battle_map') if own else step['map'])
        if op == 'other':
            return step['line']
        return tr('line_' + op)

    # ---- the form -----------------------------------------------------------
    def form(self, window, key):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        name = self.files[key]['name']
        column.addWidget(_heading(name))

        top = QHBoxLayout()
        top.addWidget(QLabel(tr('scene_name')))
        box = QLineEdit(name)
        box.setMaxLength(30)
        box.editingFinished.connect(lambda: self.rename(window, key, box))
        box.pending = lambda: self.rename(window, key, box)
        window.editors['name'] = box
        top.addWidget(box)
        column.addLayout(top)
        users = [r['name'] for r in self.users(name)]
        column.addWidget(_note(tr('scene_used', ', '.join(users)) if users
                               else tr('scene_unused')))

        steps = self.steps(key)
        self.step = max(0, min(self.step, len(steps) - 1))
        shown = QListWidget()
        shown.addItems(['%2d. %s' % (n + 1, self.describe(window, s))
                        for n, s in enumerate(steps)])
        shown.setCurrentRow(self.step)
        shown.setMinimumHeight(130)

        def pick(n):
            if n >= 0 and n != self.step:
                self.step = n
                # after the list has finished with its own signal
                QTimer.singleShot(0, window, window.show_form)

        shown.currentRowChanged.connect(pick)
        window.editors['steps'] = shown
        QTimer.singleShot(0, shown, lambda: shown.scrollToItem(
            shown.currentItem()) if shown.currentItem() else None)
        column.addWidget(shown, 2)

        def move(by):
            new = list(steps)
            at = self.step
            new[at], new[at + by] = new[at + by], new[at]
            self.step = at + by
            self.put_steps(window, key, new)

        def drop():
            new = steps[:self.step] + steps[self.step + 1:]
            self.step = max(0, self.step - 1)
            self.put_steps(window, key, new)

        # the character the new step is about: the one selected, or the last
        actor = next((s['actor'] for s in reversed(steps[:self.step + 1])
                      if s.get('actor')), MARCHE)

        def add():
            step = scenedata.new_step(self.adding, actor, tr('new_line'))
            at = self.step + 1 if steps else 0
            self.step = at
            self.put_steps(window, key, steps[:at] + [step] + steps[at:])

        row = QHBoxLayout()
        row.addWidget(self.combo(
            window, 'add_kind', [(op, tr('step_' + op)) for op in ADDABLE],
            self.adding, lambda v: setattr(self, 'adding', v)))
        for label, call, on in (
                ('add_step', add, True),
                ('step_up', lambda: move(-1), self.step > 0),
                ('step_down', lambda: move(1), self.step < len(steps) - 1),
                ('step_drop', drop, bool(steps))):
            button = QPushButton(tr(label))
            button.setEnabled(on)
            button.clicked.connect(lambda *_, call=call: call())
            window.editors[label] = button
            row.addWidget(button)
        row.addStretch()
        column.addLayout(row)
        if scenedata.unjoined(steps):
            warning = _note(tr('side_unjoined'))
            window.editors['side_warning'] = warning
            column.addWidget(warning)

        if steps:
            self.step_editor(window, key, steps, column)
        column.addWidget(_note(tr('scene_help')))

        buttons = QHBoxLayout()
        quick = QPushButton(tr('stage_scene'))
        quick.setToolTip(tr('stage_help_button'))
        quick.clicked.connect(
            lambda *_: QTimer.singleShot(0, lambda: window.watch_own(name)))
        window.editors['quick_view'] = quick
        buttons.addWidget(quick)
        watch = QPushButton(tr('preview_scene'))
        watch.setToolTip(tr('preview_help'))
        watch.clicked.connect(
            lambda *_: QTimer.singleShot(0, lambda: window.watch(name)))
        window.editors['preview'] = watch
        buttons.addWidget(watch)
        buttons.addStretch()
        button = QPushButton(tr('delete'))
        button.clicked.connect(lambda *_: self.delete(window, key))
        window.editors['delete'] = button
        buttons.addWidget(button)
        column.addLayout(buttons)
        return page

    def step_editor(self, window, key, steps, column):
        tr = window.tr_
        step = steps[self.step]
        op = step['op']

        def put(field, value, widget=None):
            new = [dict(s) for s in steps]
            new[self.step][field] = value
            self.put_steps(window, key, new, widget, field)

        specials = window.tables['specials']
        cast = [(i, '%d · %s' % (i, specials.get(i, 'name')))
                for i in specials.ids() if i >= MARCHE]
        row = QHBoxLayout()

        def beside(label, widget):
            side = QVBoxLayout()
            side.addWidget(QLabel(tr(label)))
            side.addWidget(widget)
            row.addLayout(side)

        def number(field, high, label=None):
            beside(label or field, self.spin(
                window, field, 0, high, step[field],
                lambda v: put(field, v)))

        def choice(field, choices, label):
            # `combo` adds a value written by hand that is not on the list
            beside(label, self.combo(window, field, choices, step[field],
                                     lambda v: put(field, v)))

        if 'actor' in step:
            beside('speaker' if op == 'say' else 'actor', self.combo(
                window, 'actor', cast, step['actor'],
                lambda v: put('actor', v)))
        if op == 'look':
            beside('other_actor', self.combo(
                window, 'other', cast, step['other'],
                lambda v: put('other', v)))
        if op in ('place', 'walk'):
            number('x', 15)
            number('y', 15)
        if op in ('place', 'walk', 'turn'):
            choice('facing', self.facings(window), 'turn_way')
        if op == 'walk':
            number('speed', 65535, 'walk_speed')
        if op == 'say':
            at = 2 if window.language == 'vi' else 1
            choice('flags', [(0, tr('box_default'))]
                   + [(row[0], row[at]) for row in BOX], 'box_corner')
        if op in ('gesture', 'pose'):
            number('anim', 65535, 'gesture_number')
        if op == 'gesture':
            choice('mode', [(0, tr('gesture_once')), (1, tr('gesture_loop'))],
                   'gesture_how')
        if op == 'pose':
            number('picture', 255, 'pose_picture')
        if op == 'wait':
            number('frames', 255)
        if op == 'music':
            songs = sorted(int(n[:-4])
                           for n in self.workspace.files.listdir('music')
                           if n.endswith('.mid') and n[:-4].isdigit())
            beside('song', self.combo(
                window, 'song',
                [('default', tr('song_default'))]
                + [(n, str(n)) for n in songs],
                step['song'], lambda v: put('song', v)))
        if op == 'map':
            names = self.quests.game.map_places
            beside('map', self.combo(
                window, 'map',
                [(scenedata.SCENE_MAP, tr('battle_map'))]
                + [(i, '%d · %s' % (i, names.get(i, '')))
                   for i in range(1, 163)],
                step['map'], lambda v: put('map', v)))
        row.addStretch()
        column.addLayout(row)
        if op in scenedata.ALONGSIDE:
            self.side_box(window, key, steps, column)
        if op in ('gesture', 'pose'):
            column.addWidget(_note(tr('gesture_help')))

        if op == 'say':
            body, tail = split(step['text'])
            text = Editor(body, None)

            def say():
                new = join(text.toPlainText(), tail)
                if new == step['text']:
                    return
                try:
                    self.check_text(new)
                except ValueError as e:
                    window.refused(text, 'text', e)
                    return
                put('text', new, text)

            text.done = text.pending = say
            text.setFixedHeight(70)
            window.editors['text'] = text
            column.addWidget(text)
            column.addWidget(_note(tr('text_help')))
        if op == 'other':
            line = QLineEdit(step['line'])

            def other():
                new = line.text().strip()
                if new and new != step['line']:
                    put('line', new, line)

            line.editingFinished.connect(other)
            line.pending = other
            window.editors['line'] = line
            column.addWidget(line)
            column.addWidget(_note(tr('other_help')))
        if 'actor' in step:
            self.map_of(window, key, steps, column)

    def side_box(self, window, key, steps, column):
        """Whether the script waits for the selected step."""
        box = QCheckBox(window.tr_('side'))
        box.setChecked(bool(steps[self.step].get('side')))

        def put(on):
            new = [dict(s) for s in steps]
            if on:
                new[self.step]['side'] = True
                # somewhere it is waited for, in the list to be moved
                if scenedata.unjoined(new):
                    new.append(scenedata.new_step('join', MARCHE))
            else:
                del new[self.step]['side']
            self.put_steps(window, key, new)

        box.toggled.connect(
            lambda on: QTimer.singleShot(0, window, lambda: put(on)))
        window.editors['side'] = box
        column.addWidget(box)

    def map_of(self, window, key, steps, column):
        """Who stands where at the selected step; a click moves them."""
        tr = window.tr_
        step = steps[self.step]
        maps = [s['map'] for s in steps[:self.step + 1] if s['op'] == 'map']
        map_id = maps[-1] if maps else scenedata.SCENE_MAP
        if map_id == scenedata.SCENE_MAP:
            battles = self.users(self.files[key]['name'])
            map_id = battles[0].get('encounter', {}).get('map') \
                if battles else None
        game = self.quests.game
        grid = game.terrain(map_id) if isinstance(map_id, int) else None
        if not grid:
            column.addWidget(_note(tr('scene_no_map')))
            return
        there = scenedata.actors_before(steps, self.step)
        facing = scenedata.facing_before(steps, self.step)
        specials = window.tables['specials']
        units = [{'x': x, 'y': y,
                  'label': self.actor_name(window, a)[:2],
                  'picture': window.looks.on_map(window.tables, 0, a,
                                                 facing.get(a, 0))
                  if a > 1 and a in specials.ids() else None}
                 for a, (x, y) in there.items()]
        selected = list(there).index(step['actor']) \
            if step['actor'] in there else -1
        view = MapView(map_picture(self.workspace, map_id), grid, units,
                       [], selected).animate(
            map_motion(self.workspace, map_id))
        if step['op'] in ('place', 'walk'):
            column.addWidget(_note(tr('click_tile')))

            def click(x, y):
                new = [dict(s) for s in steps]
                new[self.step].update(x=x, y=y)
                self.put_steps(window, key, new)

            view.clicked.connect(click)
        window.editors['map_view'] = view
        area = QScrollArea()
        area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        area.setMinimumHeight(240)
        area.setWidget(view)
        area.setAlignment(Qt.AlignCenter)
        column.addWidget(area, 3)
        x, y = there.get(step['actor'], (8, 8))
        spot = view.spot(x, y)
        QTimer.singleShot(30, area, lambda: area.ensureVisible(
            int(spot.x()), int(spot.y()), 200, 100))
