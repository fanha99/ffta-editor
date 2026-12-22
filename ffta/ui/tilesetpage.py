"""The Map tiles page: the tile sets of the game and pictures added as sets.
Writes tilesets/tNN.png in the workspace."""
import os
import re
import shutil

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ffta.field import mapdata, picmap, tilesets
from ffta.ui.art import ZOOM
from ffta.ui.data import reference
from ffta.ui.i18n import words
from ffta.ui.pages import _heading, _note

FOLDER = 'tilesets'


def _picture(tiles, palette, banks, first=0):
    """The tiles from number `first` on, 32 a row, each in its bank."""
    colours = [(v & 31) << 3 | (v & 0x3E0) << 6 | (v & 0x7C00) << 9
               for v in (int.from_bytes(palette[i:i + 2], 'little')
                         for i in range(0, len(palette), 2))]
    count = len(tiles) // 32
    wide, high = 8 * tilesets.ACROSS, 8 * max(1, -(-count // tilesets.ACROSS))
    image = QImage(wide, high, QImage.Format_RGB32)
    image.fill(0x404040)
    for t in range(count):
        bank = banks.get(first + t, 0)
        x0, y0 = t % tilesets.ACROSS * 8, t // tilesets.ACROSS * 8
        for k in range(64):
            v = tiles[32 * t + k // 2] >> 4 * (k & 1) & 15
            if v and bank * 16 + v < len(colours):
                image.setPixel(x0 + k % 8, y0 + k // 8,
                               0xFF000000 | colours[bank * 16 + v])
    return image


class TilesetsPage:
    name = 'tilesets'
    error = None
    fields, columns = {}, []
    restorable = False
    tr_ = staticmethod(words('en'))     # the window sets its own

    def __init__(self, workspace, maps):
        self.workspace, self.maps = workspace, maps
        self.palette = 0
        self.drawn, self.read = {}, {}
        self.sets = []              # [[maps of each palette]] of each set
        for r in reference(workspace, 'tilesets'):
            if int(r['palette']) == 0:
                self.sets.append([])
            self.sets[-1].append([int(m) for m in r['maps'].split()])
        self.listed = self._listing()

    # ---- which sets there are -----------------------------------------------
    def shipped(self):
        return self.sets

    def _map(self, map_id):
        """Shipped map `map_id` as the game has it: the sets are the game's."""
        if map_id not in self.read:
            self.read[map_id] = mapdata.read_dir(os.path.join(
                self.workspace.original, 'maps', '%03d' % map_id))
        return self.read[map_id]

    def _listing(self):
        root = self.workspace.at(FOLDER)
        names = os.listdir(root) if os.path.isdir(root) else []
        return tuple(sorted(int(m[1]) for m in (
            re.fullmatch(r't(\d\d)\.png', n) for n in names) if m))

    def ids(self):
        self.listed = self._listing()
        n = len(self.shipped())
        return list(range(1, n + 1)) + [n + k for k in self.listed]

    def is_new(self, i):
        return i > len(self.shipped())

    def path(self, i):
        return self.workspace.at('%s/t%02d.png'
                                 % (FOLDER, i - len(self.shipped())))

    def used_by(self, i):
        return [] if self.is_new(i) else \
            sorted(m for maps in self.shipped()[i - 1] for m in maps)

    def palettes(self, i):
        """A name for each palette of set `i`."""
        if self.is_new(i):
            return ['']
        return [self.tr_('tiles_shipped', _numbers(maps))
                for maps in self.shipped()[i - 1]]

    # ---- the table the window wants -----------------------------------------
    def label(self, i):
        if self.is_new(i):
            return '%3d  %s' % (i, self.tr_('tiles_added'))
        places = self.maps.places()
        names = list(dict.fromkeys(filter(None, map(places.get,
                                                    self.used_by(i)))))
        return '%3d  %s  %s' % (
            i, self.tr_('tiles_shipped', _numbers(self.used_by(i))),
            ', '.join(names[:2]) + (', …' if len(names) > 2 else ''))

    def searched(self, i):
        places = self.maps.places()
        return ' '.join([self.label(i)]
                        + [places.get(m, '') for m in self.used_by(i)])

    def icon(self, i):
        return QIcon()

    def modified(self, i):
        return self.is_new(i)

    @property
    def rows(self):
        return [i for i in self.ids() if self.is_new(i)]

    def reload_if_changed(self):
        before, self.listed = self.listed, self._listing()
        return before != self.listed

    # ---- changes ------------------------------------------------------------
    def add_picture(self, path):
        """Keep the picture at `path` as a new set; returns its id."""
        tilesets.from_picture(picmap.read_png(path))    # refuses what will not do
        number = max(self._listing(), default=0) + 1
        if number > 99:
            raise ValueError('no room for another set of tiles')
        os.makedirs(self.workspace.at(FOLDER), exist_ok=True)
        i = len(self.shipped()) + number
        shutil.copyfile(path, self.path(i))
        return i

    def remove(self, i):
        out = self.maps._aside(os.path.basename(self.path(i)))
        shutil.move(self.path(i), out)
        return out

    def new_map(self, i, palette=0):
        """An empty map with set `i`; returns the map's id."""
        area = tuple(self.maps.area)
        if self.is_new(i):
            data = tilesets.map_of_picture(picmap.read_png(self.path(i)), area)
            return self.maps.from_tiles(data, self.path(i))
        first = self.shipped()[i - 1][palette][0]
        data = tilesets.empty_map(self._map(first), area)
        return self.maps.from_tiles(data)

    # ---- the form -----------------------------------------------------------
    def picture(self, i, palette):
        if self.is_new(i):
            tiles, colours, banks = tilesets.from_picture(
                picmap.read_png(self.path(i)))
            row = 32 * tilesets.ACROSS          # the blank row ahead of them
            return _picture(tiles[row:], colours, banks, tilesets.ACROSS)
        if (i, palette) not in self.drawn:
            maps = self.shipped()[i - 1][palette]
            data = self._map(maps[0])
            self.drawn[i, palette] = _picture(
                data['tiles'], data['palette'],
                tilesets.banks_of([self._map(m)['layers'] for m in maps]),
                data['tile_base'])
        return self.drawn[i, palette]

    def choose_picture(self, window):
        path = QFileDialog.getOpenFileName(window, window.tr_('tiles_picture'),
                                           '', 'PNG (*.png)')[0]
        if not path:
            return
        try:
            i = self.add_picture(path)
        except (ValueError, OSError) as e:
            window.fail(str(e))
            return
        window.search.clear()
        window.show_table('tilesets', i)

    def drop(self, window, i):
        out = self.remove(i)
        before = i - 1
        window.show_table('tilesets', before if self.is_new(before) else None)
        window.statusBar().showMessage(window.tr_('map_removed', out))

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(self.label(i).strip()))
        palettes = self.palettes(i)
        self.palette = min(self.palette, len(palettes) - 1)

        def button(row, key, call):
            b = QPushButton(tr(key))
            b.clicked.connect(lambda *_: call())
            row.addWidget(b)
            window.editors[key] = b

        here = self.used_by(i)
        if here:
            row = QHBoxLayout()
            row.addWidget(QLabel(tr('tiles_used')))
            box = QComboBox()
            for m in here:
                box.addItem(self.maps.label(m).strip(), m)
            window.editors['tiles_maps'] = box
            row.addWidget(box)
            button(row, 'open_battle', lambda: (
                window.search.clear(),
                window.show_table('maps', box.currentData())))
            row.addStretch()
            column.addLayout(row)
        if len(palettes) > 1:
            row = QHBoxLayout()
            row.addWidget(QLabel(tr('tiles_palette')))
            box = QComboBox()
            box.addItems(palettes)
            box.setCurrentIndex(self.palette)

            def pick(k):
                self.palette = k
                window.show_form()

            box.activated.connect(pick)
            window.editors['tiles_palette'] = box
            row.addWidget(box)
            row.addStretch()
            column.addLayout(row)
        column.addWidget(_note(tr('tiles_help')))
        try:
            image = self.picture(i, self.palette)
        except (ValueError, OSError, KeyError) as e:
            column.addWidget(_note(str(e)))
            image = None
        if image:
            label = QLabel()
            label.setPixmap(QPixmap.fromImage(image.scaled(image.size() * ZOOM)))
            label.setFixedSize(image.size() * ZOOM)
            label.setAlignment(Qt.AlignTop)
            window.editors['tiles_view'] = label
            area = QScrollArea()
            area.setWidget(label)
            column.addWidget(area, 1)

        row = QHBoxLayout()
        button(row, 'tiles_new_map', lambda: self.maps.add(
            window, lambda: self.new_map(i, self.palette)))
        row.addStretch()
        if self.is_new(i):
            button(row, 'tiles_remove', lambda: self.drop(window, i))
        column.addLayout(row)
        return page


def _numbers(ids):
    """'1, 4-7, 9'"""
    out = []
    for m in sorted(ids):
        if out and m == out[-1][1] + 1:
            out[-1][1] = m
        else:
            out.append([m, m])
    return ', '.join(str(a) if a == b else '%d-%d' % (a, b) for a, b in out)
