"""The pictures of a job, above its fields: the portrait and battle sprite as
player and as enemy, and the small picture of the menus.  A job with no look of
its own shows the special units that are of it.  Display only."""
import csv
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ffta.core.arcfmt import BASE, A7Archive
from ffta.gfx import ownpal, portraits, spritewrite
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import read_indexed
from ffta.ui.art import zoomed

SMALL = 0x083B5A5C          # 'A7' archive: the menu pictures, 4x5 tiles
SMALL_SIZE = 4, 5
SIGNS = 52                  # from here on they are signs, not people
MONSTERS = range(6, 19)     # races; their menu entries are signs or filler
SOLDIER = 2                 # the one job that means sprite 0 and portrait 0
FACES = 103                 # portraits the workspace has


def _int(row, name):
    """A number of a sheet row; 0 where the cell is absent or is no number."""
    try:
        return int(row.get(name) or 0)
    except ValueError:
        return 0


def image(rows, colours):
    """A QImage of colour numbers; 0, or one past the colours, is clear."""
    out = QImage(len(rows[0]), len(rows), QImage.Format_ARGB32)
    out.fill(0)
    for y, row in enumerate(rows):
        for x, v in enumerate(row):
            if 0 < v < len(colours):
                r, g, b = colours[v][:3]
                out.setPixel(x, y, 0xFF000000 | r << 16 | g << 8 | b)
    return out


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


class Looks:
    def __init__(self, workspace):
        self.ws = workspace
        rom = self.rom = workspace.rom
        self.jobs = portraits.job_records(rom)
        self.default = portraits.palettes(rom)      # what the PNGs carry
        self.faces = A7Archive(rom, portraits.PAL_ARCHIVES[0])
        self.units = sp.bases(rom)['palettes']
        self.icons = sp.u32(rom, spritewrite.ICON_PTRS[0])
        self.small = A7Archive(rom, SMALL)
        self.sets = len(sp.sprite_sets(rom, sp.bases(rom)))

    def portrait(self, path, number, entry):
        """The portrait PNG at `path` in the job's palette `entry`.  A picture
        with colours of its own is shown as it is."""
        rows, colours = read_indexed(path)
        usual = self.default.get(number)
        if usual is not None and [tuple(c) for c in colours] \
                == portraits.png_palette(usual) and entry < self.faces.count:
            colours = portraits.png_palette(self.faces.colors(entry))
        return image(rows, colours)

    def standing(self, number, palette, own=0, facing=0):
        """Sprite set `number` standing and facing `facing` (0..3), from the
        workspace, in palette `palette`, or in own palette `own` (1-based) if
        not 0.  As the game does: action 0, 1, 1, 0 for facing 0..3 (front,
        back, back, front), mirrored for 2 and 3."""
        folder = self.ws.at('sprites/%03d' % number)
        sheet = os.path.join(folder, spritewrite.SHEET)
        if not os.path.isfile(sheet):
            return None
        with open(sheet, encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f, delimiter='\t'))
        action = (0, 1, 1, 0)[facing & 3]
        pose = [r for r in rows if r.get('action') == str(action)]
        if not any(r.get('picture', '-') != '-' for r in pose):
            # a set without that action stands still as its first picture
            pose = [r for r in rows if r.get('picture', '-') != '-'][:1]
        if own:
            colours = sp.palette(self.rom, ownpal.UNIT_TABLES[0], own - 1)
        else:
            colours = sp.palette(self.rom, self.units, palette)

        read, shown, parts = {}, None, []
        for r in pose:
            name = r.get('picture', '-')
            if name != '-':
                path = os.path.join(folder, name)
                if not os.path.isfile(path):
                    return None
                if name not in read:
                    read[name] = image(read_indexed(path)[0], colours)
                shown = read[name], _int(r, 'x'), _int(r, 'y')
            if shown:               # a row with no picture only moves it
                picture, x, y = shown
                if _int(r, 'flip_x'):
                    picture = picture.mirrored(True, False)
                parts.append((picture, x + _int(r, 'dx'), y + _int(r, 'dy'),
                              _int(r, 'duration')))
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

    def menu(self, number, palette):
        """The small picture of the menus; None for a set the game lacks."""
        if number >= self.sets:
            return None
        entry = self.rom[self.icons - BASE + 2 * number]
        # entry 0 is the soldier's, and what a set without a picture names
        if entry >= min(SIGNS, self.small.count) \
                or entry == 0 and number != self.jobs[2]['sprite']:
            return None
        data = self.small.decode(entry)
        wide, high = SMALL_SIZE
        if len(data) != wide * high * 32:
            return None
        rows = [[0] * (wide * 8) for _ in range(high * 8)]
        for k in range(wide * high):
            for p in range(64):
                byte = data[k * 32 + p // 2]
                rows[k // wide * 8 + p // 8][k % wide * 8 + p % 8] = \
                    byte >> 4 if p & 1 else byte & 15
        return image(rows, sp.palette(self.rom, self.units, palette))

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
