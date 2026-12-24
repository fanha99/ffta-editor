"""The Maps page: paint the terrain of a map, copy a map as a new one, make one
from a picture, or draw one in Tiled."""
import os
import xml.etree.ElementTree as ET

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (QColor, QDesktopServices, QIcon, QImage, QPainter,
                           QPen, QPixmap)
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ffta.field import mapdata
from ffta.pic.bgr import rgb
from ffta.ui import mapsdata
from ffta.ui.art import ZOOM
from ffta.ui.data import engine
from ffta.ui.i18n import words
from ffta.ui.inputs import ComboBox, SpinBox
from ffta.ui.mapview import (MapView, animate, map_motion, map_picture,
                             tile_picture)
from ffta.ui.pages import _heading, _note
from ffta.ui.quests import Game

# what the map's view can show; the first is the one painted on
VIEWS = ('terrain', 'ground', 'props', 'tiles')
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
        self.view, self.bank = 'terrain', 0
        self.tileset = 1
        self.skies = None              # engine/skies.tsv, when asked
        self.new_widgets = {}           # those of the "New…" form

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

    def to_tiled(self, window, i):
        try:
            path, old = self.export_tiled(i)
        except (ValueError, OSError, KeyError) as e:
            window.fail(str(e))
            return
        message = window.tr_('map_exported', path)
        if old:
            message += ' ' + window.tr_('map_exported_old', old)
        window.statusBar().showMessage(message)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def from_tiled(self, window, i):
        start = self.tiled_path(i)
        if not os.path.exists(start):
            start = ''
        path = QFileDialog.getOpenFileName(window, window.tr_('map_tmx'),
                                           start, 'Tiled (*.tmx)')[0]
        if not path:
            return
        try:
            added, recoloured, kept = self.import_tiled(i, path)
        except (ValueError, OSError, KeyError, ET.ParseError) as e:
            window.fail(str(e))
            return
        window.undo.clear()             # its steps predate the file
        window.show_table('maps', i)
        window.statusBar().showMessage(window.tr_(
            'map_imported', added, recoloured, kept))

    def remove_map(self, window, i):
        try:
            if window.tables['quests'].uses_map(i) \
                    or window.tables['shipped'].on_map(i):
                raise ValueError(window.tr_('map_used'))
            out = self.remove(i)
        except (ValueError, OSError) as e:
            window.fail(str(e))
            return
        window.undo.clear()             # its steps may name the map
        window.show_table('maps', i - 1 if self.is_new(i - 1) else None)
        window.statusBar().showMessage(window.tr_('map_removed', out))

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        heading = self.label(i).strip()
        if self.modified(i) and not self.is_new(i):
            heading += '   ● ' + tr('modified')
        column.addWidget(_heading(heading))
        self.battles_row(window, i, column)
        self.scenes_row(window, i, column)
        self.sky_row(window, i, column)

        def button(row, key, call, name=None):
            b = QPushButton(tr(key))
            b.clicked.connect(lambda *_: call())
            row.addWidget(b)
            window.editors[name or key] = b
            return b

        def spin(row, value, top, put, name):
            box = SpinBox()
            box.setRange(0, top)
            box.setValue(value)
            box.valueChanged.connect(put)
            row.addWidget(box)
            window.editors[name] = box
            return box

        def show(name):
            self.view = name
            window.show_form()

        row = QHBoxLayout()
        row.addWidget(QLabel(tr('map_view')))
        views = ComboBox()
        for name in VIEWS:
            views.addItem(tr('map_view_' + name), name)
        views.setCurrentIndex(VIEWS.index(self.view))
        views.activated.connect(lambda *_: show(views.currentData()))
        window.editors['view'] = views
        row.addWidget(views)
        if self.view == 'tiles':
            row.addWidget(QLabel(tr('map_bank')))

            def bank(value):
                self.bank = value
                window.show_form()

            spin(row, self.bank, 7, bank, 'bank')
        row.addStretch()
        column.addLayout(row)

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
        if self.view != 'terrain':      # the brush paints nothing there
            for k in range(row.count()):
                if row.itemAt(k).widget():
                    row.itemAt(k).widget().setEnabled(False)
        column.addWidget(_note(tr('map_help' if self.view == 'terrain'
                                  else 'map_help_' + self.view)))
        try:
            view = self.picture_of(window, i)
        except (ValueError, OSError, KeyError) as e:
            column.addWidget(_note(str(e)))
            column.addStretch()
            return page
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
        if self.is_new(i):
            button(row, 'map_folder', lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(self.folder(i))))
        else:
            button(row, 'export_files',
                   lambda: window.export_files('maps/%03d' % i))
        row.addStretch()
        if not self.is_new(i):
            button(row, 'restore', window.restore_row)
        elif i == self.ids()[-1]:
            button(row, 'map_remove', lambda: self.remove_map(window, i))
        column.addLayout(row)

        row = QHBoxLayout()
        button(row, 'map_tmx_export', lambda: self.to_tiled(window, i))
        button(row, 'map_tmx_import', lambda: self.from_tiled(window, i))
        row.addStretch()
        column.addLayout(row)

        return page

    # ---- a new map ----------------------------------------------------------
    def new_choices(self, window):
        """The ways to make a map, for the "New…" form."""
        tr = window.tr_
        sets = window.tables['tilesets']
        sets.tr_, sets.window = tr, window

        def row(*widgets):
            holder = QWidget()
            line = QHBoxLayout(holder)
            line.setContentsMargins(24, 0, 0, 0)
            for w in widgets:
                line.addWidget(w)
            line.addStretch()
            return holder

        def listed(choices, value):
            box = ComboBox()
            for n, label in choices:
                box.addItem(label, n)
            box.setCurrentIndex(max(0, box.findData(value)))
            box.setSizeAdjustPolicy(
                QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(32)
            return box

        maps = listed([(n, self.label(n).strip()) for n in self.ids()],
                      window.current
                      or window.picked.get(('maps', False)))
        tiles = listed([(n, sets.label(n).strip()) for n in sets.ids()],
                       self.tileset)
        colours = ComboBox()

        def chosen():
            self.tileset = tiles.currentData()
            colours.clear()
            colours.addItems(sets.palettes(self.tileset))
            colours.setVisible(len(sets.palettes(self.tileset)) > 1)

        chosen()
        tiles.currentIndexChanged.connect(lambda *_: chosen())

        area, spins = [QLabel(tr('map_area'))], {}
        for k, name in enumerate(('x0', 'y0', 'x1', 'y1')):
            box = spins['area_' + name] = SpinBox()
            box.setRange(0, 15)
            box.setValue(self.area[k])
            box.valueChanged.connect(
                lambda v, k=k: self.area.__setitem__(k, v))
            area += [QLabel(name), box]

        def copy():
            self.add(window, lambda: self.copy(maps.currentData()))

        def empty():
            self.add(window, lambda: sets.new_map(tiles.currentData(),
                                                  colours.currentIndex()))

        choices = [
            ('copy', tr('new_map_copy'), '', row(maps), copy),
            ('tiles', tr('new_map_tiles'), tr('new_map_tiles_help'),
             row(tiles, colours), empty),
            ('picture', tr('new_map_picture'), '', row(*area),
             lambda: self.choose_picture(window))]
        self.new_widgets = dict(spins, copy_of=maps, new_tileset=tiles,
                                new_palette=colours)
        return choices

    def picture_of(self, window, i):
        """The widget of what is being looked at."""
        if self.view == 'terrain':
            view = TerrainView(map_picture(self.workspace, i),
                               self.grid(i)).fit()
            view.animate(map_motion(self.workspace, i))
            view.clicked.connect(lambda x, y: self.paint_cell(window, x, y,
                                                              view.picking))
            return view
        motion = None
        if self.view == 'tiles':
            image, banks = tile_picture(self.workspace, i, self.bank)
            window.editors['bank'].setMaximum(banks - 1)
        else:
            layers = (1,) if self.view == 'ground' else (0,)
            image = map_picture(self.workspace, i, layers)
            motion = map_motion(self.workspace, i, layers)
        label = QLabel()

        def show(image):
            label.setPixmap(QPixmap.fromImage(
                image.scaled(image.size() * ZOOM)))

        show(image)
        if motion:
            animate(label, motion, show)
        label.setStyleSheet('background: #202020')
        label.setFixedSize(image.size() * ZOOM)
        return label

    def sky_picture(self, number, width, height):
        """Sky gradient `number` as a pixmap, the screen's 160 lines shrunk
        or stretched to `height`."""
        image = QImage(1, mapdata.SKY_LINES, QImage.Format_RGB32)
        if self.skies is None:
            self.skies = {int(r['sky']): [int(w, 16)
                                          for w in r['lines'].split()]
                          for r in engine(self.workspace, 'skies')}
        for y, v in enumerate(self.skies[number]):
            image.setPixel(0, y, QColor(*rgb(v)).rgb())
        return QPixmap.fromImage(image.scaled(width, height))

    def sky_row(self, window, i, column):
        tr = window.tr_
        now = [int(v) for v in self.get(i, mapsdata.SKY).split()]
        row = QHBoxLayout()
        boxes = []
        for k, name in enumerate(('day', 'night')):
            row.addWidget(QLabel(tr('sky_' + name)))
            box = ComboBox()
            box.setIconSize(QSize(24, 24))
            for n in range(mapdata.SKIES):
                box.addItem(QIcon(self.sky_picture(n, 24, 24)), str(n), n)
            box.setCurrentIndex(now[k])
            window.editors['sky_' + name] = box
            boxes.append(box)
            row.addWidget(box)
            preview = QLabel()
            preview.setPixmap(self.sky_picture(now[k], 96, 64))
            preview.setFixedSize(96, 64)
            window.editors['sky_%s_preview' % name] = preview
            row.addWidget(preview)
        for box in boxes:
            box.activated.connect(lambda *_: window.commit(
                mapsdata.SKY, '%d %d' % tuple(b.currentData()
                                              for b in boxes)))
        row.addStretch()
        column.addLayout(row)
        column.addWidget(_note(tr('sky_help')))

    def scenes_row(self, window, i, column):
        """The scenes played on the map, the game's own and the new ones."""
        tr = window.tr_
        here = []               # (page, scene, label)
        for name in ('scenes', 'game_scenes'):
            table = window.tables[name]
            table.tr_, table.window = tr, window
            table.reload_if_changed()
            here += [(name, key, table.label(key)) for key in table.on_map(i)]
        row = QHBoxLayout()
        row.addWidget(QLabel(tr('scenes_here')))
        if not here:
            row.addWidget(QLabel(tr('none')))
        else:
            box = ComboBox()
            box.setMinimumWidth(220)
            box.setSizeAdjustPolicy(
                QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(40)
            for name, key, label in here:
                box.addItem(label, '%s %s' % (name, key))
            window.editors['scenes_here'] = box
            row.addWidget(box)
            b = QPushButton(tr('open_battle'))

            def go():
                name, key = box.currentData().split(' ', 1)
                window.search.clear()
                window.show_table(name, key)

            b.clicked.connect(lambda *_: go())
            window.editors['open_scene'] = b
            row.addWidget(b)
        row.addStretch()
        column.addLayout(row)

    def battles_row(self, window, i, column):
        tr = window.tr_
        shipped = window.tables['shipped']
        shipped.tr_ = tr
        here = shipped.on_map(i)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr('battles_here')))
        if not here:
            row.addWidget(QLabel(tr('none')))
        else:
            box = ComboBox()
            box.setMinimumWidth(220)
            for e in here:
                box.addItem(shipped.label(e).strip(), e)
            window.editors['battles'] = box
            row.addWidget(box)
            b = QPushButton(tr('open_battle'))
            b.clicked.connect(lambda *_: (
                window.search.clear(),
                window.show_table('shipped', box.currentData())))
            window.editors['open_battle'] = b
            row.addWidget(b)
        row.addStretch()
        column.addLayout(row)
