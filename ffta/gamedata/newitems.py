"""New item ids.  Item ids 376 and up are mission items in the game (id - 375),
so a build with new items moves that boundary up by BLOCK: the mission items
start at 392.

Item icons are looked up by id, and the icons 376..391 hold the mission items'
range only in part: the ids in IDS have a blank placeholder there, so a new
item takes one of them and its source's icon.  The others stay empty records.

In the workspace files a new item is FIRST + k (1000, 1001, ...), and a mission
item is still 375 + its number; `finish` turns both into the game's ids.
"""
import struct

from ffta.core.arcfmt import A7Archive
from ffta.gamedata.worldmap import (PAIRS, POOL, TREASURE, TREASURE_PAIRS,
                                    TREASURE_POOL)
from ffta.gamedata.items import ITEM, ITEM_COUNT, ITEM_STRIDE
from ffta.gamedata.missions import COUNT as MISSIONS, MISSION
from ffta.gamedata.missions import STRIDE as MISSION_STRIDE

B = 0x08000000
FIRST = 1000            # a new item, as the files name it
BLOCK = 16              # how far the mission items move
# the game's ids of new items, in order
IDS = (376, 377, 378, 379, 381, 382, 383, 385, 388, 389, 390, 391)
LAST = ITEM_COUNT - 1   # 375, the last item of the game
NEW_LAST = LAST + BLOCK

# literal words holding 375, read where `id > 375` means a mission item, plus
# the one added to a mission item number and the two counts of the shop's
# random pick.  The other 375s bound the consumables (362..375) and stay.
BOUNDARY = [0x08015F90, 0x0801954C, 0x08039F5C, 0x0803A610, 0x0803EB8C,
            0x0803F074, 0x08045A2C, 0x08046068, 0x080460E8, 0x080CB4B4,
            0x080D215C, 0x080D21A4]
MINUS32 = [0x0803A654, 0x08045A30, 0x0804606C, 0x080460EC]     # -375
MINUS16 = [0x0803EB90, 0x0803F078]                             # -375 & 0xFFFF
COUNT_CMP = 0x08018DB4  # `movs r0, #376 >> 1` before `lsls r0, #1`
CODE_END = 0x08200000
TABLE_LITERALS = 67     # code words that point into the item table
# The mission item table (16-byte records) is read with the item id, through
# a pointer to where its record of id 0 would be.
BY_ID, BY_ID_STRIDE = 0x0851FAA4, 16
BY_ID_LITERALS = [0x08015FAC, 0x08039F84, 0x0804B9FC]
CLAN_GIFT, CLAN_GIFT_STRIDE, CLAN_GIFTS = 0x08528256, 12, 64
THROWN, THROWN_ROWS, THROWN_ITEMS = 0x085295D4, 10, 20     # stats.thrown_items
REWARDS = (0x22, 0x24)  # mission record: reward_item1, reward_item2
OFFER, OFFER_STRIDE, OFFERS = 0x08564670, 27, 128      # world-map quests
OFFER_ITEMS = (7, 10)   # cost_item, reward
ICONS, ICON_LITERAL = 0x083C83FC, 0x080CB998
PALETTE_OF = 0x083C7FE4     # 2 bytes an icon, from +4
CODEBOOK = 4 + 0x400 + 64   # the archive's shared dictionary, and some over
UNIT = 0x30             # encounter unit record; five items from +8


def table_literals(rom):
    """(address, offset into the item table) of every pointer into it."""
    end = ITEM + ITEM_COUNT * ITEM_STRIDE
    out = [(B + i, w - ITEM) for i in range(0, CODE_END - B, 4)
           for w in [struct.unpack_from('<I', rom, i)[0]]
           if ITEM <= w < end and w != BY_ID]
    if len(out) != TABLE_LITERALS:
        raise ValueError('expected %d pointers to the item table, found %d'
                         % (TABLE_LITERALS, len(out)))
    return out


def _icons(builder, sources):
    """Give each new id its source's icon, in place of the placeholder."""
    old = A7Archive(builder.src, ICONS)
    order = list(range(old.count))
    for i, source in zip(IDS, sources):
        order[i] = source
        builder.write(PALETTE_OF + 4 + 2 * i,      # the accessor adds 4
                      builder.src[PALETTE_OF - B + 4 + 2 * source:][:2])
    at, offsets, body = 8 + 4 * len(order), [], bytearray()
    for i in order:
        offsets.append(at + len(body))
        body += old.entry(i)
    head = b'A7' + struct.pack('>HI%dI' % len(order), len(order),
                               at + len(body), *offsets)
    book = builder.src[old.codebook_addr() - B:][:CODEBOOK]
    builder.repoint(ICON_LITERAL, builder.alloc(head + body + book),
                    expect=ICONS)


def add(builder, records):
    """Append new items: [(item to copy, record bytes)], FIRST becoming IDS[0].
    Moves the table and the mission-item boundary.  Call once per builder."""
    if len(records) > len(IDS):
        raise ValueError('at most %d new items' % len(IDS))
    table = bytearray(builder.buf[ITEM - B:][:ITEM_COUNT * ITEM_STRIDE])
    table += bytes(ITEM_STRIDE * BLOCK)
    for i, (_, rec) in zip(IDS, records):
        table[i * ITEM_STRIDE:(i + 1) * ITEM_STRIDE] = rec
    pointers = table_literals(builder.src)
    address = builder.alloc(bytes(table))
    for literal, offset in pointers:
        builder.repoint(literal, address + offset, expect=ITEM + offset)

    def word(at, old, new):
        if builder.u32(at) != old:
            raise ValueError('%08X does not hold %X' % (at, old))
        builder.set_u32(at, new)

    for at in BY_ID_LITERALS:
        word(at, BY_ID, BY_ID - BLOCK * BY_ID_STRIDE)
    for at in BOUNDARY:
        word(at, LAST, NEW_LAST)
    for at in MINUS32:
        word(at, -LAST & 0xFFFFFFFF, -NEW_LAST & 0xFFFFFFFF)
    for at in MINUS16:
        word(at, -LAST & 0xFFFF, -NEW_LAST & 0xFFFF)
    if builder.u16(COUNT_CMP) != 0x2000 | (LAST + 1) >> 1:
        raise ValueError('%08X is not the expected compare' % COUNT_CMP)
    builder.set_u8(COUNT_CMP, (NEW_LAST + 1) >> 1)
    _icons(builder, [source for source, _ in records])
    builder.new_items = len(records)


def game_id(ident, new_items):
    """The id the game uses for an item as the files name it.  Values that are
    neither (gil, law cards) stay."""
    if FIRST <= ident < FIRST + len(IDS):
        if ident - FIRST >= new_items:
            raise ValueError('there is no new item %d' % ident)
        return IDS[ident - FIRST]
    if new_items and LAST < ident <= LAST + 255:
        return ident + BLOCK
    return ident


def finish(builder):
    """Turn the item ids of the files into the game's in a built image: every
    place that holds a reward code or an equipped item."""
    n = builder.new_items
    cells = [MISSION + i * MISSION_STRIDE + o
             for i in range(MISSIONS) for o in REWARDS]
    cells += [CLAN_GIFT + i * CLAN_GIFT_STRIDE + 1 for i in range(CLAN_GIFTS)]
    cells += [THROWN + 2 * k for k in range(THROWN_ROWS * THROWN_ITEMS)]
    cells += [OFFER + i * OFFER_STRIDE + o
              for i in range(OFFERS) for o in OFFER_ITEMS]
    cells += [base + 4 * k + 2
              for base, count, _, _ in TREASURE for k in range(count)]
    cells += [TREASURE_PAIRS + 4 * k + 2 for k in range(PAIRS)]
    cells += [TREASURE_POOL + 2 * k for k in range(POOL)]
    for e in range(1, builder.enc_count + 1):
        r = builder._enc(e)
        first = builder.u32(r + 4)
        cells += [first + u * UNIT + 8 + 2 * k
                  for u in range(builder.u16(r)) for k in range(5)]
    for a in set(cells):
        was = builder.u16(a)
        now = game_id(was, n)
        if now != was:
            struct.pack_into('<H', builder.buf, a - B, now)
