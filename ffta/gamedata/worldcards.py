"""The card keeper of a town (08050F1C): the greeting and the menu (080510B0),
the stock list with each card's rate and rank (08051DB4) and the trade
(08052870).  Drawn over the
room from a workspace's files, like the pub (worldpub, whose layers, compose and
menu it uses; ffta/ui/worldpub.py draws both).

    worldcards.open(world, state, location)
    worldcards.press(world, state, key, members) -> False once it is left
    worldcards.layers(world, state, members)     # worldpub.Layers
    worldpub.compose(world, layers, backdrop)

state['menu'] is {'kind': 'cards', 'screen', 'place', 'row', 'first', ...};
the screens are 'menu', 'say', 'list', 'trade' and 'confirm'.  state['stock']
is the keeper's 20 cards and state['market'] the (up, down) categories; a
state without them gets what cards.card_stock and cards.new_market draw.
state['hand'] is the 20 law cards owned (none without it).

Not done: the discard, the market news of Gossip, the HELP of SELECT, a page
at a time with L.
docs/formats/graphics.md ("The card keeper").
"""
from ffta import savefile
from ffta.gamedata import cards, worldpub
from ffta.gamedata.worldmenu import (Glyphs, ICON_COLOURS, Window, box_frame,
                                     box_text, icon_colours)
from ffta.gfx.sprites import OBJ_SIZE
from ffta.scene import boxtext
from ffta.strings import textcodec

EVENT, KEEPER = 'cards_event', 'cards_keeper'
GREETING, AGAIN, LIST, NONE_LEFT, BYE, FIRST_VISIT = 108, 109, 110, 111, 115, 141
TRADE, GOSSIP, LEAVE = range(3)
MET = 0x5AD
ICON = 16
LIST_TITLE = 1
NEEDS_CARDS, OFFER, DONE, NO_TRADE = 112, 113, 114, 116
TRADE_LIST = 2, 6, 15, 14
TRADE_ROWS = 4
TRADE_TITLE_COLUMN = 11
WANTED = 2, 1, 15, 5
PRICE = 18, 3, 11, 2
TOTALS = 18, 6, 11, 4
SIGN_AT = 70, 48
MARKED = 3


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


def _go(state, screen, **more):
    state['menu'] = dict(state['menu'], screen=screen, **more)


def _say(state, number, then, **more):
    _go(state, 'say', message=number, then=then, page=0, **more)


def hand(state):
    """The law cards owned, closed up as the game keeps them."""
    return [card for card in state.get('hand', ()) if card]


def _marked_points(world, state):
    cards_held = hand(state)
    return sum(cards.card_rank(world, cards_held[i])
               for i in state['menu']['marked']) & 0xFF


def _wanted_price(world, state):
    card = stock(world, state)[state['menu']['wanted']]
    return cards.price(world, _market(state), card)


def _trade(state):
    """The trade screen as it is built: nothing marked, the cursor on top."""
    _go(state, 'trade', row=0, first=0, marked=(), tick=0)


def _give(world, state):
    """cards.trade on a save slot made of what the walk holds."""
    data = bytearray(savefile.CARD_STOCK + savefile.STOCK_COUNT)
    owned = hand(state) + [0] * savefile.CARD_COUNT
    for i in range(savefile.CARD_COUNT):
        savefile.put(data, savefile.CARDS + 2 * i, 2, owned[i])
    for at, value in _market(state).items():
        data[at] = value
    end = savefile.CARD_STOCK + savefile.STOCK_COUNT
    data[savefile.CARD_STOCK:end] = bytes(state['stock']).ljust(
        savefile.STOCK_COUNT, b'\0')
    cards.trade(world, data, state['menu']['marked'], state['menu']['wanted'])
    state['hand'] = savefile.hand(data)
    state['stock'] = list(data[savefile.CARD_STOCK:end])


def _leave_say(world, state):
    menu = state['menu']
    if menu['then'] == 'trade':
        _trade(state)
        return
    row, first = menu.get('back') or (0, 0)
    if menu['then'] == 'list':
        row = min(row, max(len(stock(world, state)) - 1, 0))
        first = min(first, row)
    _go(state, menu['then'], row=row, first=first, greeting=AGAIN, back=None)


def _pages(world, state, members):
    return len(boxtext.layout(Glyphs(world),
                              _message(world, state['menu']['message'],
                                       members)))


def open(world, state, place):
    state['menu'] = {'kind': 'cards', 'screen': 'menu', 'place': place,
                     'row': 0, 'first': 0, 'tick': 0, 'greeting': GREETING}
    flags = state.setdefault('flags', set())
    if MET not in flags:
        flags.add(MET)
        _say(state, FIRST_VISIT, 'list')


def press(world, state, key, members=()):
    menu = state['menu']
    screen = menu['screen']
    if screen == 'trade':
        _press_trade(world, state, key)
    elif screen == 'confirm':
        _press_confirm(world, state, key, members)
    elif screen == 'say':
        if key not in ('a', 'b'):
            return True
        if menu['page'] + 1 < _pages(world, state, members):
            _go(state, screen, page=menu['page'] + 1)
        elif menu['then'] is None:
            del state['menu']
            return False
        else:
            _leave_say(world, state)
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
            row = min(max(row, 0), len(ids) - 1)
            state['menu'] = worldpub._scroll(menu, row, len(ids), rows)
        elif key == 'a' and ids:
            at = menu['row'], menu['first']
            if hand(state):
                state['menu'] = dict(menu, wanted=menu['row'], back=at)
                _trade(state)
            else:
                _say(state, NEEDS_CARDS, 'list', back=at)
        elif key == 'b':
            _go(state, 'menu', row=0, first=0, greeting=AGAIN)
    return True


def _press_trade(world, state, key):
    menu = state['menu']
    count = len(hand(state))
    if key in ('up', 'down'):
        row = menu['row'] + (1 if key == 'down' else -1)
        row = min(max(row, 0), count - 1)
        state['menu'] = worldpub._scroll(menu, row, count, TRADE_ROWS)
    elif key == 'a':
        _go(state, 'trade',
            marked=tuple(sorted(set(menu['marked']) ^ {menu['row']})))
        if _wanted_price(world, state) <= _marked_points(world, state):
            _go(state, 'confirm', page=0, answer=0)
    elif key == 'b':
        row, first = menu['back']
        _go(state, 'list', row=row, first=first, back=None)


def _press_confirm(world, state, key, members):
    menu = state['menu']
    last = len(boxtext.layout(Glyphs(world),
                              _message(world, OFFER, members))) - 1
    if menu['page'] < last:
        if key in ('a', 'b'):
            _go(state, 'confirm', page=menu['page'] + 1)
    elif key in ('left', 'right'):
        _go(state, 'confirm', answer=1 - menu['answer'])
    elif key == 'b':
        _trade(state)
    elif key == 'a' and menu['answer']:
        _say(state, NO_TRADE, 'trade')
    elif key == 'a':
        _give(world, state)
        _say(state, DONE, 'list')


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


def _arrows(world, window, column, above, up_y, below, down_y):
    """The arrows of a list that goes on past what it shows."""
    arrow, = world.screen['pub_arrow']
    for more, y, flip in ((above, up_y, False), (below, down_y, True)):
        if more:
            worldpub._sprite(world, window.pointer, 'obj_small', (arrow,), 1,
                             column * 8, y, vflip=flip)


def _rank(world, window, card, column, row):
    """RANK and the number, from the tile (column, row) of the window."""
    word = world.screen['pub_banner_tiles']
    rank_tile, digit = word[0], word[3]
    banner = world.sheet_tiles('worldmap/banner_tiles_alt')
    dot, = world.screen['dot_palette']
    for k in range(4):
        window.put(window.panel, banner, rank_tile + k, column + k, row, dot)
    for k, d in enumerate(str(cards.card_rank(world, card))):
        window.put(window.panel, window.frame, digit + int(d), column + 4 + k,
                   row, window.text_colour)


def _card_icon(world, card):
    law, antilaw = world.screen['cards_icons']
    return antilaw if card > cards.LAWS else law


def _wanted_window(world, layers, card):
    left, top, width, height = WANTED
    window = Window(world, 0, 0, 0, 0, frame=False)
    box_frame(world, window, left, top, width, height)
    _icon(world, window, _card_icon(world, card), 8, 1)
    line = boxtext.layout(Glyphs(world), textcodec.loads(
        _card_name(world, card) + '@0'))[0].lines[0]
    box_text(world, window, [line], left + 2, top)
    _rank(world, window, card, 4, 3)
    layers.add(window)


def _sign(world, layers, tick):
    """The animated TRADE sign, the frame it shows after `tick` frames."""
    rows = world.table('trade_sign')
    steps = {}
    for r in rows:
        steps.setdefault(int(r['step']), []).append(r)
    tick %= sum(int(pieces[0]['ticks']) for pieces in steps.values())
    for step in sorted(steps):
        tick -= int(steps[step][0]['ticks'])
        if tick < 0:
            break
    for r in reversed(steps[step]):
        a0, a1, a2 = (int(r['attr%d' % k]) for k in range(3))
        w, h = OBJ_SIZE[a0 >> 14][a1 >> 14]
        x, y = (a1 & 0x1FF ^ 0x100) - 0x100, (a0 & 0xFF ^ 0x80) - 0x80
        tile = a2 & 0x3FF
        worldpub._sprite(world, layers.pointer, 'trade_sign',
                         range(tile, tile + w * h // 64), w // 8,
                         SIGN_AT[0] + x, SIGN_AT[1] + y)


def _trade_window(world, layers, state):
    menu = state['menu']
    left, top, width, height = TRADE_LIST
    owned = hand(state)
    first, row = menu['first'], menu['row']
    window = worldpub._frame(world, left, top - 1, width, height + 1)
    window.title(world.screen['pub_titles'][LIST_TITLE], TRADE_TITLE_COLUMN)
    for n, card in enumerate(owned[first:first + TRADE_ROWS]):
        line = 2 + 3 * n
        _icon(world, window, _card_icon(world, card), 8, line)
        window.text(_card_name(world, card), 24, line, 8 * (width - 1),
                    world.rules['picked_palette'] if first + n == row
                    else window.text_colour,
                    MARKED if first + n in menu['marked'] else 0)
        _rank(world, window, card, 4, line + 2)
    window.hand((0, 1), left * 8 - 8, (top + 3 * (row - first)) * 8 + 12)
    _arrows(world, window, left + width - 1, first > 0, top * 8 + 3,
            first + TRADE_ROWS < len(owned), (top + height) * 8 - 12)
    layers.add(window)
    wanted = stock(world, state)[menu['wanted']]
    _wanted_window(world, layers, wanted)
    _figures(world, layers, PRICE, [(0, _wanted_price(world, state))])
    _figures(world, layers, TOTALS, [(2, len(menu['marked'])),
                                     (3, _marked_points(world, state))])
    _sign(world, layers, menu['tick'])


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
    _arrows(world, window, left + width - 1, first > 0, (top + 1) * 8 + 3,
            first + shown < len(ids), (top + 2 + 2 * shown) * 8 - 3)
    layers.add(window)
    if ids:
        _info_window(world, layers, state, ids[row])


def _info_window(world, layers, state, card):
    """RATE, the points a trade asks, and RANK of the card."""
    _figures(world, layers, world.screen['cards_info_window'], [
        (0, cards.price(world, _market(state), card)),
        (1, cards.card_rank(world, card))])


def _figures(world, layers, box, rows):
    """A box of lines, each a word of cardlabels and a number at the right."""
    left, top, width, height = box
    right = 8 * (width - 1)
    window = Window(world, 0, 0, 0, 0, frame=False)
    box_frame(world, window, left, top, width, height)
    labels = {int(r['id']): r['text'] for r in world.table('cardlabels')}
    glyphs = Glyphs(world)
    lines = []
    for label, value in rows:
        line = boxtext.layout(glyphs, textcodec.loads(
            labels[label] + '@0'))[0].lines[0]
        digits = [0x118 + int(d) for d in str(value)]
        x = right - 8 - sum(glyphs.width(g) for g in digits)
        for glyph in digits:
            line.append((x, glyph))
            x += glyphs.width(glyph)
        lines.append(line)
    box_text(world, window, lines, left, top - 1)
    layers.add(window)


def layers(world, state, members=()):
    menu = state['menu']
    out = worldpub.Layers()
    out.colours = icon_colours(world)
    if menu['screen'] == 'list':
        _list_window(world, out, state)
    elif menu['screen'] == 'trade':
        _trade_window(world, out, state)
    elif menu['screen'] == 'confirm':
        out.say = _message(world, OFFER, members)
        out.say_page = menu['page']
        out.answer = menu['answer']
    elif menu['screen'] == 'say':
        out.say = _message(world, menu['message'], members)
        out.say_page = menu['page']
    else:
        out.say = _message(world, menu['greeting'], members)
        left, top, width = world.screen['cards_menu_window']
        worldpub.menu_window(world, out, left - 1, top, width + 1,
                             world.screen['cards_menu'], menu['row'],
                             menu['tick'])
    worldpub.add_funds(world, state, out)
    return out
