"""The window.  It edits a workspace's spreadsheets (ffta/ui/data.py) and uses
ffta.workspace for everything else."""
import contextlib
import io
import os
import re
import subprocess
import sys

from PySide6.QtCore import QSettings, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QIcon,
                           QKeySequence, QPixmap, QUndoCommand, QUndoStack)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit,
    QProgressDialog, QPushButton, QScrollArea, QSplitter, QTabBar, QTabWidget,
    QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ffta import __version__, modfile, workspace
from ffta.battle import actors
from ffta.core.rompath import default_rom
from ffta.gamedata import items as items_module
from ffta.gamedata import names, stats
from ffta.gamedata.abilities import effect_label, read_effects
from ffta.gamedata.jobs import ITEM_TYPES, RACES, race_label
from ffta.scene import newscene, preview
from ffta.ui import player
from ffta.ui import stageplayer
from ffta.ui.art import ZOOM, Animations, item_icons, zoomed
from ffta.ui.aipage import AiPage
from ffta.ui.battlenumberspage import BattleNumbersPage
from ffta.ui.data import FILES, GROWS, Table, name_texts, users
from ffta.ui.i18n import words
from ffta.ui.jobview import Looks
from ffta.ui.lawdata import SECTIONS as LAWS
from ffta.ui.learnpage import LearnPage
from ffta.ui.lawspage import LawsPage
from ffta.ui.mapspage import MapsPage
from ffta.ui.mediadata import SECTIONS as MEDIA
from ffta.ui.mediapage import MediaPage
from ffta.ui.newform import NewForm
from ffta.ui.pages import Dialogue, People, Portraits
from ffta.ui.questpage import QuestPage
from ffta.ui.scenepage import ScenePage
from ffta.ui.battleunits import BattleUnits
from ffta.ui import bitlist
from ffta.ui.shippedpage import ShippedPage
from ffta.ui.tilesetpage import TilesetsPage
from ffta.ui.gamescenes import GameScenes
from ffta.ui.inputs import ComboBox
from ffta.ui.worlddata import FILES as WORLD_FILES
from ffta.ui.worldpage import WorldPage
from ffta.ui.worldmapview import WorldMapView

# the left menu: group -> entries; one not in PAGES is not built yet
MENU = (
    ('mission_group', ('missions', 'shipped')),   # battle_units: hidden for now
    ('story', ('game_scenes', 'dialogue')),
    ('characters', ('jobs', 'specials', 'people', 'portraits', 'sprites')),
    ('gear', ('abilities', 'learn', 'items', 'spells', 'combos',
              'thrown_items')),
    ('world', ('maps', 'tilesets', 'worldmap', 'worldart')),
    ('rules', tuple(LAWS) + ('ai', 'battle_numbers')),
    ('media', ('screens', 'songs')),
)
# menu entry -> its two tables: the game's records, and the ones added
PAIRS = {'missions': ('missions', 'quests'),
         'shipped': ('shipped', 'quests'),     # ours: the new pub battles
         'game_scenes': ('game_scenes', 'scenes')}
ENTRY = {'missions': 'missions', 'quests': 'missions', 'shipped': 'shipped',
         'game_scenes': 'game_scenes', 'scenes': 'game_scenes'}
LABELS = {'game_scenes': 'scenes_menu'}
# a field whose name means something else on another page
FIELD_LABELS = {('combos', 'power'): 'combo_power'}
# the pages whose list of the user's records can grow
ADDABLE = tuple(GROWS) + ('maps', 'tilesets', 'dialogue',
                          'sprites') + tuple(PAIRS)
# the lists of a page: the game's records, the ones added, the changed ones
ORIGIN, YOURS, CHANGED = range(3)
SHELVES = ('tab_origin', 'tab_yours', 'tab_changed')
_STATS = ['hp', 'mp', 'speed', 'attack', 'defence', 'power', 'resistance']
_RESIST = ['resist_' + e for e in items_module.ELEMENTS[1:]]
# table -> ((tab, fields), ...); every other column goes under "advanced"
TABS = {
    'jobs': (('stats', ['race'] + _STATS + ['grow_' + s for s in _STATS]
              + ['move', 'jump', 'evade', 'innate_element', 'status_resist']
              + _RESIST),
             ('abilities_tab', ['first_ability', 'last_ability']),
             ('looks', ['sprite', 'portrait'])),
    'abilities': (('combat', ['element', 'power', 'mp', 'ap', 'range',
                              'range_vertical', 'area', 'area_vertical',
                              'effect1', 'effect2', 'effect3', 'animation']),
                  ('flags_tab', ['flags'])),
    'items': (('general', ['type', 'slot', 'buy_price', 'sell_price',
                           'element', 'range']),
              ('stats', ['attack', 'defence', 'magic', 'resistance', 'speed',
                         'evade', 'move', 'jump']),
              ('properties_tab', ['property_1', 'property_2', 'property_3',
                                  'flags'])),
    'specials': (('general', ['name_id', 'job', 'start_job', 'second_job']),
                 ('looks', ['sprite', 'water_sprite', 'portrait'])),
    'missions': (('general', ['type', 'rank', 'pub', 'month', 'days_listed',
                              'days_limit']),
                 ('rewards', ['reward_item1', 'reward_item2'])),
    'combos': (('general', ['power', 'range', 'accuracy']),),
    'thrown_items': (('general', ['item%d' % n for n in
                                  range(1, stats.THROWN_ITEMS + 1)]),),
}
PAGES = tuple(FILES) + ('people', 'dialogue', 'portraits', 'quests',
                        'scenes', 'game_scenes', 'ai', 'worldmap', 'maps', 'tilesets', 'shipped',
                        'battle_units', 'learn', 'battle_numbers') + tuple(LAWS) + tuple(MEDIA)
MODIFIED = QColor('#b35c00')
MATCHES = 400               # dialogue lines a search lists at most
# a mission's `type` -> the mark it wears in the list
MISSION_MARKS = {0: '✉', 1: '⚑', 2: '⚔', 3: '★', 4: '∅', 5: '▶'}


class Edit(QUndoCommand):
    def __init__(self, window, table, i, column, value):
        super().__init__('%s %s %s' % (table.name, i, column))
        self.window, self.table, self.i = window, table, i
        self.column, self.new = column, value
        self.old = table.get(i, column)

    def redo(self):
        self.table.set(self.i, self.column, self.new)
        self.window.after_edit(self.table, self.i)

    def undo(self):
        self.table.set(self.i, self.column, self.old)
        self.window.after_edit(self.table, self.i)


class StoreRecord(QUndoCommand):
    """A record added (`row`) or removed (None)."""

    def __init__(self, window, table, i, row, was):
        super().__init__('%s %d' % (table.name, i))
        self.window, self.table, self.i = window, table, i
        self.old, self.new = table.rows.get(i), row
        self.was = was

    def put(self, row, shown):
        self.table.put(self.i, row)
        self.window.show_table(self.table.name, shown)

    def redo(self):
        self.put(self.new, self.was if self.new is None else self.i)

    def undo(self):
        self.put(self.old, self.was if self.old is None else self.i)


class StoreQuests(QUndoCommand):
    """The whole of new_battles.json before and after, and what to show."""

    def __init__(self, window, table, text, was, becomes):
        super().__init__(table.name)
        self.window, self.table = window, table
        self.old, self.new = table.text(), text
        self.was, self.becomes = was, becomes

    def redo(self):
        self.table.store(self.new)
        self.window.show_table(self.table.name, self.becomes)

    def undo(self):
        self.table.store(self.old)
        self.window.show_table(self.table.name, self.was)


class StoreScene(QUndoCommand):
    """One scene's file (None: none), and new_battles.json when its missions
    change with it, before and after."""

    def __init__(self, window, key, text, quests, was, becomes):
        super().__init__('scenes')
        self.window, self.key = window, key
        self.table = window.tables['scenes']
        missions = window.tables['quests']
        self.old, self.new = self.table.text_of(key), text
        self.quests = None if quests is None else (missions.text(), quests)
        self.was, self.becomes = was, becomes

    def put(self, which, shown):
        self.table.write(self.key, (self.old, self.new)[which])
        if self.quests:
            self.window.tables['quests'].store(self.quests[which])
        self.window.show_table('scenes', shown)

    def redo(self):
        self.put(1, self.becomes)

    def undo(self):
        self.put(0, self.was)


class StoreLine(QUndoCommand):
    """A line of dialogue added (`text`) or taken away (None)."""

    def __init__(self, window, key, text, was, becomes):
        super().__init__('dialogue %s' % key)
        self.window, self.key, self.was, self.becomes = window, key, was, becomes
        lines = window.tables['dialogue']
        self.old = lines.get(key) if lines.has(key) else None
        self.new = text

    def put(self, text, shown):
        self.window.tables['dialogue'].put(self.key, text)
        self.window.show_table('dialogue', shown)

    def redo(self):
        self.put(self.new, self.becomes)

    def undo(self):
        self.put(self.old, self.was)


class Job(QThread):
    """A slow call off the window's thread: done(result, error text)."""
    done = Signal(object, str)

    def __init__(self, call, parent):
        super().__init__(parent)
        self.call = call

    def run(self):
        output = io.StringIO()      # the tools print; a window has no console
        try:
            with contextlib.redirect_stdout(output):
                result = self.call()
        except (Exception, SystemExit) as e:
            self.done.emit(None, str(e) or type(e).__name__)
        else:
            self.done.emit(result, '')


class Window(QMainWindow):
    def __init__(self, settings=True):
        super().__init__()
        self.settings = QSettings('FFTA Editor', 'FFTA Editor') \
            if settings else None
        self.language = self.setting('language', 'vi')
        self.ws, self.tables, self.table, self.current = None, {}, None, None
        self.job = self.bar = None
        self.tab, self.editors = 0, {}
        self.open_groups, self.keep, self.line = set(), None, None
        self.shown = []
        self.yours, self.picked = False, {}     # which list, what was in it
        self.dialog = None
        self.world_map = None
        self.undo = QUndoStack(self)
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1280, screen.width() - 40),
                    min(900, screen.height() - 60))
        self.build()

    def setting(self, key, default=''):
        return self.settings.value(key, default) if self.settings else default

    def remember(self, key, value):
        if self.settings:
            self.settings.setValue(key, value)

    # ---- the frame ----------------------------------------------------------
    def build(self):
        """(Re)build every widget, so that a change of language is complete."""
        self.tr_ = tr = words(self.language)
        keep = (self.table.name if self.table else 'jobs'), self.current
        if self.bar:
            self.removeToolBar(self.bar)
            for a in self.actions_.values():
                a.setShortcut(QKeySequence())
            self.bar.deleteLater()

        self.bar = bar = QToolBar()
        self.addToolBar(bar)
        bar.setMovable(False)
        self.actions_ = {}

        def action(key, call, needs=True, shortcut=None):
            a = QAction(tr(key), bar)
            a.triggered.connect(lambda *_: call())
            a.setEnabled(not needs or self.ws is not None)
            if shortcut:
                a.setShortcut(shortcut)
            bar.addAction(a)
            self.actions_[key] = a

        action('new', self.new_workspace, needs=False)
        action('new_modded', self.new_from_modded, needs=False)
        action('open', self.choose_workspace, needs=False, shortcut='Ctrl+O')
        action('open_mod', self.open_mod, needs=False)
        action('save_mod', self.save_mod, shortcut='Ctrl+S')
        bar.addSeparator()
        action('check', self.check)
        action('play', self.play)
        action('export', self.export)
        action('export_files', self.choose_files)
        bar.addSeparator()
        action('undo', self.undo.undo, shortcut=QKeySequence.Undo)
        action('redo', self.undo.redo, shortcut=QKeySequence.Redo)
        bar.addSeparator()
        language = ComboBox()
        language.addItem('Tiếng Việt', 'vi')
        language.addItem('English', 'en')
        language.setCurrentIndex(language.findData(self.language))
        language.activated.connect(
            lambda *_: self.set_language(language.currentData()))
        bar.addWidget(language)

        self.menu = QTreeWidget()
        self.menu.setHeaderHidden(True)
        for group, entries in MENU:
            top = QTreeWidgetItem(self.menu, [tr(group)])
            top.setFlags(Qt.ItemIsEnabled)
            for key in entries:
                item = QTreeWidgetItem(top, [tr(LABELS.get(key, key))])
                if key in PAGES:
                    item.setData(0, Qt.UserRole, key)
                else:
                    item.setDisabled(True)
                    item.setToolTip(0, tr('later'))
        self.menu.expandAll()
        self.menu.currentItemChanged.connect(self.menu_picked)

        middle = QWidget()
        column = QVBoxLayout(middle)
        column.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit(placeholderText=tr('search'))
        self.search.textChanged.connect(self.filter)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self.row_picked)
        self.list.itemClicked.connect(self.heading_clicked)
        self.new_button = QPushButton(tr('new_record'))
        self.new_button.clicked.connect(lambda *_: self.new_clicked())
        self.tabs = QTabBar()
        self.tabs.setExpanding(True)
        for key in SHELVES:
            self.tabs.addTab(tr(key))
        self.tabs.currentChanged.connect(self.switch_tab)
        self.duplicate_button = QPushButton(tr('duplicate'))
        self.duplicate_button.clicked.connect(lambda *_: self.duplicate())
        buttons = QHBoxLayout()
        buttons.addWidget(self.new_button)
        buttons.addWidget(self.duplicate_button)
        column.addWidget(self.search)
        column.addLayout(buttons)
        column.addWidget(self.tabs)
        column.addWidget(self.list)
        self.grouping = QCheckBox(tr('group_race'))
        self.grouping.setChecked(self.setting('group_race') == 'yes')
        self.grouping.toggled.connect(self.group_jobs)
        column.addWidget(self.grouping)

        self.form = QScrollArea(widgetResizable=True)

        across = QSplitter()
        for widget in (self.menu, middle, self.form):
            across.addWidget(widget)
        across.setStretchFactor(2, 1)
        across.setSizes([190, 310, 600])

        self.problems = QListWidget()
        self.problems.setWordWrap(True)
        self.problems.itemDoubleClicked.connect(self.go_to)
        self.problems.setToolTip(tr('goto'))
        self.problems.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.problems.setContextMenuPolicy(Qt.ActionsContextMenu)
        copy = QAction(tr('copy'), self.problems)
        copy.setShortcut(QKeySequence.Copy)
        copy.setShortcutContext(Qt.WidgetShortcut)
        copy.triggered.connect(self.copy_problems)
        self.problems.addAction(copy)
        below = QWidget()
        column = QVBoxLayout(below)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(QLabel(tr('problems')))
        column.addWidget(self.problems)

        down = QSplitter(Qt.Vertical)
        down.addWidget(across)
        down.addWidget(below)
        down.setStretchFactor(0, 1)
        down.setSizes([560, 110])
        self.setCentralWidget(down)
        self.title()
        if self.ws:
            self.show_table(*keep)
        else:
            self.form.setWidget(QLabel(tr('no_workspace'),
                                       alignment=Qt.AlignCenter))

    def set_language(self, language):
        self.language = language
        self.remember('language', language)
        self.build()

    def title(self):
        name = ' — %s' % self.ws.mod.get('name', '') if self.ws else ''
        self.setWindowTitle('FFTA Editor ' + __version__ + name)

    # ---- the workspace ------------------------------------------------------
    def load(self, path):
        """Show the workspace at `path`; False (and why) if it is not one."""
        try:
            ws = workspace.Workspace(path)
            ws.convert()
            tables = {name: Table(ws, name) for name in FILES}
            tables.update(dialogue=Dialogue(ws), portraits=Portraits(ws),
                          quests=QuestPage(ws),
                          ai=AiPage(ws), worldmap=WorldPage(ws),
                          maps=MapsPage(ws), shipped=ShippedPage(ws),
                          people=People(ws), learn=LearnPage(ws),
                          battle_numbers=BattleNumbersPage(ws))
            tables['tilesets'] = TilesetsPage(ws, tables['maps'])
            tables['battle_units'] = BattleUnits(tables['shipped'])
            tables.update((s, MediaPage(ws, s)) for s in MEDIA)
            tables.update((s, LawsPage(ws, s)) for s in LAWS)
            tables['scenes'] = ScenePage(ws, tables['quests'])
            tables['game_scenes'] = GameScenes(ws, tables['shipped'],
                                               tables['quests'])
            for kind, strings in (('specials', 'characters'), ('jobs', 'units'),
                                  ('items', 'units'), ('abilities', 'ui')):
                tables[kind].text_of = {'name_id': name_texts(ws, strings)}
            tables['specials'].upto = lambda: max(tables['jobs'].ids())
            icons = item_icons(ws)
            animations = Animations(ws)
            looks = Looks(ws)
        except (Exception, SystemExit) as e:
            self.fail(str(e))
            return False
        self.close_world_map()
        self.ws, self.tables, self.table, self.current = ws, tables, None, None
        self.item_icons, self.animations = icons, animations
        self.looks = looks
        self.open_groups, self.line = set(), None
        self.yours, self.picked = False, {}
        self.shelf, self.entry = ORIGIN, None
        self.undo.clear()
        self.build()
        return True

    def choose_workspace(self):
        path = QFileDialog.getExistingDirectory(self, self.tr_('choose_folder'))
        if path:
            self.open_folder(path)

    def open_folder(self, path):
        """load(), a workspace of before converted first, which takes a while."""
        if os.path.isdir(os.path.join(path, '.ffta', 'original')):
            self.run(lambda: workspace.Workspace(path).convert(),
                     lambda _: self.load(path), 'converting')
        else:
            self.load(path)

    def rom_path(self):
        path = self.setting('rom') or default_rom()
        if not os.path.isfile(path):
            path = QFileDialog.getOpenFileName(
                self, self.tr_('choose_rom'), '', 'GBA (*.gba)')[0]
        if path:
            self.remember('rom', path)
        return path

    def _new_folder(self):
        path = QFileDialog.getExistingDirectory(self, self.tr_('choose_folder'))
        if path and os.listdir(path):
            self.fail(self.tr_('not_empty'))
            return ''
        return path

    def modded_path(self):
        """A modded image to build on; not remembered as the ROM."""
        return QFileDialog.getOpenFileName(
            self, self.tr_('choose_modded'), '', 'GBA (*.gba)')[0]

    def new_workspace(self):
        self._create(self.rom_path())

    def new_from_modded(self):
        self._create(self.modded_path())

    def _create(self, rom):
        out = rom and self._new_folder()
        if out:
            self.run(lambda: workspace.create(rom, out),
                     lambda _: self.load(out))

    def open_mod(self):
        mod = QFileDialog.getOpenFileName(self, self.tr_('open_mod'), '',
                                          '*.fftamod *.gba')[0]
        rom = mod and (self.modded_path() if modfile.made_on_modded(mod)
                       else self.rom_path())
        out = rom and self._new_folder()
        if out:
            self.run(lambda: workspace.open_mod(mod, out, rom),
                     lambda _: self.load(out))

    def save_mod(self):
        self.flush()
        start = self.ws.at('build/%s.fftamod' % os.path.basename(self.ws.path))
        os.makedirs(os.path.dirname(start), exist_ok=True)
        out = QFileDialog.getSaveFileName(self, self.tr_('save_mod'), start,
                                          '*.fftamod')[0]
        if out:
            self.run(lambda: workspace.save(self.ws, out),
                     lambda _: self.tell(self.tr_('saved', out)))

    # ---- check, export, play ------------------------------------------------
    def run(self, call, then, message='working'):
        self.flush()
        wait = QProgressDialog(self.tr_(message), None, 0, 0, self)
        wait.setWindowModality(Qt.ApplicationModal)
        wait.setWindowTitle('FFTA Editor')
        wait.setMinimumDuration(0)
        wait.show()

        def done(result, error):
            wait.close()
            if error:
                self.show_problems(error)
            else:
                then(result)

        self.job = Job(call, self)
        self.job.done.connect(done)
        self.job.start()

    def checked(self):
        """Build in memory: [problem text], empty when all is well."""
        b, _, status = self.ws.build()
        found = ['%s: %s' % (name, kind) for kind in ('unknown', 'readonly')
                 for name in status[kind]]
        return found + [actors.describe(p)
                        for p in actors.check(self.ws.rom, b.result())]

    def check(self):
        def then(found):
            self.problems.clear()
            self.problems.addItems(found or [self.tr_('no_problems')])
        self.run(self.checked, then)

    def copy_problems(self):
        """The selected lines of the list, or all of them if none is."""
        items = [self.problems.item(i) for i in range(self.problems.count())]
        chosen = [x for x in items if x.isSelected()] or items
        QApplication.clipboard().setText('\n'.join(x.text() for x in chosen))

    def show_problems(self, text):
        self.problems.clear()
        self.problems.addItems(
            [x.strip() for x in text.splitlines() if x.strip()])

    def go_to(self, item):
        text = re.search(r"'(\w+)', (\d+), (\d+)", item.text())
        if text and 'dialogue' in self.tables:
            key = '%s %s:%s' % text.groups()
            if self.tables['dialogue'].has(key):
                self.search.clear()
                self.show_table('dialogue', key)
                return
        found = re.search(r'(\w+)\.tsv line (\d+)', item.text())
        if found and found.group(1).startswith('law_'):
            for name in LAWS:
                i = self.tables[name].id_at(found.group(1),
                                            int(found.group(2)))
                if i is not None:
                    self.search.clear()
                    self.show_table(name, i)
        elif found and found.group(1).startswith('ai_'):
            i = self.tables['ai'].id_at(found.group(1), int(found.group(2)))
            if i is not None:
                self.search.clear()
                self.show_table('ai', i)
        elif found and found.group(1) in WORLD_FILES:
            i = self.tables['worldmap'].id_at(found.group(1),
                                              int(found.group(2)))
            if i is not None:
                self.search.clear()
                self.show_table('worldmap', i)
        elif found and found.group(1) in ('units', 'encounters'):
            i = self.tables['shipped'].id_at_line(found.group(1),
                                                  int(found.group(2)))
            if i is not None:
                self.search.clear()
                self.show_table('shipped', i)
        elif found and found.group(1) in self.tables:
            i = self.tables[found.group(1)].id_at_line(int(found.group(2)))
            if i is not None:
                self.search.clear()
                self.show_table(found.group(1), i)

    def export(self):
        def then(path):
            folder = os.path.dirname(path)
            self.tell(self.tr_('exported', folder))
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        self.run(lambda: workspace.write_build(self.ws), then)

    def choose_files(self):
        """Ask which of the game's files to put into the workspace."""
        names = self.ws.files.shipped.listdir()
        every = self.tr_('export_files_all')
        name, taken = QInputDialog.getItem(
            self, self.tr_('export_files'), self.tr_('export_files_which'),
            names + [every], names.index('stats'), False)
        if taken:
            self.export_files('' if name == every else name)

    def export_files(self, rel):
        """Put the game's files of `rel` into the workspace and show their
        folder."""
        path = self.ws.at(rel) if rel else self.ws.path

        def then(_):
            QDesktopServices.openUrl(QUrl.fromLocalFile(
                path if os.path.isdir(path) else os.path.dirname(path)))
        self.run(lambda: self.ws.export(rel), then)

    def play(self):
        def build():
            return workspace.emulator(workspace.write_build(self.ws))

        def then(command):
            subprocess.Popen(command, cwd=os.path.dirname(command[-1]))
        self.run(build, then)

    def watch(self, scene):
        """Play one scene in a window of its own; `scene` is an event number
        or a new scene's name."""
        core = player.core_path()
        if not os.path.isfile(core):
            self.fail(self.tr_('preview_no_core', core))
            return

        def build():
            image = preview.workspace_image(self.ws, scene)
            path = self.ws.at('build/preview.gba')
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(image)
            return path

        def then(path):
            program = [sys.executable, '--play-scene'] \
                if getattr(sys, 'frozen', False) \
                else [sys.executable, '-m', 'ffta.ui.player']
            subprocess.Popen(
                program + [os.path.abspath(path), '--language', self.language],
                cwd=workspace.ROOT)
        self.run(build, then, 'preview_building')

    def watch_own(self, scene):
        """Play one scene with our own player: no emulator, no build."""
        def build():
            return preview.workspace_scene_data(self.ws, scene)

        def then(found):
            self.stage_player = stageplayer.StagePlayer(*found, self.language,
                                                        parent=self)
            self.stage_player.setAttribute(Qt.WA_DeleteOnClose)
            self.stage_player.show()
            self.stage_player.setFocus()
        self.run(build, then, 'stage_opening')

    def show_world_map(self):
        """The map of this workspace in its own window, read anew."""
        self.close_world_map()
        self.world_map = WorldMapView(self.ws, self.tr_, parent=self)
        self.world_map.show()

    def close_world_map(self):
        if self.world_map is not None:
            self.world_map.close()
            self.world_map.deleteLater()
            self.world_map = None

    def tell(self, text):
        QMessageBox.information(self, 'FFTA Editor', text)

    def fail(self, text):
        QMessageBox.warning(self, 'FFTA Editor', text)

    # ---- the list and the form ----------------------------------------------
    def menu_picked(self, item, _=None):
        key = item and item.data(0, Qt.UserRole)
        if key and self.ws:
            self.show_table(key, shelf=ORIGIN)

    # ---- the lists of a page ------------------------------------------------
    def entry_for(self, name, row):
        """The menu entry that shows record `row` of table `name`."""
        if name == 'quests' and self.entry == 'shipped' \
                and (row is None or row.startswith('b')):
            return 'shipped'
        return ENTRY.get(name, name)

    def is_new(self, name, i):
        """Whether record `i` was added, not the game's."""
        table = self.tables[name]
        if name in ('quests', 'scenes'):
            return True
        if name in GROWS:
            return table.added(i)
        if name in ('maps', 'tilesets', 'sprites'):
            return table.is_new(i)
        if name == 'dialogue':
            return i not in table.original
        return False

    def listed(self, name, shelf):
        """The record ids of one list of `name`."""
        entry = self.entry_for(name, None)
        if entry in PAIRS:
            name = PAIRS[entry][shelf == YOURS]
        table = self.tables[name]
        ids = table.ids()
        if entry == 'shipped' and shelf == YOURS:
            return [i for i in ids if i.startswith('b')]
        ids = [i for i in ids if self.is_new(name, i) == (shelf == YOURS)]
        if shelf == CHANGED:
            return [i for i in ids if table.modified(i)]
        return ids

    def switch_tab(self, k):
        if not self.table:
            return
        self.flush()
        name = self.table.name
        if self.entry in PAIRS:
            name = PAIRS[self.entry][k == YOURS]
        self.show_table(name, self.picked.get((self.entry, k)), k)

    def label_tabs(self):
        self.tabs.setTabVisible(YOURS, self.entry in ADDABLE)
        for k, key in enumerate(SHELVES):
            self.tabs.setTabText(k, '%s (%d)' % (
                self.tr_(key), len(self.listed(self.table.name, k))))

    def show_table(self, name, row=None, shelf=None):
        entry = self.entry_for(name, row)
        same = self.table is not None and self.entry == entry
        self.entry = entry
        self.table = self.tables[name]
        self.menu.blockSignals(True)
        for g in range(self.menu.topLevelItemCount()):
            top = self.menu.topLevelItem(g)
            for k in range(top.childCount()):
                if top.child(k).data(0, Qt.UserRole) == entry:
                    self.menu.setCurrentItem(top.child(k))
        self.menu.blockSignals(False)
        self.table.tr_ = self.tr_           # the Laws list has words in it
        self.table.window = self
        every = self.table.ids()
        stays = same and self.shelf == CHANGED and (
            row is None or row in every and self.table.modified(row))
        if entry in PAIRS:          # ours are a table of their own
            if name == PAIRS[entry][1]:
                shelf = YOURS
            elif shelf is None:
                shelf = CHANGED if stays else ORIGIN
        elif shelf is None:         # follow the record asked for
            if row in every:
                shelf = YOURS if self.is_new(name, row) \
                    else CHANGED if stays else ORIGIN
            else:
                shelf = self.shelf if same else ORIGIN
        self.shelf, self.yours = shelf, shelf == YOURS
        self.tabs.blockSignals(True)
        self.tabs.setTabVisible(YOURS, entry in ADDABLE)
        self.tabs.setCurrentIndex(shelf)
        self.tabs.blockSignals(False)
        ids = self.listed(name, shelf)
        self.grouping.setVisible(name == 'jobs')
        if name == 'dialogue' and shelf == ORIGIN and every:
            if row not in ids:
                row = self.line if self.line in ids else ids[0]
            self.open_line(row)
        self.fill(name)
        self.new_button.setEnabled(entry in ADDABLE)
        self.new_button.setToolTip(
            self.tr_('add_%s_tip' % name) if name in GROWS
            else '' if entry in ADDABLE else self.tr_('new_none'))
        if not ids:
            self.current, self.editors = None, {}
            self.show_duplicate()
            error = getattr(self.table, 'error', None)
            if shelf == CHANGED:
                text = self.tr_('none_changed')
            elif shelf == YOURS:
                empty = {'missions': 'no_quests', 'shipped': 'no_new_battles',
                         'game_scenes': 'no_scenes'}.get(entry, 'none_yours')
                text = error or self.tr_(empty)
            else:
                text = error or self.tr_('no_media')
            self.form.setWidget(QLabel(text, alignment=Qt.AlignCenter,
                                       wordWrap=True))
            self.count()
            return
        if row not in ids:      # the first records of most tables are blanks
            start = {'jobs': 2, 'dialogue': 0, 'portraits': 0,
                     'quests': 0, 'scenes': 0, 'people': 0,
                     'worldmap': 0, 'game_scenes': 0, 'learn': '1 1',
                     'thrown_items': 0,
                     'battle_numbers': '',
                     **dict.fromkeys((*LAWS, *MEDIA), '')}.get(name, 1)
            row = next((i for i in ids if start and i >= start), ids[0])
        self.list.setCurrentRow(self.shown.index(row))
        self.filter()
        self.count()

    def fill(self, name):
        """Draw the list of `name`; nothing is picked."""
        ids = self.listed(name, self.shelf)
        self.list.blockSignals(True)
        self.list.clear()
        size = QSize(16, 16) * ZOOM        # an item icon
        if name == 'portraits':
            for i in ids:
                size = size.expandedTo(self.table.picture(i).size())
        self.list.setIconSize(size)
        self.shown = self.arranged(name)
        for i in self.shown:
            item = QListWidgetItem()
            if isinstance(i, tuple):        # a heading, not to be picked
                item.setText(self.heading_text(name, i))
                # a click opens or closes a group of dialogue
                item.setFlags(Qt.ItemIsEnabled
                              if name == 'dialogue' and i[0] != 'more'
                              else Qt.NoItemFlags)
                item.setBackground(self.palette().alternateBase())
                self.list.addItem(item)
                continue
            item.setData(Qt.UserRole, i)
            self.label_row(item, i)
            if name == 'items':
                item.setIcon(self.item_icon(i))
            self.list.addItem(item)
        self.list.blockSignals(False)

    def heading_text(self, name, key):
        if name == 'people':
            return self.tr_('people_' + key[0])
        if name == 'learn':
            return self.tables[name].race_name(key[0])
        if name == 'game_scenes':
            table = self.tables[name]
            maps = [m for k in table.ids() if int(k.split(':')[0]) == key[0]
                    for m in table.maps(k)]
            return self.tr_('scene_group', key[0],
                            table.place_name(maps[0]) if maps else '')
        if name == 'dialogue':
            return self.dialogue_heading(key)
        return race_label(key[0], self.tr_)

    # ---- the groups of the dialogue list ------------------------------------
    def dialogue_heading(self, key):
        table, tr = self.tables['dialogue'], self.tr_
        if key[0] == 'more':
            return tr('more_matches', key[1])
        kind = key[0]
        banks = table.groups[kind]
        if len(key) == 1:
            ids = [i for lines in banks.values() for i in lines]
            title, indent = tr('lines_' + kind), ''
        else:
            ids, indent = banks[key[1]], '      '
            title = self.bank_name(*key)
        opened = self.search.text() or key in self.open_groups
        changed = sum(i in table.rows for i in ids)
        return '%s%s %s  (%d)%s' % (indent, '▾' if opened else '▸', title,
                                    len(ids), '  ●' if changed else '')

    def bank_name(self, kind, bank):
        table, tr = self.tables['dialogue'], self.tr_
        if kind == 'battle':
            shipped = self.tables['shipped']
            e = shipped.entries.get(bank)
            name = ', '.join(shipped.called.get(e, [])) \
                or shipped.where.get(e, '')
            return ('%s %d · %s' % (tr('bank_battle'), bank, name)).rstrip(' ·')
        named = 'bank_%s_%d' % (kind, bank)
        if tr(named) != named:
            return tr(named)
        lines = (table.label(i).split('  ', 1)[1]
                 for i in table.groups[kind][bank])
        first = next((x for x in lines if x and x != 'dummy'), '')
        return '%s %d · %s' % (tr('bank_' + kind), bank, first[:30])

    def open_line(self, i):
        """Open the groups that hold dialogue line `i`."""
        kind, bank = self.tables['dialogue'].group_of(i)
        self.open_groups |= {(kind,), (kind, bank)}
        self.keep = i

    def heading_clicked(self, item):
        if not self.table or self.table.name != 'dialogue' or self.search.text():
            return
        key = self.shown[self.list.row(item)]
        if not isinstance(key, tuple) or key[0] == 'more':
            return
        self.flush()
        self.open_groups ^= {key}
        self.refill()

    def refill(self):
        """The dialogue list again, around the line in the form."""
        top = self.list.verticalScrollBar().value()
        self.fill('dialogue')
        if self.current in self.shown:
            self.list.blockSignals(True)
            self.list.setCurrentRow(self.shown.index(self.current))
            self.list.blockSignals(False)
        self.list.verticalScrollBar().setValue(top)

    def dialogue_list(self):
        """The open groups, or what the search finds."""
        table = self.tables['dialogue']
        wanted = self.search.text().lower()
        out, found, left = [], 0, 0
        for kind, banks in table.groups.items():
            rows = []
            for bank, lines in banks.items():
                if wanted:
                    hit = []
                    for i in lines:
                        match = wanted in table.searched(i).lower()
                        if i == self.keep or match and found < MATCHES:
                            hit.append(i)
                            found += match
                        elif match:
                            left += 1
                else:
                    hit = lines if (kind, bank) in self.open_groups else []
                if kind == 'config':        # one bank: no heading of its own
                    rows += hit
                elif hit or not wanted:
                    rows += [(kind, bank)] + hit
            if wanted:
                out += [(kind,)] + rows if rows else []
            elif kind == 'config':
                out.append((kind,))
                if (kind,) in self.open_groups:
                    out += banks[0]
            else:
                out.append((kind,))
                if (kind,) in self.open_groups:
                    out += rows
        return out + ([('more', left)] if left else [])

    def group_jobs(self, on):
        self.remember('group_race', 'yes' if on else 'no')
        if self.table and self.table.name == 'jobs':
            self.flush()
            self.show_table('jobs', self.current)

    def race_of(self, i):
        return self.number(self.tables['jobs'].get(i, 'race')) or 0

    def arranged(self, name):
        """The list as shown: record ids, and (race,) where a heading goes."""
        if name == 'dialogue' and self.shelf == ORIGIN:
            return self.dialogue_list()
        ids = self.listed(name, self.shelf)
        if name == 'learn':
            return self.tables[name].arranged(ids)
        if name == 'game_scenes':
            out, group = [], None
            for i in ids:
                if int(i.split(':')[0]) != group:
                    group = int(i.split(':')[0])
                    out.append((group,))
                out.append(i)
            return out
        if name == 'people' and self.shelf == ORIGIN:
            starts = dict(names.PEOPLE_GROUPS)
            return [x for i in ids
                    for x in ([(starts[i],)] if i in starts else []) + [i]]
        if name != 'jobs' or not self.grouping.isChecked():
            return ids
        out, race = [], None
        for i in sorted(ids, key=lambda i: (self.race_of(i), i)):
            if self.race_of(i) != race:
                race = self.race_of(i)
                out.append((race,))
            out.append(i)
        return out

    def count(self):
        if self.table.name in ('quests', 'scenes', 'game_scenes'):
            key = 'quest_count' if self.table.name == 'quests' \
                else 'scene_count'
            text = self.tr_(key, len(self.table.ids()))
        else:
            n = sum(map(self.table.modified, self.table.rows))
            text = self.tr_('changed', n)
        self.statusBar().showMessage(text)
        self.label_tabs()

    def new_clicked(self):
        self.flush()
        entry = self.entry
        if entry == 'missions':
            self.ask([(kind, self.tr_('new_' + kind),
                       self.tr_('new_%s_help' % kind), None,
                       lambda kind=kind: self.add_quest(kind))
                      for kind in ('battles', 'dispatches')])
        elif entry == 'shipped':
            self.add_quest('battles')
        elif entry == 'game_scenes':
            self.add_scene()
        elif entry == 'maps':
            self.ask(self.table.new_choices(self))
        elif entry == 'tilesets':
            self.table.choose_picture(self)
        elif entry == 'dialogue':
            self.ask_line()
        elif entry == 'sprites':
            self.ask_copy('set', [(i, self.table.label(i))
                                  for i in self.table.ids()],
                          self.current, self.tr_('new_sprites_help'),
                          self.add_set)
        elif entry in GROWS:
            self.ask_copy('copy', [(i, '%d  %s' % (i, self.name_of(entry, i)))
                                   for i in self.table.ids()], self.template(),
                          self.tr_('add_%s_tip' % entry), self.add_record)

    def ask(self, choices):
        self.search.clear()
        self.dialog = NewForm(self, choices)
        self.dialog.open()

    def ask_copy(self, key, records, current, hint, add, label='new_copy'):
        """The form for a record that starts from one picked in a list."""
        box = ComboBox()
        for i, text in records:
            box.addItem(text, i)
        box.setCurrentIndex(max(0, box.findData(current)))
        box.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(32)
        self.new_from = box
        self.ask([(key, self.tr_(label), hint, box,
                   lambda: add(box.currentData()))])

    def ask_line(self):
        """The form for a new line of dialogue: the bank it goes in."""
        lines = self.tables['dialogue']
        banks = [b for b in lines.groups.get('story', {})
                 if lines.next_in(b) is not None]
        current = lines.group_of(self.current)[1] if self.current \
            and self.current.startswith('story ') else None
        self.ask_copy('line', [(b, self.bank_name('story', b)) for b in banks],
                      current, self.tr_('new_dialogue_help'), self.add_line,
                      'new_dialogue')

    def add_line(self, bank, text=None):
        self.flush()
        lines = self.tables['dialogue']
        index = lines.next_in(bank)
        if index is None:
            self.fail(self.tr_('bank_full'))
            return
        key = 'story %d:%d' % (bank, index)
        self.search.clear()
        try:
            self.undo.push(StoreLine(
                self, key, text or self.tr_('new_line') + newscene.END,
                self.current, key))
        except (ValueError, OSError) as e:
            self.fail(str(e))

    def remove_line(self):
        self.flush()
        key, scenes = self.current, self.tables['game_scenes']
        used = [s for s in scenes.ids()
                if any((scenes.message(s, x) or ('',))[0] == key
                       for x in scenes.get(s, 'script').split('\n'))]
        if used:
            self.fail(self.tr_('record_used', ', '.join(used)))
            return
        try:
            self.undo.push(StoreLine(self, key, None, key, None))
        except (ValueError, OSError) as e:
            self.fail(str(e))

    def add_set(self, source):
        """A new sprite set, a copy of set `source`."""
        self.flush()
        try:
            i = self.tables['sprites'].add_set(source)
        except (ValueError, OSError) as e:
            self.fail(str(e))
            return
        self.search.clear()
        self.show_table('sprites', i)

    def remove_set(self):
        self.flush()
        table, i = self.table, self.current
        used = table.users_of(i, self.tables)
        if used:
            self.fail(self.tr_('record_used', ', '.join(used)))
            return
        try:
            table.remove_set(i)
        except (ValueError, OSError) as e:
            self.fail(str(e))
            return
        self.undo.clear()           # its steps may name the files
        self.show_table('sprites')

    def add_quest(self, kind):
        self.flush()
        self.tables['quests'].add(self, kind)

    def add_scene(self):
        self.flush()
        self.tables['scenes'].add(self)

    def template(self):
        """The record a new one starts as, unless another is picked: the one
        shown, or the one last shown in the game's list."""
        name = self.table.name
        if self.current is not None:
            return self.current
        if self.picked.get((name, ORIGIN)) is not None:
            return self.picked[name, ORIGIN]
        ids = self.table.ids()
        start = 2 if name == 'jobs' else 1
        return next((i for i in ids if i >= start), ids[0])

    def add_record(self, template):
        self.flush()
        try:
            i, row = self.table.copy_of(template)
            self.search.clear()
            self.undo.push(StoreRecord(self, self.table, i, row, self.current))
        except (ValueError, OSError) as e:
            self.fail(str(e))

    def battle_template(self, i):
        """The mission a new battle copies to be like shipped battle `i`, or
        None."""
        templates = self.tables['quests'].game.templates
        return next((m for m, (e, _) in templates.items() if e == i), None)

    def can_duplicate(self):
        table, i = self.table, self.current
        if i is None:
            return False
        name = table.name
        if name in ('quests', 'scenes', 'maps') or name in GROWS:
            return True
        if name == 'missions':
            game = self.tables['quests'].game
            return i in game.templates or i in game.dispatches
        if name == 'shipped':
            return self.battle_template(i) is not None
        if name == 'tilesets':
            return table.is_new(i)
        if name == 'dialogue':
            return i.startswith('story ') \
                and table.next_in(table.group_of(i)[1]) is not None
        if name == 'sprites':
            return table.free() is not None
        return False

    def show_duplicate(self):
        can = self.can_duplicate()
        self.duplicate_button.setEnabled(can)
        self.duplicate_button.setToolTip(
            '' if can else self.tr_('duplicate_none'))

    def duplicate(self):
        """Another record like the one shown."""
        self.flush()
        if not self.can_duplicate():
            return
        table, i = self.table, self.current
        name = table.name
        if name in ('quests', 'scenes'):
            table.duplicate(self, i)
        elif name in GROWS:
            self.add_record(i)
        elif name in ('missions', 'shipped'):
            quests = self.tables['quests']
            mission = self.battle_template(i) if name == 'shipped' else i
            called = self.name_of('missions', mission) + ' 2'
            if mission in quests.game.templates:
                kind, record = 'battles', quests.new_battle(called, mission)
            else:
                kind = 'dispatches'
                record = dict(quests.new_dispatch(called), template=mission)
            text, key = quests.added(kind, record)
            self.search.clear()
            self.store_quests(text, None, key)
        elif name == 'maps':
            table.add(self, lambda: table.copy(i))
        elif name == 'tilesets':
            try:
                new = table.add_picture(table.path(i))
            except (ValueError, OSError) as e:
                self.fail(str(e))
                return
            self.show_table(name, new)
        elif name == 'dialogue':
            self.add_line(table.group_of(i)[1], table.get(i))
        elif name == 'sprites':
            self.add_set(i)

    def remove_record(self):
        self.flush()
        table, i = self.table, self.current
        used = users(self.ws, table.name, i)
        if used:
            self.fail(self.tr_('record_used', ', '.join(used)))
            return
        try:
            before = i - 1
            self.undo.push(StoreRecord(
                self, table, i, None, before
                if before in table.ids() and table.added(before) else None))
        except (ValueError, OSError) as e:
            self.fail(str(e))

    def store_scene(self, key, text, quests, was, becomes):
        try:
            self.undo.push(StoreScene(self, key, text, quests, was, becomes))
        except (ValueError, OSError) as e:
            self.fail(str(e))

    def store_quests(self, text, was, becomes):
        table = self.tables['quests']
        try:
            self.undo.push(StoreQuests(self, table, text, was, becomes))
        except (ValueError, OSError) as e:
            self.fail(str(e))

    def refused(self, box, field, error):
        self.statusBar().showMessage(
            self.tr_('bad_value', self.tr_(field), error))
        box.setStyleSheet('background: #ffd0d0; color: black')

    def item_icon(self, i):
        table = self.tables['items']
        if table.added(i):
            i = table.source_of(i) or 0
        return self.item_icons[i] if 0 < i < len(self.item_icons) else QIcon()

    def name_of(self, name, i):
        """What to call record `i` of a table in lists and drop-downs."""
        if name == 'combos':        # as the learn list that names it does
            learn = self.tables['learn']
            row = learn.family(5).get(i)
            return learn.names.get(int(row['name_id']), '?') if row \
                else self.tr_('none')
        if name == 'thrown_items':  # row min(level / 5, 9) of the thrower
            return self.tr_('thrown_levels', max(1, 5 * i),
                            5 * i + 4 if i < stats.THROWN_ROWS - 1 else 50)
        text = self.tables[name].get(i, 'name')
        if name == 'jobs':
            race = self.number(self.tables[name].get(i, 'race'))
            if race in RACES:
                text = '%s (%s)' % (text, RACES[race].title())
        return text

    def label_row(self, item, i):
        table = self.table
        modified = table.modified(i)
        if table.name in FILES:
            text = '%3d  %s' % (i, self.name_of(table.name, i))
            searched = text
            if table.name == 'missions':
                kind = self.number(table.get(i, 'type'))
                if kind in MISSION_MARKS:
                    text = '%3d  %s  %s' % (i, MISSION_MARKS[kind],
                                            self.name_of(table.name, i))
                    what = self.tr_('mission_type_%d' % kind)
                    item.setToolTip(what)
                    searched = '%s %s' % (text, what)
        else:
            text, searched = table.label(i), table.searched(i)
            item.setIcon(table.icon(i))
        item.setData(Qt.UserRole + 1, searched.lower())
        item.setText(text + ('  ●' if modified else ''))
        item.setForeground(MODIFIED if modified else
                           self.palette().text().color())

    def filter(self):
        if self.table and self.table.name == 'dialogue' \
                and self.shelf == ORIGIN:
            self.keep = None
            self.refill()
            return
        wanted = self.search.text().lower()
        heading, found = None, False
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.UserRole) is None:
                if heading:
                    heading.setHidden(not found)
                heading, found = item, False
                continue
            item.setHidden(wanted not in item.data(Qt.UserRole + 1))
            found = found or not item.isHidden()
        if heading:
            heading.setHidden(not found)

    def row_picked(self, item, _=None):
        if item and item.data(Qt.UserRole) is not None:
            self.current = item.data(Qt.UserRole)
            self.picked[self.entry, self.shelf] = self.current
            if self.table.name == 'dialogue':
                self.line = self.current
            self.show_form()

    def show_form(self):
        table, i, tr = self.table, self.current, self.tr_
        # not setWidget alone: the old form may be inside its own signal
        old = self.form.takeWidget()
        tabs = old.findChild(QTabWidget) if old else None
        tab = self.tab = tabs.currentIndex() if tabs else self.tab
        if old:
            old.hide()
            old.deleteLater()
        self.editors = {}
        self.show_duplicate()
        if self.duplicate_button.isEnabled():
            self.editors['duplicate'] = self.duplicate_button
        if table.name not in FILES:
            page = table.form(self, i)
            # an added line or sprite set has nothing to go back to
            added = table.name in ('dialogue', 'sprites') \
                and self.is_new(table.name, i)
            if added or getattr(table, 'restorable', True):
                button = QPushButton(tr('remove_record' if added
                                        else 'restore'))
                if table.name == 'sprites' and added:
                    button.clicked.connect(lambda *_: self.remove_set())
                elif added:
                    button.clicked.connect(lambda *_: self.remove_line())
                else:
                    button.clicked.connect(lambda *_: self.restore_row())
                if added:
                    button.setEnabled(table.removable(i))
                    button.setToolTip(tr('remove_record_tip'))
                    self.editors['remove'] = button
                row = QHBoxLayout()
                row.addStretch()
                row.addWidget(button)
                page.layout().addLayout(row)
            self.form.setWidget(page)
            return
        page = QWidget()
        column = QVBoxLayout(page)
        heading = self.name_of(table.name, i)
        if table.modified(i):
            heading += '   ● ' + tr('modified')
        heading = QLabel(heading)
        heading.setStyleSheet('font-size: 18px; font-weight: bold')
        top = QHBoxLayout()
        if table.name == 'items' and not self.item_icon(i).isNull():
            picture = QLabel()
            picture.setPixmap(self.item_icon(i).pixmap(QSize(16, 16) * ZOOM))
            top.addWidget(picture)
        top.addWidget(heading)
        top.addStretch()
        column.addLayout(top)
        if table.name == 'jobs':
            column.addWidget(self.looks.widget(self, table, i))
        if table.name == 'missions':
            self.battle_link(column, table, i)
        tabs = QTabWidget()
        listed = {f for _, fields in TABS[table.name] for f in fields}
        rest = [c for c in table.columns
                if c not in ('id', 'name') and c not in listed]
        pages = TABS[table.name]
        if table.added(i) and table.name in GROWS \
                and 'name_id' in table.columns and 'name_id' not in listed:
            pages = ((pages[0][0], ['name_id'] + pages[0][1]),) + pages[1:]
            rest = [c for c in rest if c != 'name_id']
        rest = [c for c in rest if c != 'copy']
        for key, fields in pages + (('advanced', rest),):
            body = QWidget()
            whole = QVBoxLayout(body)
            fields = [f for f in fields if f in table.columns]
            plays = key != 'advanced' and 'animation' in fields
            # two columns leave the effect room under the values
            half = -(-len(fields) // 2) if plays else len(fields)
            columns = QHBoxLayout()
            for part in filter(None, (fields[:half], fields[half:])):
                form = QFormLayout()
                for field in part:
                    label = (field if key == 'advanced'
                             else tr(FIELD_LABELS.get((table, field), field)))
                    form.addRow(label, self.editor(table, i, field,
                                                   key == 'advanced'))
                columns.addLayout(form, 1)
            whole.addLayout(columns)
            if plays:
                value = self.number(table.get(i, 'animation')) or 0
                whole.addWidget(self.animations.preview(value, tr))
            whole.addStretch()
            scroll = QScrollArea(widgetResizable=True)
            scroll.setWidget(body)
            tabs.addTab(scroll, tr(key))
        tabs.setCurrentIndex(tab)
        column.addWidget(tabs)
        # a record of ours has nothing to go back to: it can be taken away
        added = table.added(i)
        button = QPushButton(tr('remove_record' if added else 'restore'))
        button.clicked.connect(
            lambda *_: self.remove_record() if added else self.restore_row())
        if added:
            button.setEnabled(table.removable(i))
            button.setToolTip(tr('remove_record_tip'))
        self.editors['remove' if added else 'restore'] = button
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button)
        column.addLayout(row)
        self.form.setWidget(page)

    def battle_link(self, column, table, i):
        """A button to the battle mission `i` leads to, if it has one."""
        shipped = self.tables['shipped']
        e = shipped.battle_of(self.number(table.get(i, 'encounter_entry')) or 0)
        if e is None:
            return
        button = QPushButton(self.tr_(
            'mission_battle', e, shipped.encounters.row(e)['map']))

        def go():
            self.search.clear()
            self.show_table('shipped', e)
        button.clicked.connect(lambda *_: go())
        self.editors['battle'] = button
        row = QHBoxLayout()
        row.addWidget(button)
        row.addStretch()
        column.addLayout(row)

    @staticmethod
    def number(text):
        try:
            return int(text, 0)
        except ValueError:
            return None

    def choices(self, field):
        """[(value, label, icon or picture)] for a field picked by name, or None."""
        tr, table = self.tr_, self.table.name
        if field in ('element', 'innate_element'):
            return [(k, tr('resist_' + e) if e else tr('none'), None)
                    for k, e in enumerate(items_module.ELEMENTS)]
        if field.startswith('resist_'):
            return [(0, tr('weak'), None), (1, tr('normal'), None),
                    (2, tr('strong', 2), None), (3, tr('strong', 3), None)]
        if field in ('effect1', 'effect2', 'effect3'):
            return [(e['id'], '%d · %s' % (e['id'], effect_label(e, tr)), None)
                    for e in read_effects(self.ws.rom)]
        if field == 'race':
            return [(0, tr('none'), None)] + [
                (k, race_label(k, tr), None) for k in range(1, 24)]
        if field in ('job', 'start_job', 'second_job') and table == 'specials':
            return [(i, self.name_of('jobs', i), None)
                    for i in self.tables['jobs'].ids()]
        if field == 'power' and table == 'combos':
            return [(k, '%d%%' % v, None)
                    for k, v in enumerate(stats.COMBO_PERCENT)]
        if table == 'thrown_items':
            return [(i, self.name_of('items', i), self.item_icon(i))
                    for i in self.tables['items'].ids() if i]
        if field.startswith('reward_item'):
            return [(i, self.name_of('items', i), self.item_icon(i))
                    for i in self.tables['items'].ids()]
        if field == 'name_id':
            return [(k, '%d · %s' % (k, v), None)
                    for k, v in self.tables[table].text_of[field].items()]
        if field == 'animation':
            return [(0, tr('none'), None)] + [
                (i, self.animations.label(i), None)
                for i in sorted(self.animations.abilities)]
        if table == 'items' and field.startswith('property_'):
            return [(k, bitlist.property_label(k, tr), None)
                    for k in bitlist.PROPERTY_CODES]
        if field == 'slot':
            return [(k, v, None) for k, v in items_module.SLOTS.items()]
        if field == 'type' and table == 'missions':
            return [(k, '%s  %s' % (mark, tr('mission_type_%d' % k)), None)
                    for k, mark in MISSION_MARKS.items()]
        if field == 'type' and table == 'items':
            return [(k, v or tr('none'), None)
                    for k, v in enumerate(ITEM_TYPES)]
        if field == 'portrait':
            return [(i, str(i), self.tables['portraits'].picture(i))
                    for i in range(103)]
        return None

    def sprite_picture(self, value):
        """Set `value` standing, in the first shared palette."""
        standing = self.looks.standing(value, 0)
        return QPixmap.fromImage(standing) if standing else QPixmap()

    def editor(self, table, i, field, plain):
        value = table.get(i, field)
        number = self.number(value)
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        choices = None if plain else self.choices(field)
        bits = None if plain or field != 'flags' \
            else bitlist.BITS.get(table.name)
        if bits:
            box = bitlist.BitList(number or 0, bits, self.tr_)
            box.picked.connect(
                lambda value: self.commit(field, str(value)))
        elif choices:
            box = ComboBox()
            box.setMinimumWidth(220)
            box.setMaxVisibleItems(16)
            size = QSize()      # the largest picture in the list
            for k, label, icon in choices:
                if isinstance(icon, QPixmap):   # QIcon never enlarges it
                    picture, icon = icon, None
                    if not picture.isNull():
                        icon = QIcon(picture)
                        size = size.expandedTo(picture.size())
                elif icon is not None:
                    size = size.expandedTo(QSize(16, 16) * ZOOM)
                if not size.isEmpty():
                    box.setIconSize(size)
                if icon and not icon.isNull():
                    box.addItem(icon, label, k)
                else:
                    box.addItem(label, k)
            if box.findData(number) < 0:
                box.addItem(self.tr_('reward_code', number)
                            if field.startswith('reward_item') else value,
                            number)
            box.setCurrentIndex(box.findData(number))
            box.activated.connect(
                lambda _, b=box: self.commit(field, str(b.currentData())))
        else:
            box = QLineEdit(value)
            box.setMaximumWidth(140)
            box.editingFinished.connect(
                lambda b=box: self.commit(field, b.text()))
        rule = table.fields.get(field)
        tips = ['%d..%d' % (rule[4], rule[5])] if rule and not bits else []
        if not table.added(i):
            tips.append(self.tr_('restore_tip',
                                 table.original[i].get(field, '')))
        box.setToolTip(' · '.join(tips))
        if not table.added(i) and table.changed(i, field):
            box.setStyleSheet('background: #ffe9c7; color: black')
        line.addWidget(box)
        if field in ('sprite', 'water_sprite') and not plain:
            picture = self.sprite_picture(number or 0)
            if not picture.isNull():
                shown = QLabel()
                shown.setPixmap(zoomed(picture))
                line.addWidget(shown)
        line.addStretch()
        self.editors[field] = box
        return holder

    def commit(self, field, text):
        table, i = self.table, self.current
        if i is None or field not in table.columns \
                or text == table.get(i, field):
            return
        try:
            value = table.check(field, text)
            if value != table.get(i, field):
                self.undo.push(Edit(self, table, i, field, value))
        except (ValueError, OSError) as e:
            self.statusBar().showMessage(
                self.tr_('bad_value', self.tr_(field), e))
            box = self.editors.get(field)   # a map's cell has no box
            if box:
                box.setStyleSheet('background: #ffd0d0; color: black')

    def flush(self):
        """Store what is typed in a box that still has the focus: the toolbar
        does not take it."""
        for field, box in list(getattr(self, 'editors', {}).items()):
            if self.editors.get(field) is not box:
                return          # the form was drawn again
            if isinstance(box, QLineEdit):
                if box.isModified():
                    getattr(box, 'pending',
                            lambda: self.commit(field, box.text()))()
            elif isinstance(box, QPlainTextEdit):
                if box.document().isModified():
                    box.pending()
            elif hasattr(box, 'pending'):       # a number being typed
                box.pending()

    def closeEvent(self, event):
        self.flush()
        super().closeEvent(event)

    def restore_row(self):
        table, i = self.table, self.current
        fields = [c for c in table.columns
                  if c not in ('id', 'name') and table.changed(i, c)
                  and c in table.original.get(i, {})]
        if fields:
            self.undo.beginMacro(self.tr_('restore'))
            for c in fields:
                self.undo.push(Edit(self, table, i, c, table.original[i][c]))
            self.undo.endMacro()

    def after_edit(self, table, i):
        """Show one changed record again, wherever the window is now."""
        if table is not self.table:
            self.show_table(table.name, i)
            return
        if table.name == 'dialogue' and self.shelf == ORIGIN:
            if i not in self.shown:     # a line never changes its group
                self.show_table(table.name, i)
                return
            for row, key in enumerate(self.shown):
                if isinstance(key, tuple):
                    self.list.item(row).setText(self.dialogue_heading(key))
        elif self.arranged(table.name) != self.shown:   # another race now
            self.show_table(table.name, i)
            return
        if getattr(table, 'shared', False):
            for row in range(self.list.count()):
                item = self.list.item(row)
                self.label_row(item, item.data(Qt.UserRole))
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.UserRole) == i:
                self.label_row(item, i)
                if i == self.current:
                    self.show_form()
                else:
                    self.list.setCurrentItem(item)
                break
        self.count()

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() == event.Type.ActivationChange
                and self.isActiveWindow() and self.table):
            if any([t.reload_if_changed() for t in self.tables.values()]):
                self.undo.clear()
                self.show_table(self.table.name, self.current)
                self.statusBar().showMessage(self.tr_('reloaded'))


def main(argv):
    app = QApplication.instance() or QApplication([])
    window = Window()
    window.show()
    # none is opened by itself: several windows may work on different ones
    if argv and os.path.exists(os.path.join(argv[0], 'mod.json')):
        window.load(argv[0])
    return app.exec()
