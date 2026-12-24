"""The window that plays one scene: an image made by ffta/scene/preview.py run
on the mGBA core, past the title screen.

    python -m ffta.ui.player IMAGE [--language en|vi]

A process of its own, because the core holds one game per process.  No sound.
"""
import os
import sys

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QLabel,
                               QLayout, QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)

from ffta.core import mgba
from ffta.ui.i18n import words

BOOT = 780              # frames from power on to the first one of the scene
SCALE = 3
# KEYINPUT bits, as mGBA's own window maps the keyboard
A, B, SELECT, START, RIGHT, LEFT, UP, DOWN, R, L = range(10)
KEYS = {Qt.Key_X: A, Qt.Key_Space: A, Qt.Key_Z: B, Qt.Key_Backspace: SELECT,
        Qt.Key_Return: START, Qt.Key_Enter: START, Qt.Key_Right: RIGHT,
        Qt.Key_Left: LEFT, Qt.Key_Up: UP, Qt.Key_Down: DOWN, Qt.Key_S: R,
        Qt.Key_A: L}


def core_path():
    """The mGBA core: the usual place, else beside the built program."""
    if os.path.isfile(mgba.CORE) or not getattr(sys, 'frozen', False):
        return mgba.CORE
    return os.path.join(os.path.dirname(sys.executable),
                        os.path.basename(mgba.CORE))


def pause_button(tr):
    """A button that stays down while paused, and then says what a press does."""
    button = QPushButton(tr('player_play'))
    wide = button.sizeHint().width()
    button.setText(tr('player_pause'))      # as wide with either word
    button.setMinimumWidth(max(wide, button.sizeHint().width()))
    button.setCheckable(True)
    button.toggled.connect(lambda paused: button.setText(
        tr('player_play' if paused else 'player_pause')))
    return button


class Player(QWidget):
    def __init__(self, core, language):
        super().__init__()
        self.core, self.tr_ = core, words(language)
        self.frame, self.start = 0, None
        self.held, self.fast, self.clicked = set(), False, 0
        self.setWindowTitle(self.tr_('player_title'))
        self.setFocusPolicy(Qt.StrongFocus)
        column = QVBoxLayout(self)
        self.screen_ = QLabel(self.tr_('player_loading'))
        self.screen_.setAlignment(Qt.AlignCenter)
        self.screen_.setFixedSize(240 * SCALE, 160 * SCALE)
        column.addWidget(self.screen_)
        row = QHBoxLayout()
        self.restart = QPushButton(self.tr_('player_restart'))
        self.restart.clicked.connect(lambda *_: self.rewind())
        self.pause = pause_button(self.tr_)
        self.auto = QCheckBox(self.tr_('player_auto'))
        self.speed = QCheckBox(self.tr_('player_fast'))
        for widget in (self.restart, self.pause, self.auto, self.speed):
            widget.setFocusPolicy(Qt.NoFocus)   # keys go to the game
            row.addWidget(widget)
        row.addStretch()
        column.addLayout(row)
        note = QLabel(self.tr_('player_help'))
        note.setWordWrap(True)
        note.setFixedWidth(240 * SCALE)
        column.addWidget(note)
        # else a short desktop squeezes the buttons onto the picture
        column.setSizeConstraint(QLayout.SetFixedSize)
        self.clock = QTimer(self)
        self.clock.setTimerType(Qt.PreciseTimer)
        self.clock.timeout.connect(self.tick)
        self.clock.start(16)

    def run_frame(self, keys, draw):
        self.core.keys, self.core.want = keys, draw
        self.core.lib.retro_run()
        self.frame += 1

    def keys(self):
        held = set(self.held)
        if self.clicked > self.frame or (self.auto.isChecked()
                                         and self.frame % 40 < 6):
            held.add(A)
        return 0x3FF & ~sum(1 << k for k in held)

    def tick(self):
        if self.start is None:          # the title screen, not shown
            for _ in range(60):
                self.run_frame(mgba.demo_keys(self.frame), False)
                if self.frame == BOOT:
                    self.start = self.core.state()
                    break
            return
        if self.pause.isChecked():
            return
        times = 4 if self.fast or self.speed.isChecked() else 1
        for n in range(times):
            self.run_frame(self.keys(), n == times - 1)
        self.draw()

    def draw(self):
        if self.core.picture is None:
            return
        width, height, rgb = self.core.rgb()
        picture = QImage(rgb, width, height, width * 3, QImage.Format_RGB888)
        self.screen_.setPixmap(QPixmap.fromImage(picture).scaled(
            width * SCALE, height * SCALE))

    def rewind(self):
        if self.start is not None:
            self.core.load_state(self.start)
            self.frame, self.clicked = BOOT, 0
            self.pause.setChecked(False)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Tab:
            self.fast = True
        elif event.key() in KEYS:
            self.held.add(KEYS[event.key()])

    def keyReleaseEvent(self, event):
        if event.isAutoRepeat():
            return
        if event.key() == Qt.Key_Tab:
            self.fast = False
        elif event.key() in KEYS:
            self.held.discard(KEYS[event.key()])

    def event(self, event):
        # Tab would move the focus instead of reaching keyPressEvent
        if event.type() == event.Type.KeyPress and event.key() == Qt.Key_Tab:
            self.keyPressEvent(event)
            return True
        if event.type() == event.Type.WindowDeactivate:
            self.held.clear()
            self.fast = False
        return super().event(event)

    def mousePressEvent(self, event):
        self.clicked = self.frame + 6   # a tap of A
        self.setFocus()


def main(argv):
    language = 'vi'
    if '--language' in argv:
        at = argv.index('--language')
        language = argv[at + 1]
        argv = argv[:at] + argv[at + 2:]
    if len(argv) != 1:
        print(__doc__)
        return 2
    app = QApplication.instance() or QApplication(sys.argv[:1])
    try:
        core = mgba.Core(core_path(), argv[0])
    except (Exception, SystemExit) as e:
        QMessageBox.warning(None, 'FFTA Editor', str(e))
        return 1
    window = Player(core, language)
    window.show()
    window.setFocus()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
