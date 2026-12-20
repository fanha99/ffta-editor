"""A battle map with its tiles, to place units and deployment tiles by clicking.

The picture is the shipped map's two tile layers; tile (x, y) at height h is a
32x16 diamond centred on (256 + 16*(x-y), 244 + 8*(x+y) - 8*(h-2)) on it
(docs/guide.md)."""
import os
import struct

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ffta.field import mapdata, terrain
from ffta.ui import mapsdata
from ffta.ui.art import ZOOM

SIZE = 512
OUT_OF_PLAY, NO_STANDING = 8, 1
_cache = {}


def _tile(data, at):
    out = []
    for b in data[at:at + 32]:
        out += [b & 0xF, b >> 4]
    return out


def map_picture(workspace, map_id, layers=(1, 0)):
    """The map as a 512x512 image, or None for one there is none of: the ROM's
    own, or the workspace's when it was added or its art edited.  `layers`
    are drawn in that order: 1 the ground, 0 the props."""
    found = _art(workspace, map_id)
    if found is None:
        return None
    key, read = found
    key += layers,
    if key not in _cache:
        _cache[key] = _draw(read(), layers)
    return _cache[key]


def tile_picture(workspace, map_id, bank, across=16):
    """The map's tiles in palette `bank`, `across` a row, and how many banks
    there are; None for a map there is none of."""
    found = _art(workspace, map_id)
    if found is None:
        return None
    data = found[1]()
    colours = _colours(data['palette'])
    tiles = data['tiles']
    count = len(tiles) // 32
    wide, high = across * 8, max(1, (count + across - 1) // across) * 8
    pixels = [0xFF404040 if (x // 8 + y // 8) % 2 else 0xFF505050
              for y in range(high) for x in range(wide)]
    for t in range(count):
        for k, v in enumerate(_tile(tiles, 32 * t)):
            if v and bank * 16 + v < len(colours):
                y = t // across * 8 + k // 8
                pixels[y * wide + t % across * 8 + k % 8] = \
                    colours[bank * 16 + v]
    raw = struct.pack('<%dI' % len(pixels), *pixels)
    image = QImage(raw, wide, high, QImage.Format_ARGB32).copy()
    return image, len(colours) // 16


def _art(workspace, map_id):
    """(cache key, reader) of a map's art, or None."""
    folder = mapsdata.folder_of(workspace, map_id)
    if folder is None:
        return None
    art = ()
    if os.path.isdir(folder):
        art = tuple(x for x in mapsdata.stamp(folder)
                    if x[0] not in ('terrain.tsv', 'map.json'))

    def read():
        if map_id <= terrain.COUNT and _shipped(workspace, folder):
            return mapdata.read_map(workspace.rom, map_id)
        return mapdata.read_dir(folder)

    return (folder, art), read


def _shipped(workspace, folder):
    """Whether the art of a shipped map's folder is as it was extracted."""
    was = os.path.join(workspace.original, 'maps', os.path.basename(folder))
    for name in os.listdir(was):
        if name in ('terrain.tsv', 'map.json'):
            continue
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            return True             # the build completes it from the original
        with open(path, 'rb') as a, open(os.path.join(was, name), 'rb') as b:
            if a.read() != b.read():
                return False
    return True


def _colours(palette):
    return [0xFF000000 | (v & 31) << 19 | (v >> 5 & 31) << 11
            | (v >> 10 & 31) << 3
            for v, in struct.iter_unpack('<H', bytes(palette))]


def _draw(data, layers):
    colours = _colours(data['palette'])
    tiles, base = data['tiles'], data['tile_base']
    moving = {}             # tile number -> pixels of an animation's 1st frame
    for anim in data['anims'].values():
        first = (anim['dest'] & 0xFFFF) // 32
        for k in range(anim['size'] // 32):
            moving[first + k] = _tile(anim['tiles'], 32 * k)
    pixels = [0xFF202020] * (SIZE * SIZE)
    entries = struct.unpack_from('<8192H', data['layers'], 0)
    cache = {}
    for layer in layers:
        for k in range(4096):
            e = entries[layer * 4096 + k]
            if not e:
                continue
            raw = e & 0x3FF
            if raw not in cache:
                t = raw - base
                if 0 <= t < len(tiles) // 32:
                    cache[raw] = _tile(tiles, 32 * t)
                else:
                    cache[raw] = moving.get(raw)
            px = cache[raw]
            if px is None:
                continue
            flip_x, flip_y, bank = e >> 10 & 1, e >> 11 & 1, e >> 12
            left, top = k % 64 * 8, k // 64 * 8
            for y in range(8):
                sy = 7 - y if flip_y else y
                for x in range(8):
                    v = px[sy * 8 + (7 - x if flip_x else x)]
                    if v and bank * 16 + v < len(colours):
                        pixels[(top + y) * SIZE + left + x] = \
                            colours[bank * 16 + v]
    raw = struct.pack('<%dI' % len(pixels), *pixels)
    return QImage(raw, SIZE, SIZE, QImage.Format_ARGB32).copy()


def centre(x, y, height):
    return 256 + 16 * (x - y), 244 + 8 * (x + y) - 8 * (height - 2)


class MapView(QWidget):
    """Shows units and deployment tiles; `clicked(x, y)` names the tile."""
    clicked = Signal(int, int)

    def __init__(self, picture, grid, units, deploy, selected):
        super().__init__()
        self.picture, self.grid = picture, grid
        self.units, self.deploy, self.selected = units, deploy, selected
        points = [centre(x, y, grid[y][x][0]) for y in range(16)
                  for x in range(16) if self.playable(x, y)]
        self.area = QRect(0, 0, SIZE, SIZE)
        if points:          # only the part with tiles, and room around it
            xs, ys = zip(*points)
            self.area = QRect(QPoint(min(xs) - 24, min(ys) - 32),
                              QPoint(max(xs) + 24, max(ys) + 24))
        self.setFixedSize(self.area.size() * ZOOM)
        self.setCursor(Qt.PointingHandCursor)

    def playable(self, x, y):
        height, flags = self.grid[y][x]
        return height > 0 and not flags & OUT_OF_PLAY

    def spot(self, x, y):
        """Where on the widget the centre of a tile is."""
        cx, cy = centre(x, y, self.grid[y][x][0])
        return QPointF((cx - self.area.x()) * ZOOM,
                       (cy - self.area.y()) * ZOOM)

    def diamond(self, x, y):
        c = self.spot(x, y)
        return QPolygonF([c + QPointF(dx * ZOOM, dy * ZOOM) for dx, dy in
                          ((0, -8), (16, 0), (0, 8), (-16, 0))])

    def tile_at(self, point):
        hit = None
        # drawn back to front, so the last one holding the point is on top
        for x, y in sorted(((x, y) for y in range(16) for x in range(16)),
                           key=lambda t: t[0] + t[1]):
            if self.playable(x, y) and self.diamond(x, y).containsPoint(
                    point, Qt.OddEvenFill):
                hit = x, y
        return hit

    def mousePressEvent(self, event):
        hit = self.tile_at(event.position())
        if hit:
            self.clicked.emit(*hit)

    def paintEvent(self, event):
        p = QPainter(self)
        if self.picture:
            p.drawImage(QRect(QPoint(0, 0), self.size()), self.picture,
                        self.area)
        else:
            p.fillRect(self.rect(), QColor('#202020'))
        start = {tuple(t) for t in self.deploy}
        for y in range(16):
            for x in range(16):
                if not self.playable(x, y):
                    continue
                p.setPen(QPen(QColor(255, 255, 255, 70), 1))
                p.setBrush(QColor(0, 120, 255, 120) if (x, y) in start
                           else QColor(0, 0, 0, 110)
                           if self.grid[y][x][1] & NO_STANDING
                           else Qt.NoBrush)
                p.drawPolygon(self.diamond(x, y))
        p.setRenderHint(QPainter.Antialiasing)
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        for n, u in enumerate(self.units):
            x, y = u.get('x'), u.get('y')
            if x is None or y is None or not (0 <= x < 16 and 0 <= y < 16):
                continue
            c = self.spot(x, y)
            p.setPen(QPen(Qt.white, 2))
            p.setBrush(QColor('#e8a000' if n == self.selected else '#c02020'))
            p.drawEllipse(c, 11, 11)
            p.drawText(QRect(int(c.x()) - 12, int(c.y()) - 12, 24, 24),
                       Qt.AlignCenter, u.get('label', str(n + 1)))
