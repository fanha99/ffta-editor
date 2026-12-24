"""The pages that are not spreadsheets: dialogue and portraits.

Each answers what the window asks of a data.Table (ids, get, check, set,
changed, modified, columns, original, rows), so undo, "back to the original"
and the list work the same way, and draws its own form."""
import os
import re
import shutil
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

from ffta.gamedata import names
from ffta.gfx import portraits
from ffta.gfx.screens_gba import read_indexed
from ffta.strings import dialogue
from ffta.strings import textcodec as tc
from ffta.ui.data import reference

# the codes that close a message; the window keeps them out of the editor
TAIL = re.compile(r'(?:@a|@c|@0|@p)*$')


def split(text):
    """A stored line -> (what is edited, the closing codes)."""
    at = TAIL.search(text).start()
    return text[:at].replace('@n', '\n'), text[at:]


def join(body, tail):
    return body.replace('\n', '@n') + tail


def _heading(text):
    label = QLabel(text)
    label.setStyleSheet('font-size: 18px; font-weight: bold')
    return label


def _note(text):
    label = QLabel(text)
    label.setWordWrap(True)
    return label


class Editor(QPlainTextEdit):
    """A text box that hands over its text when the focus leaves it."""

    def __init__(self, text, done):
        super().__init__(text)
        self.done = done

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() != Qt.PopupFocusReason:
            self.done()


class Dialogue:
    name = 'dialogue'
    columns = ['text']

    def __init__(self, workspace):
        self.workspace = workspace
        self.path = workspace.at('dialogue.txt')
        self.banks = None           # engine/editor/banks.tsv, when asked
        original = workspace.was('dialogue.txt')
        self.original = {k: {'text': v}
                         for k, v in self._read(original)[1].items()}
        self.load()

    @staticmethod
    def group_of(key):
        kind, rest = key.split(' ')
        return kind, int(rest.split(':')[0])

    @staticmethod
    def _read(path):
        """(the file's lines, {'story 0:1': text}, {key: line index})."""
        with open(path, encoding='utf-8-sig', newline='') as f:
            lines = f.read().split('\n')
        texts, where, key = {}, {}, None
        for n, line in enumerate(lines):
            m = dialogue.HEAD.match(line.rstrip('\r'))
            if m:
                key = '%s %s:%s' % m.group(1, 2, 3)
            elif key and line.rstrip('\r') and not line.startswith('#'):
                texts[key], where[key] = line.rstrip('\r'), n
                key = None
        return lines, texts, where

    def _stamp(self):
        try:
            s = os.stat(self.path)
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def load(self):
        self.stamp = self._stamp()
        if self.stamp is None:              # a deleted file means "no change"
            self.lines, self.texts, self.where = [], {}, {}
        else:
            self.lines, self.texts, self.where = self._read(self.path)
        self.rows = {k for k, v in self.texts.items()
                     if v != self.original.get(k, {}).get('text')}
        self._group()

    def _group(self):
        # {kind: {bank: [keys]}}, as the list groups the game's lines
        self.groups = {}
        for k in self.original:
            kind, bank = self.group_of(k)
            self.groups.setdefault(kind, {}).setdefault(bank, []).append(k)

    def reload_if_changed(self):
        if self._stamp() == self.stamp:
            return False
        self.load()
        return True

    def ids(self):
        """The game's messages, then the ones added to it."""
        return list(self.original) + [k for k in self.texts
                                      if k not in self.original]

    def has(self, i):
        return i in self.original or i in self.texts

    def next_in(self, bank):
        """The number of a line added to story bank `bank`, or None when it
        takes no more."""
        if self.banks is None:
            self.banks = {int(r['bank']): r for r in
                          reference(self.workspace, 'banks')}
        if bank not in self.banks or self.banks[bank]['messages'] == '-':
            return None
        count = int(self.banks[bank]['messages'])
        # several bank numbers may be one bank: what was added to any counts
        tops = {n: r['top'] for n, r in self.banks.items()}
        for k in self.ids():
            kind, rest = k.split(' ')
            other, index = map(int, rest.split(':'))
            if kind == 'story' and tops[other] == tops[bank]:
                count = max(count, index + 1)
        return count if count < 0xF0 else None

    def removable(self, i):
        """Only the last line added to a bank: the numbers stay in a row."""
        kind, rest = i.split(' ')
        bank, index = map(int, rest.split(':'))
        after = self.next_in(bank)
        return i not in self.original and index + 1 == (
            0xF0 if after is None else after)

    def put(self, i, text):
        """Store a line, adding it if there is none; None takes an added line
        away."""
        self.reload_if_changed()
        if self.has(i) and text is not None:
            self.set(i, 'text', text)
            return
        if i in self.original or (text is None and i not in self.where):
            return
        lines = list(self.lines)
        if text is None:
            n = self.where[i]
            del lines[n - 1:n + 2]      # header, text, the blank after it
        else:
            self.check('text', text)
            while lines and not lines[-1].rstrip('\r'):
                lines.pop()
            kind, bank = self.group_of(i)
            lines += ['', '[%s %d:%s flags=%02X comp=0]'
                      % (kind, bank, i.rsplit(':', 1)[1], dialogue.TEXT_FLAGS),
                      text, '', '']
        self._store(lines)
        self.load()

    def _store(self, lines):
        temp = self.path + '.tmp'
        with open(temp, 'w', encoding='utf-8', newline='') as f:
            f.write('\n'.join(lines))
        os.replace(temp, self.path)

    def get(self, i, column='text'):
        if i in self.texts:
            return self.texts[i]
        return self.original.get(i, {}).get('text', '')

    def changed(self, i, column='text'):
        return self.get(i) != self.original.get(i, {}).get('text')

    def modified(self, i):
        return self.changed(i)

    def check(self, column, text):
        try:
            tc.loads(text)
        except tc.TextError as e:
            raise ValueError(e)
        return text

    def set(self, i, column, text):
        self.reload_if_changed()
        if text == self.get(i):
            return
        if text != self.original.get(i, {}).get('text'):
            self.check(column, text)
        if i not in self.where:
            raise ValueError('%s is not in dialogue.txt' % i)
        n = self.where[i]
        self.lines[n] = text + ('\r' if self.lines[n].endswith('\r') else '')
        self._store(self.lines)
        self.texts[i] = text
        self.rows.discard(i)
        if self.changed(i):
            self.rows.add(i)
        self.stamp = self._stamp()

    # ---- the list and the form ----------------------------------------------
    def label(self, i):
        line = split(self.get(i))[0].replace('\n', ' ')
        return '%s  %s' % (i, line[:60])

    def searched(self, i):
        return '%s %s' % (i, split(self.get(i))[0].replace('\n', ' '))

    def icon(self, i):
        return QIcon()

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(i + (
            '   ● ' + tr('modified') if self.changed(i) else '')))
        body, tail = split(self.get(i))
        box = Editor(body, None)
        box.done = lambda: window.commit('text', join(box.toPlainText(), tail))
        box.pending = box.done
        if self.changed(i):
            box.setStyleSheet('background: #ffe9c7; color: black')
        window.editors['text'] = box
        column.addWidget(box, 2)
        column.addWidget(_note(tr('text_help')))
        if i.startswith('config '):
            column.addWidget(_note(tr('text_fixed')))
        if i in self.original:
            column.addWidget(QLabel(tr('original')))
            shown = QPlainTextEdit(split(self.original[i]['text'])[0])
            shown.setReadOnly(True)
            column.addWidget(shown, 1)
        return page


class People:
    """names/people.tsv: the random names of units who join the clan."""
    name = 'people'
    columns = ['text']

    def __init__(self, workspace):
        self.path = workspace.at('names/people.tsv')
        original = workspace.was('names/people.tsv')
        self.original = {i: {'text': v}
                         for i, v in self._read(original)[1].items()}
        self.load()

    @staticmethod
    def _read(path):
        """(the file's lines, {id: name}, {id: line index})."""
        with open(path, encoding='utf-8-sig', newline='') as f:
            lines = f.read().split('\n')
        texts, where = {}, {}
        for n, line in enumerate(lines[1:], 1):
            i, tab, text = line.rstrip('\r').partition('\t')
            if tab and i.isdigit():
                texts[int(i)], where[int(i)] = text, n
        return lines, texts, where

    def _stamp(self):
        try:
            s = os.stat(self.path)
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def load(self):
        self.stamp = self._stamp()
        if self.stamp is None:              # a deleted file means "no change"
            self.lines, self.texts, self.where = [], {}, {}
        else:
            self.lines, self.texts, self.where = self._read(self.path)
        self.rows = {i for i, v in self.texts.items()
                     if v != self.original.get(i, {}).get('text')}

    def reload_if_changed(self):
        if self._stamp() == self.stamp:
            return False
        self.load()
        return True

    def ids(self):
        return list(self.original)

    def get(self, i, column='text'):
        if i in self.texts:
            return self.texts[i]
        return self.original.get(i, {}).get('text', '')

    def changed(self, i, column='text'):
        return self.get(i) != self.original.get(i, {}).get('text')

    def modified(self, i):
        return self.changed(i)

    def check(self, column, text):
        if not text.strip() or set(text) & set('\t\r\n@'):
            raise ValueError('a name is one line of text, without @')
        try:
            names.encode(text)
        except tc.TextError as e:
            raise ValueError(e)
        return text

    def set(self, i, column, text):
        self.reload_if_changed()
        if text == self.get(i):
            return
        if text != self.original[i]['text']:
            self.check(column, text)
        if i not in self.where:
            raise ValueError('name %s is not in people.tsv' % i)
        n = self.where[i]
        end = '\r' if self.lines[n].endswith('\r') else ''
        self.lines[n] = '%d\t%s%s' % (i, text, end)
        temp = self.path + '.tmp'
        with open(temp, 'w', encoding='utf-8', newline='') as f:
            f.write('\n'.join(self.lines))
        os.replace(temp, self.path)
        self.texts[i] = text
        self.rows.discard(i)
        if self.changed(i):
            self.rows.add(i)
        self.stamp = self._stamp()

    def id_at_line(self, line):
        return next((i for i, n in self.where.items() if n == line - 1), None)

    # ---- the list and the form ----------------------------------------------
    @staticmethod
    def group(i):
        return [key for first, key in names.PEOPLE_GROUPS if i >= first][-1]

    def label(self, i):
        return '%3d  %s' % (i, self.get(i))

    def searched(self, i):
        return self.label(i)

    def icon(self, i):
        return QIcon()

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(self.get(i) + (
            '   ● ' + tr('modified') if self.changed(i) else '')))
        column.addWidget(_note(tr('people_' + self.group(i))))
        box = QLineEdit(self.get(i))
        box.setMaximumWidth(240)
        box.editingFinished.connect(lambda: window.commit('text', box.text()))
        if self.changed(i):
            box.setStyleSheet('background: #ffe9c7; color: black')
        window.editors['text'] = box
        column.addWidget(box)
        column.addWidget(QLabel('%s: %s' % (tr('original'),
                                            self.original[i]['text'])))
        column.addWidget(_note(tr('people_help')))
        column.addStretch()
        return page


def _pixmap(png):
    """The QPixmap of a PNG's bytes, a null one if it is none."""
    out = QPixmap()
    out.loadFromData(png)
    return out


def _odd(path):
    """Whether a portrait PNG is there and ends in another colour than the
    export's palettes do."""
    try:
        colours = read_indexed(path)[1]
    except (OSError, ValueError):
        return False
    return tuple(colours[-1]) != tuple(portraits.STRAY)


class _GamePortraits:
    """{portrait: {'png': bytes}} of the ROM's own, drawn when asked."""

    def __init__(self, page):
        self.page = page

    def get(self, i, default=None):
        return self[i] if 0 <= i < self.page.COUNT else default

    def __getitem__(self, i):
        return {'png': self.page.workspace.files.was_data(self.page.rel(i))}


class Portraits:
    name = 'portraits'
    columns = ['png']
    COUNT = 103

    def __init__(self, workspace):
        self.workspace = workspace
        self.folder = workspace.at('portraits')
        self.original = _GamePortraits(self)
        self.drawn = {}             # portrait -> (its file's stamp, QPixmap)
        # a PNG whose last colour is not the export's may be from an old
        # export, whose palettes only the ROM still tells
        if any(_odd(os.path.join(self.folder, name))
               for name in workspace.edited_in('portraits')):
            portraits.upgrade(workspace.rom, self.folder)
        self.load()

    @staticmethod
    def file(i):
        return 'portrait%03d.png' % i

    @classmethod
    def rel(cls, i):
        return 'portraits/' + cls.file(i)

    def path(self, i):
        return self.workspace.find(self.rel(i))

    def picture(self, i):
        """Portrait `i` as the workspace has it, a QPixmap."""
        now = self._stamp(i)
        if i not in self.drawn or self.drawn[i][0] != now:
            self.drawn[i] = now, _pixmap(self.get(i))
        return self.drawn[i][1]

    def _stamp(self, i):
        try:
            s = os.stat(os.path.join(self.folder, self.file(i)))
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def _stamps(self):
        return [self._stamp(i) for i in range(self.COUNT)]

    def load(self):
        self.stamps = self._stamps()
        self.rows = {i for i in range(self.COUNT) if self.changed(i)}

    def reload_if_changed(self):
        if self._stamps() == self.stamps:
            return False
        self.load()
        return True

    def ids(self):
        return list(range(self.COUNT))

    def get(self, i, column='png'):
        return self.workspace.files.data(self.rel(i))

    def changed(self, i, column='png'):
        return self.workspace.edited(self.rel(i))

    def modified(self, i):
        return self.changed(i)

    def check(self, column, data):
        """`data` if the build would take it as this portrait."""
        return data

    def refusal(self, i, path):
        """Why the build would refuse `path` as portrait i, or ''."""
        with tempfile.TemporaryDirectory() as folder:
            try:
                shutil.copyfile(path, os.path.join(folder, self.file(i)))
                portraits.apply(self.workspace.rom, folder)    # as a build
            except (Exception, SystemExit) as e:
                return str(e) or type(e).__name__
        return ''

    def set(self, i, column, data):
        os.makedirs(self.folder, exist_ok=True)
        target = os.path.join(self.folder, self.file(i))
        temp = target + '.tmp'
        with open(temp, 'wb') as f:
            f.write(data)
        os.replace(temp, target)
        self.rows.discard(i)
        if self.changed(i):
            self.rows.add(i)
        self.stamps = self._stamps()

    # ---- the list and the form ----------------------------------------------
    def label(self, i):
        return '%3d' % i

    def searched(self, i):
        return str(i)

    def icon(self, i):
        return QIcon(self.picture(i))

    def choose(self, window, i):
        path = QFileDialog.getOpenFileName(window, window.tr_('replace'), '',
                                           'PNG (*.png)')[0]
        if not path:
            return
        why = self.refusal(i, path)
        if why:
            window.fail(why)
            return
        with open(path, 'rb') as f:
            window.commit('png', f.read())

    def copy_out(self, window, i):
        path = QFileDialog.getSaveFileName(window, window.tr_('export_png'),
                                           self.file(i), 'PNG (*.png)')[0]
        if path:
            shutil.copyfile(self.path(i), path)

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading('%s %d%s' % (tr('portrait'), i, (
            '   ● ' + tr('modified')) if self.changed(i) else '')))
        pictures = QHBoxLayout()
        game = _pixmap(self.original[i]['png'])
        shown = [(tr('now'), self.picture(i))]
        if self.changed(i):
            shown.append((tr('original'), game))
        for title, drawn in shown:
            side = QVBoxLayout()
            side.addWidget(QLabel(title))
            picture = QLabel()
            picture.setPixmap(drawn)
            side.addWidget(picture)
            side.addStretch()
            pictures.addLayout(side)
        pictures.addStretch()
        column.addLayout(pictures)
        size = game.size()
        column.addWidget(_note(tr('portrait_help', size.width(),
                                  size.height())))
        buttons = QHBoxLayout()
        for key, call in (('replace', self.choose),
                          ('export_png', self.copy_out)):
            button = QPushButton(tr(key))
            button.clicked.connect(
                lambda *_, call=call: call(window, i))
            buttons.addWidget(button)
            window.editors[key] = button
        buttons.addStretch()
        column.addLayout(buttons)
        column.addStretch()
        return page
