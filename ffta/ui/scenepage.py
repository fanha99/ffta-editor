"""The Scenes page: what is said and done before a new battle.

It asks of the window what pages.py's pages ask.  Each change is one undo step
over the scene's file and, when a mission names the scene, new_battles.json."""
import json

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from ffta.scene import scriptasm
from ffta.ui import commands, scenedata
from ffta.ui.commands import BOX, FACING
from ffta.ui.gamescenes import Context, GameScenes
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
    # the characters a line names, as the game's scenes read it
    actors_of = GameScenes.actors_of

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
        """Store the steps; the reason when they cannot be."""
        try:
            text = self.with_steps(key, steps)
        except ValueError as e:
            if widget is not None:
                window.refused(widget, field, e)
            else:
                window.statusBar().showMessage(
                    window.tr_('bad_value', window.tr_(field), e))
            return str(e)
        if text != self.text_of(key):
            window.store_scene(key, text, None, key, key)

    def formable(self, line):
        """Whether the command form can show a line.  A line of dialogue it
        cannot: the text of one belongs to its "say" step."""
        command, words = commands.split_line(line) if line else (None, [])
        if command is None or command == 'message':
            return False
        if command == commands.LABEL:
            return True
        source = ['@%s:' % w[1:] for w in words if w.startswith('@')] + [line]
        try:
            scriptasm.loads('\n'.join(source), self.lens)
        except (ValueError, scriptasm.AsmError):
            return False
        return True

    def open_command(self, window, key, new):
        """The command form for the selected step, or for one to go below
        it."""
        context = CommandContext(self, window, key, new)
        line = None if new else scenedata.line_of(context.steps[self.step])
        dialog = commands.CommandDialog(
            window, context, line, context.apply,
            window.tr_('new_step' if new else 'edit_step',
                       self.files[key]['name']))
        dialog.finished.connect(dialog.deleteLater)
        window.editors['dialog'] = dialog
        dialog.open()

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

    def listed(self, window, steps, n):
        """Step `n` as the list shows it: a branch of several is bracketed."""
        line = self.describe(window, steps[n])
        run = scenedata.block(steps, n)
        if len(run) > 1:
            mark = '┌' if n == run.start else \
                '└' if n == run.stop - 1 else '│'
            line = '%s %s' % (mark, line)
        return '%2d. %s' % (n + 1, line)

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
            line = step['line']
            command = commands.split_line(line)[0] if line else None
            if command == commands.LABEL or not self.formable(line):
                return line
            return '%s  —  %s' % (commands.title(command, window.language)
                                  .rsplit('  (', 1)[0], line)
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
        shown.addItems([self.listed(window, steps, n)
                        for n in range(len(steps))])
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
            new, self.step = scenedata.move(steps, self.step, by)
            self.put_steps(window, key, new)

        def drop():
            new = steps[:self.step] + steps[self.step + 1:]
            self.step = max(0, self.step - 1)
            self.put_steps(window, key, new)

        # the character the new step is about: the one selected, or the last
        actor = next((s['actor'] for s in reversed(steps[:self.step + 1])
                      if s.get('actor')), MARCHE)

        def add():
            if self.adding == 'other':
                self.open_command(window, key, True)
                return
            step = scenedata.new_step(self.adding, actor, tr('new_line'))
            # below the whole branch, never inside it
            at = scenedata.block(steps, self.step).stop if steps else 0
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
        found = [tr('warn_' + kind, n, *([] if who is None
                    else [self.actor_name(window, who)]))
                 for kind, n, who in scenedata.problems(steps)
                 if kind != 'ends' or self.files[key].get('battle')]
        if found:
            warning = _note('\n'.join(found))
            window.editors['step_warning'] = warning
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
        line = scenedata.line_of(step)
        formed = self.formable(line)
        if op == 'other' and formed or op != 'other' and formed \
                and len(line.split()) > 1:
            name = 'edit_command' if op == 'other' else 'all_fields'
            button = QPushButton(tr('edit_step_button' if op == 'other'
                                    else name))
            button.clicked.connect(
                lambda *_: self.open_command(window, key, False))
            window.editors[name] = button
            column.addWidget(button, 0, Qt.AlignLeft)
        if step.get('side') or scenedata.branchable(line):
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
        if op == 'other' and not formed:
            line = QLineEdit(step['line'])

            def other():
                new = line.text().strip()
                if not new or new == step['line']:
                    return
                if step.get('side') and not scenedata.branchable(new):
                    window.refused(line, 'line', tr('not_in_branch'))
                    return
                put('line', new, line)

            line.editingFinished.connect(other)
            line.pending = other
            window.editors['line'] = line
            column.addWidget(line)
            column.addWidget(_note(tr('other_help')))
        if 'actor' in step:
            self.map_of(window, key, steps, column)

    def side_box(self, window, key, steps, column):
        """Whether the script waits for the selected step, and which branch
        it is in."""
        tr = window.tr_
        at = self.step
        step = steps[at]
        side = step.get('side')

        def check(name, on, change):
            box = QCheckBox(tr(name))
            box.setChecked(on)
            box.toggled.connect(lambda on: QTimer.singleShot(
                0, window, lambda: change(on)))
            window.editors[name] = box
            column.addWidget(box)

        def put(on):
            if on:
                new = [dict(s) for s in steps]
                new[at]['side'] = True
                # somewhere it is waited for, in the list to be moved
                if scenedata.unjoined(new):
                    new.append(scenedata.new_step('join', MARCHE))
            else:
                new, self.step = scenedata.leave(steps, at)
            self.put_steps(window, key, new)

        def same(on):
            change = scenedata.join_above if on else scenedata.split_branch
            new = change(steps, at)
            if on and scenedata.unjoined(new):
                new.append(scenedata.new_step('join', MARCHE))
            self.put_steps(window, key, new)

        check('side', bool(side), put)
        above = at and steps[at - 1].get('side')
        if above:
            check('side_same', above == side, same)
        run = scenedata.block(steps, at)
        if len(run) > 1:
            info = _note(tr('branch_info', run.start + 1, run.stop))
            window.editors['branch_info'] = info
            column.addWidget(info)

    def map_view(self, window, key, steps, index, tile=None, actor=None):
        """The map as it is after step `index`, with `actor` on `tile` if
        given; (None, None) when there is no map."""
        maps = [s['map'] for s in steps[:index + 1] if s['op'] == 'map']
        map_id = maps[-1] if maps else scenedata.SCENE_MAP
        if map_id == scenedata.SCENE_MAP:
            battles = self.users(self.files[key]['name'])
            map_id = battles[0].get('encounter', {}).get('map') \
                if battles else None
        game = self.quests.game
        grid = game.terrain(map_id) if isinstance(map_id, int) else None
        if not grid:
            return None, None
        there = scenedata.actors_before(steps, index)
        if actor is not None and tile is not None:
            there[actor] = tile
        facing = scenedata.facing_before(steps, index)
        specials = window.tables['specials']
        units = [{'x': x, 'y': y,
                  'label': self.actor_name(window, a)[:2],
                  'picture': window.looks.on_map(window.tables, 0, a,
                                                 facing.get(a, 0))
                  if a > 1 and a in specials.ids() else None}
                 for a, (x, y) in there.items()]
        selected = list(there).index(actor) if actor in there else -1
        view = MapView(map_picture(self.workspace, map_id), grid, units,
                       [], selected).animate(
            map_motion(self.workspace, map_id))
        x, y = tile or there.get(actor, (8, 8))
        return view, view.spot(x, y)

    def map_of(self, window, key, steps, column):
        """Who stands where at the selected step; a click moves them."""
        tr = window.tr_
        step = steps[self.step]
        view, spot = self.map_view(window, key, steps, self.step,
                                   actor=step['actor'])
        if view is None:
            column.addWidget(_note(tr('scene_no_map')))
            return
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
        QTimer.singleShot(30, area, lambda: area.ensureVisible(
            int(spot.x()), int(spot.y()), 200, 100))


class CommandContext(Context):
    """What the command form has to choose from for a step of a new scene."""

    offered = [m for m in commands.COMMANDS if m != 'message']

    def __init__(self, page, window, key, new):
        self.scenes, self.window, self.key = page, window, key
        self.new = new
        self.steps = page.steps(key)
        self.n = page.step
        self.was = page.text_of(key)
        self.lines = scenedata.lines_of(self.steps)[0]
        self.character = next(
            (a for s in reversed(self.steps[:self.n + 1])
             for a in page.actors_of(scenedata.line_of(s))
             if a not in (0, 255)), MARCHE)
        self.made = None

    def labels(self):
        """Those written by hand: a branch's own are not to jump to."""
        found = (scriptasm.DEFINE.match(scenedata.line_of(s))
                 for s in self.steps)
        return [m.group(1) for m in found if m]

    def messages(self):
        return []

    def map_view(self, tile, actor):
        return self.scenes.map_view(self.window, self.key, self.steps, self.n,
                                    tile, actor)

    def apply(self, line, dialog):
        """Put `line` in the scene; the reason when it cannot be."""
        page, tr = self.scenes, self.window.tr_
        if page.text_of(self.key) != self.was:
            return tr('script_changed')
        step = {'op': 'other', 'line': line}
        at = self.n
        if self.new:
            at = scenedata.block(self.steps, at).stop if self.steps else 0
        else:
            side = self.steps[at].get('side')
            if side:
                if not scenedata.branchable(line):
                    return tr('not_in_branch')
                step['side'] = side
        new = self.steps[:at] + [step] + self.steps[at + (not self.new):]
        before, page.step = page.step, at
        why = page.put_steps(self.window, self.key, new)
        if why:
            page.step = before
        return why
