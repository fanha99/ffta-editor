"""The world map in a window: drawn from the workspace's files by
ffta.gamedata.worldview and walked by worldwalk, with no build."""
import random

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel,
                               QLayout, QPushButton, QVBoxLayout,
                               QWidget)

from ffta import savefile
from ffta.gamedata import (cards, missionflow, worldcards, worldmenu,
                           worldpub, worldview, worldwalk)
from ffta.pic import bgr
from ffta.scene import built, clan
from ffta.ui import worldpub as pubview
from ffta.ui.inputs import ComboBox

ROOMS = {'pub': worldpub, 'cards': worldcards}

ZOOM = 3
NEW_PLACE = -1
FPS = 59.73
SCROLL_MAX = 192
SIGN_FRAMES = 4


class Screen(QLabel):
    """The 240 x 160 picture; tells the view where it was clicked."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setFixedSize(worldview.W * ZOOM, worldview.H * ZOOM)
        self.setMouseTracking(True)

    def spot(self, event):
        p = event.position()
        return int(p.x()) // ZOOM, int(p.y()) // ZOOM + self.view.state['scroll']

    def mouseMoveEvent(self, event):
        self.view.point(*self.spot(event))

    def mousePressEvent(self, event):
        x, y = self.spot(event)
        slot = self.view.world.slot_under(x, y) if self.view.world else 0
        if not slot:
            return
        if event.button() == Qt.LeftButton:
            self.view.walk_to(slot)
        elif event.button() == Qt.RightButton:
            self.view.put(slot)

    def wheelEvent(self, event):
        self.view.scroll_by(-16 if event.angleDelta().y() > 0 else 16)


class WorldMapView(QWidget):
    def __init__(self, workspace, tr, parent=None):
        super().__init__(parent, Qt.Window)
        self.ws, self.tr_ = workspace, tr
        self.world, self.state, self.frames = None, None, None
        self.walk, self.image = None, None
        self.room, self.members = None, ()
        self.stay = False
        self.setWindowTitle(tr('worldview_title'))
        self.setFocusPolicy(Qt.StrongFocus)
        column = QVBoxLayout(self)
        column.setSizeConstraint(QLayout.SetFixedSize)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr('worldview_places')))
        self.places = ComboBox()
        self.places.addItem(tr('worldview_new_game'), False)
        self.places.addItem(tr('worldview_every'), True)
        self.places.activated.connect(lambda *_: self.restart())
        row.addWidget(self.places)
        self.locked = QCheckBox(tr('worldview_locked'))
        self.locked.clicked.connect(lambda *_: self.restart())
        row.addWidget(self.locked)
        row.addStretch()
        column.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr('worldview_clan')))
        self.clan = ComboBox()
        for behaviour in (1, 3, 0):
            self.clan.addItem(tr('worldview_clan_%d' % behaviour), behaviour)
        self.clan.addItem(tr('worldview_place'), NEW_PLACE)
        row.addWidget(self.clan)
        row.addStretch()
        for key, call in (('worldview_restart', self.restart),
                          ('worldview_reload', self.reload)):
            button = QPushButton(tr(key))
            button.clicked.connect(lambda *_, c=call: c())
            row.addWidget(button)
        column.addLayout(row)
        self.screen_ = Screen(self)
        column.addWidget(self.screen_)
        self.status = QLabel()
        column.addWidget(self.status)
        note = QLabel(tr('worldview_help'))
        note.setWordWrap(True)
        note.setFixedWidth(worldview.W * ZOOM)
        column.addWidget(note)
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(lambda: self.step())
        self.sign = QTimer(self)
        self.sign.setInterval(int(SIGN_FRAMES * 1000 / FPS))
        self.sign.timeout.connect(self.turn_sign)
        self.reload()

    def fail(self, error):
        self.timer.stop()
        self.frames = None
        self.status.setText(str(error) or type(error).__name__)

    def reload(self):
        self.room = None
        try:
            self.world = worldview.World(self.ws.files)
        except Exception as e:
            self.world = None
            self.fail(e)
            return
        self.restart()

    def restart(self):
        """A new game's map again, without clans."""
        if self.world is None:
            return
        self.timer.stop()
        self.frames = None
        state = worldview.new_state()
        x, y = state['figures'][0]['x'], state['figures'][0]['y']
        state['party'] = next((n for n, at in self.world.slots.items()
                               if at == (x, y)), min(self.world.slots))
        state['markers'] = []
        if self.places.currentData():
            placed = state['places']
            taken = {slot for slot, _ in placed.values()}
            free = (n for n in sorted(self.world.slots) if n not in taken)
            for location in sorted(self.world.kinds):
                if location not in placed and self.world.kinds[location]:
                    slot = next(free, None)
                    if slot:
                        placed[location] = slot, 1
            self.open_keeper(state)
        state['open'] = 3 if self.locked.isChecked() else 0
        self.state = state
        self.stand()

    def open_keeper(self, state):
        """The card keeper in every town, and law cards to trade there."""
        state['flags'] = {self.world.rules['card_keeper_flag']}
        held = missionflow.holdings(state)
        for card in cards.card_stock(self.world, cards.law_set(state['flags']),
                                     random.Random()):
            if card:
                savefile.add_card(held, card)

    def stand(self, follow=True):
        """The screen while nobody moves; `follow` scrolls to the party."""
        state, slots = self.state, self.world.slots
        x, y = slots[state['party']]
        figures = [{'x': x, 'y': y, 'facing': state.get('facing', 0)}]
        figures += [{'x': slots[m['slot']][0], 'y': slots[m['slot']][1],
                     'kind': m['looks'] + 1, 'hidden': m['hidden']}
                    for m in state['markers']]
        state.update(figures=figures, cursor=(x + 8, y + 8),
                     cursor_shown=True, buttons=(24, 24))
        if follow:
            state['scroll'] = max(0, min(SCROLL_MAX, y + 8 - 100))
        self.show_state(state)
        self.say()

    def say(self, more=''):
        text = self.tr_('worldview_at', self.state['month'], self.state['day'],
                        self.state['party'])
        self.status.setText(text + ('   ' + more if more else ''))

    def turn_sign(self):
        """The TRADE sign of the card keeper moves on."""
        menu = self.state.get('menu') or {}
        if menu.get('screen') != 'trade':
            self.sign.stop()
            return
        menu['tick'] += SIGN_FRAMES
        self.show_state(self.state)

    def show_state(self, state):
        if (state.get('menu') or {}).get('screen') == 'trade' \
                and not self.sign.isActive():
            self.sign.start()
        try:
            if (state.get('menu') or {}).get('kind') in ROOMS:
                self.show_image(self.room.draw(state, self.members))
                return
            rows = self.world.draw(state)
        except Exception as e:
            self.fail(e)
            return
        colours = {}
        data = bytearray()
        for row in rows:
            for c in row:
                rgb = colours.get(c)
                if rgb is None:
                    rgb = colours[c] = bytes(bgr.rgb(c))
                data += rgb
        self.show_image(QImage(bytes(data), worldview.W, worldview.H,
                               3 * worldview.W, QImage.Format_RGB888).copy())

    def show_image(self, image):
        self.image = image
        self.screen_.setPixmap(QPixmap.fromImage(self.image).scaled(
            self.screen_.size()))

    KEYS = {Qt.Key_Return: 'a', Qt.Key_Enter: 'a', Qt.Key_Escape: 'b',
            Qt.Key_Up: 'up', Qt.Key_Down: 'down', Qt.Key_Space: 'start',
            Qt.Key_Left: 'left', Qt.Key_Right: 'right',
            Qt.Key_I: 'r', Qt.Key_L: 'l', Qt.Key_S: 'select'}

    def keyPressEvent(self, event):
        key = self.KEYS.get(event.key())
        if key:
            self.press(key)
        else:
            super().keyPressEvent(event)

    def press(self, key):
        """A key of the pad on the map: START opens the menu, R a place's
        Info, A takes the row, B leaves."""
        if self.world is None or self.frames is not None:
            return
        menu = self.state.get('menu')
        try:
            if menu is not None and menu['kind'] in ROOMS:
                if not ROOMS[menu['kind']].press(self.world, self.state, key,
                                                 self.members):
                    self.open_town(menu['place'])
                    return
                self.show_state(self.state)
                return
            if menu is not None and (menu['kind'] == 'help'
                                     or menu.get('help') is not None):
                if key in ('a', 'b'):
                    self.turn_help()
                return
            if menu is None:
                if key == 'start':
                    self.open_menu('foot')
                elif key == 'r':
                    self.open_info()
                elif key == 'l':
                    self.open_law()
                elif key == 'select':
                    self.open_help()
                return
            if menu['kind'] == 'law' and key in ('left', 'right', 'select'):
                if key == 'select':
                    self.state['menu'] = dict(menu, help=0)
                else:
                    self.state['menu'] = dict(menu,
                                              column=int(key == 'right'))
                self.show_state(self.state)
                return
            rows = worldmenu.items(self.world, self.state)
            if menu['kind'] == 'law' and key in ('up', 'down'):
                row = menu['row'] + (1 if key == 'down' else -1)
                first = menu['first']
                if not 0 <= row < worldmenu.LAW_ROWS:
                    first = (first + row - menu['row']) % worldmenu.LAW_DAYS
                    row = menu['row']
                self.state['menu'] = dict(menu, row=row, first=first)
                self.show_state(self.state)
                return
            if key in ('up', 'down') and rows:
                row = menu['row'] + (1 if key == 'down' else -1)
                self.state['menu'] = dict(menu, row=row % len(rows), tick=0)
            elif key == 'b':
                up = {'list': 'foot', 'system': 'foot'}.get(menu['kind'])
                if up:
                    self.open_menu(up)
                    return
                del self.state['menu']
                self.timer.stop()
                self.stand()
                return
            elif key == 'a' and rows:
                what = rows[menu['row']][0]
                if menu['kind'] == 'foot' and what in (3, 4):
                    self.open_menu('list' if what == 3 else 'system')
                    return
                if menu['kind'] == 'list':
                    self.pick_place(what)
                    return
                if menu['kind'] == 'town' and what[2] == 'pub':
                    self.open_pub(menu['place'])
                    return
                if menu['kind'] == 'town' and what[2] == 'card keeper':
                    self.open_cards(menu['place'])
                    return
            self.show_state(self.state)
        except Exception as e:
            self.fail(e)

    def open_info(self):
        """R: the Info window of the place under the cursor."""
        slot = self.world.slot_under(*self.state['cursor'])
        location = next((n for n, (at, _) in self.state['places'].items()
                         if at == slot), None)
        if location is None:
            return
        self.state['menu'] = {'kind': 'info', 'place': location, 'row': 0}
        self.show_state(self.state)

    def open_help(self):
        """SELECT: the HELP box of the place under the cursor."""
        slot = self.world.slot_under(*self.state['cursor'])
        location = next((n for n, (at, _) in self.state['places'].items()
                         if at == slot), None)
        message = location and worldmenu.place_message(self.world, location)
        if not message:
            return
        self.state['menu'] = {'kind': 'help', 'message': message, 'page': 0}
        self.show_state(self.state)

    def turn_help(self):
        """A or B in a HELP box: the next page, after the last one close."""
        menu = self.state['menu']
        here = 'page' if menu['kind'] == 'help' else 'help'
        message = menu['message'] if menu['kind'] == 'help' else \
            worldmenu.law_message(self.world, menu)
        if menu[here] + 1 < len(worldmenu.help_pages(self.world, message)):
            self.state['menu'] = dict(menu, **{here: menu[here] + 1})
        elif menu['kind'] == 'help':
            del self.state['menu']
        else:
            self.state['menu'] = dict(menu, help=None)
        self.show_state(self.state)

    def open_law(self):
        """L: the Law window, the calendar set 0 from today."""
        self.state['menu'] = {'kind': 'law', 'set': 0, 'row': 0, 'first': 0,
                              'day': self.state['day']}
        self.show_state(self.state)

    def arrive(self, arrived):
        """What `Walk.arrival` says: a story mission or a town's menu."""
        if not arrived:
            return
        if arrived[0] == 'mission':
            self.say(self.tr_('worldview_mission', arrived[1]))
        elif arrived[0] == 'town':
            self.open_town(arrived[1])

    def open_town(self, location):
        """What arriving at a town, or A on it, opens."""
        self.state['menu'] = {'kind': 'town', 'place': location, 'row': 0}
        self.show_state(self.state)

    def open_pub(self, location):
        """The pub of a town: its own screen until it is left."""
        self.open_room(worldpub, location)

    def open_cards(self, location):
        """The card keeper of a town, in the same way."""
        self.open_room(worldcards, location)

    def open_room(self, rules, location):
        if self.room is None or self.room.rules is not rules:
            try:
                self.room = pubview.Room(self.world, built.of(self.ws), rules)
            except (Exception, SystemExit) as e:
                self.fail(e)
                return
            self.members = clan.new_game(self.room.data).members
        rules.open(self.world, self.state, location)
        self.show_state(self.state)

    def open_menu(self, kind):
        self.state['menu'] = {'kind': kind, 'row': 0, 'tick': 0}
        self.show_state(self.state)

    def pick_place(self, location):
        """The Area List's choice: the map stays there and the place shakes."""
        state = worldmenu.point(self.world, self.state)
        del state['menu']
        state.pop('effect', None)
        self.state.pop('menu')
        self.state.update(cursor=state['cursor'], scroll=state['scroll'],
                          cursor_shown=True)
        self.walk, self.stay = None, True
        base = dict(self.state)
        self.run_frames(dict(base, effect=('pick', location, t))
                        for t in range(self.world.effect_frames['pick']))

    def point(self, x, y):
        if self.world is None or self.frames is not None \
                or self.state.get('menu') \
                or (x, y) == self.state['cursor']:
            return
        self.state['cursor'] = x, y
        self.show_state(self.state)
        slot = self.world.slot_under(x, y)
        self.say(self.tr_('worldview_over', slot) if slot else '')

    def scroll_by(self, lines):
        if self.world is None or self.frames is not None \
                or self.state.get('menu'):
            return
        self.state['scroll'] = max(0, min(SCROLL_MAX,
                                          self.state['scroll'] + lines))
        self.show_state(self.state)

    def put(self, slot):
        """What a right click does, as the box above says."""
        if self.world is None or self.state.get('menu'):
            return
        if self.clan.currentData() == NEW_PLACE:
            self.add_place(slot)
        else:
            self.toggle_clan(slot)

    def add_place(self, slot):
        """The next place not on the map lands on a free spot."""
        if self.world is None or self.frames is not None:
            return
        places = self.state['places']
        if any(at == slot for at, _ in places.values()):
            return
        location = next((n for n, kind in sorted(self.world.kinds.items())
                         if kind and n not in places), None)
        if location is None:
            return
        places[location] = slot, 1
        try:
            length = len(self.world.drop())
        except Exception as e:
            self.fail(e)
            return
        y = self.world.slots[slot][1]
        if not 32 <= y - self.state['scroll'] <= 128:
            self.state['scroll'] = max(0, min(SCROLL_MAX, y - 80))
        state = dict(self.state)
        self.walk = None
        self.run_frames(dict(state, effect=('drop', location, t))
                        for t in range(length))

    def toggle_clan(self, slot):
        if self.world is None or self.frames is not None:
            return
        markers = self.state['markers']
        kept = [m for m in markers if m['slot'] != slot]
        if len(kept) == len(markers):
            kept.append({'slot': slot, 'looks': len(markers) % 3,
                         'behaviour': self.clan.currentData(), 'goal': slot,
                         'home': slot, 'days': 120, 'hidden': False})
        self.state['markers'] = kept
        self.stand(follow=False)

    def walk_to(self, slot):
        if self.world is None or self.frames is not None \
                or self.state.get('menu'):
            return
        try:
            self.walk = worldwalk.Walk(self.world, self.state)
            if not self.walk.route(self.walk.party.slot, slot):
                if slot != self.state['party']:
                    self.say(self.tr_('worldview_no_way', slot))
                    return
                arrived = self.walk.arrival()
                self.arrive(arrived)
                return
        except Exception as e:
            self.fail(e)
            return
        self.run_frames(self.walk.journey(slot))

    def run_frames(self, frames):
        self.frames, self.done = frames, 0
        self.clock.start()
        self.timer.start()

    def step(self, due=None):
        """Run what moves up to the frame that is due and draw that one."""
        if self.frames is None:
            return
        if due is None:
            due = int(self.clock.elapsed() * FPS / 1000) + 1
        shown = None
        while self.done < due:
            frame = next(self.frames, None)
            if frame is None:
                break
            shown, self.done = frame, self.done + 1
        if self.done >= due:
            if shown:
                self.show_state(shown)
            return
        self.timer.stop()
        self.frames = None
        walk = self.walk
        if self.stay:
            self.stay = False
            self.show_state(self.state)
            return
        if walk is None:
            self.stand(follow=False)
            return
        self.state.update(
            party=walk.party.slot, facing=walk.party.facing,
            month=walk.month, day=walk.day,
            markers=[dict(f.marker, slot=f.slot) for f in walk.markers])
        self.state.update(places=walk.state['places'],
                          turf=walk.state.get('turf', {}),
                          missions=walk.state.get('missions', []),
                          days=walk.state.get('days', {}),
                          dispatch=walk.state.get('dispatch', {}),
                          flags=walk.state.get('flags', set()))
        self.stand()
        if walk.stopped:
            self.say(self.tr_('worldview_met'))
            return
        self.arrive(walk.arrival())

    def hideEvent(self, event):
        self.timer.stop()
        self.frames = None
        super().hideEvent(event)
