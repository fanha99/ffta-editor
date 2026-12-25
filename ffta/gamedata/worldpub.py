"""The pub of a town (0805CF5C): its menu, the rumours and missions on offer,
a mission's pages, accepting one, quitting one.  Drawn over the room from a workspace's files,
with the windows of worldmenu; the room and the speech boxes are the scene
player's (ffta/ui/worldpub.py).  The card keeper (worldcards) draws with the
same Layers, compose, menu_window and add_funds.

    worldpub.open(world, state, location)
    worldpub.press(world, state, key, members) -> False once the pub is left
    worldpub.layers(world, state)              # Layers
    worldpub.compose(world, layers, backdrop)  # 160 rows of 240 BGR555

state['menu'] is {'kind': 'pub', 'screen', 'place', 'row', ...}; the screens
are 'menu', 'say' (the keeper speaks), 'rumors', 'rumor', 'missions',
'detail', 'members', 'confirm', 'running', 'quit' (a running mission's pages)
'quit_confirm', 'equip' (which mission items to bring) and 'items' (the ones
held).  `members` are the clan's units (ffta.scene.clan), of whom a dispatch
takes one.

Not drawn: the status screen R Info opens.
docs/formats/graphics.md ("The pub").
"""
import random

from ffta import savefile
from ffta.gamedata import cards, missionflow, worldmission, worldview
from ffta.gamedata.worldmenu import (Glyphs, ICON_COLOURS, Window,
                                     box_frame, box_text, icon_colours,
                                     pointer_tile)
from ffta.gfx.screens_gba import tile
from ffta.scene import boxtext
from ffta.strings import dialogue, textcodec

EVENT, KEEPER = 'pub_event', 'pub_keeper'
GREETING, AGAIN = 62, 63
HEARD = 64
NO_RUMORS, NO_MISSIONS, WHAT_MISSION, ACCEPTED_ONES, NONE_TAKEN = 65, 66, 67, 68, 69
NOBODY, FEE, REQUIRED_ITEMS, SKILL, JOB, DISPATCH = 70, 71, 72, 74, 75, 76
CHOOSE, NOTHING_HELD, ALL_SET, BE_SURE = 77, 80, 84, 86
ASK_ITEMS, NO_ITEMS_NEEDED = 88, 89
TOLD_ITEMS = 0x202
EQUIP_WINDOW, ITEMS_WINDOW = 5, 6
EQUIP_OK = 2
ITEMS_TITLE = 15
EMPTY_SLOT, OK_WORD = 0x40, 0x43
REQUIRED_COLOUR = 10
DIM = 3
REMOVE_LABEL = (23, 19, 10), (28, 19, 11)
AWAY_OR_UNFIT = 0x1C
PREVIEW_ANIMATIONS = {0: 3, 1: 6, 2: 6, 3: 0, 4: 0, 5: 3}
NEVER_SENT = (2, 8)
LEVEL_ROW = 13
THANKS, WINDOW_SHOPPING = 78, 85
QUITTED, ASK_QUIT = 81, 3
PAID, GIL, PROMPT_Y, PROMPT_AT = 68, 732, 7, ((40, 0), (72, 4))
QUITTABLE, QUIT_PAGE = 4, 3
RUMOR_TEXTS, RUMOR_READ = 8, 0x500
SPECIAL_ICON = 1
RUMORS, MISSIONS, QUIT, LEAVE = range(4)
MENU_WINDOW, RUMOR_WINDOW, MISSION_WINDOW, MEMBER_WINDOW = 1, 2, 3, 4
QUIT_WINDOW = 7
TEXT_WINDOW = 2, 1, 26, 19
REFUSALS = {'not enough gil': FEE, 'the unit has another job': JOB,
            'the clan skill is too low': SKILL,
            'a mission item is missing': REQUIRED_ITEMS}


class Layers:
    """What lies over the room: the windows' `panel` (opaque), `fill`
    (see-through) and `pointer`, {(x, y): colour number}; the message the
    keeper speaks (`say`)."""

    def __init__(self):
        self.panel, self.fill, self.pointer, self.colours = {}, {}, {}, []
        self.say, self.say_page = None, 0
        self.preview = None

    def add(self, window):
        self.panel.update(window.panel)
        self.fill.update(window.fill)
        self.pointer.update(window.pointer)


def _numbers(world, name):
    return world.screen[name]


def message(world, key, values=()):
    """A message of dialogue.txt as the game's bytes, `values` {code: text}
    put in its variables."""
    return textcodec.loads(_text(world, key, values))


def _text(world, key, values=()):
    if not hasattr(world, 'messages'):
        world.messages = dialogue.load(world.at('dialogue.txt'))
    text = world.messages[key]
    for code, value in dict(values).items():
        if code != 'items':
            text = text.replace('@%%(%02X)' % code, value)
    return text


def rumors(world, state):
    return worldmission.rumors(world, state['menu']['place'],
                               state.get('flags', ()),
                               state.get('variables', {}))


def _dice(state):
    """state['dice'], made if there is none."""
    return state.setdefault('dice', random.Random())


def _listed(world, state):
    """[(mission id, status)] of the game's list; a state without one gets
    what a day would have put there."""
    if not state.get('missions'):
        ids = worldmission.board(
            world, state.get('flags', set()), state.get('variables', {}),
            state.get('month', 1), state['places'],
            rng=_dice(state),
            rolled=state.setdefault('rolled', {}))
        state['missions'] = ids
    return state['missions']


def offered(world, state):
    """The ids the pub lists (080D0590); the statuses follow."""
    markers = sum(1 for m in state.get('markers', ()) if m)
    shown, state['missions'] = worldmission.pub_board(
        world, _listed(world, state), state['menu']['place'], state['places'],
        markers, flags=state.get('flags', ()))
    return shown


def running(world, state):
    return [i for i, status in state.get('missions', ())
            if status == 0 and i not in worldmission.DUMMIES]


def open(world, state, place):
    state['menu'] = {'kind': 'pub', 'screen': 'menu', 'place': place,
                     'row': 0, 'tick': 0, 'greeting': GREETING}
    state['menu']['shown'] = offered(world, state)


def _go(state, screen, **more):
    menu = state['menu']
    state['menu'] = dict(menu, screen=screen, **more)


def _say(state, number, then, values=(), **more):
    """The keeper speaks; a key goes on to screen `then`."""
    _go(state, 'say', message=number, then=then, values=dict(values),
        say_page=0, **dict({'bare': False, 'a_only': False,
                           'window': False}, **more))


def _menu(state, row):
    _go(state, 'menu', row=row, first=0, greeting=AGAIN)


def _accepted(world, state, bare=False):
    """The row of the running missions: the list, or that there is none.
    `bare`: the gil is not on the screen any more."""
    if running(world, state):
        _say(state, ACCEPTED_ONES, 'running', row=0, first=0, back=QUIT,
             a_only=False, bare=bare)
    else:
        _say(state, NONE_TAKEN, 'menu', a_only=True, bare=bare)


def _rows(world, state):
    """The ids the open list shows."""
    screen = state['menu']['screen']
    if screen == 'rumors':
        return [r['title'] for r in rumors(world, state)]
    if screen == 'missions':
        return state['menu']['shown']
    if screen == 'running':
        return running(world, state)
    return []


def pages(world, state):
    """How many pages the open text has."""
    menu = state['menu']
    if menu['screen'] == 'say':
        return len(boxtext.layout(Glyphs(world), message(
            world, ('table', 4, menu['message']), menu['values'])))
    if menu['screen'] == 'rumor':
        return len(_rumor_pages(world, menu['rumor']))
    if menu['screen'] == 'equip':
        return menu['say_page'] + 1
    return 4 if menu.get('unit') is not None or menu.get('asked') else 3


def _rumor_pages(world, rumor):
    return boxtext.layout(Glyphs(world), message(
        world, ('table', RUMOR_TEXTS, rumor - 1)))


def _scroll(menu, row, count, rows):
    row = row % count if count <= rows else max(0, min(row, count - 1))
    first = min(max(menu.get('first', 0), row - rows + 1), row)
    return dict(menu, row=row, first=first)


def _window(world, kind):
    return {k: int(v) for k, v in next(
        r for r in world.table('pub_windows')
        if int(r['window']) == kind).items()}


def press(world, state, key, members=()):
    menu = state['menu']
    screen = menu['screen']
    if screen == 'menu':
        if key in ('up', 'down'):
            _go(state, screen, row=(menu['row'] + (1 if key == 'down' else -1))
                % 4)
        elif key == 'b' or key == 'a' and menu['row'] == LEAVE:
            del state['menu']
            return False
        elif key == 'a' and menu['row'] == RUMORS:
            if rumors(world, state):
                _say(state, HEARD, 'rumors', row=0, first=0)
            else:
                _say(state, NO_RUMORS, 'menu')
        elif key == 'a' and menu['row'] == MISSIONS:
            shown = offered(world, state)
            if shown:
                _say(state, WHAT_MISSION, 'missions', row=0, first=0,
                     shown=shown)
            else:
                _say(state, NO_MISSIONS, 'menu')
        elif key == 'a':
            _accepted(world, state)
    elif screen == 'say':
        if key == 'a' or key == 'b' and not menu.get('a_only'):
            left = pages(world, state) - menu['say_page'] - 1
            if menu['then'] == 'equip' and left == 1:
                _go(state, 'equip', say_page=menu['say_page'] + 1)
            elif left:
                _go(state, screen, say_page=menu['say_page'] + 1)
            elif menu['then'] == 'equip_again':
                _equip(world, state, False, menu['cursor'], opened=True)
            elif menu['then'] == 'accepted':
                _accepted(world, state, bare=True)
            else:
                _go(state, menu['then'], a_only=False,
                    **({'greeting': AGAIN} if menu['then'] == 'menu' else {}))
    elif screen in ('rumors', 'missions', 'running'):
        ids = _rows(world, state)
        rows = _window(world, {'rumors': RUMOR_WINDOW,
                               'missions': MISSION_WINDOW,
                               'running': QUIT_WINDOW}[screen])['rows']
        if key in ('up', 'down') and ids:
            state['menu'] = _scroll(menu, menu['row']
                                    + (1 if key == 'down' else -1),
                                    len(ids), rows)
        elif key == 'b':
            _menu(state, {'rumors': RUMORS, 'missions': MISSIONS,
                          'running': QUIT}[screen])
        elif key == 'a' and screen == 'rumors':
            rumor = ids[menu['row']]
            state.setdefault('flags', set()).add(RUMOR_READ + rumor)
            _go(state, 'rumor', rumor=rumor, page=0)
        elif key == 'a' and screen == 'missions':
            _go(state, 'detail', mission=ids[menu['row']], page=0, unit=None,
                asked=False, held=None)
        elif key == 'a' and ids:
            ident = ids[menu['row']]
            _go(state, 'quit', mission=ident, page=QUIT_PAGE, asked=True,
                unit=state.get('accepted', {}).get(ident, {}).get('unit'))
    elif screen == 'quit':
        if key in ('left', 'right'):
            _go(state, screen, page=(menu['page'] + (1 if key == 'right'
                                                     else -1))
                % pages(world, state))
        elif key in ('a', 'b'):
            flags = missionflow.mission(world, menu['mission'])['flags']
            if key == 'a' and flags & QUITTABLE:
                _go(state, 'quit_confirm', answer=0)
            else:
                _go(state, 'running')
    elif screen == 'quit_confirm':
        if key in ('left', 'right', 'up', 'down'):
            _go(state, screen, answer=1 - menu['answer'])
        elif key == 'b':
            _go(state, 'quit')
        elif key == 'a' and menu['answer']:
            _go(state, 'running')
        elif key == 'a':
            _quit(world, state, members)
    elif screen == 'rumor':
        if key in ('a', 'b'):
            if key == 'a' and menu['page'] + 1 < pages(world, state):
                _go(state, screen, page=menu['page'] + 1)
            else:
                _go(state, 'rumors')
    elif screen == 'detail':
        if menu.get('asked') and menu['page'] == 3 and key in ('a', 'b'):
            if key == 'a':
                _go(state, 'confirm', answer=0)
            else:
                _equip(world, state, True)
        elif key in ('left', 'right', 'l', 'r'):
            step = -1 if key in ('left', 'l') else 1
            _go(state, screen,
                page=(menu['page'] + step) % pages(world, state))
        elif key == 'b':
            _go(state, 'missions')
        elif key == 'a':
            _take(world, state, members)
    elif screen == 'members':
        window = _window(world, MEMBER_WINDOW)
        members = sendable(world, state, members, menu['mission'])
        if key in ('up', 'down') and members:
            state['menu'] = _scroll(
                dict(menu, first=menu.get('member_first', 0)),
                menu.get('member', 0) + (1 if key == 'down' else -1),
                len(members), window['rows'])
            _go(state, screen, member=state['menu']['row'],
                member_first=state['menu']['first'], row=menu['row'],
                first=menu['first'])
        elif key == 'b':
            _go(state, 'detail')
        elif key == 'a' and members:
            unit = members[menu.get('member', 0)]
            _check(world, state, unit)
    elif screen == 'confirm':
        if key in ('left', 'right', 'up', 'down'):
            _go(state, screen, answer=1 - menu['answer'])
        elif key == 'b':
            _go(state, 'detail')
        elif key == 'a' and menu['answer']:
            _say(state, WINDOW_SHOPPING, 'missions', unit=None, asked=False,
                 held=None)
        elif key == 'a':
            _accept(world, state, members)
    elif screen == 'equip':
        _press_equip(world, state, key)
    elif screen == 'items':
        _press_items(world, state, key)
    return True


def _take(world, state, members):
    """A on a mission's page: a dispatch asks whom to send."""
    ident = state['menu']['mission']
    mission = missionflow.mission(world, ident)
    if mission['type']:
        if members:
            leader = min(members, key=lambda m: m.slot)
            _go(state, state['menu']['screen'], leader=textcodec_name(leader))
        _check(world, state, None)
    elif not sendable(world, state, members):
        _say(state, NOBODY, 'detail')
    else:
        state.setdefault('clan_levels', [[1, 0] for _ in range(9)])
        reason = missionflow.why_not(world, state, ident, terms=True)
        if reason:
            _refuse(world, state, ident, None, reason)
        elif not sendable(world, state, members, ident):
            _refuse(world, state, ident, None, 'the unit has another job')
        else:
            _hold(world, state)
            _say(state, DISPATCH, 'members', member=0, member_first=0,
                 bare=True)


def sendable(world, state, members, ident=None):
    """The members a dispatch can choose from, in the game's order
    (080611F0); with `ident`, those of the job it asks for."""
    away = {a.get('unit') for a in state.get('accepted', {}).values()}
    job = ident and missionflow.mission(world, ident)['need_job']
    return [m for m in sorted(members, key=lambda m: -m.slot)
            if m.special not in NEVER_SENT and not m.flags & AWAY_OR_UNFIT
            and m.slot not in away
            and (not job or missionflow.job_key(world, m.job) == job)]


def _check(world, state, unit):
    """Ask to accept, or have the keeper say why not (0805DF94)."""
    ident = state['menu']['mission']
    state.setdefault('clan_levels', [[1, 0] for _ in range(9)])
    reason = missionflow.why_not(world, state, ident, unit)
    if reason is None:
        _go(state, state['menu']['screen'],
            unit=None if unit is None else unit.slot)
        _hold(world, state)
        _equip(world, state, True)
        return
    if reason in REFUSALS:
        _refuse(world, state, ident, unit, reason)


def _refuse(world, state, ident, unit, reason):
    values = _values(world, state, ident, unit)
    values[0x15] = values[0x24] if values[0x24] != '-' else values[0x25]
    _say(state, REFUSALS[reason],
         'missions' if REFUSALS[reason] == FEE else 'detail', values)


def _accept(world, state, members):
    menu = state['menu']
    ident = menu['mission']
    unit = next((m for m in members if m.slot == menu['unit']), None)
    values = _values(world, state, ident, unit)
    missionflow.accept(world, state, ident, unit, _dice(state),
                       items=menu['held']['codes'])
    state['menu']['shown'] = offered(world, state)
    _say(state, THANKS, 'missions' if state['menu']['shown'] else 'menu',
         values, row=0, first=0, shown=state['menu']['shown'], held=None)


def _hold(world, state):
    """The mission items the EQUIP window chooses from, the required ones in
    their slots (0805DF94).  `list` are records of the save, `slots` and
    `required` positions in it, `codes` what the slots pass on.  Kept while
    the mission's page stays open."""
    menu = state['menu']
    if menu.get('held'):
        return
    records = savefile.mission_items(missionflow.holdings(state))
    free = [(n, code) for n, (code, _, holder) in enumerate(records)
            if code and not holder]
    held = {'list': [n for n, _ in free], 'codes': [0, 0],
            'slots': [None, None], 'required': set(), 'taken': set()}
    mission = missionflow.mission(world, menu['mission'])
    for slot, code in enumerate((mission['need_item1'],
                                 mission['need_item2'])):
        at = next((i for i, (_, c) in enumerate(free)
                   if c == code and i not in held['taken']), None)
        if code and at is not None:
            held['slots'][slot] = at
            held['codes'][slot] = code
            held['required'].add(at)
            held['taken'].add(at)
    _go(state, menu['screen'], held=held)


def _code(state, position):
    """The mission item at `position` of the EQUIP window's list."""
    record = state['menu']['held']['list'][position]
    return savefile.mission_items(missionflow.holdings(state))[record][0]


def _equip(world, state, option, cursor=EQUIP_OK, opened=False):
    """The keeper speaks of the items (0805D1C0) and the EQUIP window opens
    with the last page."""
    menu = state['menu']
    if menu['held']['required']:
        number = ALL_SET
    elif TOLD_ITEMS in state.get('flags', ()):
        number = CHOOSE
    else:
        number = ASK_ITEMS if option else NO_ITEMS_NEEDED
    unit = next((m for m in menu.get('members', ())
                 if m.slot == menu.get('unit')), None)
    values = _values(world, state, menu['mission'], unit)
    if unit is None:
        values[0x00] = menu.get('leader', values[0x00])
    _say(state, number, 'equip', values, cursor=cursor, bare=True,
         a_only=True, window=opened)
    if pages(world, state) == 1:
        _go(state, 'equip')


def _press_equip(world, state, key):
    menu = state['menu']
    held, cursor = menu['held'], menu['cursor']
    slots, required = held['slots'], held['required']
    if key == 'down':
        cursor += 1
        if cursor > EQUIP_OK:
            cursor = 0
            for slot in slots:
                cursor += slot in required
        _go(state, 'equip', cursor=cursor)
    elif key == 'up':
        cursor -= 1
        top = next((i for i in (2, 1) if slots[i - 1] in required), 0)
        _go(state, 'equip', cursor=EQUIP_OK if cursor < top else cursor)
    elif key == 'l' and cursor < EQUIP_OK:
        if slots[cursor] is not None and slots[cursor] not in required:
            _empty(held, cursor)
    elif key == 'b':
        if missionflow.mission(world, menu['mission'])['type']:
            _go(state, 'detail', page=0, asked=False, unit=None)
        else:
            _say(state, DISPATCH, 'members', unit=None, bare=True)
    elif key == 'a' and cursor == EQUIP_OK:
        _say(state, BE_SURE, 'detail', page=3, asked=True,
             bare=True)
    elif key == 'a' and not held['list']:
        _say(state, NOTHING_HELD, 'equip_again', cursor=cursor, a_only=True,
             bare=True, window=True)
    elif key == 'a':
        _go(state, 'items', pick=0, pick_first=0)


def _empty(held, slot):
    at = held['slots'][slot]
    held['taken'].discard(at)
    held['required'].discard(at)
    held['slots'][slot], held['codes'][slot] = None, 0


def _choose(state, position):
    """A on a held item puts it in the cursor's slot, or empties the slot
    that holds it already (0805DE30); False for one in the other slot,
    which the list does not let be chosen."""
    held, cursor = state['menu']['held'], state['menu']['cursor']
    current, taken = held['slots'][cursor], held['taken']
    if position == current:
        _empty(held, cursor)
    elif position in taken:
        return False
    else:
        taken.discard(current)
        held['slots'][cursor] = position
        held['codes'][cursor] = _code(state, position)
        taken.add(position)
    return True


def _press_items(world, state, key):
    menu = state['menu']
    count = len(menu['held']['list'])
    if key in ('up', 'down'):
        step = 1 if key == 'down' else -1
        moved = _scroll(dict(menu, first=menu['pick_first']),
                        menu['pick'] + step, count,
                        _window(world, ITEMS_WINDOW)['rows'])
        _go(state, 'items', pick=moved['row'], pick_first=moved['first'])
    elif key in ('a', 'b'):
        if key == 'a' and not _choose(state, menu['pick']):
            return
        _equip(world, state, True, menu['cursor'], opened=True)


def _quit(world, state, members):
    menu = state['menu']
    ident = menu['mission']
    unit = next((m for m in members if m.slot == menu['unit']), None)
    values = _values(world, state, ident, unit)
    missionflow.quit_mission(world, state, ident)
    _say(state, QUITTED, 'accepted', values, a_only=True, row=QUIT, first=0,
         unit=None, asked=False, bare=True)


def _item(world, item):
    """The name of a reward: item or mission item `item`."""
    return world.texts('units')[_numbers(world, 'pub_item_names')[0] + item] \
        if item else '-'


def _mission_item(world, code):
    return _item(world, code and code + missionflow.FIRST_MISSION_ITEM - 1)


def _digits(value):
    """A number as the game prints it into a text: the glyphs 0x118 on,
    all of one width."""
    return ''.join('{01:%02X}' % (0x18 + int(d)) for d in str(value))


def _values(world, state, ident, unit=None):
    """The variables of a mission's pages and speeches (table 9)."""
    mission = missionflow.mission(world, ident)
    ui = world.texts('ui')
    flags = mission['flags']
    done = mission['done_mode']
    if done and not flags & 0x1C:
        done += 4
    cancel = 10 if mission['type'] == 3 else 8 if flags & 4 else 9
    rolled = state.get('rolled', {}).get(ident, {})
    items = rolled.get('items') or [
        v if v < cards.POOLED else 0
        for v in (mission['reward_item1'], mission['reward_item2'])]
    drawn = rolled.get('cards') or [mission['reward_card1'],
                                    mission['reward_card2']]
    units = world.texts('units')
    names = _numbers(world, 'pub_card_names')[0]
    skills = _numbers(world, 'pub_skill_names')[0]
    days = mission['days_limit']
    job = '-'
    if mission['need_job']:
        job = next((units[int(r['name'])] if str(r['name']).isdigit()
                    else r['name'] for r in world.files.rows('stats/jobs.tsv')
                    if missionflow.job_key(world, int(r['id']))
                    == mission['need_job']), '-')
    held = state.get('menu', {}).get('held')
    need = held['codes'] if held else (mission['need_item1'],
                                       mission['need_item2'])
    values = {
        0x00: textcodec_name(unit) if unit else '-',
        0x13: _text(world, ('fixed', 2, cancel)).split('@c')[0],
        0x14: textcodec_name(unit) if unit else '-',
        0x1B: _digits(missionflow.fee(world, state, ident)) + ui[GIL],
        0x1C: mission['name'],
        0x1D: _digits(days) if days else '-',
        0x1E: _digits(mission['done_amount']),
        0x22: _mission_item(world, held['codes'][0] if held else 0),
        0x23: _mission_item(world, held['codes'][1] if held else 0),
        0x24: _mission_item(world, need[0]),
        0x25: _mission_item(world, need[1]),
        0x18: ui[skills + mission['need_skill'] - 1]
        if mission['need_skill'] else '-',
        0x19: job,
        0x1A: _digits(mission['need_skill_level']),
        0x81: _digits(mission['gil']),
    }
    values[0x87] = _text(world, ('fixed', 2, done), {0x1E: values[0x1E]})\
        .split('@c')[0]
    for n, item in enumerate(items):
        values[0x82 + n] = _item(world, item)
    for n, card in enumerate(drawn):
        values[0x84 + n] = units[names + (card - 1) % cards.LAWS + 1] \
            if 0 < card < 255 else '-'
    values['items'] = items
    return values


def textcodec_name(unit):
    """A member's name as a message's text."""
    return unit.name.replace('@0', '') if unit else '-'


def description(world, ident):
    """The text of a mission's first page (08013C20, code 0x80)."""
    first, second = _numbers(world, 'pub_descriptions')
    bank, index = (first, ident - 1) if ident <= 200 else (second, ident - 201)
    return _text(world, ('fixed', bank, index))


def _frame(world, left, top, width, height):
    colour, = world.screen['text_palette']
    return Window(world, left, top, width, height, colour)


def _number(window, value, right, row, palette):
    """Digits ending at pixel `right` of the window."""
    data = b''.join(bytes((0x81, 0x18 + int(d))) for d in str(value)) + b'\0'
    glyphs = Glyphs(window.world)
    wide = sum(glyphs.width(0x118 + int(d)) for d in str(value))
    window.write(data, right - wide, row, right, palette)


def menu_window(world, layers, left, top, width, words, picked_row, tick):
    """A keeper's menu: `words` of ui.tsv, a dot beside each, the orb on
    `picked_row`."""
    last = width - 1
    window = _frame(world, left, top, width, 3 + 2 * len(words))
    window.title(_numbers(world, 'pub_titles')[0], 2)
    dot, = world.screen['dot_palette']
    picked, plain = world.rules['picked_palette'], window.text_colour
    ui = world.texts('ui')
    for n, word in enumerate(words):
        row = 2 + 2 * n
        for k in range(2):
            window.put(window.panel, window.frame, 11 + k, last, row + k, dot)
        window.text(ui[word], 16, row, 8 * last,
                    picked if n == picked_row else plain)
    window.hand((pointer_tile(world.screen['hand_swing'], tick),),
                (left + last) * 8 - 1, (top + 2 + 2 * picked_row) * 8 + 5)
    layers.add(window)


def _menu_window(world, layers, state):
    menu = state['menu']
    size = _window(world, MENU_WINDOW)
    menu_window(world, layers, size['x'] - 1, size['y'], size['width'] + 3,
                _numbers(world, 'pub_menu'), menu['row'],
                menu.get('tick', 0))


def add_funds(world, state, layers):
    """The clan funds panel, under the windows."""
    left, top = _numbers(world, 'pub_funds_at')
    layers.panel.update({k: v for k, v in
                         world.panels(state, (left, top)).items()
                         if k not in layers.panel})


def _list_window(world, layers, state):
    menu = state['menu']
    screen = menu['screen']
    if screen == 'members':
        kind, first, row = MEMBER_WINDOW, menu.get('member_first', 0), \
            menu.get('member', 0)
    else:
        kind = {'rumors': RUMOR_WINDOW, 'missions': MISSION_WINDOW,
                'running': QUIT_WINDOW}[screen]
        first, row = menu.get('first', 0), menu.get('row', 0)
    size = _window(world, kind)
    ids = (sendable(world, state, layers.members, menu['mission'])
           if screen == 'members' else _rows(world, state))
    shown = min(len(ids), size['rows'])
    left, width = size['x'], size['width'] + 2
    top = size['y']
    if screen in ('rumors', 'missions', 'running'):
        lines = {int(r['lines']): int(r['y'])
                 for r in world.table('pub_heights')}
        if screen == 'rumors' and len(ids) <= 8:
            top = lines[len(ids) - 1]
        elif screen != 'rumors' and len(ids) <= 6:
            top = lines[len(ids)]
    window = _frame(world, left, top, width, 3 + 2 * shown)
    titles = _numbers(world, 'pub_titles')
    window.title(titles[4] if screen == 'members' else titles[1])
    plain, picked = window.text_colour, world.rules['picked_palette']
    if screen == 'missions':
        window.title(titles[2], _numbers(world, 'pub_price_column')[0])
    mission_icon, special, new = _numbers(world, 'pub_icons')
    for n, ident in enumerate(ids[first:first + shown]):
        line = 2 + 2 * n
        colour = picked if first + n == row else plain
        if screen == 'members':
            window.text(textcodec_name(ident), 8, line, 8 * (width - 1),
                        colour)
        elif screen == 'rumors':
            window.text(world.texts('misc')[ident], 8, line, 8 * (width - 1),
                        colour)
            if RUMOR_READ + ident not in state.get('flags', ()):
                window.icon(new, 15, line)
        else:
            mission = missionflow.mission(world, ident)
            window.icon(special if mission['type'] == SPECIAL_ICON
                        else mission_icon + mission['icon'], 1, line)
            window.text(mission['name'], 24, line, 8 * (width - 1), colour)
            if screen == 'missions':
                _number(window, missionflow.fee(world, state, ident),
                        8 * (width - 1), line, colour)
    if shown:
        x = left * 8 - 8
        window.hand((0, 1), x, (top + 2 + 2 * (row - first)) * 8 + 4)
    arrow, = _numbers(world, 'pub_arrow')
    for more, y, flip in ((first > 0, (top + 1) * 8 + 3, False),
                          (first + shown < len(ids),
                           (top + 2 + 2 * shown) * 8 - 3, True)):
        if more:
            _sprite(world, window.pointer, 'obj_small', (arrow,), 1,
                    (left + width - 1) * 8, y, vflip=flip)
    layers.add(window)


def _equip_window(world, layers, state):
    """The two slots and OK (window 5), and "L Remove" (080613D0)."""
    menu = state['menu']
    held = menu['held']
    cursor, choosing = menu['cursor'], menu['screen'] == 'items'
    size = _window(world, EQUIP_WINDOW)
    window = _frame(world, size['x'], size['y'], size['width'],
                    3 + 2 * size['rows'])
    titles = _numbers(world, 'pub_titles')
    window.title(titles[6])
    ui, picked = world.texts('ui'), world.rules['picked_palette']
    for row in range(size['rows']):
        line = 2 + 2 * row
        colour = window.text_colour
        at = held['slots'][row] if row < EQUIP_OK else None
        if at in held['required'] and at is not None:
            colour = REQUIRED_COLOUR
        if row == cursor:
            colour = picked
        if row == EQUIP_OK:
            text = ui[OK_WORD]
        elif at is None:
            text = ui[EMPTY_SLOT]
        else:
            text = _mission_item(world, _code(state, at))
            _mission_icon(world, window, _code(state, at), line)
        window.text(text, 16, line, 8 * (size['width'] - 2), colour,
                    DIM if row < EQUIP_OK and at is None else 0)
    _sprite(world, window.pointer, 'obj_small', (0, 1), 2,
            (size['x'] + size['width']) * 8 - 8,
            (size['y'] + 2 + 2 * cursor) * 8 + 4, hflip=True)
    at = (held['slots'][cursor]
          if not choosing and cursor != EQUIP_OK else None)
    if at is not None and at not in held['required']:
        banner = world.sheet_tiles('worldmap/banner_tiles_alt')
        label = Window(world, 0, 0, 0, 0, frame=False)
        for first, column, row in REMOVE_LABEL:
            for n in range(5):
                label.put(label.panel, banner, first + n, column + n, row, 13)
        layers.add(label)
    layers.add(window)


def _mission_icon(world, window, code, line):
    _items_icon(window, code + missionflow.FIRST_MISSION_ITEM - 1, 0, line)


def _held_window(world, layers, state):
    """The mission items held (window 6), dim when in a slot."""
    menu = state['menu']
    held, first, row = menu['held'], menu['pick_first'], menu['pick']
    size = _window(world, ITEMS_WINDOW)
    left, top, width = size['x'], size['y'], size['width']
    count = len(held['list'])
    shown = min(count, size['rows'])
    if count <= size['rows']:
        lines = {int(r['lines']): int(r['y'])
                 for r in world.table('pub_heights')}
        top = 2 * lines[count + 1] + 4
    window = _frame(world, left, top, width, 3 + 2 * shown)
    window.title(ITEMS_TITLE)
    picked = world.rules['picked_palette']
    for n in range(shown):
        at, line = first + n, 2 + 2 * n
        colour = window.text_colour
        if at == row:
            colour = picked
        code = _code(state, at)
        _mission_icon(world, window, code, line)
        window.text(_mission_item(world, code), 16, line, 8 * (width - 2),
                    colour, DIM if at in held['taken'] else 0)
    window.hand((0, 1), left * 8 - 8, (top + 2 + 2 * (row - first)) * 8 + 4)
    arrow, = _numbers(world, 'pub_arrow')
    for more, y, flip in ((first > 0, (top + 1) * 8 + 3, False),
                          (first + shown < len(held['list']),
                           (top + 2 + 2 * shown) * 8 - 3, True)):
        if more:
            _sprite(world, window.pointer, 'obj_small', (arrow,), 1,
                    (left + width - 1) * 8, y, vflip=flip)
    layers.add(window)


def _preview(world, state, layers):
    """The window of the member the hand is on: its level and the R button
    (0802995C, 08029D48).  `layers.preview` is that member and the scene
    animation of its sprite (08060E30, 080614C4)."""
    menu = state['menu']
    ident = menu['mission']
    members = sendable(world, state, layers.members, ident)
    if not members:
        return
    member = members[menu.get('member', 0)]
    grade = missionflow.score(world, state, ident, member)
    layers.preview = member, PREVIEW_ANIMATIONS[grade]
    banner = world.sheet_tiles('worldmap/banner_tiles_alt')
    window = Window(world, 20, 8, 6, 7, frame=False)
    for row, left, middle, right in ((0, 13, 19, 14), (6, 15, 20, 16),
                                     *((n, 17, 3, 18) for n in range(1, 6))):
        for column in range(6):
            number = left if not column else right if column == 5 else middle
            window.put(window.panel, window.frame, number, column, row, 11)
    row = LEVEL_ROW - 8
    for column, number in ((1, 33), (2, 34)):
        window.put(window.panel, banner, number, column, row, 13)
    level = str(member.record.get('level', 1))
    for column, digit in enumerate(level, 5 - len(level)):
        window.put(window.panel, window.frame, 30 + int(digit), column, row,
                   13)
    layers.add(window)
    info = Window(world, 24, 2, 3, 2, frame=False)
    for n in range(6):
        info.put(info.panel, banner, 17 + n, n % 3, n // 3, 13)
    layers.add(info)


def _sprite(world, out, sheet, tiles, wide, x, y, palette=0, hflip=False,
            vflip=False):
    """An object of 8 x 8 tiles, `wide` a row."""
    data = world.sheet_tiles('worldmap/' + sheet)
    high = len(tiles) // wide
    for n, number in enumerate(tiles):
        column, row = n % wide, n // wide
        pixels = tile(data, number, 4)
        for j in range(8):
            for i in range(8):
                v = pixels[7 - j if vflip else j][7 - i if hflip else i]
                if v:
                    out[x + 8 * (wide - 1 - column if hflip else column) + i,
                        y + 8 * (high - 1 - row if vflip else row) + j] = \
                        16 * palette + v


def _items_icon(window, number, x, row):
    """16 x 16 of item `number`'s icon from pixel x of the window."""
    base, first = _numbers(window.world, 'pub_mission_icon')
    if number >= first and number != _numbers(window.world, 'pub_gil_icon')[0]:
        kind = next((int(r['kind'])
                     for r in window.world.table('item_icons')
                     if int(r['item']) == number), 0)
        number = base + kind if kind else 0
    picture = window.world.png('icons', 'items.png')
    gx, gy = number % 16 * 16, number // 16 * 16
    for j in range(16):
        for i in range(16):
            v = picture[gy + j][gx + i]
            if v & 15:
                window.panel[window.left * 8 + x + i,
                             (window.top + row) * 8 + j] = ICON_COLOURS + v


def _line(world, window, text, row, values):
    """A line of a template: text, `@g(n)` icons and `@>(n)` shifts."""
    x, glyphs = 8, Glyphs(world)
    coin, = _numbers(world, 'pub_gil_icon')
    items = values['items']
    for n, part in enumerate(text.split('@g(')):
        if n:
            code, part = int(part[:2], 16), part[3:]
            if code == 0x81:
                _items_icon(window, coin, x, row)
            elif 0x82 <= code <= 0x83 and items[code - 0x82]:
                _items_icon(window, items[code - 0x82], x, row)
            x += 16
        for code, value in values.items():
            if code != 'items':
                part = part.replace('@%%(%02X)' % code, value)
        page = boxtext.layout(glyphs, textcodec.loads(part + '@0'))[0]
        window.glyphs(page.lines[0], x, row, 8 * window.width,
                      window.text_colour)
        x += page.widths[0]


def _detail_window(world, layers, state):
    menu = state['menu']
    ident, page = menu['mission'], menu.get('page', 0)
    mission = missionflow.mission(world, ident)
    window = _frame(world, *TEXT_WINDOW)
    titles = _numbers(world, 'pub_titles')
    window.title(titles[5])
    mission_icon, special, _ = _numbers(world, 'pub_icons')
    window.icon(special if mission['type'] == SPECIAL_ICON
                else mission_icon + mission['icon'], 1, 2)
    colour = window.text_colour
    window.text(mission['name'], 24, 2, 8 * window.width, colour)
    dot, = world.screen['dot_palette']
    banner = world.sheet_tiles('worldmap/banner_tiles_alt')
    word = _numbers(world, 'pub_banner_tiles')
    rank_tile, page_tile, slash, digit = word[0], word[1], word[2], word[3]
    for k in range(4):
        window.put(window.panel, banner, rank_tile + k, 20 + k, 3, dot)
    window.put(window.panel, window.frame, digit + mission['rank'], 24, 3, dot)
    window.bar(4, 0x51, 0x50, window.text_colour)
    for k in range(3):
        window.put(window.panel, banner, page_tile + k, 19 + k, 17, dot)
    window.put(window.panel, window.frame, digit + page + 1, 22, 17, dot)
    window.put(window.panel, banner, slash, 23, 17, dot)
    window.put(window.panel, window.frame, digit + pages(world, state), 24, 17,
               dot)
    members = {m.slot: m for m in layers.members}
    values = _values(world, state, ident, members.get(menu.get('unit')))
    if menu['screen'] in ('quit', 'quit_confirm'):
        values[0x1B] = world.texts('ui')[PAID]
    if page == 0:
        text = description(world, ident)
        lines = boxtext.layout(Glyphs(world), textcodec.loads(text))[0].lines
        for n, line in enumerate(lines[:6]):
            window.glyphs(line, 8, 5 + 2 * n, 8 * window.width, colour)
    else:
        template = _text(world, ('table', 9, page))
        if not values[0x18] != '-':
            template = template.replace('/Lvl.@%(1A)', '')
        if values[0x1D] == '-':
            template = template.replace('@%(1D)days', '-')
        lines = template.split('@n')[1:]
        for n, line in enumerate(lines[:6]):
            row = 5 + 2 * n
            if '@%(13)' in line:
                row += _numbers(world, 'pub_cancel_shift')[0]
            _line(world, window, line.split('@w')[0], row, values)
    left, right, y = _numbers(world, 'pub_page_arrows')
    if menu['screen'] in ('detail', 'quit'):
        for x, flip in ((left, True), (right, False)):
            _sprite(world, window.pointer, 'menu_arrows', (0, 1, 2, 3), 2, x,
                    y, 1, hflip=flip)
    if menu['screen'] == 'quit' and mission['flags'] & QUITTABLE:
        for x, first in PROMPT_AT:
            _sprite(world, window.pointer, 'pub_prompt',
                    range(first, first + 4), 4, x, PROMPT_Y)
    layers.add(window)


def _notice(world, layers, state):
    """The box that asks to accept or to quit, the orb on the answer."""
    table, index = _numbers(world, 'pub_notice')
    if state['menu']['screen'] == 'quit_confirm':
        index = ASK_QUIT
    page = boxtext.layout(Glyphs(world),
                          message(world, ('table', table, index)))[0]
    left, top, width, height, title = _numbers(world, 'pub_notice_box')
    window = Window(world, 0, 0, 0, 0, frame=False)
    box_frame(world, window, left, top, width, height, title)
    box_text(world, window, page.lines, left, top)
    at, line = page.dots[state['menu']['answer']]
    orb, = _numbers(world, 'pub_orb')
    _sprite(world, window.pointer, 'obj_small', (orb,), 1,
            (left + 1) * 8 + at + 1, (top + 1) * 8 + 16 * line + 4)
    layers.add(window)


def _rumor_window(world, layers, state):
    menu = state['menu']
    window = _frame(world, *TEXT_WINDOW)
    window.title(_numbers(world, 'pub_titles')[3])
    all_pages = _rumor_pages(world, menu['rumor'])
    page = min(menu.get('page', 0), len(all_pages) - 1)
    for n, line in enumerate(all_pages[page].lines[:8]):
        window.glyphs(line, 8, 2 + 2 * n, 8 * window.width,
                      window.text_colour)
    if page + 1 < len(all_pages):
        arrow, x, y = _numbers(world, 'pub_text_arrow')
        _sprite(world, window.pointer, 'obj_small', (arrow, arrow + 1), 1, x,
                y, 2)
    layers.add(window)


def layers(world, state, members=()):
    menu = state['menu']
    screen = menu['screen']
    out = Layers()
    out.members = list(members)
    funds = False
    if screen == 'menu':
        out.say = message(world, ('table', 4, menu['greeting']))
        _menu_window(world, out, state)
        funds = True
    elif screen == 'say':
        out.say = message(world, ('table', 4, menu['message']),
                          menu['values'])
        out.say_page = menu['say_page']
        funds = (menu['message'] != WINDOW_SHOPPING
                 and not menu.get('bare'))
        if menu.get('window'):
            _equip_window(world, out, state)
    elif screen in ('rumors', 'missions', 'running', 'members'):
        _list_window(world, out, state)
        funds = screen == 'missions'
        if screen == 'members':
            _preview(world, state, out)
    elif screen == 'rumor':
        _rumor_window(world, out, state)
    elif screen == 'equip':
        out.say = message(world, ('table', 4, menu['message']),
                          menu['values'])
        out.say_page = menu['say_page']
        _equip_window(world, out, state)
    elif screen == 'items':
        _equip_window(world, out, state)
        _held_window(world, out, state)
    else:
        _detail_window(world, out, state)
        if screen in ('confirm', 'quit_confirm'):
            _notice(world, out, state)
    if funds:
        add_funds(world, state, out)
    out.colours = icon_colours(world)
    return out


def compose(world, over, backdrop):
    """The windows of `over` on `backdrop`, 160 rows of BGR555."""
    bg = world.palette['bg'] + over.colours
    obj = world.palette['obj']
    eva, evb = world.screen['pub_blend']
    out = []
    for y, row in enumerate(backdrop):
        row = list(row)
        for x in range(worldview.W):
            if (x, y) in over.panel:
                row[x] = bg[over.panel[x, y]]
            elif (x, y) in over.fill:
                row[x] = worldview._blend(bg[over.fill[x, y]], row[x], eva,
                                          evb)
            if (x, y) in over.pointer:
                row[x] = obj[over.pointer[x, y]]
        out.append(row)
    return out
