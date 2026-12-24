#!/usr/bin/env python3
"""The cards the game rolls (ffta/gamedata/cards.py) against the game's own
routines, called in mGBA: the card keeper's stock, the random reward card and
the rewards of the missions a listing adds.  Under a minute.

    python tests/cards_test.py

Needs the mGBA core (thirdparty/README.md).
"""
import shutil
import struct

import testlib as t
from ffta import export_assets
from ffta.core import mgba
from ffta.gamedata import cards, worldmission, worldview

STEPS = ('laws', 'world map', 'data tables', 'battle tables', 'clan rules')

# the serialized state of mGBA: registers, CPSR, the two words fetched ahead
REGS, PREFETCH = 0x20, 0x2F8
IWRAM, EWRAM = 0x19000, 0x21000
SYSTEM_THUMB_NO_IRQ = 0xFF
LOOP = 0x0203F000                   # "b .", where a called routine returns to
STACK = 0x03007E00

SEED = 0x030034B0                   # the generator's state
STAGE, STOCK = 0x02001F6A, 0x02002E64
MONTH, PLACES = 0x02002FBA, 0x02002CC0
LIST_HEAD = 0x020028C8
SET_FLAG, REFILL, CHOOSE_SET, REWARD_CARD, LIST_MISSIONS = (
    0x080C9574, 0x080CBF34, 0x08035E04, 0x080D21A8, 0x080CFCD0)


class Machine:
    """The game a few seconds after power on, its save block cleared, to
    call single routines in."""

    def __init__(self, path, rom):
        self.rom = rom
        self.core = mgba.Core(mgba.CORE, path)
        for _ in range(300):
            self.core.lib.retro_run()
        self.base = bytearray(self.core.state())
        self.base[EWRAM:EWRAM + 0x3400] = bytes(0x3400)
        self.base[self.at(LOOP):self.at(LOOP) + 2] = b'\xfe\xe7'
        self.fresh()

    def fresh(self):
        self.now = bytearray(self.base)

    def at(self, address):
        if address >> 24 == 2:
            return EWRAM + (address & 0x3FFFF)
        return IWRAM + (address & 0x7FFF)

    def read(self, address, size=1):
        at = self.at(address)
        return int.from_bytes(self.now[at:at + size], 'little')

    def write(self, address, value, size=1):
        at = self.at(address)
        self.now[at:at + size] = value.to_bytes(size, 'little')

    def call(self, routine, *args):
        state = bytearray(self.now)
        regs = list(args) + [0] * (4 - len(args))
        struct.pack_into('<4I', state, REGS, *regs)
        struct.pack_into('<3I', state, REGS + 13 * 4, STACK, LOOP | 1,
                         routine + 2)
        struct.pack_into('<I', state, REGS + 64, SYSTEM_THUMB_NO_IRQ)
        offset = routine - 0x08000000
        struct.pack_into('<2I', state, PREFETCH, *struct.unpack_from(
            '<2H', self.rom, offset))
        self.core.load_state(bytes(state))
        for _ in range(60):                 # a listing takes more than one
            self.core.lib.retro_run()
            self.now = bytearray(self.core.state())
            result, pc = (struct.unpack_from('<I', self.now, REGS + 4 * n)[0]
                          for n in (0, 15))
            if LOOP <= pc <= LOOP + 4:
                break
        else:
            raise SystemExit('routine %08X did not return (pc %08X)'
                             % (routine, pc))
        return result

    def stock(self):
        return [self.read(STOCK + i) for i in range(cards.STOCK_SLOTS)]


def differs(pairs):
    """The first (case, game, port) whose two sides differ, and how many."""
    bad = [p for p in pairs if p[1] != p[2]]
    return not bad and bool(pairs), '%d of %d: %s' % (len(bad), len(pairs),
                                                      bad[:1])


def seeds(n):
    return [(0x9E3779B9 * k + 1) & 0xFFFFFFFF for k in range(n)]


def refills(world, game):
    pairs, stocks = [], []
    for stage in range(7):
        for seed in seeds(24):
            game.write(STAGE, stage)
            game.write(SEED, seed, 4)
            game.call(REFILL)
            rng = cards.game_dice(world, seed)
            stock = cards.card_stock(world, stage, rng)
            pairs.append(((stage, seed), (game.stock(), game.read(SEED, 4)),
                          (stock, rng.state)))
            stocks.append(stock)
    t.check('the card stock, its order and the generator after it equal the '
            'game\'s (7 stages, 24 seeds)', *differs(pairs))
    drawn = [c for s in stocks for c in s if c]
    counts = {sum(map(bool, s)) for s in stocks}
    t.check('the cases hold 10 to 20 cards, doubles, antilaw and R cards',
            counts == set(range(10, 21))
            and any(len(set(filter(None, s))) < sum(map(bool, s))
                    for s in stocks)
            and any(85 < c <= 170 for c in drawn)
            and any(c > 170 for c in drawn), counts)
    other = cards.card_stock(world, 0, cards.game_dice(world, seeds(1)[0] + 1))
    t.check('control: another seed gives another stock', other != stocks[0])


def law_sets(world, game):
    pairs = []
    chosen = [flag for flag, _ in cards.STAGE_FLAGS]
    cases = [()] + [(f,) for f in chosen] + [tuple(chosen), (0x206, 0x215),
                                             (0x21D,)]
    for flags in cases:
        game.fresh()
        for flag in flags:
            game.call(SET_FLAG, flag, 1)
        game.write(STAGE, 7)                # none of them: a refill follows
        game.write(SEED, 77, 4)
        game.call(CHOOSE_SET)
        stage = cards.law_set(set(flags))
        rng = cards.game_dice(world, 77)
        pairs.append((flags, (game.read(STAGE), game.stock(),
                              game.read(SEED, 4)),
                      (stage, cards.card_stock(world, stage, rng), rng.state)))
    t.check('the story flags choose the game\'s law set, and a change '
            'refills the stock', *differs(pairs))


def reward_cards(world, game):
    pairs, got = [], []
    reached = [f for f, _ in cards.REWARD_FLAGS]
    cases = [reached[:n] for n in range(7)] + [[0x21D], [0x36, 0x209]]
    for flags in cases:
        game.fresh()
        for flag in flags:
            game.call(SET_FLAG, flag, 1)
        for seed in seeds(30):
            game.write(SEED, seed, 4)
            card = game.call(REWARD_CARD)
            rng = cards.game_dice(world, seed)
            mine = cards.random_card(world, set(flags), rng)
            pairs.append(((flags, seed), (card, game.read(SEED, 4)),
                          (mine, rng.state)))
            got.append(mine)
    t.check('the random reward card and the generator after it equal the '
            'game\'s (%d flag sets, 30 seeds)' % len(cases), *differs(pairs))
    t.check('the cases give law, antilaw and group cards',
            any(c <= 85 for c in got) and any(85 < c <= 170 for c in got)
            and any(c > 170 for c in got))


def entries(game):
    """The game's mission list: [(id, number, items, cards)] in order."""
    out, node = [], game.read(LIST_HEAD, 4)
    while node:
        item = game.read(node, 4)
        out.append((game.read(item, 2) & 0x3FF, game.read(item + 6, 2),
                    [game.read(item + 8, 2), game.read(item + 10, 2)],
                    [game.read(item + 12, 2), game.read(item + 14, 2)]))
        node = game.read(node + 8, 4)
    return out


def open_missions(world, first, count):
    """Story flags that open the `count` ranked missions from the `first`-th
    and mark the others done."""
    missions, _ = worldmission.table(world)
    ranked = [i for i in sorted(missions)
              if 0 < i < 512 and int(missions[i]['rank'])]
    group = set(ranked[first:first + count])
    flags = {worldmission.DONE_FLAG + i for i in ranked if i not in group}
    for i in group:
        for k in (1, 2, 3):
            flag = int(missions[i]['cond%d_flag' % k])
            if (flag < worldmission.VARIABLE
                    and int(missions[i]['cond%d_value' % k]) == 1):
                flags.add(flag)
    return tuple(sorted(flags))


def listings(world, game):
    places = {n: (n, 1) for n in range(1, 31)}
    pairs, sizes, random_cards, pooled = [], [], 0, 0
    missions, _ = worldmission.table(world)
    cases = [((), 1, set(places), 5), ((0x206, 0x209, 0x45), 2, set(places), 9),
             ((0x206, 0x209, 0x20C, 0x211, 0x215), 3, {2, 3, 8, 5, 9}, 12345),
             ((), 4, {2, 3, 8}, 0xFFFFFFFF)]
    cases += [(open_missions(world, first, count), month, set(places), seed)
              for first, count, month, seed in ((0, 55, 1, 1), (50, 40, 2, 3),
                                                (120, 55, 1, 8),
                                                (200, 55, 3, 21))]
    for flags, month, held, seed in cases:
        game.fresh()
        for flag in flags:
            game.call(SET_FLAG, flag, 1)
        for n, (slot, state) in places.items():
            if n in held:
                game.write(PLACES + 12 * (n - 1) + 1, state)
                game.write(PLACES + 12 * (n - 1) + 3, slot)
        game.write(MONTH, month)
        game.write(SEED, seed, 4)
        game.call(LIST_MISSIONS, 0)
        rng, rolled = cards.game_dice(world, seed), {}
        listed = worldmission.board(world, set(flags), {}, month, held,
                                    rng=rng, rolled=rolled)
        mine = [(i, rolled[i]['number'], rolled[i]['items'],
                 rolled[i]['cards']) for i, _ in listed]
        pairs.append(((month, seed), (entries(game), game.read(SEED, 4)),
                      (mine, rng.state)))
        sizes.append(len(mine))
        for i in rolled:
            random_cards += int(missions[i]['reward_card1']) == cards.ROLL_CARD
            pooled += int(missions[i]['reward_item1']) >= cards.POOLED
    t.check('a listing\'s missions, their rolled items and cards and the '
            'generator equal the game\'s (%s missions)' % sizes,
            *differs(pairs))
    t.check('those listings roll random cards and pool items, none past the '
            '64 the list holds', random_cards > 50 and pooled > 10
            and max(sizes) <= 64, (random_cards, pooled, max(sizes)))


def main():
    rom = t.rom()
    work = t.work('cards', 'x')[:-2]
    shutil.rmtree(work, ignore_errors=True)
    for step in STEPS:
        export_assets.export(rom, work, only=step)
    world = worldview.World(work)
    game = Machine(t.ROM, rom)
    refills(world, game)
    law_sets(world, game)
    reward_cards(world, game)
    listings(world, game)
    t.finish()


if __name__ == '__main__':
    main()
