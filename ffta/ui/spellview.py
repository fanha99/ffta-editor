"""An ability's effect, played as ffta/gfx/spells draws it, with the
workspace's spells/ edits, and its cells at their real size.  It reads the
workspace's engine/play files (ffta.playdata), not the ROM.  The drawn
frames are kept in the workspace under build/spells/."""
import hashlib
import json
import os
import sys

from PySide6.QtCore import QElapsedTimer, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from ffta import playdata
from ffta.core.build import RomBuilder
from ffta.gfx import spell
from ffta.gfx.spells import assets, effect

ZOOM = 2
ACROSS = 4                      # cells of a part in one row
GROUND = (32, 40, 56)           # what the frames are drawn over
_running = set()                # threads, kept until they end
_images = {}                    # spells/ folder -> (stamp, image with edits)


def _exported(ws):
    """The folder of the workspace's play.bin and play.tsv."""
    ws.need_original()
    path = ws.find('engine/play.tsv')
    if not os.path.exists(path):
        raise OSError('%s is missing: open the workspace with the ROM it was '
                      'made from to extract it' % path)
    return os.path.dirname(path)


def edited(ws):
    """The exported play image with the workspace's spell colours and tiles
    applied."""
    folder = ws.at('spells')
    stamp = max((os.stat(os.path.join(d, n)).st_mtime_ns
                 for d, _, names in os.walk(folder) for n in names),
                default=0)
    if _images.get(folder, (None,))[0] != stamp:
        builder = RomBuilder(playdata.image(_exported(ws)), check_sha1=False)
        assets.apply(builder, folder)
        _images[folder] = stamp, builder.result()
    return _images[folder][1]


def _stamp(ws, animation):
    """What the stored frames of a workspace were drawn from."""
    said = hashlib.sha1()
    for name in ('play.tsv', 'play.bin'):
        with open(os.path.join(_exported(ws), name), 'rb') as f:
            said.update(f.read())
    folder = ws.at('spells')
    for d, folders, names in os.walk(folder):
        folders.sort()
        for name in sorted(names):
            at = os.stat(os.path.join(d, name))
            said.update(('%s %d %d\n' % (os.path.relpath(
                os.path.join(d, name), folder), at.st_size,
                at.st_mtime_ns)).encode())
    # the drawing code; a built program has no sources, only itself
    routines = os.path.dirname(assets.__file__)
    for code in (spell.__file__, playdata.__file__, __file__, *sorted(
            os.path.join(routines, n) for n in
            (os.listdir(routines) if os.path.isdir(routines) else ())
            if n.endswith('.py'))):
        code = code if os.path.isfile(code) else sys.executable
        said.update(b'%d' % os.stat(code).st_mtime_ns)
    said.update(b'%d' % animation)
    return said.hexdigest()


def _draw(ws, animation, folder, stamp):
    """Draw the animation into `folder`; index.json is written last."""
    os.makedirs(folder, exist_ok=True)
    note = os.path.join(folder, 'index.json')
    if os.path.exists(note):
        os.remove(note)
    played = effect(edited(ws), animation)
    ground = [[GROUND] * 240] * 160

    def save(name, data, wide, high):
        image = QImage(data, wide, high, 3 * wide, QImage.Format_RGB888)
        if not image.save(os.path.join(folder, name)):
            raise OSError('cannot write %s' % os.path.join(folder, name))

    frames = played.frames()
    for i, frame in enumerate(frames):
        save('frame%03d.png' % i, played.compose(frame, ground), 240, 160)
    parts = []
    for n, (name, (wide, high, pictures)) in enumerate(played.parts()):
        for i, data in enumerate(pictures):
            save('part%d-%02d.png' % (n, i), data, wide, high)
        parts.append([name, wide, high, len(pictures)])
    spell.write_sound(os.path.join(folder, 'sound.wav'), played.rom,
                      played.sounds())
    with open(note, 'w', encoding='utf-8') as f:
        json.dump({'stamp': stamp, 'frames': len(frames), 'parts': parts}, f)


def render(ws, animation):
    """(frames as QImages, WAV path, [(name, wide, high, [QImage])]), stored
    under build/spells/ and drawn again only when what made them changed."""
    folder = ws.at('build/spells/%d' % animation)
    stamp = _stamp(ws, animation)

    def stored():
        try:
            with open(os.path.join(folder, 'index.json'),
                      encoding='utf-8') as f:
                note = json.load(f)
        except (OSError, ValueError):
            return None
        if note.get('stamp') != stamp:
            return None

        def image(name):
            out = QImage(os.path.join(folder, name))
            if out.isNull():
                raise OSError(name)
            return out

        try:
            return ([image('frame%03d.png' % i)
                     for i in range(note['frames'])],
                    os.path.join(folder, 'sound.wav'),
                    [(name, wide, high, [image('part%d-%02d.png' % (n, i))
                                         for i in range(count)])
                     for n, (name, wide, high, count)
                     in enumerate(note['parts'])])
        except OSError:                 # a file was taken away
            return None

    result = stored()
    if result is None:
        _draw(ws, animation, folder, stamp)
        result = stored()
    if result is None:
        raise OSError('the frames in %s cannot be read back' % folder)
    return result


def pixmap(image):
    return QPixmap.fromImage(image.scaled(image.width() * ZOOM,
                                          image.height() * ZOOM))


class Render(QThread):
    done = Signal(object, str)

    def __init__(self, ws, animation):
        super().__init__()
        self.ws, self.animation = ws, animation
        _running.add(self)
        self.finished.connect(lambda: _running.discard(self))

    def run(self):
        try:
            self.done.emit(render(self.ws, self.animation), '')
        except (Exception, SystemExit) as e:
            self.done.emit(None, str(e) or type(e).__name__)


class SpellView(QWidget):
    def __init__(self, ws, animation, tr):
        super().__init__()
        self.ws, self.animation, self.tr_ = ws, animation, tr
        self.frames, self.sound, self.shown_parts = [], None, False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.button = QPushButton(tr('spell_play'))
        self.button.clicked.connect(lambda *_: self.load())
        self.audible = QCheckBox(tr('spell_sound'))
        self.audible.setChecked(True)
        self.audible.setVisible(sys.platform == 'win32')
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
        """Draw the frames again (the files may have changed), then play."""
        self.button.setEnabled(False)
        self.status.setText(self.tr_('spell_drawing'))
        thread = Render(self.ws, self.animation)
        thread.done.connect(self.loaded)
        thread.start()

    def loaded(self, result, error):
        self.button.setEnabled(True)
        if result is None:
            self.status.setText(error)
            return
        self.frames, self.sound, parts = result
        self.status.setText(self.tr_('spell_note'))
        self.show_parts(parts)
        self.screen_.show()
        self.play()

    def show_parts(self, parts):
        while self.parts.count():
            self.parts.takeAt(0).widget().deleteLater()
        for name, wide, high, pictures in parts:
            box = QWidget()
            grid = QGridLayout(box)
            grid.setContentsMargins(0, 8, 0, 0)
            key, _, number = name.partition(' ')
            grid.addWidget(QLabel(self.tr_('spell_' + key, *(
                [int(number)] if number else []), wide, high)),
                0, 0, 1, ACROSS)
            for i, data in enumerate(pictures):
                label = QLabel()
                label.setPixmap(pixmap(data))
                grid.addWidget(label, 1 + i // ACROSS, i % ACROSS)
            grid.setColumnStretch(ACROSS, 1)
            self.parts.addWidget(box)

    def play(self):
        if self.sound and sys.platform == 'win32' and self.audible.isChecked():
            import winsound
            winsound.PlaySound(self.sound, winsound.SND_FILENAME
                               | winsound.SND_ASYNC)
        self.clock.start()
        self.timer.start()
        self.step()

    def step(self):
        t = int(self.clock.elapsed() * spell.FPS / 1000)
        if t >= len(self.frames):
            self.timer.stop()
            return
        self.screen_.setPixmap(pixmap(self.frames[t]))
