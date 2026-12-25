"""An ability's effect, played as ffta/gfx/spells draws it, with the
workspace's spells/ and audio/ edits built into the ROM in memory.  Each frame
is drawn as it is shown and the sound mixed with it; nothing is stored."""
import copy
import struct

from PySide6.QtCore import QElapsedTimer, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ffta.battle import poses
from ffta.gamedata import index
from ffta.gfx import spell, sprites
from ffta.gfx.spellfast import Painter
from ffta.gfx.spells import PLAYABLE, before, effect, numbers, units
from ffta.scene import built

ZOOM = 2
GROUND = (32, 40, 56)
TAIL = 8
UNITS = ('sprites', 'sprite_edits', 'learn', 'stats')
RANGE = 6


def edited(ws):
    """The ROM with the workspace's sound, spell colours, tiles and numbers,
    and its unit sprites and who learns what; without those where they do not
    build on their own."""
    try:
        return ws.image(UNITS + built.SPELLS)[0]
    except (Exception, SystemExit):
        return ws.image(built.SPELLS)[0]


def actor(rom, animation):
    """(attacker's sprite set, weapon item, whether on oneself) for a preview:
    the first job that can use the animation's ability with every pose it asks
    for, else the first that can use it; (None, None, False) for none."""
    check = poses.Check(rom)
    base = index.address(rom, 'abilities') - poses.B
    asked = poses.table().get(animation, ())
    weapons, first = {}, None
    for i in range(1, sprites.ITEM_COUNT):
        at = sprites.ITEMS - poses.B + i * sprites.ITEM_REC
        if struct.unpack_from('<H', rom, at + poses.ITEM_SPRITE)[0]:
            weapons.setdefault(rom[at + poses.ITEM_TYPE], i)
    for _, _, _, number, _, kinds, entry, played in poses.users(rom):
        if played != animation or not 0 < number < len(check.sets):
            continue
        own = rom[base + entry['ref'] * poses.ABILITY_REC + RANGE] == 0
        for kind in [k for k in kinds if k in weapons] or [0]:
            found = number, weapons[kind] if kind else 0, own
            first = first or found
            if not any(check.fault(number, c, e, (kind,) if kind else ())
                       for c, e in asked):
                return found
    return first or (None, None, False)


def timing(rom, animation, number, weapon):
    """The numbers that time `animation` by the attacker shown, sprite set
    `number` holding item `weapon`; {} where its set lacks a pose or an event
    the routine waits for, which keeps the captured attacker's."""
    if number is None:
        return {}
    kind = rom[sprites.ITEMS - poses.B + weapon * sprites.ITEM_REC
               + poses.ITEM_TYPE] if weapon else None
    pose = poses.ATTACK_POSE.get(kind, poses.UNARMED) \
        + (spell.ATTACKER[1]() & 3)
    check = poses.Check(rom)
    if not 0 < number < len(check.sets) or check.lacks(number, pose) or any(
            check.fault(number, c, e, (kind,) if kind else ())
            for c, e in poses.table().get(animation, ())):
        return {}
    return {'attacker.set': number, 'attacker.pose': pose,
            'attacker.swing': spell.swing_song(kind)}


def players(image, animation, at_of, mine):
    """(the casting before it or None, its player, their frames), made and run
    under the numbers `mine`, without them where that fails."""
    try:
        with numbers.instead(mine):
            played = effect(image, animation)
            played.stands = at_of((played.x, played.y))
            cast = before(image, animation, *at_of((played.x, played.y)))
            return [(one, one.frames()) for one in (cast, played) if one]
    except Exception:
        if not mine:
            raise
        return players(image, animation, at_of, {})


def shown_frames(image, animation):
    """[(player, its frames with the units)] as the preview plays them."""
    attacker, weapon, own = actor(image, animation)

    def beside(target):
        return target if own else units.beside(*target)

    made = players(image, animation, beside,
                   timing(image, animation, attacker, weapon))
    target = made[-1][0].x, made[-1][0].y
    return [(one, units.add(one, frames, beside(target), target, attacker,
                            weapon)) for one, frames in made]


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
        self.units = QCheckBox(tr('spell_units'))
        self.units.setChecked(True)
        self.units.setEnabled(animation in PLAYABLE)
        self.units.toggled.connect(lambda *_: self.draw())
        self.shown = None
        row.addWidget(self.button)
        row.addWidget(self.audible)
        row.addWidget(self.units)
        row.addStretch()
        column.addLayout(row)
        self.screen_ = QLabel()
        self.screen_.setFixedSize(240 * ZOOM, 160 * ZOOM)
        self.screen_.hide()
        column.addWidget(self.screen_)
        self.status = QLabel()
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
            self.frames = []
            for one, frames in shown_frames(image, self.animation):
                painter = Painter(one, GROUND)
                self.frames += [(painter, frame) for frame in frames]
            self.shown = None
        except (Exception, SystemExit) as e:
            self.status.setText(str(e) or type(e).__name__)
            self.status.show()
            return
        from ffta.ui.stageplayer import Sound
        if image is not self.image:
            self.close_sound()
            self.sound, self.image = Sound(image), image
        self.status.clear()
        self.status.hide()
        self.screen_.show()
        QTimer.singleShot(0, self.reveal)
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
        self.at = 0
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
            self.shown = shown
            self.draw()

    def draw(self):
        """The last frame due, with the units or without."""
        if self.shown is None:
            return
        painter, frame = self.shown
        if not self.units.isChecked():
            frame = copy.copy(frame)
            frame.units = []
        self.screen_.setPixmap(pixmap(painter.draw(frame), 240, 160))

    def close_sound(self):
        if self.sound is not None:
            self.sound.close()

    def hideEvent(self, event):
        self.timer.stop()
        self.close_sound()
        super().hideEvent(event)
