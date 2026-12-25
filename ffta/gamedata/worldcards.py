"""The card keeper of a town (08050F1C): the greeting and the menu (080510B0),
the stock list with each card's rate and rank (08051DB4).  Drawn over the
room from exported files, like the pub (worldpub, whose layers, compose and
menu it uses; ffta/ui/worldpub.py draws both).

    worldcards.open(world, state, location)
    worldcards.press(world, state, key, members) -> False once it is left
    worldcards.layers(world, state, members)     # worldpub.Layers
    worldpub.compose(world, layers, backdrop)

state['menu'] is {'kind': 'cards', 'screen', 'place', 'row', 'first', ...};
the screens are 'menu', 'say' and 'list'.  state['stock'] is the keeper's 20
cards and state['market'] the (up, down) categories; a state without them
gets what cards.card_stock and cards.new_market draw.

Not done: the trade (08052870, A on a card does nothing), the discard, the
market news of Gossip, the HELP of SELECT, a page at a time with L.
docs/formats/graphics.md ("The card keeper").
"""
from ffta import savefile
from ffta.gamedata import cards, worldpub
from ffta.gamedata.worldmenu import (Glyphs, ICON_COLOURS, Window, box_frame,
                                     box_text, icon_colours)
from ffta.scene import boxtext
from ffta.strings import textcodec

EVENT, KEEPER = 'cards_event', 'cards_keeper'
# message numbers of table 4
GREETING, AGAIN, LIST, NONE_LEFT, BYE, FIRST_VISIT = 108, 109, 110, 111, 115, 141
# the menu's rows (08051D50)
TRADE, GOSSIP, LEAVE = range(3)
MET = 0x5AD                     # flag: the keeper has explained the trade
ICON = 16                       # an item icon's width and height
LIST_TITLE = 1                  # LIST, in pub_titles


def stock(world, state):
    """The cards the list shows: as many places as the stock has cards
    (080CCA54)."""
    if 'stock' not in state:
        state['stock'] = cards.card_stock(
            world, cards.law_set(state.get('flags', ())),
            worldpub._dice(state))
    held = state['stock']
    return list(held[:sum(1 for card in held if card)])


def _market(state):
    """The bytes of a save slot that hold the market, as cards.price reads
    them."""
    if 'market' not in state:
        data = bytearray(savefile.MARKET + 4)
        cards.new_market(data, worldpub._dice(state))
        state['market'] = tuple(data[savefile.MARKET:savefile.MARKET + 2])
    up, down = state['market']
    return {savefile.MARKET: up, savefile.MARKET + 1: down}


# ---------------------------------------------------------------- opening, keys
def _go(state, screen, **more):
    state['menu'] = dict(state['menu'], screen=screen, **more)


def _say(state, number, then, **more):
    _go(state, 'say', message=number, then=then, page=0, **more)


def _pages(world, state, members):
    return len(boxtext.layout(Glyphs(world),
                              _message(world, state['menu']['message'],
                                       members)))


def open(world, state, place):
    state['menu'] = {'kind': 'cards', 'screen': 'menu', 'place': place,
                     'row': 0, 'first': 0, 'tick': 0, 'greeting': GREETING}
    flags = state.setdefault('flags', set())
    if MET not in flags:            # the first visit goes on to the list
        flags.add(MET)
        _say(state, FIRST_VISIT, 'list')


def press(world, state, key, members=()):
    menu = state['menu']
    screen = menu['screen']
    if screen == 'say':
        if key not in ('a', 'b'):
            return True
        if menu['page'] + 1 < _pages(world, state, members):
            _go(state, screen, page=menu['page'] + 1)
        elif menu['then'] is None:
            del state['menu']
            return False
        else:
            _go(state, menu['then'], row=0, first=0, greeting=AGAIN)
    elif screen == 'menu':
        if key in ('up', 'down'):
            _go(state, screen, row=(menu['row'] + (1 if key == 'down' else -1))
                % 3)
        elif key == 'b' or key == 'a' and menu['row'] == LEAVE:
            _say(state, BYE, None)
        elif key == 'a' and menu['row'] == TRADE:
            if stock(world, state):
                _say(state, LIST, 'list')
            else:
                _say(state, NONE_LEFT, 'menu')
    elif screen == 'list':
        ids = stock(world, state)
        if key in ('up', 'down') and ids:
            rows = world.screen['cards_list_window'][3]
            row = menu['row'] + (1 if key == 'down' else -1)
            row = min(max(row, 0), len(ids) - 1)     # no going round
            state['menu'] = worldpub._scroll(menu, row, len(ids), rows)
        elif key == 'b':
            _go(state, 'menu', row=0, first=0, greeting=AGAIN)
    return True


# ---------------------------------------------------------------- drawing
def _message(world, number, members):
    name = worldpub.textcodec_name(members[0] if members else None)
    return worldpub.message(world, ('table', 4, number), {0: name})


def _card_name(world, card):
    first, = world.screen['pub_card_names']
    return world.texts('units')[
        first + (card - cards.LAWS if card > cards.LAWS else card)]


def _icon(world, window, number, x, row):
    """Icon `number` of icons/items.png from pixel x of the window."""
    picture = world.png('icons', 'items.png')
    across = len(picture[0]) // ICON
    gx, gy = number % across * ICON, number // across * ICON
    for j in range(ICON):
        for i in range(ICON):
            v = picture[gy + j][gx + i]
            if v & 15:
                window.panel[window.left * 8 + x + i,
                             (window.top + row) * 8 + j] = ICON_COLOURS + v


def _list_window(world, layers, state):
    menu = state['menu']
    left, top, width, rows = world.screen['cards_list_window']
    ids = stock(world, state)
    first, row = menu['first'], menu['row']
    shown = min(len(ids), rows)
    window = worldpub._frame(world, left, top, width, 3 + 2 * rows)
    window.title(world.screen['pub_titles'][LIST_TITLE])
    law, antilaw = world.screen['cards_icons']
    for n, card in enumerate(ids[first:first + shown]):
        line = 2 + 2 * n
        _icon(world, window, antilaw if card > cards.LAWS else law, 8, line)
        window.text(_card_name(world, card), 24, line, 8 * (width - 1),
                    world.rules['picked_palette'] if first + n == row
                    else window.text_colour)
    if shown:
        window.hand((0, 1), left * 8 - 8, (top + 2 + 2 * (row - first)) * 8 + 4)
    arrow, = world.screen['pub_arrow']
    for more, y, flip in ((first > 0, (top + 1) * 8 + 3, False),
                          (first + shown < len(ids),
                           (top + 2 + 2 * shown) * 8 - 3, True)):
        if more:
            worldpub._sprite(world, window.pointer, 'obj_small', (arrow,), 1,
                             (left + width - 1) * 8, y, vflip=flip)
    layers.add(window)
    if ids:
        _info_window(world, layers, state, ids[row])


def _info_window(world, layers, state, card):
    """RATE, the points a trade asks, and RANK of the card."""
    left, top, width, height = world.screen['cards_info_window']
    right, = world.screen['cards_info_right']
    window = Window(world, 0, 0, 0, 0, frame=False)
    box_frame(world, window, left, top, width, height)
    labels = {int(r['id']): r['text'] for r in world.table('cardlabels')}
    values = (cards.price(world, _market(state), card),
              cards.card_rank(world, card))
    glyphs = Glyphs(world)
    lines = []
    for n, value in enumerate(values):
        label = boxtext.layout(glyphs, textcodec.loads(
            labels[n] + '@0'))[0].lines[0]
        digits = [0x118 + int(d) for d in str(value)]
        x = right - 8 - sum(glyphs.width(g) for g in digits)
        for glyph in digits:
            label.append((x, glyph))
            x += glyphs.width(glyph)
        lines.append(label)
    box_text(world, window, lines, left, top - 1)
    layers.add(window)


def layers(world, state, members=()):
    menu = state['menu']
    out = worldpub.Layers()
    out.colours = icon_colours(world)
    if menu['screen'] == 'list':
        _list_window(world, out, state)
    elif menu['screen'] == 'say':
        out.say = _message(world, menu['message'], members)
        out.say_page = menu['page']
    else:
        out.say = _message(world, menu['greeting'], members)
        left, top, width = world.screen['cards_menu_window']
        # like the pub's, the left edge is a column off the screen
        worldpub.menu_window(world, out, left - 1, top, width + 1,
                             world.screen['cards_menu'], menu['row'],
                             menu['tick'])
    worldpub.add_funds(world, state, out)
    return out
