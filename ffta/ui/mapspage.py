"""The Maps page: paint the terrain of a map, copy a map as a new one, or make
one from a picture."""
from PySide6.QtCore import QPoint, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSpinBox, QVBoxLayout,
                               QWidget)

from ffta.ui import mapsdata
from ffta.ui.art import ZOOM
from ffta.ui.i18n import words
from ffta.ui.mapview import MapView, map_picture
from ffta.ui.pages import _heading, _note
from ffta.ui.quests import Game

# the colour of a tile for each flag; the first that is set wins
COLOURS = ((8, QColor(0, 0, 0, 170)), (1, QColor(200, 40, 40, 130)),
           (2, QColor(0, 120, 255, 130)), (4, QColor(200, 80, 220, 130)))


class TerrainView(MapView):
    """Every cell of the grid with its height; a click paints or picks one."""

    def __init__(self, picture, grid):
        super().__init__(picture, grid, [], [], -1)
        self.picking = False

    def playable(self, x, y):
        return True                 # a cell without a tile can be given one

    def spot(self, x, y):
        height = self.grid[y][x][0] or 2
        cx, cy = 256 + 16 * (x - y), 244 + 8 * (x + y) - 8 * (height - 2)
        return QPoint((cx - self.area.x()) * ZOOM,
                      (cy - self.area.y()) * ZOOM).toPointF()

    def fit(self):
        """Room for every cell at the height it has."""
        points = [(256 + 16 * (x - y),
                   244 + 8 * (x + y) - 8 * ((self.grid[y][x][0] or 2) - 2))
                  for y in range(16) for x in range(16)]
        xs, ys = zip(*points)
        self.area = QRect(QPoint(min(xs) - 24, min(ys) - 16),
                          QPoint(max(xs) + 24, max(ys) + 16))
        self.setFixedSize(self.area.size() * ZOOM)
        return self

    def mousePressEvent(self, event):
        self.picking = event.button() == Qt.RightButton
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#202020'))
        if self.picture:
            seen = self.area.intersected(self.picture.rect())
            p.drawImage(QRect((seen.topLeft() - self.area.topLeft()) * ZOOM,
                              seen.size() * ZOOM), self.picture, seen)
        font = p.font()
        font.setPixelSize(6 * ZOOM)
        p.setFont(font)
        for total in range(31):         # back to front
            for x in range(max(0, total - 15), min(15, total) + 1):
                y = total - x
                height, flags = self.grid[y][x]
                p.setPen(QPen(QColor(255, 255, 255, 90 if height else 30), 1))
                p.setBrush(next((c for bit, c in COLOURS
                                 if height and flags & bit), Qt.NoBrush))
                p.drawPolygon(self.diamond(x, y))
                if height:
                    c = self.spot(x, y).toPoint()
                    box = QRect(c - QPoint(16, 10), c + QPoint(16, 10))
                    p.setPen(Qt.black)      # read on snow as on lava
                    p.drawText(box.translated(1, 1), Qt.AlignCenter,
                               str(height))
                    p.setPen(Qt.white)
                    p.drawText(box, Qt.AlignCenter, str(height))


class MapsPage(mapsdata.Maps):
    tr_ = staticmethod(words('en'))     # the window sets its own
    restorable = False                  # the form has its own button

    def __init__(self, workspace):
        super().__init__(workspace)
        self.brush_height, self.brush_flags = 2, 0
        self.area = [2, 2, 13, 13]      # the standing tiles of a picture map
        self.scroll, self.scrolled = None, (None, 0, 0)

    def places(self):
        if not hasattr(self, '_places'):
            self._places = Game(self.workspace).map_places
        return self._places

    def label(self, i):
        if self.is_new(i):
            return '%3d  %s' % (i, self.tr_(
                'map_new', self.listed[i - mapsdata.terrain.COUNT - 1]))
        return '%3d  %s' % (i, self.places().get(i, ''))

    def searched(self, i):
        return self.label(i)

    def icon(self, i):
        return QIcon()

    def paint_cell(self, window, x, y, pick):
        column = 'cell %d %d' % (x, y)
        if pick:
            h, flags = (int(v) for v in self.get(window.current,
                                                 column).split('/'))
            self.brush_height, self.brush_flags = h, flags
            window.show_form()
            return
        window.commit(column, '%d/%d' % (self.brush_height, self.brush_flags))

    def add(self, window, make):
        """Run `make` and show the map it gives, or say why it gave none."""
        try:
            i = make()
        except (ValueError, OSError) as e:
            window.fail(str(e))
            return
        window.show_table('maps', i)

    def choose_picture(self, window):
        path = QFileDialog.getOpenFileName(window, window.tr_('map_picture'),
                                           '', 'PNG (*.png)')[0]
        if path:
            self.add(window, lambda: self.from_picture(path, tuple(self.area)))

    def remove_map(self, window, i):
        try:
            if window.tables['quests'].uses_map(i):
                raise ValueError(window.tr_('map_used'))
            out = self.remove(i)
        except (ValueError, OSError) as e:
            window.fail(str(e))
            return
        window.undo.clear()             # its steps may name the map
        window.show_table('maps', i - 1)
        window.statusBar().showMessage(window.tr_('map_removed', out))

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        heading = self.label(i).strip()
        if self.modified(i) and not self.is_new(i):
            heading += '   ● ' + tr('modified')
        column.addWidget(_heading(heading))

        def button(row, key, call, name=None):
            b = QPushButton(tr(key))
            b.clicked.connect(lambda *_: call())
            row.addWidget(b)
            window.editors[name or key] = b
            return b

        def spin(row, value, top, put, name):
            box = QSpinBox()
            box.setRange(0, top)
            box.setValue(value)
            box.valueChanged.connect(put)
            row.addWidget(box)
            window.editors[name] = box
            return box

        row = QHBoxLayout()
        row.addWidget(QLabel(tr('map_height')))
        spin(row, self.brush_height, 31,
             lambda v: setattr(self, 'brush_height', v), 'brush_height')
        for bit in mapsdata.FLAGS:
            box = QCheckBox(tr('map_flag_%d' % bit))
            box.setChecked(bool(self.brush_flags & bit))
            box.toggled.connect(lambda on, bit=bit: setattr(
                self, 'brush_flags',
                self.brush_flags | bit if on else self.brush_flags & ~bit))
            row.addWidget(box)
            window.editors['brush_flag_%d' % bit] = box
        row.addStretch()
        column.addLayout(row)
        column.addWidget(_note(tr('map_help')))
        try:
            picture = map_picture(self.workspace, i)
            grid = self.grid(i)
        except (ValueError, OSError, KeyError) as e:
            column.addWidget(_note(str(e)))
            column.addStretch()
            return page
        view = TerrainView(picture, grid).fit()
        view.clicked.connect(lambda x, y: self.paint_cell(window, x, y,
                                                          view.picking))
        window.editors['map_view'] = view
        # stay where the user scrolled to, unless the map is another one
        if self.scroll is not None:
            try:
                self.scrolled = (self.scrolled[0],
                                 self.scroll.horizontalScrollBar().value(),
                                 self.scroll.verticalScrollBar().value())
            except RuntimeError:        # Qt has deleted it
                pass
        area = self.scroll = QScrollArea()
        area.setWidget(view)
        shown, across, down = self.scrolled
        if shown != i:
            across, down = (view.width() - 600) // 2, 0
        self.scrolled = i, across, down
        QTimer.singleShot(0, area, lambda: (
            area.horizontalScrollBar().setValue(across),
            area.verticalScrollBar().setValue(down)))
        column.addWidget(area, 1)

        row = QHBoxLayout()
        button(row, 'map_copy',
               lambda: self.add(window, lambda: self.copy(i)))
        button(row, 'map_folder', lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(self.folder(i))))
        row.addStretch()
        if not self.is_new(i):
            button(row, 'restore', window.restore_row)
        elif i == self.ids()[-1]:
            button(row, 'map_remove', lambda: self.remove_map(window, i))
        column.addLayout(row)

        row = QHBoxLayout()
        button(row, 'map_from_picture', lambda: self.choose_picture(window))
        row.addWidget(QLabel(tr('map_area')))
        for k, name in enumerate(('x0', 'y0', 'x1', 'y1')):
            row.addWidget(QLabel(name))
            spin(row, self.area[k], 15,
                 lambda v, k=k: self.area.__setitem__(k, v), 'area_' + name)
        row.addStretch()
        column.addLayout(row)
        return page
