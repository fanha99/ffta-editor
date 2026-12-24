"""A battle map with its tiles, to place units and deployment tiles by clicking.

The picture is the shipped map's two tile layers; tile (x, y) at height h is a
32x16 diamond centred on (256 + 16*(x-y), 244 + 8*(x+y) - 8*(h-2)) on it
(docs/guide.md)."""
import os
import struct
from array import array

from PySide6.QtCore import (QElapsedTimer, QPoint, QPointF, QRect, Qt, QTimer,
                            Signal)
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ffta.field import mapdata, terrain
from ffta.pic.bgr import rgb
from ffta.ui import mapsdata
from ffta.ui.art import ZOOM

SIZE = 512
OUT_OF_PLAY, NO_STANDING = 8, 1
_cache = {}
_BLANK = array('I', [0xFF202020]) * 8


def _tile(data, at):
    out = []
    for b in data[at:at + 32]:
        out += [b & 0xF, b >> 4]
    return out


def map_picture(workspace, map_id, layers=(1, 0)):
    """The map as a 512x512 image, or None for one there is none of: the ROM's
    own, or the workspace's when it was added or its art edited.  `layers`
    are drawn in that order: 1 the ground, 0 the props."""
    drawn = _drawn(workspace, map_id, layers)
    return drawn and drawn[2]


def map_motion(workspace, map_id, layers=(1, 0)):
    """A Motion of the map, or None where nothing of it moves."""
    drawn = _drawn(workspace, map_id, layers)
    if drawn is None or not drawn[0].moving:
        return None
    return Motion(*drawn[:2])


def _drawn(workspace, map_id, layers):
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
            return mapdata.read_dir(os.path.join(
                workspace.original, 'maps', os.path.basename(folder)))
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
    return [0xFF000000 | r << 16 | g << 8 | b
            for r, g, b in (rgb(v) for v, in
                            struct.iter_unpack('<H', bytes(palette)))]


class _Cells:
    """A map drawn 8x8 cell by cell, so that only what moves is drawn anew."""

    def __init__(self, data, layers, blank=_BLANK):
        self.blank = blank
        self.colours = _colours(data['palette'])
        self.tiles, self.base = data['tiles'], data['tile_base']
        self.layers = layers
        self.entries = struct.unpack_from('<8192H', data['layers'], 0)
        # animations: (first VRAM tile, tiles, pixels, [(duration, offset)])
        self.anims = [((a['dest'] & 0xFFFF) // 32, a['size'] // 32,
                       a['tiles'], a['frames'])
                      for _, a in sorted(data['anims'].items())]
        moved = {first + k for first, count, _, _ in self.anims
                 for k in range(count)}
        self.moving = [k for k in range(4096)
                       if any(self.entries[n * 4096 + k]
                              and self.entries[n * 4096 + k] & 0x3FF in moved
                              for n in layers)]

    def frames(self, ticks):
        """The frame each animation shows `ticks` screen frames in."""
        found = []
        for _, _, _, frames in self.anims:
            left = ticks % (sum(d for d, _ in frames) or 1)
            for n, (duration, _) in enumerate(frames):
                if left < duration:
                    break
                left -= duration
            found.append(n)
        return tuple(found)

    def draw(self, pixels, cells, shown):
        """Draw `cells` into `pixels` with the animations at frames `shown`."""
        moving = {}             # VRAM tile -> (pixels, offset)
        for (first, count, tiles, frames), n in zip(self.anims, shown):
            for k in range(count):
                moving[first + k] = tiles, 32 * (frames[n][1] + k)
        cache = {}
        for k in cells:
            left, top = k % 64 * 8, k // 64 * 8
            for y in range(8):
                at = (top + y) * SIZE + left
                pixels[at:at + 8] = self.blank
            for layer in self.layers:
                e = self.entries[layer * 4096 + k]
                if not e:
                    continue
                raw = e & 0x3FF
                if raw not in cache:
                    t = raw - self.base
                    if raw in moving:       # it is copied over what was there
                        cache[raw] = _tile(*moving[raw])
                    elif 0 <= t < len(self.tiles) // 32:
                        cache[raw] = _tile(self.tiles, 32 * t)
                    else:
                        cache[raw] = None
                px = cache[raw]
                if not px:
                    continue
                flip_x, flip_y, bank = e >> 10 & 1, e >> 11 & 1, e >> 12
                for y in range(8):
                    sy = 7 - y if flip_y else y
                    for x in range(8):
                        v = px[sy * 8 + (7 - x if flip_x else x)]
                        if v and bank * 16 + v < len(self.colours):
                            pixels[(top + y) * SIZE + left + x] = \
                                self.colours[bank * 16 + v]


def _image(pixels):
    return QImage(pixels.tobytes(), SIZE, SIZE, QImage.Format_ARGB32).copy()


def _draw(data, layers):
    """(cells, pixels, image) of a map at the start of its animations."""
    cells = _Cells(data, layers)
    pixels = array('I', [0xFF202020]) * (SIZE * SIZE)
    cells.draw(pixels, range(4096), cells.frames(0))
    return cells, pixels, _image(pixels)


class Motion:
    """A map's picture as its water and lava move."""

    def __init__(self, cells, pixels):
        self.cells, self.pixels = cells, pixels[:]
        self.shown = cells.frames(0)
        self.image = _image(self.pixels)

    def at(self, ticks):
        """Draw the picture `ticks` screen frames in; False if it is as was."""
        shown = self.cells.frames(ticks)
        if shown == self.shown:
            return False
        self.shown = shown
        self.cells.draw(self.pixels, self.cells.moving, shown)
        self.image = _image(self.pixels)
        return True


def animate(widget, motion, show):
    """Call `show(image)` as `motion` changes, for as long as `widget` lives."""
    clock, timer = QElapsedTimer(), QTimer(widget)

    def tick():
        if motion.at(clock.elapsed() * 60 // 1000):     # 60 frames a second
            show(motion.image)

    clock.start()
    timer.timeout.connect(tick)
    timer.start(50)


def _opaque(picture):
    """The part of `picture` that is not clear."""
    xs, ys = [], []
    for y in range(picture.height()):
        for x in range(picture.width()):
            if picture.pixel(x, y) >> 24:
                xs.append(x)
                ys.append(y)
    if not xs:
        return picture.rect()
    return QRect(QPoint(min(xs), min(ys)), QPoint(max(xs), max(ys)))


def centre(x, y, height):
    return 256 + 16 * (x - y), 244 + 8 * (x + y) - 8 * (height - 2)


class MapView(QWidget):
    """Shows units and deployment tiles; `clicked(x, y)` names the tile.

    A unit with a 'picture' (a QImage) stands on its tile as that, any other
    is a numbered disc."""
    clicked = Signal(int, int)

    def __init__(self, picture, grid, units, deploy, selected):
        super().__init__()
        self.picture, self.grid = picture, grid
        self.units, self.deploy, self.selected = units, deploy, selected
        self.pick_units = True      # off: a click is on the tile, not a unit
        points = [centre(x, y, grid[y][x][0]) for y in range(16)
                  for x in range(16) if self.playable(x, y)]
        self.area = QRect(0, 0, SIZE, SIZE)
        if points:          # only the part with tiles, and room around it
            xs, ys = zip(*points)
            self.area = QRect(QPoint(min(xs) - 24, min(ys) - 48),
                              QPoint(max(xs) + 24, max(ys) + 24))
        self.setFixedSize(self.area.size() * ZOOM)
        self.setCursor(Qt.PointingHandCursor)
        self.ticks = 0
        self.moving = [u['picture'] for u in units
                       if len(getattr(u.get('picture'), 'frames', ())) > 1]
        self.boxes = {}             # id of a picture -> its opaque part
        if self.moving:
            self._stir()

    def _stir(self):
        """Play the units' standing poses for as long as the view lives."""
        clock, timer = QElapsedTimer(), QTimer(self)

        def tick():
            now = clock.elapsed() * 60 // 1000      # 60 frames a second
            if any(p.index(now) != p.index(self.ticks) for p in self.moving):
                self.ticks = now
                self.update()

        clock.start()
        timer.timeout.connect(tick)
        timer.start(50)

    def animate(self, motion):
        """Move the picture as `motion` does; None leaves it still."""
        if motion:
            def show(image):
                self.picture = image
                self.update()
            animate(self, motion, show)
        return self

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

    def standing(self):
        """[(number, unit, tile)] of the units on the map, back to front."""
        found = []
        for n, u in enumerate(self.units):
            x, y = u.get('x'), u.get('y')
            if x is not None and y is not None and 0 <= x < 16 and 0 <= y < 16:
                found.append((n, u, (x, y)))
        return sorted(found, key=lambda f: (sum(f[2]), f[0] == self.selected))

    def stands(self, picture, x, y):
        """Where on the widget a unit's picture goes: feet on the tile."""
        box = self.boxes.get(id(picture))
        if box is None:
            box = self.boxes[id(picture)] = _opaque(picture)
        c = self.spot(x, y)
        return QPoint(int(c.x()) - (box.x() * 2 + box.width()) * ZOOM // 2,
                      int(c.y()) - (box.y() + box.height() - 4) * ZOOM)

    def unit_at(self, point):
        """The tile of the frontmost unit whose picture is under `point`."""
        for _, u, tile in reversed(self.standing()):
            picture = u.get('picture')
            if picture:
                at = (QPointF(point).toPoint()
                      - self.stands(picture, *tile)) / ZOOM
                if picture.rect().contains(at) \
                        and picture.pixelColor(at).alpha():
                    return tile
        return None

    def mousePressEvent(self, event):
        hit = self.unit_at(event.position()) if self.pick_units else None
        hit = hit or self.tile_at(event.position())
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
                p.setBrush(QColor(232, 160, 0, 170)
                           if (x, y) == self.chosen()
                           else QColor(0, 120, 255, 120) if (x, y) in start
                           else QColor(0, 0, 0, 110)
                           if self.grid[y][x][1] & NO_STANDING
                           else Qt.NoBrush)
                p.drawPolygon(self.diamond(x, y))
        p.setRenderHint(QPainter.Antialiasing)
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        for n, u, (x, y) in self.standing():
            c = self.spot(x, y)
            fill = QColor('#e8a000' if n == self.selected else '#c02020')
            picture = u.get('picture')
            if picture:             # the unit, and its number at its feet
                size = picture.size() * ZOOM
                frames = getattr(picture, 'frames', None)
                p.drawImage(QRect(self.stands(picture, x, y), size),
                            frames[picture.index(self.ticks)][0]
                            if frames else picture)
                radius, c = 7, c + QPointF(0, 7 * ZOOM)
            else:
                radius = 11
            p.setPen(QPen(Qt.white, 2 if radius > 7 else 1))
            p.setBrush(fill)
            p.drawEllipse(c, radius, radius)
            font.setPixelSize(10 if picture else 13)
            p.setFont(font)
            p.drawText(QRect(int(c.x()) - 12, int(c.y()) - 12, 24, 24),
                       Qt.AlignCenter, u.get('label', str(n + 1)))

    def chosen(self):
        """The tile of the selected unit when it is shown as a picture."""
        if 0 <= self.selected < len(self.units):
            u = self.units[self.selected]
            if u.get('picture'):
                return u.get('x'), u.get('y')
        return None
