"""An ability's effect, played as ffta/gfx/spells draws it, with the
workspace's spells/ edits, and its cells at their real size.  It reads the
workspace's spells/ and audio/ files (ffta.playdata), not the ROM.  Each frame is
drawn as it is shown and the sound mixed with it; nothing is stored."""
import os
import shutil
import tempfile

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from ffta import playdata
from ffta.core.build import RomBuilder
from ffta.gfx import spell
from ffta.gfx.spellfast import Painter
from ffta.gfx.spells import assets, before, effect, numbers, playfiles
from ffta.sound import playfiles as soundfiles

ZOOM = 2
ACROSS = 4                      # cells of a part in one row
GROUND = (32, 40, 56)           # what the frames are drawn over
TAIL = 8                        # silent frames that let the sink play out
_images = {}                    # play folder -> (stamp, image with edits)


def _exported(ws):
    """The folder the players' image is read by: the workspace's engine/."""
    ws.need_original()
    path = ws.find(playdata.INDEX)
    if not os.path.exists(path):
        raise OSError('%s is missing: open the workspace with the ROM it was '
                      'made from to extract it' % path)
    return ws.at('engine')


def _changes(ws):
    """[(path in spells/, stamp)] of the files that differ from the export."""
    folder, out = ws.at('spells'), []
    names = ['palettes.tsv', 'numbers.tsv']
    for part, ext in (('tiles', '.png'), ('data', '.tsv')):
        found = os.path.join(folder, part)
        if os.path.isdir(found):
            names += ['%s/%s' % (part, n) for n in sorted(os.listdir(found))
                      if n.lower().endswith(ext)]
    for name in names:
        mine = os.path.join(folder, name)
        if not os.path.exists(mine):
            continue
        was = os.path.join(ws.original, 'spells', name)
        with open(mine, 'rb') as f:
            data = f.read()
        if os.path.exists(was):
            with open(was, 'rb') as f:
                if f.read() == data:
                    continue
        out.append((name, hash(data)))
    return out


def _sounds(ws):
    """What the stamps of the sound's files, audio/ and the extracted one,
    say: the image is made anew when one is edited."""
    out = []
    for top in (ws.at('audio'), os.path.join(ws.original, 'audio')):
        for folder, _, names in os.walk(top):
            for name in names:
                path = os.path.join(folder, name)
                made = os.stat(path)
                out.append((path, made.st_mtime_ns, made.st_size))
    return tuple(sorted(out))


def edited(ws):
    """The exported play image with the workspace's sound, spell colours,
    tiles and numbers applied."""
    play, changes = _exported(ws), _changes(ws)
    stamp = (os.stat(ws.find(playdata.INDEX)).st_mtime_ns,
             tuple(changes), _sounds(ws))
    if _images.get(play, (None,))[0] != stamp:
        image = bytearray(playdata.image(play))
        soundfiles.overlay(image, ws.at('audio'))    # over the extracted
        image = bytes(image)
        if changes:             # only those: reading every picture is slow
            builder = RomBuilder(image, check_sha1=False)
            with tempfile.TemporaryDirectory() as temp:
                names = ['spells/' + name for name, _ in changes]
                for name in playfiles.wanted(names):
                    name = name[len('spells/'):]
                    out = os.path.join(temp, name)
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    shutil.copyfile(os.path.join(ws.at('spells'), name), out)
                assets.apply(builder, temp)
            image = builder.result()
        _images[play] = stamp, image
    return _images[play][1]


def pixmap(data, wide, high):
    """RGB bytes as a pixmap at the window's size."""
    image = QImage(data, wide, high, 3 * wide, QImage.Format_RGB888)
    return QPixmap.fromImage(image.scaled(wide * ZOOM, high * ZOOM))


class SpellView(QWidget):
    def __init__(self, ws, animation, tr):
        super().__init__()
        self.ws, self.animation, self.tr_ = ws, animation, tr
        self.frames = []
        self.sound, self.image, self.at = None, None, 0
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.button = QPushButton(tr('spell_play'))
        self.button.clicked.connect(lambda *_: self.load())
        self.audible = QCheckBox(tr('spell_sound'))
        self.audible.setChecked(True)
        row.addWidget(self.button)
        row.addWidget(self.audible)
        row.addStretch()
        column.addLayout(row)
        self.screen_ = QLabel()
        self.screen_.setFixedSize(240 * ZOOM, 160 * ZOOM)
        self.screen_.hide()
        column.addWidget(self.screen_)
        self.status = QLabel(tr('spell_note'))
        self.status.setWordWrap(True)
        column.addWidget(self.status)
        self.parts = QVBoxLayout()
        column.addLayout(self.parts)
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self.step)

    def load(self):
        """Read the files again (they may have changed), then play."""
        try:
            image = edited(self.ws)
            numbers.use(self.ws.find('spells/player.tsv'))
            played = effect(image, self.animation)
            cast = before(image, self.animation)
            self.frames = [(painter, frame)
                           for one in (cast, played) if one
                           for painter in [Painter(one, GROUND)]
                           for frame in one.frames()]
            parts = played.parts()
        except (Exception, SystemExit) as e:
            self.status.setText(str(e) or type(e).__name__)
            return
        # stageplayer imports the pages that import this one
        from ffta.ui.stageplayer import Sound
        if image is not self.image:
            self.close_sound()
            self.sound, self.image = Sound(image), image
        self.status.setText(self.tr_('spell_note'))
        self.show_parts(parts)
        self.screen_.show()
        self.play()

    def show_parts(self, parts):
        while self.parts.count():
            self.parts.takeAt(0).widget().deleteLater()
        for name, (wide, high, pictures) in parts:
            box = QWidget()
            grid = QGridLayout(box)
            grid.setContentsMargins(0, 8, 0, 0)
            key, _, number = name.partition(' ')
            grid.addWidget(QLabel(self.tr_('spell_' + key, *(
                [int(number)] if number else []), wide, high)),
                0, 0, 1, ACROSS)
            for i, data in enumerate(pictures):
                label = QLabel()
                label.setPixmap(pixmap(data, wide, high))
                grid.addWidget(label, 1 + i // ACROSS, i % ACROSS)
            grid.setColumnStretch(ACROSS, 1)
            self.parts.addWidget(box)

    def play(self):
        self.close_sound()
        self.sound.mixer.stop()
        self.at = 0             # game frames run so far
        self.clock.start()
        self.timer.start()
        self.step()

    def step(self):
        """Run the game frames that are due: their sound, and the last one's
        picture."""
        due = int(self.clock.elapsed() * spell.FPS / 1000) + 1
        shown = None
        while self.at < due:
            if self.at < len(self.frames):
                shown = self.frames[self.at]
                for song in shown[1].sounds:
                    self.sound.mixer.play(song)
            elif not self.sound.mixer.players \
                    and self.at >= len(self.frames) + TAIL:
                self.timer.stop()
                break
            self.sound.frame(self.audible.isChecked())
            self.at += 1
        if shown is not None:
            painter, frame = shown
            self.screen_.setPixmap(pixmap(painter.draw(frame), 240, 160))

    def close_sound(self):
        if self.sound is not None:
            self.sound.close()

    def hideEvent(self, event):
        self.timer.stop()
        self.close_sound()
        super().hideEvent(event)
