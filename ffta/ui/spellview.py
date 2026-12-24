"""An ability's effect, played as ffta/gfx/spells draws it, with the
workspace's spells/ and audio/ edits built into the ROM in memory.  Each frame
is drawn as it is shown and the sound mixed with it; nothing is stored."""
from PySide6.QtCore import QElapsedTimer, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ffta.gfx import spell
from ffta.gfx.spellfast import Painter
from ffta.gfx.spells import before, effect, numbers
from ffta.scene import built

ZOOM = 2
GROUND = (32, 40, 56)           # what the frames are drawn over
TAIL = 8                        # silent frames that let the sink play out


def edited(ws):
    """The ROM with the workspace's sound, spell colours, tiles and numbers."""
    return ws.image(built.SPELLS)[0]


def pixmap(data, wide, high):
    """RGB bytes as a pixmap at the window's size."""
    image = QImage(data, wide, high, 3 * wide, QImage.Format_RGB888)
    return QPixmap.fromImage(image.scaled(wide * ZOOM, high * ZOOM))


class SpellView(QWidget):
    def __init__(self, ws, animation, tr):
        super().__init__()
        self.ws, self.animation = ws, animation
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
        self.status = QLabel()          # why it does not play
        self.status.setWordWrap(True)
        self.status.hide()
        column.addWidget(self.status)
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self.step)

    def load(self):
        """Read the files again (they may have changed), then play."""
        try:
            image = edited(self.ws)
            numbers.use(self.ws.at('spells/player.tsv'))
            played = effect(image, self.animation)
            cast = before(image, self.animation)
            self.frames = [(painter, frame)
                           for one in (cast, played) if one
                           for painter in [Painter(one, GROUND)]
                           for frame in one.frames()]
        except (Exception, SystemExit) as e:
            self.status.setText(str(e) or type(e).__name__)
            self.status.show()
            return
        # stageplayer imports the pages that import this one
        from ffta.ui.stageplayer import Sound
        if image is not self.image:
            self.close_sound()
            self.sound, self.image = Sound(image), image
        self.status.clear()
        self.status.hide()
        self.screen_.show()
        QTimer.singleShot(0, self.reveal)       # once it has its place
        self.play()

    def reveal(self):
        """Scroll the page so that the whole picture is in view."""
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:
            area.ensureWidgetVisible(self.screen_, 0, 4)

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
