#!/usr/bin/env python3
"""The mission rules (ffta/gamedata/missionflow.py, worldmission.py, cards.py
and savefile's holdings) against the game's own routines, called in mGBA.
Under a minute.

    python tests/missions_test.py

Needs the mGBA core (thirdparty/README.md).
"""
import random
import shutil

import testlib as t
from ffta import export_assets, savefile
from ffta.gamedata import missionflow as mf
from ffta.gamedata import cards, worldmission, worldpub, worldview
from ffta.scene import clan, romdata
from cards_test import LIST_MISSIONS, MONTH, PLACES, SEED, SET_FLAG
from cards_test import open_missions

STEPS = ('laws', 'world map', 'data tables', 'battle tables', 'clan rules',
         'font', 'dialogue', 'names')
EWRAM_BASE = 0x02000000
HOLDINGS = ((savefile.ITEMS, 4 * (savefile.ITEM_SLOTS + savefile.EXTRA_SLOTS)),
            (savefile.CARDS, 2 * savefile.CARD_COUNT),
            (savefile.FLAGS, savefile.FLAG_COUNT // 8),
            (savefile.VARIABLES, savefile.VARIABLE_COUNT),
            (savefile.MISSION_ITEMS, 4 * savefile.MISSION_ITEM_SLOTS))
BLOCK_AT, BLOCK, QUEUE = 0x03002810, 0x02030000, 0x914
PLACE_REWARDS, ADD_ITEM, SORT_HAND = 0x0803890C, 0x080CA900, 0x080CB27C
SWAP_ITEM, SWAP_CARD, RELEASE = 0x08038524, 0x0803865C, 0x080CF118
WORKSPACE, ENTRY = 0x02003CB0, 0x02031000
HELD, NODES, HEAD = 0x020021C8, 0x020025C8, 0x020028C8
HAS_NEEDS = 0x080CEECC
FREE_AREA, ACCEPT = 0x080CFA48, 0x080D0B48
NEXT_ENDED, END_RECORD = 0x080D2D54, 0x080D0ED4
PUB = 0x080D0590
MARKET_NEW, MARKET_NEXT, PRICE = 0x080CC0DC, 0x080CC198, 0x080CC218
SHOP_AT, MARKS = 0x0200F428, BLOCK + 0x1D48
MARKED_SUM, DROP_MARKED = 0x08053568, 0x08051048
CLOSE_HAND, ADD_CARD, CLOSE_STOCK = 0x080CC2B4, 0x080CCAAC, 0x080CC300
FIGURES, FIGURE = BLOCK + 0x7B8, 0x34


def load(game, d):
    """A machine holding `d`'s holdings."""
    game.fresh()
    for at, size in HOLDINGS:
        game.put(EWRAM_BASE + at, d[at:at + size])


def same(game, d):
    """[offsets of the holdings where the game's memory is not `d`]."""
    out = []
    for at, size in HOLDINGS:
        got = game.get(EWRAM_BASE + at, size)
        out += [hex(at + i) for i in range(size) if got[i] != d[at + i]]
    return out[:4]


def blank():
    return bytearray(savefile.SLOT_SIZE[0])


def holdings(rng):
    """Random holdings: often a full or nearly full list, counts near 99."""
    d = blank()
    for i in range(rng.randrange(20)):
        at = savefile.ITEMS + 4 * i
        savefile.put(d, at, 2, rng.choice((1, 2, 0x33, 0x94, 0x12E, 0x11E,
                                           20 + i)))
        d[at + 2] = rng.choice((0, 1, 98, 99))
        d[at + 3] = min(d[at + 2], rng.randrange(3))
    for i in range(rng.choice((0, 3, 13, 14))):
        at = savefile.EXTRA_ITEMS + 4 * i
        savefile.put(d, at, 2, 362 + i)
        d[at + 2] = rng.choice((1, 99))
    taken = rng.choice((0, 5, 19, 20))
    for i in rng.sample(range(savefile.CARD_COUNT), taken):
        savefile.put(d, savefile.CARDS + 2 * i, 2, rng.randrange(1, 178))
    taken = rng.choice((0, 5, 62, 63, 64))
    for i in rng.sample(range(savefile.MISSION_ITEM_SLOTS), taken):
        at = savefile.MISSION_ITEMS + 4 * i
        d[at] = rng.randrange(1, 40)
        if rng.randrange(3) == 0:
            d[at + 1], d[at + 2] = 1, rng.randrange(1, 200)
    for n in range(1, 5):
        d[savefile.VARIABLES + n] = rng.choice((0, 7, 255))
    return d


def state_of(d):
    """The port's state for the same memory."""
    return {'save': bytearray(d), 'flags': set(),
            'variables': {n: d[savefile.VARIABLES + n] for n in range(256)}}


def memory_of(state):
    d = bytearray(state['save'])
    for n, v in state['variables'].items():
        d[savefile.VARIABLES + n] = v
    for n in state['flags']:
        savefile.set_flag(d, n, True)
    return d


def write_queue(game, entries):
    game.write(BLOCK_AT, BLOCK, 4)
    for i in range(16):
        ident, kind = entries[i] if i < len(entries) else (0, 0)
        at = BLOCK + QUEUE + 8 * i
        game.write(at, ident, 2)
        game.write(at + 2, kind, 2)
        game.write(at + 4, int(ident > 0), 2)


def read_queue(game):
    return [(game.read(BLOCK + QUEUE + 8 * i, 2),
             game.read(BLOCK + QUEUE + 8 * i + 2, 2))
            for i in range(8) if game.read(BLOCK + QUEUE + 8 * i, 2)]


def rewards(game):
    pairs, exchanges, ends = [], [], []
    lost = over = waited = raised = 0
    for seed in range(36):
        rng = random.Random(seed)
        d = holdings(rng)
        items = [rng.choice((0, 1, 2, 0x33, 0x94, 0x12E, 0x11E, 362, 375,
                             376, 400)) for _ in range(rng.randrange(1, 5))]
        cards = [rng.choice((1, 90, 177)) for _ in range(rng.randrange(3))]
        entries = mf.queue(items, cards, {mf.CARD_FLAG})
        state = state_of(d)
        load(game, d)
        write_queue(game, entries)
        done = game.call(PLACE_REWARDS)
        left = mf.hand_over(state, entries)
        pairs.append((seed, (same(game, memory_of(state)), read_queue(game),
                             done), ([], list(left), int(not left))))
        waited += bool(left)
        raised += any(state['variables'][n] != d[savefile.VARIABLES + n]
                      for n in range(1, 5))
        for i, (ident, kind) in enumerate(left):
            places = 64 if kind == mf.MISSION_ITEM else 20
            place = rng.randrange(places)
            old = game.call(SWAP_ITEM if kind == mf.MISSION_ITEM
                            else SWAP_CARD, ident, place)
            mf.exchange(state, left, i, place)
            exchanges.append(((seed, i), (old, same(game, memory_of(state))),
                              (left[i][0], [])))
        game.call(SORT_HAND, WORKSPACE)
        mf.leave(state)
        ends.append((seed, same(game, memory_of(state)), []))
    t.check('the queue of rewards leaves the game\'s bag, cards, mission '
            'items, flags, variables and what waits (36 holdings)',
            *t.differs(pairs))
    t.check('the cases wait on a full list and raise the variables of the '
            'four items', waited > 5 and raised > 3, (waited, raised))
    t.check('the exchange of the discard screen (%d swaps)' % len(exchanges),
            *t.differs(exchanges))
    t.check('the hand put in order at its end', *t.differs(ends))
    d = holdings(random.Random(1))
    state = state_of(d)
    mf.hand_over(state, [(2, mf.ITEM), (5, mf.MISSION_ITEM)])
    load(game, d)
    t.check('control: the comparison sees a handed item',
            bool(same(game, memory_of(state))))


def bags(game):
    """080CA900 alone: more than one, over 99, a full second bank."""
    pairs = []
    full = blank()
    for i in range(savefile.EXTRA_SLOTS):
        savefile.put(full, savefile.EXTRA_ITEMS + 4 * i, 2, 500 + i)
    some = blank()
    savefile.put(some, savefile.ITEMS + 8, 2, 7)
    some[savefile.ITEMS + 10] = 97
    for d, ident, n in ((full, 362, 1), (some, 7, 5), (some, 7, 2),
                        (some, 8, 99), (some, 8, 100), (some, 7, 200),
                        (some, 0, 1), (some, 7, 0), (some, 361, 1),
                        (some, 362, 1), (some, 375, 1), (some, 376, 1)):
        load(game, d)
        got = game.call(ADD_ITEM, ident, n)
        mine = bytearray(d)
        back = savefile.add_item(mine, ident, n)
        pairs.append(((ident, n), (got & 0xFF, same(game, mine)),
                      (back & 0xFF, [])))
    t.check('one item added, both banks, over 99 and a full bank',
            *t.differs(pairs))


def releases(world, game):
    """A mission ends (080CF118): what it held is let go or taken."""
    missions, _ = worldmission.table(world)
    needs = [i for i, m in missions.items()
             if int(m['need_item1']) and int(m['type']) != 1]
    both = [i for i in needs if int(missions[i]['need_item2'])]
    eat = [i for i in needs if int(missions[i]['flags']) & 0x30]
    keep = [i for i in needs if i not in eat]
    pairs, took = [], 0
    for ident in (both[:6] + eat[:8] + keep[:3]):
        m = mf.mission(world, ident)
        codes = (m['need_item1'], m['need_item2'])
        for won in (True, False):
            d = blank()
            stock = [c for c in codes if c] * 2 + [99]
            for i, code in enumerate(stock):
                d[savefile.MISSION_ITEMS + 4 * i] = code
            held = tuple(savefile.reserve_mission_item(d, c, ident)
                         if c else 0 for c in codes)
            load(game, d)
            game.write(ENTRY, ident, 2)
            game.put(ENTRY + 4, bytes(held))
            game.call(RELEASE, ENTRY, int(won))
            consumed = tuple(c if won and m['flags'] & bit else 0
                             for bit, c in zip(mf.CONSUMES, codes))
            mine = bytearray(d)
            savefile.release_mission_items(mine, ident, held, consumed)
            took += sum(mine[savefile.MISSION_ITEMS + 4 * i] == 0
                        for i in range(len(stock)))
            pairs.append(((ident, won), same(game, mine), []))
    t.check('a mission won or lost frees or takes its items as the game does '
            '(%d endings)' % len(pairs), *t.differs(pairs))
    t.check('some of them take items', took > 0 and both != [], took)


def write_list(game, listed, rng):
    """`listed` [(id, status)] into records in a shuffled order."""
    slots = rng.sample(range(64), len(listed))
    for k, ((ident, status), slot) in enumerate(zip(listed, slots)):
        node = NODES + 12 * k
        game.write(HELD + 16 * slot, ident | 5 << 10 | status << 18, 4)
        game.write(node, HELD + 16 * slot, 4)
        game.write(node + 4, node - 12 if k else 0, 4)
        game.write(node + 8, node + 12 if k + 1 < len(listed) else 0, 4)
    game.write(HEAD, NODES if listed else 0, 4)


def read_list(game):
    out, node = [], game.read(HEAD, 4)
    while node and len(out) < 70:
        item = game.read(game.read(node, 4), 4)
        out.append((item & 0x3FF, item >> 18 & 7))
        node = game.read(node + 8, 4)
    return out


def clan_has(world, game, rng):
    """Random mission items and skill levels, in the game and for the port."""
    missions, _ = worldmission.table(world)
    wanted = sorted({int(m[k]) for m in missions.values()
                     for k in ('need_item1', 'need_item2') if int(m[k])})
    codes = rng.sample(wanted, rng.randrange(min(20, len(wanted))))
    for i, code in enumerate(codes):
        at = savefile.MISSION_ITEMS + 4 * i
        game.write(EWRAM_BASE + at, code)
        if rng.randrange(2):
            game.write(EWRAM_BASE + at + 1, 1)
            game.write(EWRAM_BASE + at + 2, 9, 2)
    levels = [[rng.randrange(40), 0] for _ in range(9)]
    for i, (level, _) in enumerate(levels):
        game.write(EWRAM_BASE + savefile.CLAN_LEVEL + 2 * i, level)
    return levels


def needs(world, game):
    missions, _ = worldmission.table(world)
    ids = [i for i, m in sorted(missions.items()) if 0 < i < 400 and (
        int(m['need_item1']) or int(m['need_skill']))]
    pairs = []
    for seed in range(3):
        game.fresh()
        levels = clan_has(world, game, random.Random(seed))
        for ident in ids[seed::3][:40]:
            pairs.append(((seed, ident), game.call(HAS_NEEDS, ident) & 1,
                          int(worldmission.needs_met(world, ident, levels))))
    t.check('what the list asks of the clan is the game\'s (%d cases)'
            % len(pairs), *t.differs(pairs))
    t.check('some are met and some not', {p[1] for p in pairs} == {0, 1})


def evictions(world, game):
    missions, _ = worldmission.table(world)
    places = set(range(1, 31))
    ranked = [i for i in sorted(missions)
              if 0 < i < 512 and int(missions[i]['rank'])]
    pairs, gone_all, refused, firsts = [], [], 0, 0
    cases = []
    for first, count, month, seed in ((0, 55, 1, 1), (50, 60, 2, 3),
                                      (120, 55, 1, 8), (200, 55, 3, 21),
                                      (0, 200, 1, 5)):
        cases += [(first, count, month, seed, mix) for mix in range(4)]
    for first, count, month, seed, mix in cases:
        rng = random.Random(seed * 10 + mix)
        flags = open_missions(world, first, count)
        opened = set(ranked[first:first + count])
        others = [i for i in list(range(1, 400)) + list(range(0x150, 0x160))
                  if i not in opened]
        ids = rng.sample(others + ranked[first:first + 5], 64 - (mix == 3))
        ids = list(dict.fromkeys(ids))
        statuses = ((0, 1, 2, 3), (0, 3), (0,), (0, 2, 2, 1))[mix]
        listed = [(i, rng.choice(statuses)) for i in ids]
        game.fresh()
        levels = clan_has(world, game, rng)
        for flag in flags:
            game.call(SET_FLAG, flag, 1)
        for n in places:
            game.write(PLACES + 12 * (n - 1) + 1, 1)
            game.write(PLACES + 12 * (n - 1) + 3, n)
        game.write(MONTH, month)
        game.write(SEED, seed, 4)
        write_list(game, listed, rng)
        game.call(LIST_MISSIONS, 0)
        dice, rolled, gone = cards.game_dice(world, seed), {}, []
        mine = worldmission.board(
            world, set(flags), {}, month, places, listed, dice, rolled,
            levels, gone)
        pairs.append(((first, seed, mix), (read_list(game),
                                           game.read(SEED, 4)),
                      (mine, dice.state)))
        gone_all += [s for i, s in listed if i in gone]
        refused += len(worldmission.board(world, set(flags), {}, month, places,
                                          rng=cards.game_dice(world, seed),
                                          rolled={})) > 64 - len(listed)
        firsts += any(int(missions[i]['flags']) & worldmission.FIRST_IN_LIST
                      for i, _ in mine if i not in dict(listed))
    t.check('a listing into a full list leaves the game\'s entries, order, '
            'statuses and generator (%d lists)' % len(cases),
            *t.differs(pairs))
    t.check('entries offered, seen and waiting give way, some are listed '
            'first, some turned away', {1, 2, 3} <= set(gone_all)
            and firsts > 0 and refused > 0,
            str((sorted(gone_all), firsts, refused)))


def areas(world, game):
    pairs, all_freed = [], 0
    for seed in range(24):
        rng = random.Random(seed)
        location = rng.randrange(7, 31)
        places = {n: (n, 3 if seed % 3 == 0 and n != location
                      else rng.randrange(16)) for n in range(1, 31)}
        if seed % 3 == 0:
            places[location] = (location, 1 | rng.choice((0, 8)))
        game.fresh()
        for n, (slot, flags) in places.items():
            game.write(PLACES + 12 * (n - 1) + 1, flags)
            game.write(PLACES + 12 * (n - 1) + 2, 5)
            game.write(PLACES + 12 * (n - 1) + 3, slot)
        game.write(SEED, seed * 77 + 1, 4)
        game.call(FREE_AREA, location)
        state = {'places': dict(places), 'turf': {location: 5}}
        dice = cards.game_dice(world, seed * 77 + 1)
        mf.free_area(world, state, location, dice)
        here = PLACES + 12 * (location - 1)
        variable = mf.TURF_VARIABLE + location
        pairs.append((seed, (
            game.read(here + 1), game.read(here + 2),
            game.read(EWRAM_BASE + savefile.VARIABLES + variable),
            game.read(EWRAM_BASE + savefile.FLAGS + mf.ALL_FREED // 8)
            >> mf.ALL_FREED % 8 & 1, game.read(SEED, 4)), (
            state['places'][location][1], 0,
            state['variables'][variable],
            int(mf.ALL_FREED in state.get('flags', ())), dice.state)))
        all_freed += mf.ALL_FREED in state.get('flags', ())
    t.check('a freed area\'s flags, days, variable and generator are the '
            'game\'s (%d areas)' % len(pairs), *t.differs(pairs))
    t.check('some free the last area', all_freed > 3, str(all_freed))


def map_of(game, d, rng, party, shown):
    """Places, marker records and the screen's figures, in the game and `d`."""
    for n in range(1, 31):
        game.write(PLACES + 12 * (n - 1) + 3, n)
    for i in range(savefile.MARKER_COUNT):
        if rng.random() < shown:
            savefile.put_marker(d, i, {
                'figure': i + 1, 'slot': rng.randrange(1, 31),
                'hidden': rng.randrange(2), 'announce': rng.randrange(2),
                'mission': rng.randrange(1, 400), 'days': rng.randrange(121),
                'set': 1, 'goal': rng.randrange(32), 'entry': 9})
    load_markers(game, d)
    stood = [party] + [m['slot'] for m in map(
        lambda i: savefile.marker(d, i), range(savefile.MARKER_COUNT))
        if m['figure'] and not m['hidden']]
    game.write(BLOCK_AT, BLOCK, 4)
    for i in range(6):
        game.write(FIGURES + FIGURE * i, int(i < len(stood)))
        game.write(FIGURES + FIGURE * i + 3,
                   stood[i] - 1 if i < len(stood) else 0)
    return stood


def load_markers(game, d):
    game.put(EWRAM_BASE + savefile.MARKERS,
             d[savefile.MARKERS:savefile.MARKERS + 30])


def markers(world, game):
    missions, entries = worldmission.table(world)
    moving = [i for i, m in sorted(missions.items())
              if 0 < i < 400 and int(m['type']) == 1
              and int(m['encounter_entry'])]
    taken, gone, hidden, full = [], [], 0, 0
    for n in range(48):
        rng = random.Random(n)
        ident = moving[n % len(moving)]
        entry = int(missions[ident]['encounter_entry'])
        at = entries[entry]
        party = at if n % 4 == 1 else rng.randrange(1, 31)
        game.fresh()
        d = blank()
        stood = map_of(game, d, rng, party, (0.0, 0.5, 0.9, 1.0)[n // 4 % 4])
        full += all(savefile.marker(d, i)['figure'] for i in range(5))
        write_list(game, [(ident, 0)], rng)
        record = game.read(NODES, 4)
        game.call(ACCEPT, record, 0, 0, 0)
        state = {'save': d, 'party': party, 'places':
                 {k: (k, 0) for k in range(1, 31)},
                 'markers': [{'slot': s, 'hidden': False}
                             for s in stood[1:]]}
        mf.place_marker(world, state, ident)
        hidden += state['markers'][-1]['hidden']
        taken.append(((n, ident), same_markers(game, d), []))
        game.call(RELEASE, record, 0)
        mf.remove_marker(state, ident if n % 5 else 511)
        if n % 5:
            gone.append(((n, ident), same_markers(game, d), []))
    t.check('the marker of a type 1 mission taken is the game\'s (%d)'
            % len(taken), *t.differs(taken))
    t.check('some are hidden, some find every record taken',
            0 < hidden < len(taken) and full > 3, str((hidden, full)))
    t.check('and what its end leaves of the records', *t.differs(gone))


def same_markers(game, d):
    got = game.get(EWRAM_BASE + savefile.MARKERS, 30)
    mine = d[savefile.MARKERS:savefile.MARKERS + 30]
    return [(i // 6, i % 6, got[i], mine[i])
            for i in range(30) if got[i] != mine[i]][:4]


def ending(world, game):
    """Mission 0x17F: the screen's own loop, 080D2D54 then 080D0ED4."""
    missions, _ = worldmission.table(world)
    ended = [i for i, m in sorted(missions.items()) if 0 < i < 400 and (
        i in mf.ENDED or int(m['flags']) & mf.ENDED_BIT)]
    pairs, stay = [], 0
    for seed in range(8):
        rng = random.Random(seed)
        ids = rng.sample(ended, 10)
        ids += rng.sample([i for i in range(1, 300) if i not in ended], 8)
        rng.shuffle(ids)
        listed = [(i, rng.choice((0, 1, 2, 3))) for i in ids]
        game.fresh()
        d = blank()
        map_of(game, d, rng, 1, 0.8)
        write_list(game, listed, rng)
        state = {'save': d, 'missions': list(listed), 'flags': {0x36},
                 'days': {}}
        for _ in range(70):
            record = game.call(NEXT_ENDED)
            if not record:
                break
            game.call(END_RECORD, record)
        mf.end_others(world, state)
        waits, node = {}, game.read(HEAD, 4)
        while node:
            record = game.read(node, 4)
            if game.read(record, 4) >> 18 & 7 == worldmission.WAITING:
                ident = game.read(record, 2) & 0x3FF
                if ident in state['days']:
                    waits[ident] = game.read(record + 3)
            node = game.read(node + 8, 4)
        pairs.append((seed, (read_list(game), same_markers(game, d), waits),
                      (state['missions'], [], state['days'])))
        stay += len(state['days'])
    t.check('mission 0x17F leaves the game\'s list, waits and markers '
            '(8 lists)', *t.differs(pairs))
    t.check('some are ended and wait', stay > 0, str(stay))


def market(world, game):
    pairs = []
    for seed in range(12):
        rng = random.Random(seed)
        d = blank()
        for i in range(3):
            d[savefile.MARKET + i] = rng.randrange(10)
        d[savefile.MARKET + 3] = rng.choice((0, 1, 2, 4, 9))
        for routine, roll in ((MARKET_NEW, cards.new_market),
                              (MARKET_NEXT, cards.next_market)):
            mine = bytearray(d)
            game.fresh()
            game.put(EWRAM_BASE + savefile.MARKET,
                     d[savefile.MARKET:savefile.MARKET + 4])
            game.write(SEED, seed * 991 + 5, 4)
            game.call(routine)
            dice = cards.game_dice(world, seed * 991 + 5)
            roll(mine, dice)
            pairs.append(((seed, hex(routine)), (
                game.get(EWRAM_BASE + savefile.MARKET, 4),
                game.read(SEED, 4)), (
                bytes(mine[savefile.MARKET:savefile.MARKET + 4]),
                dice.state)))
    t.check('the market\'s categories and the generator after them are the '
            'game\'s (%d rolls)' % len(pairs), *t.differs(pairs))


def trades(world, game):
    every = [1, 2, 3, 4, 5, 9, 20, 41, 64, 85, 86, 90, 105, 170,
             171, 172, 176, 177]
    hand_at, stock_at = savefile.CARDS, savefile.CARD_STOCK
    prices, swaps, refused = [], [], 0
    for n, card in enumerate(every * 3):
        rng = random.Random(n)
        d = blank()
        up, down = (0, 0) if n < 18 else (
            (9, 1) if n < 36 else (rng.choice((1, 2, 4)), 9))
        d[savefile.MARKET], d[savefile.MARKET + 1] = up, down
        game.fresh()
        game.put(EWRAM_BASE + savefile.MARKET, bytes((up, down)))
        prices.append(((card, up, down), game.call(PRICE, card) & 0xFF,
                       cards.price(world, d, card)))
        if n % 2:
            continue
        count = rng.randrange(1, 21)
        hand = rng.sample(range(20), count)
        for i in hand:
            savefile.put(d, hand_at + 2 * i, 2, rng.choice(every))
        stock = rng.sample(range(20), rng.randrange(1, 20))
        for i in stock:
            d[stock_at + i] = rng.choice(every)
        index = rng.choice(stock)
        d[stock_at + index] = card
        marked = rng.sample(hand, rng.randrange(1, min(count, 9) + 1))
        game.put(EWRAM_BASE + hand_at, d[hand_at:hand_at + 40])
        game.put(EWRAM_BASE + stock_at, d[stock_at:stock_at + 20])
        game.write(SHOP_AT, BLOCK, 4)
        for i in range(20):
            game.write(MARKS + i, int(i in marked))
        game.call(MARKED_SUM, ENTRY, ENTRY + 1)
        enough = game.call(PRICE, card) & 0xFF <= game.read(ENTRY + 1)
        if enough:
            game.call(DROP_MARKED)
            game.call(CLOSE_HAND)
            game.call(ADD_CARD, card)
            game.write(EWRAM_BASE + stock_at + index, 0)
            game.call(CLOSE_STOCK)
        done = cards.trade(world, d, marked, index)
        refused += not done
        swaps.append((n, (enough, game.get(EWRAM_BASE + hand_at, 40),
                          game.get(EWRAM_BASE + stock_at, 20)),
                      (done, bytes(d[hand_at:hand_at + 40]),
                       bytes(d[stock_at:stock_at + 20]))))
    t.check('a stock card\'s price is the game\'s (%d cases)' % len(prices),
            *t.differs(prices))
    t.check('a trade leaves the game\'s hand and stock, or is refused as it '
            'does (%d)' % len(swaps), *t.differs(swaps))
    t.check('some trades are refused and some made',
            0 < refused < len(swaps), str(refused))


def quitting(world, game):
    """Quit Mission on a running mission (080D0ED4)."""
    missions, _ = worldmission.table(world)
    plain = [i for i, m in missions.items() if 0 < i < 512 and m['type'] != 1]
    waits = [i for i in plain if int(missions[i]['wait_after_loss'])]
    gone = [i for i in plain if not int(missions[i]['wait_after_loss'])]
    rng = random.Random(81)
    wanted = [i for i in waits if int(missions[i]['need_item1'])][:4]
    wanted += waits[:3] + gone[:3]
    pairs = []
    for n, ident in enumerate(wanted):
        m = mf.mission(world, ident)
        d = blank()
        codes = [c for c in (m['need_item1'], m['need_item2']) if c]
        for i, code in enumerate(codes + [99]):
            d[savefile.MISSION_ITEMS + 4 * i] = code
        held = tuple(savefile.reserve_mission_item(d, c, ident) if c else 0
                     for c in (m['need_item1'], m['need_item2']))
        listed = [(i, rng.randrange(3)) for i in rng.sample(plain, 4)
                  if i != ident]
        listed.insert(n % (len(listed) + 1), (ident, 0))
        load(game, d)
        write_list(game, listed, rng)
        node = next(k for k, (i, _) in enumerate(listed) if i == ident)
        record = game.read(NODES + 12 * node, 4)
        game.put(record + 4, bytes(held))
        game.call(END_RECORD, record)
        state = {'save': bytearray(d), 'missions': list(listed), 'days': {},
                 'accepted': {ident: {'holds': held}}}
        mf.quit_mission(world, state, ident)
        left = game.read(record + 3, 1) if ident in waits else None
        pairs.append((('list', ident), read_list(game), state['missions']))
        pairs.append((('days', ident), left, state['days'].get(ident)))
        pairs.append((('held', ident), same(game, state['save']), []))
    t.check('a quit mission waits or leaves the list and frees its items as '
            'in the game', *t.differs(pairs))


def dispatching(world):
    """A dispatch's two pages, its member list (080611F0) and refusals."""
    missions, _ = worldmission.table(world)
    ident = next(i for i in missions if 0 < i < 512 and not any(
        mf.mission(world, i)[k]
        for k in ('type', 'need_job', 'need_item1', 'need_skill')))
    units = [clan.Member(slot, special, 2, flags=flags)
             for slot, (special, flags) in enumerate(
                 ((2, 0), (8, 0), (1, 0), (1, 0x4), (1, 0)))]

    def offer():
        return {'save': bytearray(blank()), 'funds': 99999, 'days': {},
                'missions': [(ident, worldmission.OFFERED)], 'accepted': {},
                'places': {}, 'clan_levels': [[99, 0] for _ in range(9)],
                'menu': {'screen': 'detail', 'mission': ident, 'page': 0,
                         'unit': None, 'asked': False, 'shown': [ident],
                         'place': 0}}

    state = offer()
    worldpub.press(world, state, 'a', units)
    seen = [state['menu']['screen'], state['menu']['message']]
    for _ in range(2):
        worldpub.press(world, state, 'a', units)
        seen.append(state['menu']['screen'])
    worldpub.press(world, state, 'a', units)
    seen.append(state['menu']['unit'])
    t.check('a dispatch speaks two pages, then lists the members who can go',
            seen == ['say', 76, 'say', 'members', 4], str(seen))
    state = offer()
    worldpub.press(world, state, 'a', units[:2])
    seen = [state['menu']['message']]
    state = offer()
    state['funds'] = 0
    worldpub.press(world, state, 'a', units)
    seen.append(state['menu']['message'])
    t.check('the keeper refuses before the list is shown',
            seen == [70, 71], str(seen))
    equipping(world, offer(),
              clan.new_game(romdata.RomData(t.rom())).members, ident)


def equipping(world, state, units, ident):
    """The EQUIP window of a dispatch (0805E354, 0805E5C0)."""
    for i, code in enumerate((5, 6, 7)):
        state['save'][savefile.MISSION_ITEMS + 4 * i] = code

    def keys(*pressed):
        for key in pressed:
            worldpub.press(world, state, key, units)

    def to_window():
        for _ in range(6):
            if state['menu']['screen'] == 'say':
                keys('a')

    keys('a')
    for _ in range(3):
        to_window()
        if state['menu']['screen'] == 'members':
            keys('a')
    to_window()
    menu = state['menu']
    seen = [menu['screen'], menu['cursor']]
    keys('up', 'up', 'a')
    seen.append(state['menu']['screen'])
    keys('down', 'down', 'down')
    seen.append(state['menu']['pick'])
    keys('up', 'a')
    to_window()
    seen.append(state['menu']['held']['codes'][:])
    keys('a', 'a')
    to_window()
    seen.append(state['menu']['held']['codes'][:])
    keys('down', 'a', 'a')
    seen += [state['menu']['screen'], state['menu']['held']['codes'][:]]
    keys('down', 'a')
    to_window()
    keys('l')
    seen.append(state['menu']['held']['codes'][:])
    keys('a', 'down', 'a')
    to_window()
    keys('down')
    seen.append(state['menu']['cursor'])
    t.check('the EQUIP window opens on OK, its short list wraps, A takes an '
            'item not in the other slot and L puts it back',
            seen == ['equip', 2, 'items', 0, [7, 0], [5, 0], 'items', [5, 0],
                     [5, 0], 2],
            str(seen))
    keys('a')
    to_window()
    keys('a', 'a')
    held = [(c, f, m) for c, f, m in
            savefile.mission_items(state['save'])[:3]]
    missionflow_items = [c for c, _, m in held if m == ident]
    mf.quit_mission(world, state, ident)
    back = [c for c, _, m in savefile.mission_items(state['save'])[:3] if m]
    t.check('the items chosen go with the mission, unlocked, and come back',
            missionflow_items and not any(f & 1 for _, f, m in held
                                          if m == ident) and not back,
            '%s %s' % (held, back))


def pub(world, game):
    """The pub leaves mission 0x17F out while a special unit is in."""
    missions, _ = worldmission.table(world)
    pairs, seen = [], set()
    for n, flag in enumerate((None, 0x258, 0x25A, 0x25C, None, 0x259)):
        rng = random.Random(n)
        listed = [(i, rng.choice((1, 2))) for i in
                  rng.sample(range(20, 200), 6)] + [(0x17F, 2)]
        rng.shuffle(listed)
        game.fresh()
        for place in range(1, 31):
            game.write(PLACES + 12 * (place - 1) + 3, place)
        if flag:
            game.call(SET_FLAG, flag, 1)
        write_list(game, listed, rng)
        count = game.call(PUB, ENTRY, 16, 5) & 0xFF
        ids = [game.read(game.read(ENTRY + 4 * i, 4), 2) & 0x3FF
               for i in range(count)]
        shown, after = worldmission.pub_board(
            world, listed, 5, set(range(1, 31)), flags={flag})
        pairs.append(((n, flag), (ids, read_list(game)), (shown, after)))
        seen.add((bool(flag), 0x17F in shown))
    t.check('the pub\'s list with mission 0x17F is the game\'s (%d)'
            % len(pairs), *t.differs(pairs))
    t.check('it is shown only without those flags',
            seen == {(False, True), (True, False)}, str(seen))


def main():
    rom = t.rom()
    work = t.work('missions', 'x')[:-2]
    shutil.rmtree(work, ignore_errors=True)
    for step in STEPS:
        export_assets.export(rom, work, only=step)
    world = worldview.World(work)
    game = t.Machine(t.ROM, rom)
    rewards(game)
    bags(game)
    releases(world, game)
    needs(world, game)
    evictions(world, game)
    areas(world, game)
    markers(world, game)
    ending(world, game)
    market(world, game)
    trades(world, game)
    pub(world, game)
    quitting(world, game)
    dispatching(world)
    t.finish()


if __name__ == '__main__':
    main()
