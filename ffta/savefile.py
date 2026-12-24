#!/usr/bin/env python3
"""Read, check, edit and create FFTA (US) battery saves.

    python -m ffta.savefile check SAV
    python -m ffta.savefile info  SAV [--data DIR]
    python -m ffta.savefile set   SAV OUT [--slot N] [--money N]
                             [--unit I.field=V] [--ability I.E=AP]
                             [--item ID=QTY]
                             [--card I=ID] [--poke OFF=HEX]
                             [--flag N=0|1] [--var N=V] [--date MONTH/DAY]
                             [--place LOC=SLOT] [--here SLOT]
                             [--done MISSION] [--story MISSION] [--data DIR]
    python -m ffta.savefile newgame ROM OUT.sav --recomp PATH [--frame N]

To move a save on in the story: --place puts location LOC (1..30) on world map
slot SLOT, --here moves the party there, --done marks a mission finished and,
with --data, applies what winning it does to flags, variables and the clan's
level and skills (the last only with story flag 515, as in the game).  Nothing checks
that the result is a state the game could have reached.

--data is a workspace or an exported assets folder: names, missions, clan
levels and what a unit can carry and learn are read from it, as edited.

--unit's fields are the record's (items, reaction, support and combo need
--data: they follow the game's rules, and an item comes from the bag);
--ability is AP in points, or `mastered`, of an entry of the race's learn list.

`check` exits 1 if the file holds no save, or if the newest copy of any slot
fails its checksum.  `set` never writes over its input.

Layout, and how `newgame` gets the game to write a save: docs/formats/save.md.
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile
import zlib

from ffta.core import files as datafiles
from ffta.core.mgba import command

MAGIC = b'FFTEX000'
SECTOR = 0x1000
SECTORS = 16
SIZE = SECTOR * SECTORS
SLOT_SIZE = {0: 0x2FC4, 1: 0x2FC4, 2: 0x3CA8}

UNIT, UNIT_STRIDE, UNIT_COUNT = 0x80, 0x108, 24
ITEMS, ITEM_SLOTS = 0x1940, 361
EXTRA_ITEMS, EXTRA_SLOTS = 0x1EE4, 14       # items 362..375 (080CB210)
ITEM_TOP = 99                               # of one item (080CA900)
MISSION_ITEMS, MISSION_ITEM_SLOTS = 0x2B08, 64   # {u8 item, u8 held, u16}
MARKERS, MARKER_COUNT, MARKER_REC = 0x2E34, 5, 6    # who stands on the map
# name: (first bit, bits) of a marker record
MARKER_FIELDS = {
    'figure': (0, 3), 'set': (3, 1), 'looks': (4, 2), 'behaviour': (6, 4),
    'goal': (10, 5), 'hidden': (15, 1), 'slot': (16, 5), 'announce': (21, 1),
    'leaving': (22, 1), 'entry': (23, 8), 'mission': (32, 9), 'days': (41, 7),
}
ITEM_FIELDS = ['item1', 'item2', 'item3', 'item4', 'item5']
MONEY = 0x1F64
CARDS, CARD_COUNT = 0x1F3C, 20
# the card keeper: the market's categories {up, down, next up, next down},
# a byte each, and the stock, a byte a card
MARKET, CARD_STOCK, STOCK_COUNT = 0x2E5E, 0x2E64, 20
MARCHE_NAME, CLAN_NAME = 0x1F1C, 0x21A0
CLAN_LEVEL = 0x21B4
SKILLS = ('combat', 'magic', 'smithing', 'craft', 'appraise', 'gather',
          'negotiate', 'track')
FLAGS = 0x1F70
CLOCK = 0x2FBC                                   # u16 hours, u8 min, u8 sec
MISSION_DONE_FLAG = 0x2FF                        # story flag = this + id
FLAG_COUNT, VARIABLES = 0x600, 0x2030
VARIABLE_COUNT = 0x100
PLACES, PLACE_REC, PLACE_COUNT, SLOTS = 0x2CC0, 12, 30, 30
SLOT_NOW, SLOT_DRAWN = 0x1F69, 0x2E54
MONTH, DAY = 0x2FBA, 0x2FBB
MISSION_COUNT = 512

# name: (offset in the 0x108-byte unit record, size).  `occupied` is the special
# unit index (0 empty, 1 generic) and `portrait` the unit's own job.
UNIT_FIELDS = {
    'name_ref': (0x00, 4), 'occupied': (0x04, 1), 'own_job': (0x05, 1),
    'race': (0x06, 1), 'job': (0x07, 1), 'job2': (0x08, 1),
    'level': (0x09, 1), 'exp': (0x0A, 1),
    'hp': (0x18, 2), 'hp_max': (0x1A, 2), 'mp': (0x1C, 2), 'mp_max': (0x1E, 2),
    'attack': (0x20, 2), 'defence': (0x22, 2), 'power': (0x24, 2),
    'resistance': (0x26, 2),
    'item1': (0x2A, 2), 'item2': (0x2C, 2), 'item3': (0x2E, 2),
    'item4': (0x30, 2), 'item5': (0x32, 2),
    'name_kind': (0x106, 1), 'speed': (0xD2, 2), 'reaction': (0x3A, 1),
    'support': (0x3B, 1), 'combo': (0x3C, 1), 'jp': (0xD6, 2),
    'red_cards': (0x102, 1), 'yellow_cards': (0x103, 1),
}
# what a field can hold, where its size allows more (docs/formats/save.md)
UNIT_LIMITS = dict(
    level=(1, 50), exp=(0, 99), job=(1, 115), job2=(0, 115), race=(1, 23),
    name_kind=(0, 2),
    **{n: (0, 999) for n in ('hp', 'hp_max', 'mp', 'mp_max', 'attack',
                             'defence', 'power', 'resistance', 'speed')})


class Copy(object):
    """One header sector and the save it points at."""

    def __init__(self, sav, sector):
        head = sav[sector * SECTOR:][:0x80]
        self.sector = sector
        self.counter, self.crc = struct.unpack_from('<II', head, 8)
        self.slot = head[0x10]
        self.map = tuple(head[0x12:0x16])
        self.data = None
        self.error = None
        if self.slot not in SLOT_SIZE:
            self.error = 'slot byte %d' % self.slot
        elif max(self.map) >= SECTORS or len(set(self.map)) != 4:
            self.error = 'bad sector map %r' % (self.map,)
        elif self.map[0] != sector:
            self.error = 'sector map does not start with its own sector'
        else:
            self.data = bytearray().join(
                sav[s * SECTOR:(s + 1) * SECTOR] for s in self.map)
            if checksum(self.data, self.slot) != self.crc:
                self.error = 'checksum %08X, computed %08X' % (
                    self.crc, checksum(self.data, self.slot))


def checksum(data, slot):
    buf = bytearray(data[:SLOT_SIZE[slot]])
    buf[0x0C:0x10] = bytes(4)
    buf[0x12:0x17] = bytes(5)
    return zlib.crc32(bytes(buf))


def copies(sav):
    if len(sav) < SIZE:
        raise SystemExit('not a 64 KiB save: %d bytes' % len(sav))
    return [Copy(sav, s) for s in range(SECTORS)
            if sav[s * SECTOR:s * SECTOR + 8] == MAGIC]


def newest(sav):
    """{slot: Copy} - the one the game would load."""
    best = {}
    for c in copies(sav):
        # first one wins a tie (the game compares signed; same below 2**31)
        if c.slot not in best or c.counter > best[c.slot].counter:
            best[c.slot] = c
    return best


def rebuild(sav, copy, data):
    """Put edited data back into the same four sectors with a fresh CRC."""
    data = bytearray(data)
    struct.pack_into('<I', data, 0x0C, checksum(data, copy.slot))
    data[0x12:0x16] = bytes(copy.map)
    data[0x16] = 0
    out = bytearray(sav)
    for i, s in enumerate(copy.map):
        out[s * SECTOR:(s + 1) * SECTOR] = data[i * SECTOR:(i + 1) * SECTOR]
    return bytes(out)


def get(data, off, size):
    return int.from_bytes(data[off:off + size], 'little')


def put(data, off, size, value):
    if not 0 <= value < 1 << 8 * size:
        raise SystemExit('%d does not fit %d byte(s)' % (value, size))
    data[off:off + size] = value.to_bytes(size, 'little')


def read_name(data, off, limit=10):
    """A name buffer: 0x80 <code> pairs, NUL ended."""
    from ffta.strings.text import char
    out = ''
    for i in range(off, off + 2 * limit, 2):
        if data[i] == 0:
            break
        out += char(data[i + 1])
    return out


def names_of(data):
    """(table, id) -> the name of a job or an item of `data`, a Files."""
    ids = {(r['table'], int(r['id'])): int(r['name_id']) for r in data.rows(
        'engine/editor/name_ids.tsv', ('table', 'id'))}
    text = {int(r['id']): r['text'] for r in data.rows('names/units.tsv')}
    rows = {}

    def of(table, i):
        if (table, i) in ids:
            return text.get(ids[table, i], '?')
        if table not in rows:           # an added one: its sheet's name
            rows[table] = {int(r['id']): r.get('name') or '?' for r in
                           data.rows('stats/%s.tsv' % table)}
        return rows[table].get(i, '?')

    return of


def info(sav, data=None):
    name = names_of(data) if data else (lambda table, i: '')
    for slot, c in sorted(newest(sav).items()):
        print('slot %d  counter %d  header sector %d  quarters %s  crc %08X  %s'
              % (slot, c.counter, c.sector, list(c.map), c.crc,
                 c.error or 'ok'))
        d = c.data
        if d is None:
            continue
        print('  clan %r level %d   money %d   played %d:%02d:%02d' % (
            read_name(d, CLAN_NAME), d[CLAN_LEVEL], get(d, MONEY, 4),
            get(d, CLOCK, 2), d[CLOCK + 2], d[CLOCK + 3]))
        for i in range(UNIT_COUNT):
            u = {k: get(d, UNIT + i * UNIT_STRIDE + o, n)
                 for k, (o, n) in UNIT_FIELDS.items()}
            if not u['occupied']:
                continue
            print('  unit %2d @0x%04X  race %d job %3d %-12s lv %2d  '
                  'hp %d/%d mp %d/%d  atk %d def %d pow %d res %d  items %s'
                  % (i, UNIT + i * UNIT_STRIDE, u['race'], u['job'],
                     name('jobs', u['job']), u['level'], u['hp'], u['hp_max'], u['mp'],
                     u['mp_max'], u['attack'], u['defence'], u['power'],
                     u['resistance'],
                     ' '.join(str(u['item%d' % n]) for n in range(1, 6)
                              if u['item%d' % n])))
        bag = [(get(d, ITEMS + 4 * i, 2), d[ITEMS + 4 * i + 2],
                d[ITEMS + 4 * i + 3]) for i in range(ITEM_SLOTS)]
        print('  inventory (id x owned/equipped): %s' % ', '.join(
            '%d%s x%d/%d' % (n, ' ' + name('items', n) if data else '',
                                q, e)
            for n, q, e in bag if n))
        cards = hand(d)
        print('  law cards: %s' % (' '.join(str(x) for x in cards if x) or '-'))
        print('  missions done: %s' % (' '.join(
            str(m) for m in range(1, 512)
            if d[FLAGS + (MISSION_DONE_FLAG + m) // 8]
            >> (MISSION_DONE_FLAG + m) % 8 & 1) or '-'))


def check(sav):
    found = newest(sav)
    if not found:
        print('FAIL: no %s header in any sector' % MAGIC.decode())
        return 1
    bad = 0
    for slot, c in sorted(found.items()):
        print('%s slot %d sector %d counter %d: %s' % (
            'FAIL' if c.error else 'ok  ', slot, c.sector, c.counter,
            c.error or 'checksum %08X' % c.crc))
        bad += bool(c.error)
    return 1 if bad else 0


# ---------------------------------------------------------------- holdings
# What the game puts into the clan's hands, as its own routines do it.  `d` is
# a slot's data, or the game's memory from 0x02000000.  A mission item is
# named by its code: item id - 375.

def item_bank(ident):
    """(offset, records) of the bank item `ident` is kept in (080CB210)."""
    if ITEM_SLOTS < ident < ITEM_SLOTS + 1 + EXTRA_SLOTS:
        return EXTRA_ITEMS, EXTRA_SLOTS
    return ITEMS, ITEM_SLOTS


def add_item(d, ident, quantity=1):
    """`quantity` of item `ident` into the bag (080CA900): into its record,
    else the first empty one, up to 99.  Returns 0, what was over 99 (lost),
    or -1 when nothing was added."""
    if not quantity or not ident:
        return -1
    at, count = item_bank(ident)
    records = range(at, at + 4 * count, 4)
    found = next((o for o in records if get(d, o, 2) == ident), None)
    if found is None:
        found = next((o for o in records if not get(d, o, 2)), None)
    if found is None:
        return -1
    put(d, found, 2, ident)
    total = d[found + 2] + quantity & 0xFF
    d[found + 2] = min(total, ITEM_TOP)
    return max(0, total - ITEM_TOP)


def item_count(d, ident):
    """How many of item `ident` the first bank holds (080388C8: the second
    is not looked at)."""
    return next((d[o + 2] for o in range(ITEMS, ITEMS + 4 * ITEM_SLOTS, 4)
                 if get(d, o, 2) == ident), 0)


def mission_items(d):
    """[(code, 1 if held by a mission, that mission)] of the 64 records."""
    return [(d[o], d[o + 1], get(d, o + 2, 2))
            for o in range(MISSION_ITEMS,
                           MISSION_ITEMS + 4 * MISSION_ITEM_SLOTS, 4)]


def add_mission_item(d, code):
    """Into the first record without an item (080384F0); only the item byte
    is written.  False when all 64 are taken."""
    for i, (held, _, _) in enumerate(mission_items(d)):
        if not held:
            d[MISSION_ITEMS + 4 * i] = code & 0xFF
            return True
    return False


def swap_mission_item(d, code, index):
    """`code` into record `index`, returning the item it had (08038524): the
    record's hold by a mission stays."""
    at = MISSION_ITEMS + 4 * index
    old, d[at] = d[at], code & 0xFF
    return old


def reserve_mission_item(d, code, ident):
    """Hold a free record of item `code` for mission `ident` (0805DD0C,
    0805DF94).  Returns the code, 0 when there is none."""
    for i, (held, _, mission_) in enumerate(mission_items(d)):
        if held == code and held and not mission_:
            d[MISSION_ITEMS + 4 * i + 1] |= 1
            put(d, MISSION_ITEMS + 4 * i + 2, 2, ident)
            return code
    return 0


def release_mission_items(d, ident, held, consumed=(0, 0)):
    """Mission `ident` gives back the two codes it holds (080CF118).
    `consumed` are the codes a win takes away: need_item1 and need_item2
    where the mission's flags say so, else 0."""
    taken = [False, False]
    for code in held:
        if not code:
            continue
        for i, (item, _, mission_) in enumerate(mission_items(d)):
            if item != code or mission_ != ident:
                continue
            at = MISSION_ITEMS + 4 * i
            d[at + 1:at + 4] = bytes(3)
            for n in range(2):
                if consumed[n] == d[at] and not taken[n]:
                    d[at:at + 4] = bytes(4)
                    taken[n] = True
            break


def hand(d):
    """The 20 law cards in hand, 0 for none."""
    return [get(d, CARDS + 2 * i, 2) for i in range(CARD_COUNT)]


def add_card(d, card):
    """Into the first empty place of the hand (08038628); False when full."""
    cards = hand(d)
    if 0 not in cards:
        return False
    put(d, CARDS + 2 * cards.index(0), 2, card)
    return True


def swap_card(d, card, index):
    """`card` into place `index`, returning what was there (0803865C)."""
    old = get(d, CARDS + 2 * index, 2)
    put(d, CARDS + 2 * index, 2, card)
    return old


def sort_cards(d):
    """The hand closed up and put in order of card ids (080CB27C)."""
    cards = sorted(c for c in hand(d) if c)
    for i, card in enumerate(cards + [0] * (CARD_COUNT - len(cards))):
        put(d, CARDS + 2 * i, 2, card)


def marker(d, index):
    """{field: value} of marker record `index`; figure 0 is a free one."""
    value = get(d, MARKERS + MARKER_REC * index, MARKER_REC)
    return {name: value >> bit & (1 << bits) - 1
            for name, (bit, bits) in MARKER_FIELDS.items()}


def put_marker(d, index, fields):
    """Write marker record `index`; what `fields` lacks is 0."""
    value = 0
    for name, (bit, bits) in MARKER_FIELDS.items():
        value |= (fields.get(name, 0) & (1 << bits) - 1) << bit
    put(d, MARKERS + MARKER_REC * index, MARKER_REC, value)


def pair(text):
    key, _, value = text.partition('=')
    return key, value


def set_flag(d, n, on):
    if not 0 <= n < FLAG_COUNT:
        raise SystemExit('flags are 0..%d' % (FLAG_COUNT - 1))
    bit = 1 << (n & 7)
    d[FLAGS + n // 8] = d[FLAGS + n // 8] & ~bit | (bit if on else 0)


def set_variable(d, n, value):
    if not 0 <= n < VARIABLE_COUNT or not 0 <= value <= 0xFF:
        raise SystemExit('variables are 0..%d, values 0..255'
                         % (VARIABLE_COUNT - 1))
    d[VARIABLES + n] = value


def mission(data, ident):
    """{column: number} of mission `ident` in stats/missions.tsv."""
    row = next((r for r in data.rows('stats/missions.tsv')
                if int(r['id']) == ident), None)
    if row is None:
        raise SystemExit('stats/missions.tsv has no mission %d' % ident)
    return {k: int(v, 0) for k, v in row.items() if k != 'name' and v}


def finish_mission(d, data, ident):
    """The done flag and, with `data` (a workspace or assets folder's Files),
    the two effects of winning and the clan experience of the mission."""
    if not 1 <= ident < MISSION_COUNT:
        raise SystemExit('missions are 1..%d' % (MISSION_COUNT - 1))
    set_flag(d, MISSION_DONE_FLAG + ident, True)
    if data is None:
        return
    found = mission(data, ident)
    for k in ('win1', 'win2'):
        target, op = found[k + '_target'], found[k + '_op']
        amount = found[k + '_amount']
        if not target or not op:
            continue
        if target < FLAG_COUNT:
            set_flag(d, target, op != 2)
            continue
        n = target - FLAG_COUNT
        now = d[VARIABLES + n]
        new = {1: now + amount, 2: now - amount, 3: amount & 0xFF}[op]
        set_variable(d, n, min(255, max(0, new)))
    train_clan(d, data, found)


def train_clan(d, data, found):
    """Add the clan experience of the mission `found`, if the story has come
    to where the game gives it."""
    from ffta.scene import clan
    gate = clan.numbers(data)['flag_clan_experience']
    if not d[FLAGS + gate // 8] >> (gate % 8) & 1:
        return
    levels = {int(r['id']): bytes(int(r[s], 0) for s in SKILLS)
              for r in data.rows('stats/clan_levels.tsv')}
    pairs = [(d[CLAN_LEVEL + 2 * i], d[CLAN_LEVEL + 2 * i + 1])
             for i in range(9)]
    gains = bytes(found['exp_' + s] for s in ('clan',) + SKILLS)
    pairs = clan.reward(pairs, gains, levels.__getitem__)
    for i, pair in enumerate(pairs):
        d[CLAN_LEVEL + 2 * i:CLAN_LEVEL + 2 * i + 2] = bytes(pair)


def story_chain(data, ident):
    """The missions that must be finished before `ident` is offered, in the
    order to finish them, and the other flags and variables they ask for."""
    order, flags, variables, seen = [], {}, {}, {ident}

    def visit(n):
        found = mission(data, n)
        for k in (1, 2, 3):
            target = found['cond%d_flag' % k]
            value = found['cond%d_value' % k]
            before = target - MISSION_DONE_FLAG
            if not target:
                continue
            if target >= FLAG_COUNT:
                n_ = target - FLAG_COUNT
                variables[n_] = max(value, variables.get(n_, 0))
            elif value and 0 < before < MISSION_COUNT:
                if before not in seen:
                    seen.add(before)
                    visit(before)
                    order.append(before)
            else:
                flags[target] = value

    visit(ident)
    return order, flags, variables


def location_of(data, ident):
    """The place whose pub and menu a mission needs on the map; 0 = none."""
    entry = mission(data, ident)['encounter_entry']
    if not entry:
        return 0
    return next(int(r['location'], 0) for r in
                data.rows('battles/entries.tsv', ('index',))
                if int(r['index']) == entry)


def progress(d, args):
    data = datafiles.of(args.data) if args.data else None
    if args.story is not None:
        if data is None or not 1 <= args.story < MISSION_COUNT:
            raise SystemExit('--story MISSION needs --data; missions are 1..%d'
                             % (MISSION_COUNT - 1))
        order, flags, variables = story_chain(data, args.story)
        for ident in order:
            finish_mission(d, data, ident)
        for n, value in flags.items():
            set_flag(d, n, value)
        for n, value in variables.items():
            set_variable(d, n, max(d[VARIABLES + n], value))
        need = location_of(data, args.story)
        if need:
            print('mission %d is offered once location %d is on the map '
                  '(--place %d=SLOT)' % (args.story, need, need))
    for ident in args.done:
        finish_mission(d, data, ident)
    for spec in args.flag:
        n, on = (int(x, 0) for x in pair(spec))
        set_flag(d, n, on)
    for spec in args.var:
        set_variable(d, *(int(x, 0) for x in pair(spec)))
    for spec in args.place:
        loc, slot = (int(x, 0) for x in pair(spec))
        if not 1 <= loc <= PLACE_COUNT or not 1 <= slot <= SLOTS:
            raise SystemExit('--place: locations and slots are 1..30')
        for other in range(PLACE_COUNT):
            a = PLACES + PLACE_REC * other
            if other != loc - 1 and d[a + 1] & 1 and d[a + 3] == slot:
                raise SystemExit('--place: slot %d holds location %d'
                                 % (slot, other + 1))
        a = PLACES + PLACE_REC * (loc - 1)
        d[a + 1] |= 1
        d[a + 3] = slot
    if args.here is not None:
        if not 1 <= args.here <= SLOTS:
            raise SystemExit('--here: slots are 1..30')
        d[SLOT_NOW] = d[SLOT_DRAWN] = args.here
    if args.date:
        month, _, day = args.date.partition('/')
        if not (month.isdigit() and day.isdigit() and 1 <= int(month) <= 5
                and 1 <= int(day) <= 20):
            raise SystemExit('--date is MONTH/DAY: 1..5 / 1..20')
        d[MONTH], d[DAY] = int(month), int(day)


def edit_unit(d, args):
    """--unit and --ability.  What the unit carries, has learnt and has set
    goes through the game's own rules (ffta/scene/clan.py), with --data."""
    from ffta.scene import assetdata, clan   # they import this module
    rules = None
    # what the unit is and carries, then what it has learnt, then what it sets
    set_last = lambda spec: pair(spec)[0].partition('.')[2] in \
        clan.SELECTED_SLOTS
    edits = [(spec, False) for spec in args.unit if not set_last(spec)]
    edits += [(spec, True) for spec in args.ability]
    edits += [(spec, False) for spec in args.unit if set_last(spec)]
    for spec, ability in edits:
        key, value = pair(spec)
        index, _, field = key.partition('.')
        if not index.isdigit() or int(index) >= UNIT_COUNT:
            raise SystemExit('%s: units are 0..%d' % (spec, UNIT_COUNT - 1))
        at = UNIT + int(index) * UNIT_STRIDE
        unit = bytearray(d[at:at + UNIT_STRIDE])
        ruled = (ability or field in clan.SELECTED_SLOTS
                 or field in ITEM_FIELDS)
        if not ruled:
            if field not in UNIT_FIELDS:
                raise SystemExit('--unit %s: fields are %s'
                                 % (spec, ', '.join(UNIT_FIELDS)))
            off, size = UNIT_FIELDS[field]
            value = int(value, 0)
            low, high = UNIT_LIMITS.get(field, (0, (1 << 8 * size) - 1))
            if not low <= value <= high:
                raise SystemExit('%s: %s is %d..%d' % (spec, field, low, high))
            put(d, at + off, size, value)
            continue
        if not args.data:
            raise SystemExit('%s needs --data: what a unit can carry and learn '
                             'is the game\'s' % spec)
        if rules is None:
            rules = clan.tables(assetdata.AssetData(args.data))
        if not unit[4]:
            raise SystemExit('%s: record %s holds no unit' % (spec, index))
        record = clan.read_record(unit, rules)
        job = unit[7]
        try:
            if ability:
                set_ability(record, rules, int(field, 0), value, job)
            elif field in clan.SELECTED_SLOTS:
                entry = int(value, 0)
                if entry:
                    kind = rules.entry(record['race'], entry)[0]
                    if kind != clan.SELECTED_SLOTS[field]:
                        raise ValueError('entry %d is not a %s ability'
                                         % (entry, field))
                    if not clan.usable(record, rules, entry):
                        raise ValueError('the unit does not have entry %d'
                                         % entry)
                record[field] = entry
            else:
                set_item(d, record, rules, unit, ITEM_FIELDS.index(field),
                         int(value, 0), job)
        except ValueError as e:
            raise SystemExit('%s: %s' % (spec, e))
        clan.write_record(unit, record)
        d[at:at + UNIT_STRIDE] = unit


def set_ability(record, rules, entry, value, job):
    """AP (in game points, a multiple of 10) of learn-list entry `entry`, or
    'mastered', as the result of a mission stores it (0x08049064)."""
    from ffta.scene import clan
    if not 1 <= entry < rules.count(record['race']):
        raise ValueError('abilities of this unit are 1..%d'
                         % (rules.count(record['race']) - 1))
    need = rules.entry(record['race'], entry)[1]
    if value == 'mastered':
        steps = need
    else:
        points = int(value, 0)
        if points % 10 or not 0 <= points <= need * 10:
            raise ValueError('AP is 0..%d in tens, or mastered' % (need * 10))
        steps = points // 10
    old = record['abilities'].get(entry, 0)
    if steps >= need:
        record['abilities'][entry] = clan.TAUGHT | steps
        clan._twin(record, rules, entry)
        return
    record['abilities'][entry] = old & clan.TAUGHT | steps
    clan._twin(record, rules, entry)
    clan.forget(record, rules, entry, job)


def set_item(d, record, rules, unit, place, item, job):
    """Item `item` into one of the five places, with the bag's counts as the
    game keeps them (func_080CAF78, func_080CAB24)."""
    from ffta.scene import clan
    old = record['items'][place]
    if item == old:
        return
    if item and item not in rules.items:
        raise ValueError('there is no item %d' % item)
    bag = {get(d, ITEMS + 4 * i, 2): ITEMS + 4 * i for i in range(ITEM_SLOTS)}
    no_bag = rules.numbers['flag_no_bag']
    counted = not (get(unit, 0x28, 2) & (clan.ENEMY | clan.GUEST)
                   or d[FLAGS + no_bag // 8] >> no_bag % 8 & 1)
    if counted and item:
        at = bag.get(item)
        if at is None or d[at + 2] <= d[at + 3]:
            raise ValueError('the bag holds no spare item %d (--item %d=N)'
                             % (item, item))
        d[at + 3] += 1
    if counted and old in bag and d[bag[old] + 3]:
        d[bag[old] + 3] -= 1
    clan.equip(record, rules, job, place, item)


def edit(sav, args):
    found = newest(sav)
    c = found.get(args.slot)
    if c is None or c.error:
        raise SystemExit('slot %d: %s' % (args.slot,
                                          c.error if c else 'empty'))
    d = c.data
    if args.money is not None:
        put(d, MONEY, 4, args.money)
    for spec in args.item:
        ident, qty = (int(x, 0) for x in pair(spec))
        slots = [ITEMS + 4 * i for i in range(ITEM_SLOTS)]
        at = next((o for o in slots if get(d, o, 2) == ident), None)
        if at is None:
            at = next((o for o in slots if not get(d, o, 2)), None)
        if at is None:
            raise SystemExit('inventory is full')
        put(d, at, 2, ident)
        put(d, at + 2, 1, qty)
    edit_unit(d, args)
    for spec in args.card:
        index, ident = (int(x, 0) for x in pair(spec))
        if not 0 <= index < CARD_COUNT:
            raise SystemExit('card slot is 0..%d' % (CARD_COUNT - 1))
        put(d, CARDS + 2 * index, 2, ident)
    for spec in args.poke:
        off, value = pair(spec)
        off, value = int(off, 0), bytes.fromhex(value)
        if not 0x17 <= off <= SLOT_SIZE[args.slot] - len(value):
            raise SystemExit('--poke %s: outside the checksummed data' % spec)
        d[off:off + len(value)] = value
    progress(d, args)
    return rebuild(sav, c, d)


# ---------------------------------------------------------------- newgame

# Assembled Thumb for 0x08FFF800 (our code). In order: run the displaced first
# call of 0x08000460; unless KEYINPUT reads L+R+Select, return to 0x08000468;
# else call the save routine 0x0813B0D4(0, 0x02000000), disable interrupts,
# set mode 3 with an identity BG2, pack flash 0x0E000000..0x0E00FFFF into
# 15-bit pixels at 0x06000000, zero the rest, and spin.
HOOK = bytes.fromhex(
    '80b56f46254b00f048f825480088254948400840244988423dd100202349244b'
    '00f03bf82349002008802349234808800020488088814c228852502288525422'
    '88521f49012000020880c8800020488088808860c8601b4c1b4d1c4e1c4f0022'
    '00230f2b07daac420cd220780134984002430833f5e71748104030800236d20b'
    '0f3beee7328002360022be4202d232800236fae7fee7104b1847184795110008'
    '30010004ff0300000403000000000002d5b01308080200040000000403040000'
    '200000040000000e0000010e00000006002c0106ff7f000069040008')
HOOK_AT = 0x08FFF800
SITE, SITE_WAS = 0x08000460, bytes.fromhex('80b56f4600f096fe')
TRIGGER = 0x0FB                                  # L+R+Select, active low


def dumper(rom):
    """A copy of the ROM image that saves and shows its flash on L+R+Select."""
    out = bytearray(rom)
    at = HOOK_AT - 0x08000000
    site = SITE - 0x08000000
    if out[site:site + 8] != SITE_WAS:
        raise SystemExit('not the US ROM this was written for')
    if out[at:at + len(HOOK)] != b'\xff' * len(HOOK):
        raise SystemExit('the space at 0x%08X is already used' % HOOK_AT)
    out[at:at + len(HOOK)] = HOOK
    # ldr r3, [pc, #0]; bx r3; .word hook|1
    out[site:site + 8] = bytes.fromhex('004b1847') + struct.pack('<I',
                                                                HOOK_AT | 1)
    return bytes(out)


def decode_frame(ppm):
    """The dumper's screen (a 240x160 PPM) back into 64 KiB of flash."""
    pixels = ppm[-240 * 160 * 3:]
    acc = held = 0
    out = bytearray()
    for i in range(0, len(pixels), 3):
        r, g, b = (x >> 3 for x in pixels[i:i + 3])
        acc |= (r | g << 5 | b << 10) << held
        held += 15
        while held >= 8:
            out.append(acc & 255)
            acc >>= 8
            held -= 8
    return bytes(out[:SIZE])


def newgame(rom, recomp, frame):
    with tempfile.TemporaryDirectory() as tmp:
        paths = [os.path.join(tmp, n) for n in
                 ('d.gba', 'blank.sav', 'keys.txt', 'f.ppm')]
        gba, blank, keys, ppm = paths
        with open(gba, 'wb') as f:
            f.write(dumper(rom))
        with open(blank, 'wb') as f:
            f.write(b'\xff' * SIZE)
        with open(keys, 'w', newline='\n') as f:
            f.write('gba-input v1\n%d %03x\n%d 3ff\n'
                    % (frame, TRIGGER, frame + 10))
        run = subprocess.run(
            [*command(recomp), 'frames', gba, '--frames', str(frame + 400), '--input',
             keys, '--sav', blank, '--out', ppm],
            capture_output=True, text=True, timeout=900)
        if run.returncode or not os.path.exists(ppm):
            raise SystemExit('recomp failed: %s' % (run.stdout + run.stderr))
        with open(ppm, 'rb') as f:
            return decode_frame(f.read())


def write_new(path, blob, sources):
    for source in sources:
        if os.path.exists(path) and os.path.samefile(path, source):
            raise SystemExit('refusing to overwrite %s' % source)
    with open(path, 'wb') as f:
        f.write(blob)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('check').add_argument('sav')
    p = sub.add_parser('info')
    p.add_argument('sav')
    p.add_argument('--data')
    p = sub.add_parser('set')
    p.add_argument('sav')
    p.add_argument('out')
    p.add_argument('--slot', type=int, default=0, choices=(0, 1, 2))
    p.add_argument('--money', type=int)
    for name in ('--unit', '--ability', '--item', '--card', '--poke', '--flag', '--var',
                 '--place'):
        p.add_argument(name, action='append', default=[])
    p.add_argument('--done', action='append', default=[], type=int)
    p.add_argument('--story', type=int)
    p.add_argument('--here', type=int)
    p.add_argument('--date')
    p.add_argument('--data')
    p = sub.add_parser('newgame')
    p.add_argument('rom')
    p.add_argument('out')
    p.add_argument('--recomp', required=True)
    p.add_argument('--frame', type=int, default=3000)
    args = ap.parse_args(argv)

    if args.cmd == 'newgame':
        with open(args.rom, 'rb') as f:
            blob = newgame(f.read(), args.recomp, args.frame)
        if check(blob):
            raise SystemExit('the frame did not decode to a valid save')
        write_new(args.out, blob, [args.rom])
        print('-> %s' % args.out)
        return 0
    with open(args.sav, 'rb') as f:
        sav = f.read()
    if args.cmd == 'check':
        return check(sav)
    if args.cmd == 'info':
        info(sav, datafiles.of(args.data) if args.data else None)
        return check(sav)
    write_new(args.out, edit(sav, args), [args.sav])
    print('-> %s' % args.out)
    return check(edit(sav, args))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
