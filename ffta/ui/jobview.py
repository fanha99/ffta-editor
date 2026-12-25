"""The pictures of a job, above its fields: the portrait and battle sprite as
player and as enemy, and the small picture of the menus.  A job with no look of
its own shows the special units that are of it.  Display only."""
import csv
import os
import struct

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ffta.core.arcfmt import A7Archive
from ffta.gfx import portraits, sheets, sprites, spritewrite
from ffta.gfx.screens_gba import read_indexed
from ffta.pic import draw, gba
from ffta.pic.bgr import rgb, same
from ffta.pic.model import Frame
from ffta.ui import qpic
from ffta.ui.art import zoomed
from ffta.ui.data import engine, reference
from ffta.ui.spritesheet import Sheets

MONSTERS = range(6, 19)     # races; their menu entries are signs or filler
SOLDIER = 2                 # the one job that means sprite 0 and portrait 0
FACES = 103                 # portraits the workspace has


def _frame(rom, bases, record):
    """(tiles, pieces) of the sprite frame whose record is at `record`, placed
    from the unit's position as facing 0 and 1 show it, in colour numbers of
    one palette."""
    at = record - sprites.BASE
    tiles, oam = struct.unpack_from('<2I', rom, at)
    dx, dy = struct.unpack_from('<2h', rom, at + 0x0C)
    pieces = draw.placed(Frame(
        gba.piece_list(rom, bases['oam'] + oam - sprites.BASE), 0, dx, dy,
        rom[at + 0x11] != 0, rom[at + 0x12] != 0))
    end = max((p.tile + p.w * p.h // 64 for p in pieces), default=0)
    start = bases['tiles'] + tiles - sprites.BASE
    return (gba.tiles(rom[start:start + 32 * end], 4),
            [p._replace(row=0, bpp=4) for p in pieces])


def _int(row, name):
    """A number of a sheet row; 0 where the cell is absent or is no number."""
    try:
        return int(row.get(name) or 0)
    except ValueError:
        return 0


def image(rows, colours):
    """A QImage of colour numbers; 0, or one past the colours, is clear."""
    return qpic.image(np.array(rows, np.uint8), qpic.opaque(colours)) \
        .convertToFormat(QImage.Format_ARGB32)


class Standing(QImage):
    """A unit standing: the first picture of its pose, and `frames`, the whole
    of it as [(picture, screen frames)], all of one size."""

    def __init__(self, frames):
        super().__init__(frames[0][0])
        self.frames = frames

    def index(self, ticks):
        """The frame shown `ticks` screen frames in; the pose repeats."""
        ticks %= sum(n for _, n in self.frames) or 1
        for i, (_, n) in enumerate(self.frames):
            if ticks < n:
                return i
            ticks -= n
        return 0


def _colours(words):
    """RGB triples of the BGR555 words of a sprite palette."""
    return [rgb(int(w, 16)) for w in words.split()]


class Looks:
    def __init__(self, workspace):
        self.ws = workspace
        self.sheets = Sheets(workspace)
        self.jobs = [{c: int(v) for c, v in r.items()}
                     for r in reference(workspace, 'job_looks')]
        self.palettes_of_faces = A7Archive(workspace.rom,
                                           portraits.PAL_ARCHIVES[0])
        # (own palette or shared, number) -> colours
        self.palettes = {
            (r['table'], int(r['index'])): _colours(r['colours'])
            for r in engine(workspace, 'sprite_palettes')}
        self.default = {}
        self.game = {}          # (set, action) -> _pose_of_rom()
        self.stood = {}         # standing() of the sets that are not edited

    def usual(self, number):
        """The colours portrait `number` was extracted with, or None."""
        if number not in self.default:
            path = self.ws.was('portraits/portrait%03d.png' % number)
            self.default[number] = [tuple(c) for c in read_indexed(path)[1]] \
                if os.path.isfile(path) else None
        return self.default[number]

    def _face_colours(self, entry):
        """The colours of a portrait palette entry, or None."""
        try:
            return self.palettes_of_faces.colors(entry)
        except (ValueError, IndexError, struct.error):
            return None

    def portrait(self, path, number, entry):
        """The portrait PNG at `path` in the job's palette `entry`.  A picture
        with colours of its own is shown as it is."""
        rows, colours = read_indexed(path)
        usual = self.usual(number)
        if usual and len(usual) == len(colours) \
                and all(map(same, colours, usual)):
            entries = self._face_colours(entry)
            if entries:
                colours = portraits.png_palette(entries)
        return image(rows, colours)

    def standing(self, number, palette, own=0, facing=0):
        """Sprite set `number` standing and facing `facing` (0..3), from the
        workspace, in palette `palette`, or in own palette `own` (1-based) if
        not 0; a sheet with colours of its own is shown in those.  As the game
        does: action 0, 1, 1, 0 for facing 0..3 (front, back, back, front),
        mirrored for 2 and 3.  None where there is no picture to show."""
        asked = number, palette, own, facing & 3
        added = self.ws.mod.get('campaign', {}).get('sprites', [])
        if any(int(r['set']) == number for r in added) \
                or not self.sheets.plain(number):
            return self._standing(*asked)
        if asked not in self.stood:
            self.stood[asked] = self._standing(*asked)
        return self.stood[asked]

    def _standing(self, number, palette, own, facing):
        action = (0, 1, 1, 0)[facing]
        colours = self.palettes.get(('own', own - 1) if own
                                    else ('shared', palette))
        added = self.ws.mod.get('campaign', {}).get('sprites', [])
        try:
            if any(int(r['set']) == number for r in added):
                parts = self._single(number, action, colours)
            elif not self.sheets.has(number):
                return None
            elif self.sheets.plain(number):
                parts = self._of_rom(number, action, colours)
            else:
                parts = self._of_sheet(number, action, colours)
        except (OSError, ValueError, KeyError):     # an edit nothing can show
            return None
        if not parts:
            return None
        left = min(x for _, x, _, _ in parts)
        top = min(y for _, _, y, _ in parts)
        size = (max(x + p.width() for p, x, _, _ in parts) - left,
                max(y + p.height() for p, _, y, _ in parts) - top)
        frames = []
        for picture, x, y, ticks in parts:
            whole = QImage(size[0], size[1], QImage.Format_ARGB32)
            whole.fill(0)
            painter = QPainter(whole)
            painter.drawImage(x - left, y - top, picture)
            painter.end()
            if facing & 2:
                whole = whole.mirrored(True, False)
            frames.append((whole, ticks))
        return Standing(frames)

    def _of_rom(self, number, action, colours):
        """As _of_sheet, of a set nothing was changed in."""
        if colours is None:             # no unit of the game has it
            return []
        if (number, action) not in self.game:
            self.game[number, action] = self._pose_of_rom(number, action)
        return [(image(rows, colours), x, y, duration)
                for rows, x, y, duration in self.game[number, action]]

    def _pose_of_rom(self, number, action):
        """[(rows of colour numbers, x, y, screen frames)] of a pose."""
        rom = self.ws.rom
        bases = sprites.bases(rom)
        rows = sheets.actions(rom, bases, number)
        drawn = {}

        def parts(record):
            """(tiles, pieces) of a frame; None if nothing of it shows."""
            if record not in drawn:
                found = record and _frame(rom, bases, record)
                drawn[record] = found \
                    if found and draw.compose(*found).numbers.any() else None
            return drawn[record]

        pose = next((frames for a, frames in rows if a == action), [])
        if not any(parts(record) for _, record in pose):
            # a set without that action stands still as its first picture
            pose = next(([f] for _, frames in rows for f in frames
                         if parts(f[1])), [])
        boxes = [parts(record) and self._box(rom, bases, record)
                 for _, record in pose]
        box = next((b for b in boxes if b), None)
        out = []
        for (duration, record), own_box in zip(pose, boxes):
            box = own_box or box    # a blank frame takes a neighbour's size
            if box:
                left, top, right, bottom = box
                size = left, top, right - left, bottom - top
                tiles, pieces = parts(record) or (gba.tiles(b'', 4), [])
                rows = draw.compose(tiles, pieces, size).numbers
                out.append((rows, left, top, duration))
        return out

    def _box(self, rom, bases, record):
        at = record - sprites.BASE
        tiles, oam = struct.unpack_from('<2I', rom, at)
        dx, dy = struct.unpack_from('<2h', rom, at + 0x0C)
        return self.sheets.box(
            spritewrite._name(bases['tiles'] + tiles, bases['oam'] + oam),
            (rom[at + 0x11], rom[at + 0x12], dx, dy))

    def _of_sheet(self, number, action, colours):
        """[(picture, x, y, screen frames)] of a shipped set's pose."""
        meta = self.sheets.meta(number)
        rows, own_colours = self.sheets.read(number)
        colours = own_colours or colours
        if colours is None:             # no unit of the game has it
            return []
        pose = next(([(r['action'], k, f) for k, f in enumerate(r['frames'])]
                     for r in meta['rows'] if r['action'] == action), [])
        if not any(f['cell'] for _, _, f in pose):
            # a set without that action stands still as its first picture
            pose = next(([(r['action'], k, f)]
                         for r in meta['rows']
                         for k, f in enumerate(r['frames']) if f['cell']), [])
        was = self.sheets.read(number, True)[0]
        places = self.sheets.places(number)
        boxes = [f['cell'] and self.sheets.box(f['picture'] + '.png',
                                               places[of, k])
                 for of, k, f in pose]
        box = next((b for b in boxes if b), None)
        parts = []
        for (of, k, frame), own_box in zip(pose, boxes):
            box = own_box or box    # a blank frame takes a neighbour's size
            if box:
                name = frame['cell'] and frame['picture'] + '.png'
                picture = image(self.sheets.shown(
                    number, rows, was, name, frame['cell'], box,
                    places[of, k]), colours)
                parts.append((picture, box[0], box[1], frame['duration']))
        return parts

    def _single(self, number, action, colours):
        """As _of_sheet, of an added set: its frames.tsv and single PNGs."""
        folder = 'sprites/%03d/' % number
        with open(self.ws.find(folder + spritewrite.SHEET),
                  encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f, delimiter='\t'))
        pose = [r for r in rows if r.get('action') == str(action)]
        if not any(r.get('picture', '-') != '-' for r in pose):
            pose = [r for r in rows if r.get('picture', '-') != '-'][:1]
        if colours is None:
            return []
        read, shown, parts = {}, None, []
        for r in pose:
            name = r.get('picture', '-')
            if name != '-':
                if name not in read:
                    path = self.ws.find(folder + name)
                    read[name] = image(read_indexed(path)[0], colours)
                shown = read[name], _int(r, 'x'), _int(r, 'y')
            if shown:               # a row with no picture only moves it
                picture, x, y = shown
                if _int(r, 'flip_x'):
                    picture = picture.mirrored(True, False)
                parts.append((picture, x + _int(r, 'dx'), y + _int(r, 'dy'),
                              _int(r, 'duration')))
        return parts

    def menu(self, number, palette):
        """The small picture of the menus; None for a set that has none."""
        path = self.ws.was('engine/editor/menu/%03d.png' % number)
        if not os.path.isfile(path):
            return None
        return image(read_indexed(path)[0], self.palettes['shared', palette])

    def on_map(self, tables, job, kind, facing=0):
        """The standing picture of a unit of job `job` in a battle, for the
        map: a special unit `kind` wears its own look, a generic one the job's
        in the enemy colours.  None where there is none to show."""
        try:
            if kind > 1 and kind in tables['specials'].ids():
                sprite, bank, own = (
                    int(tables['specials'].get(kind, f), 0)
                    for f in ('sprite', 'palette_bank', 'custom_palette'))
            else:
                table = tables['jobs']
                source = table.source_of(job) \
                    if hasattr(table, 'source_of') else job
                if source is None or not 0 <= source < len(self.jobs):
                    return None
                record = self.jobs[source]
                sprite = int(table.get(job, 'sprite'), 0)
                bank, own = record['sprite_palette'] >> 4, 0
                if sprite == 0 and source != SOLDIER and record['sprite'] == 0:
                    return None         # a job with no look of its own
            if sprite == 0xFFFF or not (own or bank <= 2):
                return None
            return self.standing(sprite, bank, own, facing)
        except (ValueError, KeyError, IndexError):
            return None

    def pictures(self, table, i, portrait_path):
        """[(group, side, QImage, zoom)] of job i as the table has it now."""
        source = table.source_of(i) if hasattr(table, 'source_of') else i
        if source is None or source >= len(self.jobs):
            return []
        record = self.jobs[source]
        try:
            sprite = int(table.get(i, 'sprite'), 0)
            face = int(table.get(i, 'portrait'), 0)
        except ValueError:
            return []
        if sprite == 0xFFFF:            # a blank job
            return []
        # 0 is the soldier's; on another job it is an empty field
        empty = record['sprite'] == 0 and source != SOLDIER
        player = record['sprite_palette'] & 15
        enemy = record['sprite_palette'] >> 4
        found = []
        path = portrait_path(face) if 0 <= face < FACES else None
        if path and os.path.isfile(path) and not (empty and face == 0):
            for side, key in (('player', 'palette_a'), ('enemy', 'palette_b')):
                found.append(('portrait', side, self.portrait(
                    path, face, record[key]), 1))
        if empty and sprite == 0:
            return found
        for side, palette in (('player', player), ('enemy', enemy)):
            if palette <= 2:
                picture = self.standing(sprite, palette)
                if picture:
                    found.append(('battle_sprite', side, picture, 2))
        race = int(table.get(i, 'race') or '0', 0)
        if player <= 2 and race not in MONSTERS:
            picture = self.menu(sprite, player)
            if picture:
                found.append(('menu_sprite', 'player', picture, 2))
        return found

    def unit_looks(self, specials, job, portrait_path):
        """[(id, portrait, standing)] of the special units of job `job`, one
        for each different name and look; a picture it lacks is None."""
        found, seen = [], set()
        for k in specials.ids():
            try:
                value = {f: int(specials.get(k, f), 0) for f in (
                    'job', 'name_id', 'sprite', 'portrait', 'portrait_palette',
                    'palette_bank', 'custom_palette')}
            except ValueError:
                continue
            key = tuple(value.values())
            if value['job'] != job or key in seen:
                continue
            seen.add(key)
            face, standing = value['portrait'], None
            path = portrait_path(face) if 0 <= face < FACES else None
            face = self.portrait(path, face, value['portrait_palette']) \
                if path and os.path.isfile(path) else None
            own, bank = value['custom_palette'], value['palette_bank']
            if own or bank <= 2:
                standing = self.standing(value['sprite'], bank, own)
            found.append((k, face, standing))
        return found

    def unit_row(self, window, job, portrait_path):
        """The special units of a job with no look of its own, side by side."""
        tr = window.tr_
        specials = window.tables['specials']
        found = self.unit_looks(specials, job, portrait_path)
        if not found:
            return QLabel(tr('no_looks'))
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(16)
        for k, face, standing in found:
            card = QVBoxLayout()
            card.addStretch()
            pictures = QHBoxLayout()
            for picture, zoom in ((face, 1), (standing, 2)):
                if picture:
                    shown = QLabel()
                    if zoom > 1:
                        picture = zoomed(picture)
                    shown.setPixmap(QPixmap.fromImage(picture))
                    shown.setToolTip(tr('click_copies'))
                    shown.mousePressEvent = lambda _, p=picture: \
                        QApplication.clipboard().setImage(p)
                    pictures.addWidget(shown, 0, Qt.AlignBottom)
            card.addLayout(pictures)
            name = specials.get(k, 'name')
            button = QPushButton('%d' % k if '{' in name
                                 else '%d  %s' % (k, name))
            button.setToolTip(tr('open_unit'))
            button.clicked.connect(
                lambda *_, k=k: window.show_table('specials', k))
            window.editors['unit%d' % k] = button
            card.addWidget(button)
            line.addLayout(card)
        line.addStretch()
        area = QScrollArea(widgetResizable=True)
        area.setWidget(row)
        area.setFixedHeight(row.sizeHint().height()
                            + area.horizontalScrollBar().sizeHint().height() + 4)
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(QLabel('<b>%s</b>' % tr('unit_looks')))
        column.addWidget(area)
        return box

    def widget(self, window, table, i):
        """The row of pictures for the job form."""
        tr = window.tr_
        faces = window.tables['portraits']
        found = self.pictures(table, i, faces.path)
        if not found:
            return self.unit_row(window, i, faces.path)
        box = QWidget()
        line = QHBoxLayout(box)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(24)
        groups = {}
        tallest = max((p.height() * zoom for _, _, p, zoom in found),
                      default=0)
        for group, side, picture, zoom in found:
            if group not in groups:
                grid = groups[group] = QGridLayout()
                grid.addWidget(QLabel('<b>%s</b>' % tr(group)), 0, 0, 1, 2)
                grid.setRowStretch(4, 1)
                line.addLayout(grid)
            grid = groups[group]
            column = 1 if side == 'enemy' else 0
            shown = QLabel()
            if zoom > 1:
                picture = zoomed(picture)
            shown.setPixmap(QPixmap.fromImage(picture))
            shown.setToolTip(tr('click_copies'))
            shown.mousePressEvent = lambda _, p=picture: \
                QApplication.clipboard().setImage(p)
            grid.setRowMinimumHeight(1, tallest)
            grid.addWidget(shown, 1, column, Qt.AlignBottom)
            grid.addWidget(QLabel(tr(side)), 2, column)
        if 'portrait' in groups:
            face = int(table.get(i, 'portrait'), 0)
            button = QPushButton(tr('edit_portrait'))
            button.clicked.connect(
                lambda *_: window.show_table('portraits', face))
            groups['portrait'].addWidget(button, 3, 0, 1, 2)
            window.editors['edit_portrait'] = button
        line.addStretch()
        return box
