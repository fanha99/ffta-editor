"""The viewer's window: a tree of pictures, one of them drawn, and where its
dots come from.  Reading, building and indexing run off the window's thread and
come back through a queue, so closing the window never waits for them."""
import os
import queue
import threading

import numpy as np
from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter,
    QTabWidget, QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ffta.ui import qpic
from ffta.view import index, kinds, sheet, source
from ffta.view.words import WORDS

CHANGED = QColor('#d9480f')
ROLE = Qt.UserRole


def _column(*widgets, margin=0):
    box = QWidget()
    column = QVBoxLayout(box)
    column.setContentsMargins(margin, margin, margin, margin)
    for w, stretch in widgets:
        if isinstance(w, QHBoxLayout):
            column.addLayout(w, stretch)
        else:
            column.addWidget(w, stretch)
    return box


def _row(*widgets):
    row = QHBoxLayout()
    for w in widgets:
        if w is None:
            row.addStretch()
        else:
            row.addWidget(w)
    return row


def _argb(colours):
    """A colour table: number 0 clear, magenta past the palette."""
    out = [0xFF000000 | r << 16 | g << 8 | b for r, g, b in colours[:256]]
    out += [0xFFFF00FF] * (256 - len(out))
    out[0] = 0
    return out


class Canvas(QWidget):
    """A drawn frame, zoomed with its dots kept square."""
    pointed = Signal(int, int)
    pinned = Signal(int, int)
    released = Signal()
    zoomed = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.image = None
        self.zoom = 4
        self.outlines = []          # QRects, in dots
        self.shaded = []            # tiles no picture shows
        self.marks = []             # [(QRect, colour)]
        self.labels = []            # [(y in dots, text)]
        self.show_outlines = False

    def sizeHint(self):
        if self.image is None:
            return QSize(1, 1)
        return QSize(self.image.width() * self.zoom + 2,
                     self.image.height() * self.zoom + 2)

    def refresh(self):
        self.resize(self.sizeHint())
        self.updateGeometry()
        self.update()

    def _scaled(self, r):
        z = self.zoom
        return QRect(r.x() * z, r.y() * z, r.width() * z, r.height() * z)

    def paintEvent(self, event):
        if self.image is None:
            return
        p = QPainter(self)
        z = self.zoom
        size = QSize(self.image.width() * z, self.image.height() * z)
        area = event.rect().intersected(QRect(0, 0, size.width(),
                                              size.height()))
        step = 8
        for y in range(area.top() // step, area.bottom() // step + 1):
            for x in range(area.left() // step, area.right() // step + 1):
                p.fillRect(QRect(x * step, y * step, step, step).intersected(
                    QRect(0, 0, size.width(), size.height())),
                    QColor('#c8c8c8' if (x + y) % 2 else '#e8e8e8'))
        p.drawImage(QRect(0, 0, size.width(), size.height()), self.image)
        for r in self.shaded:
            r = self._scaled(r)
            p.fillRect(r, QColor(40, 40, 40, 150))
            p.setPen(QPen(QColor(230, 230, 230, 170), 1))
            p.drawLine(r.topLeft(), r.bottomRight())
        if self.show_outlines:
            p.setPen(QPen(QColor('#1c7ed6'), 1))
            for r in self.outlines:
                p.drawRect(self._scaled(r).adjusted(0, 0, -1, -1))
        for r, colour in self.marks:
            p.setPen(QPen(QColor(colour), 2))
            p.drawRect(self._scaled(r))
        p.setPen(self.palette().windowText().color())
        for y, text in self.labels:
            p.drawText(2, y * z - 3, text)

    def mouseMoveEvent(self, event):
        at = event.position()
        self.pointed.emit(int(at.x()) // self.zoom, int(at.y()) // self.zoom)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.released.emit()
        else:
            at = event.position()
            self.pinned.emit(int(at.x()) // self.zoom,
                             int(at.y()) // self.zoom)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.zoomed.emit(1 if event.angleDelta().y() > 0 else -1)
        else:
            super().wheelEvent(event)


class Window(QMainWindow):
    def __init__(self, language='vi'):
        super().__init__()
        self.source = None
        self.state = None
        self.tiles_index = None
        self.listed = {}            # kind -> [(key, name)]
        self.items = {}             # (kind, key) -> QTreeWidgetItem
        self.current = None         # (kind, key)
        self.loaded = None
        self.frame = 0
        self.dot = None             # sheet.Dot under the pointer
        self.pin = None             # (x, y) of the dot kept
        self.busy = False
        self.language = language
        self._turn = 0              # which source the thread works for
        self._results = queue.Queue()
        self._poll = QTimer(self, interval=50)
        self._poll.timeout.connect(self._collect)
        self._clock = QTimer(self, singleShot=True)
        self._clock.timeout.connect(self._tick)
        self.resize(1280, 800)
        self._build_widgets()

    def tr_(self, key, *args):
        text = WORDS[key][self.language == 'vi']
        return text % args if args else text

    # ------------------------------------------------------------- widgets

    def _build_widgets(self):
        tr = self.tr_
        self.setWindowTitle(tr('title'))
        for bar in self.findChildren(QToolBar):
            self.removeToolBar(bar)
            bar.deleteLater()
        bar = self.addToolBar('')
        bar.setMovable(False)
        bar.addAction(tr('open_rom'), self.choose_rom)
        bar.addAction(tr('open_folder'), self.choose_folder)
        self.reload_action = bar.addAction(tr('reload'), self.reload)
        language = QComboBox()
        language.addItem('Tiếng Việt', 'vi')
        language.addItem('English', 'en')
        language.setCurrentIndex(language.findData(self.language))
        language.activated.connect(
            lambda *_: self.set_language(language.currentData()))
        bar.addSeparator()
        bar.addWidget(language)

        self.search = QLineEdit(placeholderText=tr('search'))
        self.search.textChanged.connect(self.filter)
        self.changed_only = QCheckBox(tr('changed_only'))
        self.changed_only.toggled.connect(self.filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(self._picked)
        left = _column((self.search, 0), (self.changed_only, 0),
                       (self.tree, 1), margin=4)

        self.zoom = QSpinBox(minimum=1, maximum=16, value=4, suffix='×')
        self.zoom.valueChanged.connect(self._zoom)
        self.outlines = QCheckBox(tr('outlines'))
        self.outlines.toggled.connect(self._outline)
        self.before = QCheckBox(tr('before'))
        self.before.toggled.connect(lambda *_: self._reshow())
        self.heading = QLabel()
        self.heading.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.canvas = self._canvas()
        self.tile_canvas = self._canvas()
        self.tabs = QTabWidget()
        for canvas, word in ((self.canvas, 'picture'),
                             (self.tile_canvas, 'tiles')):
            area = QScrollArea()
            area.setWidget(canvas)
            self.tabs.addTab(area, tr(word))
        self.tabs.currentChanged.connect(lambda *_: self._draw())
        self.animation = QComboBox()
        self.animation.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.animation.activated.connect(self._animation)
        self.play = QPushButton(tr('play'), checkable=True)
        self.play.toggled.connect(self._play)
        self.strip = QListWidget()
        self.strip.setViewMode(QListWidget.IconMode)
        self.strip.setFlow(QListWidget.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.setMovement(QListWidget.Static)
        self.strip.setIconSize(QSize(64, 64))
        self.strip.setFixedHeight(112)
        self.strip.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.strip.currentRowChanged.connect(self._strip)
        middle = _column(
            (_row(QLabel(tr('zoom')), self.zoom, self.outlines, self.before,
                  None), 0),
            (self.heading, 0), (self.tabs, 1),
            (_row(self.animation, self.play, None), 0), (self.strip, 0),
            margin=4)

        self.palettes = QListWidget()
        self.palettes.setIconSize(QSize(128, 8))
        self.palettes.setWordWrap(True)
        self.palettes.currentRowChanged.connect(lambda *_: self._draw())
        self.info = QLabel(wordWrap=True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.info.setMinimumHeight(170)
        self.also = QListWidget()
        self.also.itemClicked.connect(self._follow)
        right = _column((QLabel(tr('palettes')), 0), (self.palettes, 2),
                        (QLabel(tr('pointer')), 0), (self.info, 0),
                        (QLabel(tr('also')), 0), (self.also, 3), margin=4)

        across = QSplitter(Qt.Horizontal)
        for w in (left, middle, right):
            across.addWidget(w)
        across.setSizes([300, 660, 320])
        across.setStretchFactor(1, 1)
        self.errors = QPlainTextEdit(readOnly=True)
        self.errors.setMaximumHeight(130)
        self.errors.setStyleSheet('color: #c92a2a')
        self.errors.hide()
        self.setCentralWidget(_column((across, 1), (self.errors, 0)))
        self._info()

    def _canvas(self):
        canvas = Canvas()
        canvas.pointed.connect(self._pointed)
        canvas.pinned.connect(self._pin)
        canvas.released.connect(self._release)
        canvas.zoomed.connect(
            lambda step: self.zoom.setValue(self.zoom.value() + step))
        return canvas

    def set_language(self, language):
        self.language = language
        current, frame = self.current, self.frame
        self.play.setChecked(False)
        self._build_widgets()
        self.current = self.loaded = None
        if self.state:
            self._fill()
            self._errors(self.state.errors)
        if current:
            self.show_picture(*current, frame)

    # ------------------------------------------------------------- reading

    def choose_rom(self):
        path = QFileDialog.getOpenFileName(self, self.tr_('choose_rom'), '',
                                           'GBA (*.gba);;* (*)')[0]
        if path:
            self.open(path)

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self,
                                                self.tr_('choose_folder'))
        if path:
            self.open(path)

    def open(self, path):
        self.source = source.Source(path)
        self.state = self.tiles_index = self.loaded = self.current = None
        self.listed, self.items = {}, {}
        self.play.setChecked(False)
        for w in (self.tree, self.palettes, self.also, self.strip,
                  self.animation):
            w.clear()
        self.canvas.image = self.tile_canvas.image = None
        self.canvas.refresh()
        self.tile_canvas.refresh()
        self.heading.clear()
        self.errors.hide()
        self._start()

    def reload(self):
        if self.source and not self.busy:
            self._start()

    def _start(self):
        self._turn += 1
        self.busy = True
        self.reload_action.setEnabled(False)
        text = self.tr_('reading', self.source.path)
        if self.source.workspace and not source._current(self.source.path):
            text += '  ' + self.tr_('old_export')
        self.statusBar().showMessage(text)
        threading.Thread(target=self._work, daemon=True,
                         args=(self._turn, self.source)).start()
        self._poll.start()

    def _work(self, turn, src):
        """In a thread: touches no widget."""
        try:
            state = src.refresh()
            listed = {name: kinds.kind(name).listed(state.image)
                      for name in kinds.KINDS}
            self._results.put((turn, 'state', (state, listed)))
            # its own reader: the window reads the state's meanwhile
            image = kinds.Reader(state.image.rom, state.image.ref)
            self._results.put((turn, 'index', index.build(image)))
        except (Exception, SystemExit) as e:
            self._results.put((turn, 'failed', str(e) or type(e).__name__))

    def _collect(self):
        while not self._results.empty():
            turn, what, value = self._results.get()
            if turn != self._turn:
                continue
            if what == 'state':
                self.state, self.listed = value
                self.tiles_index = None
                current, frame = self.current, self.frame
                self.current = None
                self._fill()
                self._errors(self.state.errors)
                if current in self.items:
                    self.show_picture(*current, frame)
                else:
                    first = next(k for k in self.items)
                    self.show_picture(*first)
                self.statusBar().showMessage(self.tr_('indexing'))
                continue
            self.busy = False
            self.reload_action.setEnabled(True)
            self._poll.stop()
            if what == 'index':
                self.tiles_index = value
                self.statusBar().showMessage(self._done())
                self.filter()
                self._draw()
            else:
                self.errors.setPlainText(self.tr_('failed') + '\n' + value)
                self.errors.show()
                self.statusBar().clearMessage()

    def _done(self):
        name = os.path.basename(self.source.path)
        if self.source.workspace:
            return self.tr_('ready_changed', name, len(self.state.changed))
        return self.tr_('ready', name)

    def _errors(self, errors):
        self.errors.setVisible(bool(errors))
        self.errors.setPlainText(
            '\n'.join([self.tr_('refused'), *errors]) if errors else '')

    # ---------------------------------------------------------------- tree

    def _fill(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        self.items = {}
        self.changed_only.setVisible(self.source.workspace)
        changed = self.state.changed
        for name in kinds.KINDS:
            count = sum(k == name for k, _ in changed)
            top = QTreeWidgetItem(['%s (%d)%s' % (
                self.tr_(name), len(self.listed[name]),
                '  ● %d' % count if count else '')])
            self.tree.addTopLevelItem(top)
            for key, label in self.listed[name]:
                marked = (name, key) in changed
                item = QTreeWidgetItem([('● ' if marked else '') + label])
                item.setData(0, ROLE, (name, key))
                item.setToolTip(0, label)
                if marked:
                    item.setForeground(0, CHANGED)
                    font = item.font(0)
                    font.setBold(True)
                    item.setFont(0, font)
                top.addChild(item)
                self.items[name, key] = item
        self.tree.blockSignals(False)
        self.filter()

    def filter(self, *_):
        """Show the pictures the search and "changed only" leave."""
        text = self.search.text().strip().lower()
        only = self.changed_only.isChecked() and self.source \
            and self.source.workspace
        at = set()                  # pictures with a block at that address
        if self.tiles_index and text.startswith('0x') and len(text) == 10:
            try:
                address = int(text, 16)
            except ValueError:
                address = None
            at = {(k, key) for tile, found in self.tiles_index.items()
                  if tile[0] == address for k, key, _ in found}
        for n in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(n)
            left = 0
            for i in range(top.childCount()):
                item = top.child(i)
                which = item.data(0, ROLE)
                hide = bool(text) and text not in item.text(0).lower() \
                    and which not in at \
                    or bool(only) and which not in self.state.changed
                item.setHidden(hide)
                left += not hide
            top.setHidden(bool(text or only) and not left)
            if text or only:
                top.setExpanded(True)

    def _picked(self, item, _=None):
        which = item and item.data(0, ROLE)
        if which and which != self.current:
            self.show_picture(*which)

    # ------------------------------------------------------------- picture

    def show_picture(self, kind, key, frame=0):
        """Load a picture and draw its frame."""
        self.current = kind, key
        item = self.items.get(self.current)
        if item:
            self.tree.blockSignals(True)
            item.parent().setExpanded(True)
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)
            self.tree.blockSignals(False)
        self.play.setChecked(False)
        self.pin = None
        marked = self.current in self.state.changed
        self.before.setVisible(self.source.workspace)
        self.before.setEnabled(marked and self.current in self._base_keys())
        if not self.before.isEnabled():
            self.before.blockSignals(True)
            self.before.setChecked(False)
            self.before.blockSignals(False)
        self._load(frame)

    def _base_keys(self):
        kind = self.current[0]
        return {(kind, key)
                for key, _ in kinds.kind(kind).listed(self.state.base)}

    def reader(self):
        """The image the picture shown is read from."""
        return self.state.base if self.before.isChecked() else self.state.image

    def _load(self, frame):
        kind, key = self.current
        self.loaded = kinds.load(self.reader(), kind, key)
        self.frame = min(frame, len(self.loaded.shots) - 1)
        if not frame:           # the first frame that shows something
            self.frame = next((n for n, s in enumerate(self.loaded.shots)
                               if s.draw().numbers.any()), 0)
        label = dict(self.listed[kind]).get(key, self.loaded.name)
        self.heading.setText(label)

        row = max(self.palettes.currentRow(), 0)
        self.palettes.blockSignals(True)
        self.palettes.clear()
        used = sorted({int(n) for shot in self.loaded.shots[:8]
                       for n in np.unique(shot.draw().numbers) if n})
        for palette in self.loaded.palettes:
            item = QListWidgetItem('%s\n%s' % (
                palette.name, self.tr_('used_by', palette.users[:90])
                if palette.users else ''))
            item.setToolTip(palette.users)
            item.setIcon(self._swatch(palette.colours, used))
            self.palettes.addItem(item)
        self.palettes.setCurrentRow(row if row < len(self.loaded.palettes)
                                    else 0)
        self.palettes.blockSignals(False)

        self.animation.blockSignals(True)
        self.animation.clear()
        for name in self.loaded.animations:
            self.animation.addItem(name)
        for n, found in enumerate(self.loaded.animations.values()):
            if self.frame in found:
                self.animation.setCurrentIndex(n)
        self.animation.blockSignals(False)
        self.animation.setVisible(len(self.loaded.shots) > 1)
        self._fill_strip()
        self._draw()

    def _swatch(self, colours, used):
        """16 of the colours the picture uses, evenly taken."""
        used = [n for n in used if n < len(colours)]
        shown = [colours[n] for n in used[::max(1, -(-len(used) // 16))]]
        picture = QPixmap(128, 8)
        picture.fill(Qt.transparent)
        p = QPainter(picture)
        for i, colour in enumerate(shown):
            p.fillRect(8 * i, 0, 8, 8, QColor(*colour))
        p.end()
        return QIcon(picture)

    def colours(self):
        row = max(self.palettes.currentRow(), 0)
        return _argb(self.loaded.palettes[row].colours)

    def _frames(self):
        """The frame numbers of the animation chosen."""
        if not self.loaded:
            return []
        return self.loaded.animations.get(self.animation.currentText(), [])

    def _fill_strip(self):
        self.strip.blockSignals(True)
        self.strip.clear()
        frames = self._frames()
        many = len(frames) > 1
        self.strip.setVisible(many)
        self.play.setVisible(many and any(self.loaded.shots[n].duration
                                          for n in frames))
        if many:
            colours, box = self.colours(), self.loaded.box()
            for n in frames:
                shot = self.loaded.shots[n]
                drawn = shot.draw(box)
                picture = QPixmap(64, 64)
                picture.fill(Qt.transparent)
                if drawn.numbers.size:
                    image = qpic.image(drawn.numbers, colours)
                    if image.width() > 64 or image.height() > 64:
                        image = image.scaled(64, 64, Qt.KeepAspectRatio)
                    else:
                        k = min(64 // image.width(), 64 // image.height())
                        image = image.scaled(image.width() * k,
                                             image.height() * k)
                    p = QPainter(picture)
                    p.drawImage((64 - image.width()) // 2,
                                (64 - image.height()) // 2, image)
                    p.end()
                text = str(n) if not shot.duration else '%d · %d' % (
                    n, shot.duration)
                self.strip.addItem(QListWidgetItem(QIcon(picture), text))
            if self.frame in frames:
                self.strip.setCurrentRow(frames.index(self.frame))
        self.strip.blockSignals(False)

    def _draw(self):
        if not self.loaded:
            return
        colours = self.colours()
        tiles = self.tabs.currentIndex() == 1
        canvas = self.tile_canvas if tiles else self.canvas
        canvas.marks, canvas.labels, canvas.shaded = [], [], []
        if tiles:
            shot, areas = sheet.tile_view(self.reader(), self.loaded)
            box = (0, -8, sheet.COLUMNS * 8, 8 + max(
                [p.y + 8 for p in shot.pieces], default=0))
            canvas.labels = [(a.top + 8, '0x%08X %s' % (
                a.block.address + (a.block.offset
                                   if a.block.codec == 'raw' else 0),
                a.block.codec)) for a in areas]
            if self.tiles_index is not None:
                canvas.shaded = [
                    QRect(p.x, p.y + 8, 8, 8) for p in shot.pieces
                    if not self._used(shot, p)]
        else:
            shot, box = self.loaded.shots[self.frame], self.loaded.box()
        self.shot, self.drawn = shot, shot.draw(box)
        drawn = self.drawn
        canvas.image = qpic.image(drawn.numbers, colours) \
            if drawn.numbers.size else None
        canvas.outlines = [QRect(p.x - drawn.left, p.y - drawn.top, p.w, p.h)
                           for p in shot.pieces]
        canvas.show_outlines = self.outlines.isChecked()
        canvas.zoom = self.zoom.value()
        canvas.refresh()
        self._show_dot(self.pin)

    def _used(self, shot, piece):
        """Whether a picture that is not a tile sheet shows the piece's
        tile."""
        found = shot.locate(piece.tile // (piece.bpp // 4))
        return any(entry[0] != 'tilesheets'
                   for key in kinds.tile_keys(*found, shot.bpp)
                   for entry in self.tiles_index.get(key, ()))

    def _reshow(self):
        if self.current:
            self._load(self.frame)

    def _zoom(self, value):
        for canvas in (self.canvas, self.tile_canvas):
            canvas.zoom = value
            canvas.refresh()

    def _outline(self, on):
        for canvas in (self.canvas, self.tile_canvas):
            canvas.show_outlines = on
            canvas.update()

    # ----------------------------------------------------------- animation

    def _animation(self, *_):
        frames = self._frames()
        if frames:
            self.frame = frames[0]
        self._fill_strip()
        self._draw()

    def _strip(self, row):
        frames = self._frames()
        if 0 <= row < len(frames):
            self.frame, self.pin = frames[row], None
            self._draw()

    def _play(self, on):
        self.play.setText(self.tr_('stop' if on else 'play'))
        if on:
            self._tick()
        else:
            self._clock.stop()

    def _tick(self):
        frames = self._frames()
        if not self.play.isChecked() or not frames:
            return
        row = frames.index(self.frame) if self.frame in frames else -1
        row = (row + 1) % len(frames)
        self.strip.setCurrentRow(row)
        duration = self.loaded.shots[frames[row]].duration
        self._clock.start(max(duration, 1) * 1000 // 60)

    # ------------------------------------------------------------- pointer

    def _pointed(self, x, y):
        if self.pin is None:
            self._show_dot((x, y))

    def _pin(self, x, y):
        self.pin = x, y
        self._show_dot(self.pin)

    def _release(self):
        self.pin = None

    def point(self, x, y):
        """Keep the dot (x, y) of what is drawn, and give its sheet.Dot."""
        self._pin(x, y)
        return self.dot

    def _show_dot(self, at):
        if not self.loaded:
            return
        self.dot = at and sheet.dot(self.shot, self.drawn, *at)
        canvas = self.tile_canvas if self.tabs.currentIndex() else self.canvas
        canvas.marks = []
        if self.dot:
            p = self.shot.pieces[self.dot.piece]
            canvas.marks = [
                (QRect(p.x - self.drawn.left, p.y - self.drawn.top, p.w, p.h),
                 '#1c7ed6'),
                (QRect(at[0], at[1], 1, 1), '#e03131')]
        canvas.update()
        self._info()

    def _info(self):
        dot = self.dot if self.loaded else None
        if not dot:
            self.info.setText(self.tr_('pointer_help'))
            self.also.clear()
            return
        tr = self.tr_
        p = self.shot.pieces[dot.piece]
        lines = [tr('colour', dot.number, dot.number >> 4, dot.number & 15)
                 if dot.number else tr('clear')]
        if dot.number:
            r, g, b = self.loaded.palettes[max(
                self.palettes.currentRow(), 0)].colours[dot.number]
            lines.append('RGB %d, %d, %d  #%02X%02X%02X' % (r, g, b, r, g, b))
        lines.append(tr('piece', dot.piece, p.x, p.y, p.w, p.h,
                        (tr('flip_h') if p.hflip else '')
                        + (tr('flip_v') if p.vflip else '')))
        lines.append(tr('tile', dot.tile, dot.x, dot.y))
        if dot.block is None:
            lines.append(tr('no_block'))
        else:
            lines.append(tr('block', dot.block.address, dot.block.codec,
                            dot.block.bpp))
            text = tr('raw', dot.address) if dot.address is not None \
                else tr('packed', dot.offset)
            if dot.block.bpp == 4:
                text += ', ' + tr('nibble_high' if dot.x & 1
                                  else 'nibble_low')
            lines.append(text)
        self.info.setText('\n'.join(lines))
        self._also(dot)

    def _also(self, dot):
        self.also.clear()
        if self.tiles_index is None:
            self.also.addItem(self.tr_('also_wait'))
            return
        names = {(k, key): label for k, found in self.listed.items()
                 for key, label in found}
        for kind, key, frame in index.pictures(self.tiles_index, dot.keys):
            if (kind, key) == self.current:
                continue
            item = QListWidgetItem('%s: %s' % (self.tr_(kind),
                                               names.get((kind, key), key)))
            item.setData(ROLE, (kind, key, frame))
            item.setToolTip(item.text())
            self.also.addItem(item)
        if not self.also.count():
            self.also.addItem(self.tr_('also_none'))

    def _follow(self, item):
        which = item.data(ROLE)
        if which:
            self.search.clear()
            self.changed_only.setChecked(False)
            self.tabs.setCurrentIndex(0)
            self.show_picture(*which)
