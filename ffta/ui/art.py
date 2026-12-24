"""Pictures the window shows: item icons (from the ROM)
and a spell animation being played.  Display only."""
import functools
import struct

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap

from ffta.gfx import icons
from ffta.gfx.spells import PLAYABLE
from ffta.gfx.spells import assets as spells
from ffta.ui.spellview import SpellView

ZOOM = 2        # every picture is shown at this multiple of its own size


def zoomed(picture):
    """A QPixmap or QImage, ZOOM times as large with its pixels kept sharp."""
    return picture.scaled(picture.width() * ZOOM, picture.height() * ZOOM)


def item_icons(workspace):
    """[QIcon] by item id; empty for an image the icons are not read from."""
    out = []
    try:
        colours = icons.banks(workspace.rom)
        found = icons.load(workspace.rom, icons.ICONS, icons.NIBBLES)
    except (ValueError, IndexError, struct.error, SystemExit):
        return out
    for _, rows in found:
        image = QImage(16, 16, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        for y, row in enumerate(rows):
            for x, p in enumerate(row):
                if p:
                    image.setPixelColor(x, y, QColor(*colours[p][:3]))
        out.append(QIcon(QPixmap.fromImage(zoomed(image))))
    return out
    return out


class Animations:
    def __init__(self, workspace):
        self.ws = workspace

    @functools.cached_property
    def abilities(self):
        """{animation: the names of the abilities that play it}"""
        used = spells.abilities_by_animation(self.ws.rom)
        return {a['id']: used.get(a['id'], [])
                for a in spells.read_animations(self.ws.rom)}

    def label(self, i):
        names = [n for n in self.abilities.get(i, ()) if n not in ('', '-')]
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
