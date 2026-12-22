"""The window that plays a scene with our own player (ffta/scene/stage.py and
ffta/ui/stageview.py), beside the mGBA preview of ffta/ui/player.py.

    python -m ffta.ui.stageplayer EVENT [--language en|vi]

A press is remembered with its frame, so any earlier frame can be shown again
by running the scene anew up to it.
"""
import sys

from PySide6.QtCore import QElapsedTimer, QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout, QWidget)

from ffta.core.rompath import take_rom
from ffta.scene import scriptasm
from ffta.scene import stage as scene
from ffta.ui import stageview
from ffta.ui.i18n import words

SCALE = 3
FPS = 60
AUTO = 40               # frames a box waits before it is answered by itself
AT_MOST = 8             # frames run between two pictures
PRESS = (Qt.Key_X, Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)


def line_of(entry):
    """A Stage.seen entry as the script writes it."""
    _, _, name, args, _ = entry
    operands = scriptasm.OPERANDS[scriptasm.BY_NAME[name]][1]
    return ' '.join([name] + scriptasm._render(operands, args))


class StagePlayer(QWidget):
    def __init__(self, image, event, language, parent=None):
        """`image` is a ROM, `event` the number of the scene in it."""
        super().__init__(parent, Qt.Window)
        self.image, self.event_, self.tr_ = image, event, words(language)
        self.presses = []               # frames a button was pressed after
        self.view = None
        self.waited = 0                 # frames the box has waited
        self.setWindowTitle(self.tr_('stage_title'))
        self.setFocusPolicy(Qt.StrongFocus)
        row = QHBoxLayout(self)
        column = QVBoxLayout()
        row.addLayout(column)
        self.screen_ = QLabel()
        self.screen_.setFixedSize(240 * SCALE, 160 * SCALE)
        column.addWidget(self.screen_)
        buttons = QHBoxLayout()
        self.restart = QPushButton(self.tr_('player_restart'))
        self.restart.clicked.connect(lambda *_: self.again())
        self.pause = QPushButton(self.tr_('player_pause'))
        self.pause.setCheckable(True)
        self.step_ = QPushButton(self.tr_('stage_step'))
        self.step_.clicked.connect(lambda *_: self.one())
        self.auto = QCheckBox(self.tr_('player_auto'))
        self.fast = QCheckBox(self.tr_('player_fast'))
        for widget in (self.restart, self.pause, self.step_, self.auto,
                       self.fast):
            widget.setFocusPolicy(Qt.NoFocus)   # keys go to the scene
            buttons.addWidget(widget)
        buttons.addStretch()
        column.addLayout(buttons)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setFixedWidth(240 * SCALE)
        column.addWidget(self.status)
        note = QLabel(self.tr_('stage_help'))
        note.setWordWrap(True)
        note.setFixedWidth(240 * SCALE)
        column.addWidget(note)
        column.addStretch()
        self.lines = QListWidget()
        self.lines.setMinimumWidth(280)
        self.lines.setFocusPolicy(Qt.NoFocus)
        self.lines.itemDoubleClicked.connect(
            lambda item: self.seek(item.data(Qt.UserRole)))
        row.addWidget(self.lines, 1)
        self.begin()
        self.draw()
        self.elapsed, self.owed = QElapsedTimer(), 0.0
        self.elapsed.start()
        self.clock = QTimer(self)
        self.clock.setTimerType(Qt.PreciseTimer)
        self.clock.timeout.connect(self.tick)
        self.clock.start(16)

    # ---- the scene ----------------------------------------------------------
    def begin(self):
        """The scene at its start."""
        self.stage = scene.Stage.of_event(self.image, self.event_)
        if self.view is None:
            self.view = stageview.View(self.stage.rom)
        self.listed, self.waited = 0, 0
        self.lines.clear()

    def again(self):
        self.presses = []
        self.begin()
        self.pause.setChecked(False)
        self.draw()

    def waiting(self):
        return any(s.state == scene.KEY for s in self.stage.scripts)

    def press(self):
        if self.waiting():
            self.presses.append(self.stage.frame)
            self.stage.press()
            self.waited = 0

    def advance(self):
        """One frame of the scene."""
        self.stage.step()
        self.waited = self.waited + 1 if self.waiting() else 0
        if self.auto.isChecked() and self.waited >= AUTO:
            self.press()

    def one(self):
        self.pause.setChecked(True)
        self.advance()
        self.draw()

    def seek(self, frame):
        """Show `frame` again, paused, with the presses made before it."""
        presses = [p for p in self.presses if p < frame]
        self.begin()
        self.presses = presses
        queue = list(presses)
        while self.stage.frame < frame and not self.stage.over:
            self.stage.step()
            while queue and queue[0] <= self.stage.frame:
                queue.pop(0)
                self.stage.press()
        self.pause.setChecked(True)
        self.draw()

    def tick(self):
        self.owed += self.elapsed.restart() * FPS / 1000
        if self.pause.isChecked() or self.stage.over:
            self.owed = 0.0
            return
        frames = min(int(self.owed), AT_MOST)
        self.owed = min(self.owed - frames, 1.0)    # a slow PC only slows down
        if not frames:
            return
        for _ in range(frames * (4 if self.fast.isChecked() else 1)):
            self.advance()
        self.draw()

    # ---- what is shown ------------------------------------------------------
    def draw(self):
        picture = self.view.draw(self.stage)
        self.screen_.setPixmap(QPixmap.fromImage(picture).scaled(
            240 * SCALE, 160 * SCALE))
        new = self.stage.seen[self.listed:]
        self.listed = len(self.stage.seen)
        for entry in new:
            item = QListWidgetItem('%5d  %04X  %s' % (entry[0], entry[1],
                                                      line_of(entry)))
            item.setData(Qt.UserRole, entry[0])
            self.lines.addItem(item)
        if new:
            self.lines.setCurrentRow(self.lines.count() - 1)
            self.lines.scrollToBottom()
        self.status.setText(self.told())

    def told(self):
        said = [self.tr_('stage_frame', self.stage.frame)]
        if self.stage.error:
            said.append(self.stage.error)
        elif self.stage.over:
            said.append(self.tr_('stage_over'))
        if self.stage.skipped:
            said.append(self.tr_('stage_skipped', ', '.join(
                sorted(self.stage.skipped))))
        return ' · '.join(said)

    # ---- the keys -----------------------------------------------------------
    def keyPressEvent(self, event):
        if event.key() in PRESS:
            self.press()
        elif event.key() == Qt.Key_P:
            self.pause.toggle()
        elif event.key() == Qt.Key_Right:
            self.one()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        self.press()
        self.setFocus()


def main(argv):
    language = 'vi'
    if '--language' in argv:
        at = argv.index('--language')
        language = argv[at + 1]
        argv = argv[:at] + argv[at + 2:]
    rom_path, argv = take_rom(argv)
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = StagePlayer(rom, int(argv[0]), language)
    window.show()
    window.setFocus()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
