"""The law cards the game rolls, from exported files only: the card keeper's
stock (080CBF34), the random reward card (080D21A8) and what a mission's
rewards are when it is listed (080CFCD0).  docs/formats/game-data.md
("Laws", "Card keeper stock and reward cards").

    stage = law_set(flags)                       # 08035E04
    stock = card_stock(world, stage, rng)        # 20 cards, 0 past the last
    card = random_card(world, flags, rng)
    rolled = roll_rewards(world, ident, flags, rng)

`world` is a worldview.World on a workspace: laws/, stats/missions.tsv and
world/reward_pools.tsv.  `rng` is the game's generator (scene.clan.Rand):
the same state gives the same cards, by the same calls in the same order.
A random.Random may stand in for it where the game's seed is not tracked.
"""
from ffta.scene import clan

STOCK_SLOTS = 20
STOCK_LEAST, STOCK_SPREAD = 10, 11      # 10 + rand % 11 cards
# (highest roll of rand % 100, first column, columns); a higher roll takes
# the fixed column
RANGES = ((64, 0, 20), (89, 20, 20), (94, 40, 5))
FIXED_COLUMN = 45
LAWS = 85                       # cards 1..85; + this: the antilaw card
GROUP_CARD = 0xAB               # + law set: R1..R6 Antilaw, Allmighty
SET_DAYS = 20

# story flags, the first one set wins (08035E04); flag 0x36 is 54
STAGE_FLAGS = ((0x36, 6), (0x215, 5), (0x211, 4), (0x20C, 3), (0x209, 2),
               (0x206, 1))
# 080D21A8 has its own: the last one set wins, and 0x21D for 0x36
REWARD_FLAGS = ((0x206, 1), (0x209, 2), (0x20C, 3), (0x211, 4), (0x215, 5),
                (0x21D, 6))

NUMBERS = 310                   # the first draw of a listed mission
ROLL_CARD = 0xFF                # reward_card: a random one
POOLED = 0xFFF1                 # reward_item from here: a random pool
ANY_POOL = 0xFFFF, 7
POOL_SIZE = 20


def game_dice(world, state):
    """The game's generator at `state`."""
    return clan.Rand(clan.numbers(world), state)


def below(rng, n):
    """One draw, 0..n-1, as the game does it: rand % n."""
    if hasattr(rng, 'next'):
        return rng.next() % n
    return rng.randrange(n)


def _laws(world):
    """{law id: (has a law card, has an antilaw card)}; law 0 has neither."""
    return {int(r['id']): (int(r['law_card']), int(r['antilaw_card']))
            for r in world.files.rows('laws/law_table.tsv')}


def law_set(flags):
    """The stage of the story, 0..6: the law set and the stock row
    (save 0x1F6A)."""
    return next((n for flag, n in STAGE_FLAGS if flag in flags), 0)


def card_stock(world, stage, rng):
    """The card keeper's stock after a refill at `stage` (080CBF34): 20
    card ids, 10 to 20 drawn and the rest 0.  Doubles stay."""
    row = next(r for r in world.files.rows('laws/law_stock.tsv', ('row',))
               if int(r['row']) == stage)
    column = [int(row['c%d' % c]) for c in range(FIXED_COLUMN + 1)]
    laws = _laws(world)
    count = below(rng, STOCK_SPREAD) + STOCK_LEAST
    stock = []
    for _ in range(count):
        roll = below(rng, 100)
        for high, first, width in RANGES:
            if roll <= high:
                if not any(column[first:first + width]):
                    raise ValueError('law_stock row %d: columns %d..%d are '
                                     'empty, the game would draw for ever'
                                     % (stage, first, first + width - 1))
                card = 0
                while not card:
                    card = column[first + below(rng, width)]
                break
        else:
            card = column[FIXED_COLUMN]         # taken even if empty
        if card <= LAWS:
            law, antilaw = laws.get(card, (0, 0))
            if law and antilaw:
                if below(rng, 2) == 1:
                    card += LAWS
            elif not law:                       # also a law with neither
                card += LAWS
        stock.append(card)
    return stock + [0] * (STOCK_SLOTS - len(stock))


def random_card(world, flags, rng):
    """A reward card (080D21A8): one of all the cards of the law sets reached,
    each set's group card first, then by day the law card and the antilaw
    card.  A law of several days or sets counts each time."""
    last = 0
    for flag, n in REWARD_FLAGS:
        if flag in flags:
            last = n
    sets = {int(r['set']): r
            for r in world.files.rows('laws/law_sets.tsv', ('set',))}
    laws = _laws(world)
    cards = []
    for n in range(last + 1):
        cards.append(GROUP_CARD + n)
        for day in range(1, SET_DAYS + 1):
            ident = int(sets[n]['day%d' % day])
            law, antilaw = laws.get(ident, (0, 0))
            if law:
                cards.append(ident)
            if antilaw:
                cards.append(ident + LAWS)
    return cards[below(rng, len(cards))]


def roll_rewards(world, ident, flags, rng):
    """What the game settles as it lists mission `ident` (080CFCD0), in its
    order: a number of 0..309 (entry +6; its use is not known), the two
    reward items and the two reward cards.  0 is no reward."""
    mission = next(r for r in world.files.rows('stats/missions.tsv')
                   if int(r['id']) == ident)
    number = below(rng, NUMBERS)
    pools = {int(r['pool']): r['items'].split()
             for r in world.table('reward_pools')}
    items = []
    for key in ('reward_item1', 'reward_item2'):
        value = int(mission[key])
        if value >= POOLED:
            pool = ANY_POOL[1] if value == ANY_POOL[0] else value - POOLED
            value = int(pools[pool][below(rng, POOL_SIZE)])
        items.append(value)
    cards = []
    for key in ('reward_card1', 'reward_card2'):
        value = int(mission[key])
        if value == ROLL_CARD:
            value = random_card(world, flags, rng)
        cards.append(value)
    return {'number': number, 'items': items, 'cards': cards}
