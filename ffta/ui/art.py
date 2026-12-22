"""Pictures the window shows: item icons (from the workspace's icons/ folder)
and what a spell animation loads (from spells/).  Display only."""
import csv
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ffta.gfx.screens_gba import read_indexed
from ffta.gfx.spells import PLAYABLE
from ffta.ui.spellview import SpellView

ZOOM = 2        # every picture is shown at this multiple of its own size
SHOWN = 12      # tile pictures and colour rows one preview holds at most


def zoomed(picture):
    """A QPixmap or QImage, ZOOM times as large with its pixels kept sharp."""
    return picture.scaled(picture.width() * ZOOM, picture.height() * ZOOM)


def item_icons(workspace):
    """[QIcon] by item id; empty for an image the icons are not read from."""
    out = []
    while True:
        path = workspace.find('icons/items/%03d.png' % len(out))
        if not os.path.isfile(path):
            return out
        rows, colours = read_indexed(path)
        image = QImage(16, 16, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        for y, row in enumerate(rows):
            for x, p in enumerate(row):
                if p:
                    image.setPixelColor(x, y, QColor(*colours[p][:3]))
        out.append(QIcon(QPixmap.fromImage(zoomed(image))))
    return out


def _table(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


class Animations:
    def __init__(self, workspace):
        self.ws = workspace
        self.abilities = {int(r['animation']): r['abilities'] for r in _table(
            workspace.find('spells/animations.tsv'))}

    def label(self, i):
        names = [n for n in self.abilities.get(i, '').split(', ')
                 if n not in ('', '-')]
        more = ' +%d' % (len(names) - 3) if len(names) > 3 else ''
        return '%d · %s%s' % (i, ', '.join(names[:3]), more)

    def _using(self, name, i):
        return [r for r in _table(self.ws.find('spells/' + name))
                if str(i) in (r.get('animations') or '').split()]

    def colours(self, i):
        """[[RRGGBB]] the rows of colours animation `i` loads."""
        return [[r['c%d' % k] for k in range(16) if r.get('c%d' % k)]
                for r in self._using('palettes.tsv', i)]

    def pictures(self, i):
        """Paths of the tile pictures animation `i` loads."""
        paths = [self.ws.find('spells/tiles/%s.png' % r['tiles'][2:])
                 for r in self._using('tiles.tsv', i)]
        return [p for p in paths if os.path.isfile(p)]

    def preview(self, i, tr):
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 8, 0, 0)

        def note(text):
            label = QLabel(text)
            label.setWordWrap(True)
            column.addWidget(label)

        if i in PLAYABLE:
            column.addWidget(SpellView(self.ws, i, tr))
        else:
            note(tr('anim_note'))
        colours, pictures = self.colours(i), self.pictures(i)
        if not colours and not pictures:
            note(tr('anim_nothing'))
        if colours:
            note(tr('anim_colours', len(colours)))
        for row in colours[:SHOWN]:
            strip = QPixmap(18 * len(row), 16)
            strip.fill(Qt.transparent)
            painter = QPainter(strip)
            for k, value in enumerate(row):
                painter.fillRect(18 * k, 0, 16, 16, QColor('#' + value))
            painter.end()
            label = QLabel()
            label.setPixmap(strip)
            column.addWidget(label)
        if pictures:
            note(tr('anim_pictures', len(pictures)))
        for path in pictures[:SHOWN]:
            picture = QPixmap(path)
            label = QLabel()
            label.setPixmap(zoomed(picture))
            line = QHBoxLayout()
            line.addWidget(label)
            line.addStretch()
            column.addLayout(line)
        return box
