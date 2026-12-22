"""The window that plays a scene with our own player (ffta/scene/stage.py and
ffta/ui/stageview.py), beside the mGBA preview of ffta/ui/player.py.

    python -m ffta.ui.stageplayer EVENT [--language en|vi]

A press is remembered with its frame, so any earlier frame can be shown again
by running the scene anew up to it.
"""
import os
import sys

from PySide6.QtCore import QElapsedTimer, QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout, QWidget)

from ffta.core.rompath import ROOT
from ffta.scene import assetdata, scriptasm
from ffta.sound import mixer
from ffta.scene import stage as scene
from ffta.ui import stageview
from ffta.ui.i18n import words

SCALE = 3
# an edited sheet here shows in the scene, without a build
SHEETS = os.path.join(ROOT, 'assets', 'sprites')
FPS = 60
AUTO = 40               # frames a box waits before it is answered by itself
AT_MOST = 8             # frames run between two pictures
PRESS = (Qt.Key_X, Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)


def line_of(entry):
    """A Stage.seen entry as the script writes it."""
    _, _, name, args, _ = entry
    operands = scriptasm.OPERANDS[scriptasm.BY_NAME[name]][1]
    return ' '.join([name] + scriptasm._render(operands, args))


class Sound:
    """What the scene's `bgm`, `sfx` and `volume` sound like.  Without
    QtMultimedia or a sound device it follows along silently."""

    STOP = 0xFF             # `bgm 255`: no music

    def __init__(self, rom):
        self.mixer = mixer.Mixer(rom)
        self.sink = self.out = None
        try:
            from PySide6.QtMultimedia import (QAudioFormat, QAudioSink,
                                              QMediaDevices)
            form = QAudioFormat()
            form.setSampleRate(mixer.PER_FRAME * mixer.FPS)
            form.setChannelCount(1)
            form.setSampleFormat(QAudioFormat.Int16)
            device = QMediaDevices.defaultAudioOutput()
            if not device.isNull():
                self.sink = QAudioSink(device, form)
                self.sink.setBufferSize(mixer.PER_FRAME * 2 * 12)
        except ImportError:
            pass

    def heed(self, entry):
        """Do what a Stage.seen entry does to the sound."""
        _, _, name, args, _ = entry
        if name == 'bgm':
            if args[0] == self.STOP:
                self.mixer.players.pop(0, None)
            else:
                self.mixer.play(args[0])
        elif name == 'sfx':
            self.mixer.play(args[0] | args[1] << 8)
        elif name == 'volume':
            self.mixer.fade(args[0], args[1] | args[2] << 8, args[3])

    def frame(self, audible):
        """Run one video frame of sound, and send it out if `audible`."""
        data = self.mixer.frame()
        if not audible or self.sink is None:
            return
        if self.out is None:
            self.out = self.sink.start()
            # a head start, so that a late tick does not leave a gap
            self.out.write(bytes(mixer.PER_FRAME * 2 * 5))
        self.out.write(data)

    def close(self):
        if self.sink is not None:
            self.sink.stop()
            self.out = None


class Silence:
    """The sound of a folder exported without any to play."""

    def __init__(self):
        self.mixer = self

    def stop(self):
        pass

    def heed(self, entry):
        pass

    def frame(self, audible):
        pass

    def close(self):
        pass


class StagePlayer(QWidget):
    def __init__(self, image, event, language, parent=None):
        """`image` is a ROM or an assetdata.AssetData, `event` the number of
        the scene in it."""
        super().__init__(parent, Qt.Window)
        self.image, self.event_, self.tr_ = image, event, words(language)
        self.presses = []               # frames a button was pressed after
        self.view = None
        self.sound = None
        self.heard = 0                  # entries of stage.seen the sound has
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
        self.audible = QCheckBox(self.tr_('stage_sound'))
        self.audible.setChecked(True)
        for widget in (self.restart, self.pause, self.step_, self.auto,
                       self.fast, self.audible):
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
        self.elapsed, self.owed, self.last = QElapsedTimer(), 0.0, 0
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
            # a workspace's data has its own sheets applied already
            self.view = stageview.View(
                self.stage.data, getattr(self.stage.data, 'sheets', SHEETS))
        self.listed, self.waited, self.heard = 0, 0, 0
        self.rung = 0                   # of stage.sounds
        if self.sound is None:
            rom = self.stage.data.play_image()
            self.sound = Silence() if rom is None else Sound(rom)
        self.sound.mixer.stop()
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

    def listen(self, audible):
        """Take the sound one frame on, after the stage."""
        for entry in self.stage.seen[self.heard:]:
            self.sound.heed(entry)
        self.heard = len(self.stage.seen)
        while self.rung < len(self.stage.sounds) \
                and self.stage.sounds[self.rung][0] <= self.stage.frame:
            self.sound.mixer.play(self.stage.sounds[self.rung][1])
            self.rung += 1
        self.sound.frame(audible)

    def advance(self, audible=True):
        """One frame of the scene."""
        self.stage.step()
        self.listen(audible and self.audible.isChecked())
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
            self.listen(False)          # the music is where it would be
            while queue and queue[0] <= self.stage.frame:
                queue.pop(0)
                self.stage.press()
        self.pause.setChecked(True)
        self.draw()

    def tick(self):
        now = self.elapsed.nsecsElapsed()    # whole ms would lose 6%
        self.owed += (now - self.last) * FPS / 1e9
        self.last = now
        if self.pause.isChecked() or self.stage.over:
            self.owed = 0.0
            return
        frames = min(int(self.owed), AT_MOST)
        self.owed = min(self.owed - frames, 1.0)    # a slow PC only slows down
        if not frames:
            return
        times = 4 if self.fast.isChecked() else 1
        for n in range(frames * times):
            self.advance(n % times == 0)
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
        self.status.setText('\n'.join([self.told(), *self.view.problems]))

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

    def closeEvent(self, event):
        self.clock.stop()
        self.sound.close()
        super().closeEvent(event)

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
    source, argv = assetdata.take_source(argv)
    if len(argv) != 1:
        print(__doc__)
        return 2
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = StagePlayer(source, int(argv[0]), language)
    window.show()
    window.setFocus()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
