"""The "Scenes in the game" page: the shipped cutscene scripts, to read.

It asks of the window what pages.py's pages ask and changes nothing; a line of
dialogue is edited on the Dialogue page, which a button opens."""
import os
import struct

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QLabel, QListWidget, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from ffta.battle import battles
from ffta.scene import cutscenes, scriptasm
from ffta.strings import dialogue, dlgarc
from ffta.strings.messages import entry_slots
from ffta.ui.mapview import MapView, map_motion, map_picture
from ffta.ui.pages import _heading, _note, split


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


class GameScenes:
    name = 'game_scenes'
    columns = ['script']
    restorable = False
    error = ''

    def __init__(self, workspace, shipped, quests):
        self.workspace = workspace
        self.shipped, self.quests = shipped, quests
        self.original, self.rows = {}, set()
        self.lines_of, self.steps_shown = {}, {}
        self.stamp = None
        self.parsed = False

    # ---- reading ------------------------------------------------------------
    def _stamp(self):
        try:
            s = os.stat(self.workspace.at('scripts.txt'))
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def _load(self):
        """Read scripts.txt when the page is first asked for it."""
        if self.parsed:
            return
        self.parsed, self.stamp = True, self._stamp()
        self.lines_of = {}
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
        self.shared = rom[cutscenes.events_base(rom) - cutscenes.B
                          + cutscenes.SHARED_EVENT * 4 + 2]
        self.message_key = message_keys(rom)
        self.address = address
        path = self.workspace.at('scripts.txt')
        key = None
        if self.stamp is not None:
            with open(path, encoding='utf-8-sig') as f:
                for line in f:
                    line = line.strip()
                    head = scriptasm.HEAD.match(line)
                    if head:
                        key = '%s:%s' % head.group(1, 2)
                        self.lines_of[key] = []
                    elif key and line and not line.startswith('#'):
                        self.lines_of[key].append(
                            scriptasm.OFFSET.sub('', line))
        # event -> the map of the battle it opens
        entries = battles.read_tsv(
            self.workspace.at('battles/entries.tsv'))
        self.battle = {}            # event -> encounter
        for entry in entries:
            if int(entry['encounter']):
                self.battle.setdefault(int(entry['event']),
                                       int(entry['encounter']))

    def reload_if_changed(self):
        if not self.parsed or self._stamp() == self.stamp:
            return False
        self.parsed = False
        self._load()
        return True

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

    def message(self, key, line):
        """(Dialogue key, speaker) of a `message` line, else None."""
        words = line.split()
        if words[0] != 'message':
            return None
        n, speaker = _number(words[1]), _number(words[2])
        group = int(key.split(':')[0])
        bank, index = cutscenes.resolve_message(
            None, self.banks.get(group, 0), self.shared, n)
        return self.message_key(bank, index), speaker

    def text(self, window, line_key):
        """A line of dialogue as it is now, without its closing codes."""
        lines = window.tables['dialogue']
        if line_key not in lines.original:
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
        return False

    def modified(self, i):
        return False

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
        return line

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

    # ---- the form -----------------------------------------------------------
    def form(self, window, key):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(tr('game_scene', key)))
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
        shown = QListWidget()
        for line in lines:
            if line.startswith('@'):
                shown.addItem(line)
            else:
                shown.addItem(self.describe(window, key, line))
            if not self.message(key, line):
                shown.item(shown.count() - 1).setForeground(QColor('#808080'))
        shown.setMinimumHeight(160)
        window.editors['steps'] = shown
        column.addWidget(shown, 3)

        below = QWidget()
        under = QVBoxLayout(below)
        under.setContentsMargins(0, 0, 0, 0)
        column.addWidget(below, 4)

        def pick(n):
            self.steps_shown[key] = n
            while under.count():
                old = under.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            if n >= 0:
                self.detail(window, key, n, under)

        shown.currentRowChanged.connect(pick)
        start = self.steps_shown.get(key)
        if start is None:           # the first thing said
            start = next((n for n, x in enumerate(lines)
                          if x.startswith('message ')), 0)
        shown.setCurrentRow(min(start, len(lines) - 1))
        QTimer.singleShot(0, shown, lambda: shown.scrollToItem(
            shown.currentItem(), QListWidget.PositionAtCenter)
            if shown.currentItem() else None)
        column.addWidget(_note(tr('game_scene_help')))
        return page

    def detail(self, window, key, n, column):
        """What line `n` says, and who stands where by then."""
        tr = window.tr_
        found = self.message(key, self.lines_of[key][n])
        if found:
            text = self.text(window, found[0])
            if text is not None:
                box = QPlainTextEdit(text)
                box.setReadOnly(True)
                box.setFixedHeight(80)
                window.editors['said'] = box
                column.addWidget(box)
                button = QPushButton(tr('edit_line', found[0]))

                def go():
                    window.search.clear()
                    window.show_table('dialogue', found[0])

                button.clicked.connect(lambda *_: QTimer.singleShot(0, go))
                window.editors['edit_line'] = button
                column.addWidget(button, 0, Qt.AlignLeft)
        map_id, there, facing = self.scene_at(key, n)
        grid = self.quests.game.terrain(map_id) if map_id else None
        if not grid:
            note = _note(tr('game_scene_no_map'))
            column.addWidget(note)
            column.addStretch()
            return
        specials = window.tables['specials']
        units = [{'x': x, 'y': y, 'label': self.actor_name(window, a)[:2],
                  'picture': window.looks.on_map(window.tables, 0, a,
                                                 facing.get(a, 0))
                  if a > 1 and a in specials.ids() else None}
                 for a, (x, y) in there.items() if x < 16 and y < 16]
        speaker = found[1] if found else None
        placed = [a for a, (x, y) in there.items() if x < 16 and y < 16]
        selected = placed.index(speaker) if speaker in placed else -1
        view = MapView(map_picture(self.workspace, map_id), grid, units,
                       [], selected).animate(
            map_motion(self.workspace, map_id))
        window.editors['map_view'] = view
        area = QScrollArea()
        area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        area.setMinimumHeight(220)
        area.setWidget(view)
        area.setAlignment(Qt.AlignCenter)
        column.addWidget(area, 1)
        centre = there.get(speaker) or next(iter(there.values()), (8, 8))
        spot = view.spot(min(centre[0], 15), min(centre[1], 15))
        QTimer.singleShot(30, area, lambda: area.ensureVisible(
            int(spot.x()), int(spot.y()), 200, 100))
