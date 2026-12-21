"""The "Scenes in the game" page: the shipped cutscene scripts, edited in the
workspace's scripts.txt.

It asks of the window what pages.py's pages ask.  A script line is changed or
added in a form (commands.py), and moved or removed in the list.  A `message`
line chooses its text, which is written on the Dialogue page; a new message of
the scene's bank starts with a placeholder.  Each change is one undo step."""
import os
import struct

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QIcon, QUndoCommand
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView,
                               QPushButton, QScrollArea, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ffta.battle import battles
from ffta.scene import cutscenes, newscene, scriptasm
from ffta.strings import dialogue, dlgarc
from ffta.strings.messages import entry_slots
from ffta.ui import commands
from ffta.ui.mapview import MapView, map_motion, map_picture
from ffta.ui.pages import _heading, _note, split

MARCHE = 2
# the window's editors that belong to the selected line
EDITORS = ('edit_line', 'map_view')


def _number(word):
    return int(word, 0)


def _tile(word):
    x, y = word.split('/')
    return int(x), int(y)


def message_keys(rom):
    """A function (bank, index) -> the Dialogue page's key for that message.
    Messages of a bank that share their bytes are listed there once."""
    base = dlgarc.archive_base(rom)
    tops = dlgarc.bank_offsets(rom, base)
    banks = {}

    def key(bank, index):
        if bank not in banks:
            first, same = {}, {}
            if bank < len(tops):
                for k, off in entry_slots(rom, base + tops[bank]):
                    same[k] = first.setdefault(off, k)
            banks[bank] = same
        return 'story %d:%d' % (bank, banks[bank].get(index, index))
    return key


def read_document(path):
    """scripts.txt -> (lines before the first header, {key: (header, lines)}),
    key being 'group:script'."""
    before, blocks, key = [], {}, None
    with open(path, encoding='utf-8-sig') as f:
        for line in f.read().split('\n'):
            head = scriptasm.HEAD.match(line.strip())
            if head:
                key = '%s:%s' % head.group(1, 2)
                blocks[key] = (line, [])
            elif key:
                blocks[key][1].append(line)
            else:
                before.append(line)
    return before, blocks


def script_lines(block):
    """The instructions and labels of a block, without offsets or comments."""
    out = []
    for line in block:
        line = line.strip()
        if line and not line.startswith('#'):
            out.append(scriptasm.OFFSET.sub('', line))
    return out


class Change(QUndoCommand):
    """A script before and after, with the line of dialogue that goes with it
    (`text` None: an added line taken away again)."""

    def __init__(self, window, key, script, line=None, text=None):
        super().__init__('game_scenes %s' % key)
        self.window, self.key, self.line = window, key, line
        scenes, lines = window.tables['game_scenes'], window.tables['dialogue']
        self.old = (scenes.get(key),
                    lines.get(line) if line and lines.has(line) else None)
        self.new = (script, text)

    def put(self, state):
        script, text = state
        scenes = self.window.tables['game_scenes']
        if self.line:
            self.window.tables['dialogue'].put(self.line, text)
        scenes.set(self.key, 'script', script)
        self.window.after_edit(scenes, self.key)

    def redo(self):
        self.put(self.new)

    def undo(self):
        self.put(self.old)


class GameScenes:
    name = 'game_scenes'
    columns = ['script']
    error = ''

    def __init__(self, workspace, shipped, quests):
        self.workspace = workspace
        self.shipped, self.quests = shipped, quests
        self.path = workspace.at('scripts.txt')
        self.original, self.rows = {}, set()
        self.lines_of, self.steps_shown = {}, {}
        self.before, self.blocks, self.shipped_blocks = [], {}, {}
        self.stamp = None
        self.parsed = False

    # ---- reading ------------------------------------------------------------
    def _stamp(self):
        try:
            s = os.stat(self.path)
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def _load(self):
        """Read scripts.txt when the page is first asked for it."""
        if self.parsed:
            return
        self.parsed = True
        rom = self.workspace.rom
        base = cutscenes.archive_base(rom)
        gs = cutscenes.groups(rom, base)
        counts = [struct.unpack_from('<I', rom, g - cutscenes.B)[0] // 4
                  for g in gs]
        events = cutscenes.events(rom, n_groups=len(gs), counts=counts)
        address = {(g, k): a for g, k, a in cutscenes.slots(rom, base)}
        self.events = {}            # address -> event numbers
        for e in events:
            self.events.setdefault(address[e['group'], e['script']],
                                   []).append(e['event'])
        self.banks = cutscenes.bank_of_group(rom, events)
        self.shared_bank = rom[cutscenes.events_base(rom) - cutscenes.B
                          + cutscenes.SHARED_EVENT * 4 + 2]
        self.message_key = message_keys(rom)
        self.address = address
        self.lens = scriptasm.lengths(rom)
        original = os.path.join(self.workspace.original, 'scripts.txt')
        self.shipped_blocks = read_document(original)[1]
        self.original = {k: {'script': '\n'.join(script_lines(b))}
                         for k, (_, b) in self.shipped_blocks.items()}
        self._read()
        # event -> the map of the battle it opens
        entries = battles.read_tsv(
            self.workspace.at('battles/entries.tsv'))
        self.battle = {}            # event -> encounter
        for entry in entries:
            if int(entry['encounter']):
                self.battle.setdefault(int(entry['event']),
                                       int(entry['encounter']))

    def _read(self):
        self.stamp = self._stamp()
        if self.stamp is None:          # a deleted file means "no change"
            self.before, self.blocks = [], {}
            source = self.shipped_blocks
        else:
            self.before, self.blocks = read_document(self.path)
            source = self.blocks
        self.lines_of = {k: script_lines(b) for k, (_, b) in source.items()}
        self.rows = {k for k in self.lines_of if self.changed(k)}

    def reload_if_changed(self):
        if not self.parsed or self._stamp() == self.stamp:
            return False
        self._read()
        return True

    # ---- writing ------------------------------------------------------------
    def check(self, column, text):
        try:
            data = scriptasm.loads(text, self.lens)
        except (scriptasm.AsmError, ValueError) as e:
            raise ValueError(e)
        if len(data) > 0x7FFF:
            raise ValueError('the script is too long')
        return text

    def set(self, i, column, text):
        self.reload_if_changed()
        if text == self.get(i):
            return
        if i not in self.blocks:
            raise ValueError('%s is not in scripts.txt' % i)
        if text == self.original.get(i, {}).get('script'):
            self.blocks[i] = self.shipped_blocks[i]     # its bytes as they were
        else:
            self.check(column, text)
            self.blocks[i] = (self.blocks[i][0], text.split('\n') + [''])
        out = list(self.before)
        for head, body in self.blocks.values():
            out += [head] + body
        temp = self.path + '.tmp'
        with open(temp, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(out).rstrip('\n') + '\n')
        os.replace(temp, self.path)
        self.lines_of[i] = script_lines(self.blocks[i][1])
        self.rows.discard(i)
        if self.changed(i):
            self.rows.add(i)
        self.stamp = self._stamp()

    # ---- what one script is about ------------------------------------------
    def events_of(self, key):
        group, script = map(int, key.split(':'))
        return self.events.get(self.address.get((group, script)), [])

    def battle_of(self, key):
        """The encounter the script's event fights, or None."""
        for event in self.events_of(key):
            if event in self.battle:
                return self.battle[event]
        return None

    def map_of_word(self, key, word):
        """The map id `setmap` names: `scene` is the battle's own."""
        if word != 'scene':
            return _number(word) or None
        e = self.battle_of(key)
        record = None if e is None else self.shipped.encounters.row(e)
        return int(record['map']) if record else None

    def maps(self, key):
        out = []
        for line in self.lines_of[key]:
            words = line.split()
            if words[0] == 'setmap':
                m = self.map_of_word(key, words[1])
                if m and m not in out:
                    out.append(m)
        return out

    def on_map(self, map_id):
        """The scripts that are played on map `map_id`."""
        self.reload_if_changed()
        return [k for k in self.ids() if map_id in self.maps(k)]

    def message(self, key, line):
        """(Dialogue key, speaker) of a `message` line, else None."""
        words = line.split()
        if words[0] != 'message':
            return None
        n, speaker = _number(words[1]), _number(words[2])
        group = int(key.split(':')[0])
        bank, index = cutscenes.resolve_message(
            None, self.banks.get(group, 0), self.shared_bank, n)
        return self.message_key(bank, index), speaker

    def text(self, window, line_key):
        """A line of dialogue as it is now, without its closing codes."""
        lines = window.tables['dialogue']
        if not lines.has(line_key):
            return None
        return split(lines.get(line_key))[0]

    def messages(self, window, key):
        """The texts the script says, in its order."""
        out = []
        for line in self.lines_of[key]:
            found = self.message(key, line)
            if found:
                text = self.text(window, found[0])
                if text:
                    out.append(text.replace('\n', ' '))
        return out

    def place_name(self, map_id):
        return self.quests.game.map_places.get(map_id, '')

    # ---- what data.Table answers --------------------------------------------
    def ids(self):
        self._load()
        return list(self.lines_of)

    def get(self, i, column='script'):
        return '\n'.join(self.lines_of[i])

    def changed(self, i, column='script'):
        return self.get(i) != self.original.get(i, {}).get('script')

    def modified(self, i):
        return self.changed(i)

    def added(self, i):
        return False

    def label(self, i):
        said = self.messages(self.window, i)
        maps = self.maps(i)
        about = said[0][:44] if said else self.tr_('scene_silent')
        if maps:
            about = '%s %d · %s' % (self.tr_('map').lower(), maps[0], about)
        return '%s  %s' % (i, about)

    def searched(self, i):
        maps = self.maps(i)
        return ' '.join([i] + ['%d %s' % (m, self.place_name(m)) for m in maps]
                        + self.messages(self.window, i))

    def icon(self, i):
        return QIcon()

    # ---- words --------------------------------------------------------------
    def actor_name(self, window, i):
        specials = window.tables['specials']
        if i > 1 and i in specials.ids():
            return specials.get(i, 'name')
        return window.tr_('actor_n', i)

    def describe(self, window, key, line):
        tr = window.tr_
        words = line.split()
        op = words[0]
        who = lambda n: self.actor_name(window, _number(words[n]))
        if op == 'message':
            found, speaker = self.message(key, line)
            text = self.text(window, found)
            return '%s: “%s”' % (self.actor_name(window, speaker),
                                 found if text is None
                                 else text.replace('\n', ' '))
        if op in ('place', 'place5'):
            return tr('line_place', who(1), *_tile(words[2]))
        if op == 'walk_to':
            return tr('line_walk', who(1), _number(words[2]),
                      _number(words[3]))
        if op == 'remove_actor':
            return tr('line_remove', who(1)) if words[1] != '0' \
                else tr('line_remove_all')
        if op == 'lookat':
            return tr('line_look', who(1), who(2))
        if op == 'camera_on':
            return tr('line_camera', who(1))
        if op == 'wait':
            return tr('line_wait', _number(words[1]))
        if op == 'bgm':
            return tr('line_music', words[1])
        if op == 'setmap':
            m = self.map_of_word(key, words[1])
            return tr('line_map', '%d · %s' % (m, self.place_name(m))
                      if m else tr('battle_map'))
        command = commands.split_line(line)[0]
        if command is None or command == commands.LABEL:
            return line
        return '%s  —  %s' % (commands.title(command, window.language)
                              .rsplit('  (', 1)[0], line)

    def scene_at(self, key, index):
        """(map id, {actor: (x, y)}, {actor: facing}) after line `index`, in
        the file's order: jumps and child scripts are not followed."""
        lines = self.lines_of[key]
        map_id, there, facing = None, {}, {}
        for line in lines[:index + 1]:
            words = line.split()
            op = words[0]
            if op == 'setmap':
                map_id, there = self.map_of_word(key, words[1]), {}
                facing = {}
            elif op in ('place', 'place5'):
                there[_number(words[1])] = _tile(words[2])
                facing[_number(words[1])] = _number(words[3])
            elif op in ('walk_to', 'teleport'):
                actor = _number(words[1])
                if actor in there and 'keep' not in words[2:4]:
                    there[actor] = _number(words[2]), _number(words[3])
                if op == 'walk_to':
                    facing[actor] = _number(words[4])
            elif op == 'walk_by':       # turns the actor; where to is not followed
                facing[_number(words[1])] = _number(words[4])
            elif op in ('facing', 'set_facing'):
                facing[_number(words[1])] = _number(words[2])
            elif op == 'remove_actor':
                actor = _number(words[1])
                if actor:
                    there.pop(actor, None)
                else:
                    there.clear()
        if map_id is None:          # before the script's own setmap
            maps = self.maps(key)
            map_id = maps[0] if maps else None
        return map_id, there, facing

    # ---- changes ------------------------------------------------------------
    def store(self, window, key, lines, widget=None, field='line', line=None,
              text=None):
        """Put `lines` in place of the script's, with line of dialogue `line`
        set to `text`; a script that does not assemble is refused."""
        script = '\n'.join(lines)
        said = window.tables['dialogue']
        try:
            if script != self.get(key):
                self.check('script', script)
                for one in set(lines) - set(self.lines_of[key]):
                    found = self.message(key, one)
                    if found and found[0] != line and not said.has(found[0]):
                        raise ValueError(window.tr_('no_message', found[0]))
            elif line is None or said.has(line) and said.get(line) == text:
                return
            window.undo.push(Change(window, key, script, line, text))
        except (ValueError, IndexError, OSError) as e:
            window.statusBar().showMessage(
                window.tr_('bad_value', window.tr_(field), e))
            if widget is not None:
                widget.setStyleSheet('background: #ffd0d0; color: black')
            return str(e)

    def new_message(self, window, key):
        """(number, Dialogue key) for a message added to the scene's bank, or
        None when its bank takes no more."""
        bank = self.banks.get(int(key.split(':')[0]))
        rom = self.workspace.rom
        count = None if bank is None else dialogue.slot_count(rom, bank)
        if count is None:
            return None
        # several bank numbers may be one bank: what was added to any counts
        tops = dlgarc.bank_offsets(rom, dlgarc.archive_base(rom))
        for k in window.tables['dialogue'].ids():
            kind, rest = k.split(' ')
            other, index = map(int, rest.split(':'))
            if kind == 'story' and tops[other] == tops[bank]:
                count = max(count, index + 1)
        if count >= 0xF0:
            return None
        return count, 'story %d:%d' % (bank, count)

    def actors_of(self, line):
        """The characters a line names."""
        command, words = commands.split_line(line)
        if command is None or command == commands.LABEL:
            return []
        return [_number(w)
                for w, (_, kind) in zip(words, commands.COMMANDS[command][3])
                if kind == 'actor']

    def character(self, key, n):
        """Who line `n`, or the last line before it, is about."""
        for line in reversed(self.lines_of[key][:n + 1]):
            for actor in self.actors_of(line):
                if actor not in (0, 255):
                    return actor
        return MARCHE

    def open_form(self, window, key, n, new=False):
        """The form of line `n`, or of a line to go below it."""
        context = Context(self, window, key, n, new)
        line = None if new else self.lines_of[key][n]
        dialog = commands.CommandDialog(
            window, context, line, context.apply,
            window.tr_('new_step' if new else 'edit_step', key))
        dialog.finished.connect(dialog.deleteLater)
        window.editors['dialog'] = dialog
        dialog.open()

    def move(self, window, key, at, by):
        lines = list(self.lines_of[key])
        lines[at], lines[at + by] = lines[at + by], lines[at]
        self.steps_shown[key] = at + by
        self.store(window, key, lines)

    def drop(self, window, key, at):
        lines = list(self.lines_of[key])
        del lines[at]
        self.steps_shown[key] = max(0, at - 1)
        self.store(window, key, lines)

    # ---- the form -----------------------------------------------------------
    def form(self, window, key):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(tr('game_scene', key) + (
            '   ● ' + tr('modified') if self.changed(key) else '')))
        about = []
        maps = self.maps(key)
        if maps:
            about.append(tr('scene_maps', ', '.join(
                '%d · %s' % (m, self.place_name(m)) for m in maps)))
        events = self.events_of(key)
        if events:
            about.append(tr('scene_events', ', '.join(map(str, events))))
        e = self.battle_of(key)
        if e is not None and self.shipped.called.get(e):
            about.append(tr('scene_battle', ', '.join(self.shipped.called[e])))
        column.addWidget(_note('\n'.join(about) or tr('scene_no_event')))

        if events:
            watch = QPushButton(tr('preview_scene'))
            watch.setToolTip(tr('preview_help'))
            watch.clicked.connect(
                lambda *_: QTimer.singleShot(
                    0, lambda: window.watch(events[0])))
            window.editors['preview'] = watch
            column.addWidget(watch, 0, Qt.AlignLeft)

        lines = self.lines_of[key]
        shown = QTableWidget(len(lines), 2)
        shown.horizontalHeader().hide()
        shown.verticalHeader().hide()
        shown.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        shown.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeToContents)
        shown.setSelectionBehavior(QAbstractItemView.SelectRows)
        shown.setSelectionMode(QAbstractItemView.SingleSelection)
        shown.setEditTriggers(QAbstractItemView.NoEditTriggers)
        shown.setWordWrap(False)

        def edit(n):
            shown.selectRow(n)
            self.open_form(window, key, n)

        for n, line in enumerate(lines):
            label = line if line.startswith('@') \
                else self.describe(window, key, line)
            item = QTableWidgetItem(label)
            item.setToolTip(line)
            if not self.message(key, line):
                item.setForeground(QColor('#808080'))
            shown.setItem(n, 0, item)
            button = QPushButton(tr('edit_step_button'))
            button.setEnabled(commands.split_line(line)[0] is not None)
            button.clicked.connect(lambda *_, n=n: edit(n))
            shown.setCellWidget(n, 1, button)
        shown.cellDoubleClicked.connect(
            lambda n, _: shown.cellWidget(n, 1).isEnabled() and edit(n))
        shown.setMinimumHeight(220)
        window.editors['steps'] = shown
        column.addWidget(shown, 3)

        buttons = {}
        row = QHBoxLayout()
        for label, call in (
                ('add_step',
                 lambda n: self.open_form(window, key, n, True)),
                ('step_up', lambda n: self.move(window, key, n, -1)),
                ('step_down', lambda n: self.move(window, key, n, 1)),
                ('step_drop', lambda n: self.drop(window, key, n))):
            button = QPushButton(tr(label))
            button.clicked.connect(
                lambda *_, call=call: call(shown.currentRow()))
            window.editors[label] = buttons[label] = button
            row.addWidget(button)
        row.addStretch()
        column.addLayout(row)

        below = QWidget()
        under = QVBoxLayout(below)
        under.setContentsMargins(0, 0, 0, 0)
        column.addWidget(below, 4)

        def pick(n):
            self.steps_shown[key] = n
            buttons['step_up'].setEnabled(n > 0)
            buttons['step_down'].setEnabled(0 <= n < len(lines) - 1)
            buttons['step_drop'].setEnabled(n >= 0)
            for name in EDITORS:        # of the line shown before
                window.editors.pop(name, None)
            while under.count():
                old = under.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            if n >= 0:
                self.detail(window, key, n, under)

        shown.currentCellChanged.connect(lambda n, *_: pick(n))
        start = self.steps_shown.get(key)
        if start is None:           # the first thing said
            start = next((n for n, x in enumerate(lines)
                          if x.startswith('message ')), 0)
        if lines:
            shown.selectRow(min(start, len(lines) - 1))
        QTimer.singleShot(0, shown, lambda: shown.scrollToItem(
            shown.currentItem(), QAbstractItemView.PositionAtCenter)
            if shown.currentItem() else None)
        column.addWidget(_note(tr('game_scene_help')))
        return page

    def map_view(self, window, key, n, tile=None, actor=None):
        """The map as it is after line `n`, with `actor` on `tile` if given;
        (None, None) when there is no map."""
        map_id, there, facing = self.scene_at(key, n)
        grid = self.quests.game.terrain(map_id) if map_id else None
        if not grid:
            return None, None
        if actor is not None and tile is not None:
            there[actor] = tile
        specials = window.tables['specials']
        placed = [a for a, (x, y) in there.items() if x < 16 and y < 16]
        units = [{'x': there[a][0], 'y': there[a][1],
                  'label': self.actor_name(window, a)[:2],
                  'picture': window.looks.on_map(window.tables, 0, a,
                                                 facing.get(a, 0))
                  if a > 1 and a in specials.ids() else None}
                 for a in placed]
        selected = placed.index(actor) if actor in placed else -1
        view = MapView(map_picture(self.workspace, map_id), grid, units,
                       [], selected).animate(
            map_motion(self.workspace, map_id))
        centre = tile or there.get(actor) or next(iter(there.values()), (8, 8))
        return view, view.spot(min(centre[0], 15), min(centre[1], 15))

    def detail(self, window, key, n, column):
        """What line `n` says, if it says anything, and who stands where by
        then."""
        tr = window.tr_
        line = self.lines_of[key][n]
        found = self.message(key, line)
        if found and window.tables['dialogue'].has(found[0]):
            button = QPushButton(tr('edit_line', found[0]))
            button.clicked.connect(lambda *_: QTimer.singleShot(
                0, lambda: self.open_text(window, found[0])))
            window.editors['edit_line'] = button
            column.addWidget(button, 0, Qt.AlignLeft)
        view, spot = self.map_view(window, key, n,
                                   actor=found[1] if found else None)
        if view is None:
            column.addWidget(_note(tr('game_scene_no_map')))
            column.addStretch()
            return
        window.editors['map_view'] = view
        area = QScrollArea()
        area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        area.setMinimumHeight(260)
        area.setWidget(view)
        area.setAlignment(Qt.AlignCenter)
        column.addWidget(area, 1)
        QTimer.singleShot(30, area, lambda: area.ensureVisible(
            int(spot.x()), int(spot.y()), 200, 100))

    def open_text(self, window, line_key):
        window.search.clear()
        window.show_table('dialogue', line_key)


class Context:
    """What the form of one script line has to choose from (commands.py)."""

    offered = list(commands.COMMANDS)

    def __init__(self, scenes, window, key, n, new):
        self.scenes, self.window, self.key = scenes, window, key
        self.n, self.new = n, new
        self.lines = list(scenes.lines_of[key])
        self.character = scenes.character(key, n)
        self.made = None            # (number, Dialogue key) of a new message

    def actors(self, current):
        """Those of this scene first, then every special unit."""
        tr = self.window.tr_
        specials = self.window.tables['specials']

        def name(i):
            if i == 0:
                return tr('actor_all')
            if i == 255:
                return tr('actor_marked')
            return '%d · %s' % (i, self.scenes.actor_name(self.window, i))

        here = []
        for line in self.lines:
            here += [a for a in self.scenes.actors_of(line)
                     if a not in here and a not in (0, 255)]
        here.sort()
        out = [(i, name(i) + '  ★') for i in here]
        out += [(i, name(i)) for i in specials.ids()
                if i >= MARCHE and i != 255 and i not in here]
        out += [(0, name(0)), (255, name(255))]
        if current not in [i for i, _ in out]:
            out.insert(0, (current, name(current)))
        return out

    def labels(self):
        found = (scriptasm.DEFINE.match(line) for line in self.lines)
        return [m.group(1) for m in found if m]

    def songs(self):
        folder = self.scenes.workspace.at('music')
        if not os.path.isdir(folder):
            return []
        return sorted(int(f[:-4]) for f in os.listdir(folder)
                      if f.endswith('.mid') and f[:-4].isdigit())

    def maps(self):
        names = self.scenes.quests.game.map_places
        return [('scene', self.window.tr_('battle_map'))] + [
            (str(i), '%d · %s' % (i, names.get(i, '')))
            for i in range(1, 163)]

    def messages(self):
        """(number, text) of what a `message` line of this script can say."""
        out = []
        for n in range(0x100):
            found = self.scenes.message(self.key, 'message %d 0 0' % n)[0]
            text = self.scenes.text(self.window, found)
            if text is not None:
                out.append((n, text))
        return out

    def new_message(self):
        found = self.scenes.new_message(self.window, self.key)
        if found is None:
            return None
        self.made = found
        return found[0], self.window.tr_('new_line')

    def map_view(self, tile, actor):
        return self.scenes.map_view(self.window, self.key, self.n, tile,
                                    actor)

    def open_text(self, number):
        found = self.scenes.message(self.key, 'message %d 0 0' % number)[0]
        QTimer.singleShot(
            0, lambda: self.scenes.open_text(self.window, found))

    def apply(self, line, dialog):
        """Put `line` in the script; the reason when it cannot be."""
        tr, scenes = self.window.tr_, self.scenes
        if scenes.lines_of[self.key] != self.lines:
            return tr('script_changed')
        at = self.n + 1 if self.new else self.n
        out = self.lines[:at] + [line] + self.lines[at + (not self.new):]
        said = text = None
        words = line.split()
        if self.made and words[0] == 'message' \
                and _number(words[1]) == self.made[0]:
            said, text = self.made[1], tr('new_line') + newscene.END
        before, scenes.steps_shown[self.key] = \
            scenes.steps_shown.get(self.key), at
        why = scenes.store(self.window, self.key, out, line=said, text=text)
        if why:
            scenes.steps_shown[self.key] = before
        return why
