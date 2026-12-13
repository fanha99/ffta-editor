#!/usr/bin/env python3
"""FFTA items and weapons: the table at 0x0851D180, with checks on the reading.

    python tools/items.py <rom> [outdir]     # read-only; writes assets/items/

376 records of 0x20 bytes; record 0 is empty.  FIELDS below is the layout.

    +0x00 u16  name (index into the 'units' strings; item id + 123)
    +0x02 u16  description: global message id, item id + 706
    +0x04 u16  buy price
    +0x06 u16  sell price; also the floor of a discounted buy price
    +0x08 u8   item type, 1..30 (jobs.ITEM_TYPES, 30 = consumable)
    +0x09 u8   element, 0 none
    +0x0A u8   weapon range
    +0x0B u8   slot (SLOTS)
    +0x0C u8   flags (FLAGS)
    +0x0D u8   battle weapon palette
    +0x0E u16  battle weapon graphic, 0 on everything that is not a weapon
    +0x10 s8x4 attack, defence, magic power, resistance
    +0x14 s8x4 speed, evade, move, jump
    +0x18 u8   "unidentified" class: 'Sword?' ...; also picks a mystery price
    +0x19 u8   zero in every record
    +0x1A u8x3 properties while equipped (property_name)
    +0x1D u8   ability-grant record (0x08520080)
    +0x1E u8x2 zero in every record

Where each fact comes from
--------------------------
Code, read from the ROM (names of functions as in fftadecomp, which is
unlicensed: facts only, no code taken):

    func_080CA7A4  field getter; +0x10..+0x17 are sign-extended.  It adds a
                   save counter to one stat of items 51, 148, 286 and 302.
    func_080CBC14  price; flag bit 3 = the clan discount applies
    func_080CBDC0  shop stock: flag bit 4, 5 or 6 by progress rank (rank from
                   func_080CC8B4: u16 at 0x02001F6C <= 9, <= 19, more)
    func_080D2114  random pick among (this rank's bit | bit 7)
    func_080CABA8  equip rules; support 7 (Doublehand) + flag bit 1 = both hands
    func_080CB5A8  hair ornaments and items 287, 311, 316 are for race 4 only
    func_0812E1A8  reach of the plain attack, BY TYPE (see reach())
    func_0812EED0  the range byte (1 bare-handed)
    func_0812F8A4  a weapon's element
    func_0812F914  element affinity codes 1..40
    func_0812CB64  status immunity codes 41..59
    func_080CCF44  a grant entry with job 0xFF sets the unit's movement type
    func_08019A50  splits a description id into bank and index
    func_080CB980  icon: graphics at 0x083C83FC indexed by ITEM ID, palette in
                   the high nibble of 0x083C7FE8 + 2 * id.  Not in the record.

Plain attack reach (func_0812E1A8).  dh is the height difference; which end
it is measured from was not traced.
    spear               1 tile with dh -4..3, or 2 in a straight line with
                        limits that tighten as the middle tile rises
    bow, greatbow, gun  any tile within the range byte, no height test here
    everything else     1 tile with dh -3..2; the range byte is not read
func_0812EE98 gives bare hands type 17 (knuckles), and treats a unit with bit 2
of its field 0x28 as holding a gun (range 4).

+0x10..+0x13 are loaded signed and then clamped as unsigned to 255, so a value
of 128 or more reads as 255.

Not found: a reader for flag bits 0 and 2; any per-weapon hit rate or on-hit
status (the status codes are immunities).

The descriptions (the 376-message bank at 0x084D276C) state type, hands,
element, range and every property in words.  They are a second source that does
not pass through the record, so they carry most of the checks.
"""
import collections
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from abilities import (GRANT_COUNT, ITEM, ITEM_COUNT, ITEM_STRIDE, UI_NAMES,
                       UNIT_NAMES, names_of, read_grants, read_race_lists)
from jobs import ITEM_TYPES, read_jobs
from messages import read_bank

B = 0x08000000
OUT = 'assets/items'
DESC_LITERAL = 0x0836D6CC       # holds the address of the description bank
DESC_FIRST = 707                # global message id of item 1's description
UNIDENT, UNIDENT_COUNT = 0x08528968, 31   # {u8, u8 text, u16 price/200}
UNIDENT_UI = 686                # 'ui' string of class n is 686 + n
WOMEN_LITERAL = 0x080CB628      # in func_080CB5A8

# (name, offset, struct format).  Covers all 0x20 bytes, so a writer can pack
# a record from a decoded one.
FIELDS = [
    ('name_id', 0x00, '<H'), ('description_id', 0x02, '<H'),
    ('buy_price', 0x04, '<H'), ('sell_price', 0x06, '<H'),
    ('type', 0x08, '<B'), ('element', 0x09, '<B'), ('range', 0x0A, '<B'),
    ('slot', 0x0B, '<B'), ('flags', 0x0C, '<B'),
    ('gfx_palette', 0x0D, '<B'), ('gfx', 0x0E, '<H'),
    ('attack', 0x10, '<b'), ('defence', 0x11, '<b'), ('magic', 0x12, '<b'),
    ('resistance', 0x13, '<b'), ('speed', 0x14, '<b'), ('evade', 0x15, '<b'),
    ('move', 0x16, '<b'), ('jump', 0x17, '<b'),
    ('unidentified_class', 0x18, '<B'), ('byte_19', 0x19, '<B'),
    ('property_1', 0x1A, '<B'), ('property_2', 0x1B, '<B'),
    ('property_3', 0x1C, '<B'), ('grant', 0x1D, '<B'),
    ('byte_1E', 0x1E, '<B'), ('byte_1F', 0x1F, '<B'),
]

ELEMENTS = [None, 'fire', 'wind', 'earth', 'water', 'ice', 'lightning', 'holy',
            'dark']
SLOTS = {0: 'none', 1: 'one hand', 2: 'two hands', 3: 'head', 4: 'body',
         5: 'feet', 6: 'arms', 7: 'accessory'}
# bits 0 and 2 have no reader; their membership is checked, their use is not
FLAGS = {0: 'bit0 (no reader found)', 1: 'doublehand_takes_both',
         2: 'bit2 (no reader found)', 3: 'discountable', 4: 'shop_rank_0',
         5: 'shop_rank_1', 6: 'shop_rank_2', 7: 'random_pool_any_rank'}
# property codes (+0x1A..+0x1C)
AFFINITY = ['absorb', 'null', 'half', 'weak', 'enhance']   # 1 + 5*(elem-1) + k
STATUS = ['frog', 'stop', 'slow', 'charm', 'immobilize', 'disable', 'berserk',
          'blind', 'confuse', 'doom', 'sleep', 'petrify', 'ko', 'silence',
          'poison']                                        # codes 41..55
GROUPS = {56: ['all'],
          57: ['ko', 'petrify', 'confuse', 'berserk', 'stop', 'charm',
               'sleep'],
          58: ['zombie', 'blind', 'silence', 'frog', 'poison', 'slow',
               'immobilize', 'disable', 'doom'],
          59: ['petrify', 'frog', 'confuse', 'poison', 'blind', 'silence']}
SPECIALS = {60: 'better_steal', 61: 'drain_hp', 62: 'remove_doom',
            63: 'heal_target', 64: 'auto_raise', 65: 'auto_reflect'}
WEAPON_TYPES = range(1, 20)
# types whose graphic ids are interchangeable
GFX_FAMILY = {t: f for f, ts in enumerate(
    [(1, 2, 3, 4), (5, 6), (7,), (8,), (9,), (10, 11), (12,), (13, 14), (15,),
     (16,), (17,), (18,), (19,)]) for t in ts}
# func_080CCF44: a grant entry with this job sets the movement type
MOVEMENT_GRANT_JOB = 0xFF


def decode_record(raw):
    return {n: struct.unpack_from(f, raw, o)[0] for n, o, f in FIELDS}


def read_records(rom, base=ITEM):
    return [decode_record(rom[base - B + i * ITEM_STRIDE:][:ITEM_STRIDE])
            for i in range(ITEM_COUNT)]


def property_name(code):
    if 1 <= code <= 40:
        return '%s_%s' % (AFFINITY[(code - 1) % 5], ELEMENTS[(code + 4) // 5])
    if 41 <= code <= 55:
        return 'null_' + STATUS[code - 41]
    if code in GROUPS:
        return 'null_' + '+'.join(GROUPS[code])
    return SPECIALS.get(code, 'unknown_%d' % code if code else None)


def reach(rec):
    """What func_0812E1A8 does with the plain attack.  Hard-coded by type."""
    t = rec['type']
    if t not in WEAPON_TYPES:
        return None
    if t == 0x0F:
        return 'adjacent, or exactly 2 in a straight line (range byte unread)'
    if t in (0x0D, 0x0E, 0x13):
        return 'any tile within %d steps' % rec['range']
    return 'adjacent (range byte unread)'


# --------------------------------------------------------------- descriptions

def read_descriptions(rom):
    """{item id: description text}, located through the engine's own literal."""
    base = struct.unpack_from('<I', rom, DESC_LITERAL - B)[0]
    _, msgs = read_bank(rom, base)
    out = {}
    for item in range(1, ITEM_COUNT):
        m = msgs[item - 1]
        m = msgs[m['duplicate_of']] if 'duplicate_of' in m else m
        out[item] = m.get('text', '')
    return out


CLASS_WORDS = ['Sword', 'Blade', 'Saber', 'Knightsword', 'Greatsword',
               'Broadsword', 'Knife', 'Rapier', 'Katana', 'Staff', 'Rod',
               'Mace', 'Bow', 'Greatbow', 'Spear', 'Instrument', 'Knuckles',
               'Soul', 'Gun', 'Shield', 'Helmet', 'Ribbon', 'Hat', 'Armor',
               'Clothing', 'Robe', 'Shoes', 'Armlets', 'Accessory']
CLASS_LINE = re.compile(r'^(?:(Fire|Wind|Earth|Water|Ice|Lightning|Holy|Dark) )?'
                        r'(%s)(?:/(\d)-hand|(?= *(?:$|\(|/)))'
                        % '|'.join(CLASS_WORDS))


def parse_description(text):
    """Type, element, hands, range and properties as the game words them."""
    plain = re.sub(r'/\s+', '/', text.replace('@a@c', ''))
    lines = [s for s in re.split(r'\n|@p@c', plain) if s]
    out = {'type': None, 'element': None, 'hands': None, 'range': None,
           'tags': set(), 'women': 'omen' in plain}
    for line in lines:
        # one message has a stray control in place of "Dark Knight"
        m = CLASS_LINE.match(line.replace('@rsword', 'Knightsword'))
        if m and out['type'] is None:
            out['type'] = CLASS_WORDS.index(m.group(2)) + 1
            out['element'] = (ELEMENTS.index(m.group(1).lower())
                              if m.group(1) else 0)
            out['hands'] = int(m.group(3)) if m.group(3) else None
            out['raw_class'] = line
    m = re.search(r'(\d)-panel', plain)
    if m:
        out['range'] = int(m.group(1))
    words = {'confusion': 'confuse', 'disarm': 'disable'}
    for kind, what in re.findall(r'\[(absb|null|half|enhn)\]([A-Za-z/ ]+)',
                                 plain):
        kind = {'absb': 'absorb', 'enhn': 'enhance'}.get(kind, kind)
        for w in what.strip().split('/'):
            w = w.strip().lower()
            if w.startswith('all status'):
                w = 'all'
            # "[null]Dark" is element 8 or Blind; the check resolves it
            out['tags'].add((kind, words.get(w, w)))
    for w in re.findall(r'\(weak:(\w+)\)', plain):
        out['tags'].add(('weak', w.lower()))
    for pattern, tag in (('Drains target|Absorbs HP', 'drain_hp'),
                         ('Heals target', 'heal_target'),
                         ('Removes .{0,4}doom', 'remove_doom'),
                         ('chance to steal', 'better_steal'),
                         ('Auto-Raise', 'auto_raise'),
                         ('Auto-Reflect', 'auto_reflect')):
        if re.search(pattern, plain):
            out['tags'].add(('special', tag))
    return out


def record_tags(rec):
    tags = set()
    for n in (1, 2, 3):
        c = rec['property_%d' % n]
        if 1 <= c <= 40:
            tags.add((AFFINITY[(c - 1) % 5], ELEMENTS[(c + 4) // 5]))
        elif 41 <= c <= 55:
            tags.add(('null', STATUS[c - 41]))
        elif c in GROUPS:
            tags.update(('null', w) for w in GROUPS[c])
        elif c in SPECIALS:
            tags.add(('special', SPECIALS[c]))
        elif c:
            tags.add(('unknown', c))
    return tags


# --------------------------------------------------------------------- checks

def description_checks(recs, desc):
    """[(label, passed, of, failing ids)] against the description text."""
    parsed = {i: parse_description(desc[i]) for i in desc}

    def row(label, ids, test):
        bad = [i for i in ids if not test(recs[i], parsed[i])]
        return (label, len(ids) - len(bad), len(ids), bad)

    gear = [i for i in parsed if parsed[i]['type']]
    consumable = [i for i in parsed if not parsed[i]['type']]
    handed = [i for i in gear if parsed[i]['hands']]
    ranged = [i for i in gear if parsed[i]['range']]
    worded = [i for i in parsed if parsed[i]['tags']]

    def same_tags(r, p):
        have = record_tags(r)
        want = {('null', 'blind') if t == ('null', 'dark') and t not in have
                else t for t in p['tags']}
        return have == want

    return [
        row('type byte is the class the description names', gear,
            lambda r, p: r['type'] == p['type']),
        row('no class line <=> consumable (type 30)', sorted(parsed),
            lambda r, p: (p['type'] is None) == (r['type'] == 30)),
        row('element byte is the element in the class line', gear,
            lambda r, p: r['element'] == p['element']),
        row('slot byte is the "N-hand" of the description', handed,
            lambda r, p: r['slot'] == p['hands']),
        row('range byte is the "N-panel" of the description', ranged,
            lambda r, p: r['range'] == p['range']),
        row('properties == every tag the description lists', worded,
            same_tags),
        row('a property byte is set => the text says so',
            sorted(set(parsed) - set(consumable)),
            lambda r, p: bool(record_tags(r)) == bool(p['tags'])),
    ]


def table_checks(rom, recs, ui):
    """[(label, passed, of, failing ids)] on the table's own consistency."""
    ids = range(1, ITEM_COUNT)

    def row(label, members, test):
        members = list(members)
        bad = [i for i in members if not test(i, recs[i])]
        return (label, len(members) - len(bad), len(members), bad)

    weapon = [i for i in ids if recs[i]['type'] in WEAPON_TYPES]
    slot_of = collections.defaultdict(collections.Counter)
    ident = collections.defaultdict(collections.Counter)
    family = collections.defaultdict(collections.Counter)
    for i in ids:
        r = recs[i]
        slot_of[r['type']][r['slot']] += 1
        if r['unidentified_class'] not in (0, 30):
            ident[r['type']][r['unidentified_class']] += 1
        if r['gfx']:
            family[r['gfx']][GFX_FAMILY.get(r['type'])] += 1
    top = lambda c: c.most_common(1)[0][0] if c else None

    def price(i, r):
        cls = r['unidentified_class']
        if not cls:
            return True
        if cls >= UNIDENT_COUNT:
            return False
        text = rom[UNIDENT - B + 4 * cls + 1]
        return text == cls - 1 and ui[UNIDENT_UI + cls].endswith('?')

    def flag(bit):
        return {i for i in ids if recs[i]['flags'] >> bit & 1}

    def set_row(label, got, want):
        return (label, len(got & want), len(got | want), sorted(got ^ want))

    mythril = {i for i in weapon if recs[i]['unidentified_class'] == 30}
    def repacks(i, r):
        out = bytearray(ITEM_STRIDE)
        for n, o, f in FIELDS:
            struct.pack_into(f, out, o, r[n])
        return out == rom[ITEM - B + i * ITEM_STRIDE:][:ITEM_STRIDE]

    return [
        row('FIELDS repacks every record byte for byte', ids, repacks),
        row('name id is item id + 123', ids,
            lambda i, r: r['name_id'] == i + 123),
        row('description id is item id + 706', ids,
            lambda i, r: r['description_id'] == i + DESC_FIRST - 1),
        row('bytes 0x0F(gfx high), 0x19, 0x1E, 0x1F are zero', ids,
            lambda i, r: r['gfx'] < 256 and not (r['byte_19'] | r['byte_1E']
                                                 | r['byte_1F'])),
        row('slot is a function of type', ids,
            lambda i, r: r['slot'] == top(slot_of[r['type']])),
        row('has a graphic <=> is a weapon', ids,
            lambda i, r: bool(r['gfx']) == (r['type'] in WEAPON_TYPES)),
        row('a graphic id stays in one weapon family', weapon,
            lambda i, r: GFX_FAMILY[r['type']] == top(family[r['gfx']])),
        row('weapons have attack > 0', weapon,
            lambda i, r: r['attack'] > 0),
        row('helmets, armour, clothing, robes have defence > 0',
            (i for i in ids if recs[i]['type'] in (21, 23, 24, 25, 26)),
            lambda i, r: r['defence'] > 0),
        row('shields have evade > 0',
            (i for i in ids if recs[i]['type'] == 20),
            lambda i, r: r['evade'] > 0),
        row('shop stock only widens with rank (bits 4..6)', ids,
            lambda i, r: (r['flags'] >> 4 & 7) in (0, 4, 6, 7)),
        row('shop items sell for half the buy price',
            (i for i in ids if recs[i]['flags'] & 0x70),
            lambda i, r: r['buy_price'] and
            r['sell_price'] == r['buy_price'] // 2),
        row('discountable items are shop items', sorted(flag(3)),
            lambda i, r: r['flags'] & 0x70),
        set_row('flag bit 0 == one-hand blades, knives, staves, maces',
                flag(0), {i for i in ids if recs[i]['type'] in
                          (1, 2, 3, 4, 7, 8, 9, 10, 11, 12)}),
        set_row('flag bit 2 == great- and broadswords', flag(2),
                {i for i in ids if recs[i]['type'] in (5, 6)}),
        set_row('flag bit 7 (not consumables) == mythril weapons',
                {i for i in flag(7) if recs[i]['type'] != 30}, mythril),
        row('unidentified class is one per type (mythril apart)',
            (i for i in ids if recs[i]['unidentified_class'] not in (0, 30)),
            lambda i, r: r['unidentified_class'] == top(ident[r['type']])),
        row('unidentified record i holds text i-1, ui name ends in ?', ids,
            price),
    ]


def code_checks(rom, recs, desc, grants):
    """Constants the code hard-codes, against what the text says."""
    ids = range(1, ITEM_COUNT)
    # func_080CB5A8 loads 0x137, then adds 5 and subtracts 0x1D from that
    lit = struct.unpack_from('<I', rom, WOMEN_LITERAL - B)[0]
    women_code = {lit, lit + 5, lit + 5 - 0x1D} | \
        {i for i in ids if recs[i]['type'] == 0x16}
    women_text = {i for i in ids if parse_description(desc[i])['women']}
    moves = {g['item'] for g in grants
             if any(t['job'] == MOVEMENT_GRANT_JOB for t in g['teaches'])}
    move_text = {i for i in ids if re.search(
        r'walk on water|Walk to any height|fly anywhere', desc[i])}
    return [
        ('race-4-only items in code == items described as women\'s',
         len(women_code & women_text), len(women_code | women_text),
         sorted(women_code ^ women_text)),
        ('grant job 0xFF == boots that change movement', len(moves & move_text),
         len(moves | move_text), sorted(moves ^ move_text)),
        ('grant byte indexes inside the grant table',
         sum(recs[i]['grant'] < GRANT_COUNT for i in ids), len(ids),
         [i for i in ids if recs[i]['grant'] >= GRANT_COUNT]),
    ]


# Known disagreements between the record and the text, by check label.  A new
# one, or one of these going away, fails the run.
EXPECTED = {
    # item 41's message has a control code where "Dark Knight" should be
    'element byte is the element in the class line': [41],
}


def show(rows):
    for label, got, of, _ in rows:
        print('    %-55s %4d / %d' % (label, got, of))


def main(argv):
    with open(argv[0], 'rb') as f:
        rom = f.read()
    out_dir = argv[1] if len(argv) > 1 else OUT
    names = names_of(rom, UNIT_NAMES)
    ui = names_of(rom, UI_NAMES)
    recs = read_records(rom)
    desc = read_descriptions(rom)
    grants = read_grants(rom, names, read_race_lists(rom, ui))

    print('checks on the real table')
    real = (description_checks(recs, desc) + table_checks(rom, recs, ui)
            + code_checks(rom, recs, desc, grants))
    show(real)
    failed = [(label, bad) for label, got, of, bad in real
              if bad != EXPECTED.get(label, []) or not of]
    for label, bad in failed:
        print('FAILED: %s: items %s' % (label, bad[:20]))

    # The text is indexed by item id, not by the record's own +0x02, so a
    # shifted table cannot bring its matching description along.
    print('\ncontrols: the same checks on a shifted table (should fail)')
    for title, base in (('one record later', ITEM + ITEM_STRIDE),
                        ('one byte later', ITEM + 1)):
        bad = read_records(rom, base)
        # keep the last record in range and the enums indexable
        print('  ' + title)
        show(description_checks(bad, desc))
        if title == 'one record later':
            # byte-shifted values are too wild to index the enums below
            show(table_checks(rom, bad, ui))

    by_grant = {g['item']: [t['name'] for t in g['teaches'] if t['name']]
                for g in grants}
    jobs = read_jobs(rom, names, ui)
    items = []
    for i, r in enumerate(recs):
        t = r['type']
        women = t == 0x16 or i in (0x11F, 0x137, 0x13C)
        cls = r['unidentified_class']
        items.append(dict(
            id=i, address='0x%08X' % (ITEM + i * ITEM_STRIDE),
            name=names[r['name_id']] if i else None,
            type_name=ITEM_TYPES[t] if t < len(ITEM_TYPES) else
            {30: 'consumable'}.get(t),
            element_name=ELEMENTS[r['element']], slot_name=SLOTS[r['slot']],
            flag_names=[FLAGS[b] for b in range(8) if r['flags'] >> b & 1],
            properties=[property_name(r['property_%d' % n]) for n in (1, 2, 3)
                        if r['property_%d' % n]],
            reach=reach(r), teaches=by_grant.get(i, []),
            unidentified_name=ui[UNIDENT_UI + cls] if cls else None,
            mystery_price=200 * struct.unpack_from(
                '<H', rom, UNIDENT - B + 4 * cls + 2)[0] if cls else None,
            equippable_by=[] if not i or t == 30 else sorted({
                '%s %s' % (j['race_name'], j['name']) for j in jobs[2:44]
                if (j['race'] == 4 if t == 0x16 else
                    ITEM_TYPES[t] in j['equip_types']
                    and (j['race'] == 4 or not women))}),
            description=desc.get(i), raw=rom[
                ITEM - B + i * ITEM_STRIDE:][:ITEM_STRIDE].hex(), **r))

    os.makedirs(out_dir, exist_ok=True)
    for fname, data in (('items', items),
                        ('weapons', [x for x in items
                                     if x['type'] in WEAPON_TYPES])):
        with open(os.path.join(out_dir, fname + '.json'), 'w',
                  encoding='utf-8') as f:
            json.dump(data, f, indent=1)
    print('\n%d records, %d weapons -> %s/{items,weapons}.json'
          % (len(items), sum(x['type'] in WEAPON_TYPES for x in items),
             out_dir))
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
