"""Pictures the window shows: item icons (from the workspace's icons/ folder)
and a spell animation being played.  Display only."""
import csv
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap

from ffta.gfx.screens_gba import read_indexed
from ffta.gfx.spells import PLAYABLE
from ffta.ui.spellview import SpellView

ZOOM = 2        # every picture is shown at this multiple of its own size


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

    def preview(self, i, tr):
        """The effect's play button and sound box, dead for one that cannot be
        played."""
        view = SpellView(self.ws, i, tr)
        if i not in PLAYABLE:
            view.button.setEnabled(False)
            view.audible.setEnabled(False)
            view.button.setToolTip(tr('anim_note'))
        return view
