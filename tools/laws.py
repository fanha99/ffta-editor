#!/usr/bin/env python3
"""FFTA laws: the law table, the calendar, law cards and penalties.

    python tools/laws.py <rom> [outdir]             # checks; writes assets/laws/
    python tools/laws.py <rom> dump  DIR            # editable spreadsheets
    python tools/laws.py <rom> apply DIR OUT.gba    # changed cells -> new ROM

`dump` writes law_table, law_sets, law_stock, law_cards, law_fines,
law_status and law_judges .tsv.  Only cells that differ from the ROM are
written, so an unedited dump applies to a byte-identical image.  The columns
`name`, `test`, `targets`, `map`, `worth*` and `item_names` are there to read
by and are never written.  Round trip and edit checks: tests/laws_test.py.

86 records of 0x10 bytes at 0x08528F34, indexed by law id (0 is empty).  The
name of law n is string 625+n of the 'units' strings.

    +0x00 u8   rank 1..7; an "Rn Antilaw" card removes active laws of rank n
    +0x01 u8   the paired (recommended) law shown beside it, 0 none
    +0x02 u16  0x80 a law card exists, 0x40 an antilaw card exists;
               lower bits unread
    +0x04 u8   test type, the switch in func_081343C8 (see TYPES)
    +0x05 u8x7 parameters of the test, 0 ends nothing - zeros are skipped
    +0x0C u8   card escalation: 0 yellow only; 1 red if the target is downed;
               3 the same after an extra test
    +0x0D u8   end-of-battle penalty 1..8 for a yellow card (9: none)
    +0x0E u8   card-market category 1..9
    +0x0F u8   zero

Judges and jagds: a law binds only while a judge stands on the map.  Encounter
record +0x21 says which judge the battle gets (1..4, a unit of encounter 29);
0 means none, and every law test, card, judge-point award, the card menu and
the Laws menu first ask for the judge (08099544).  The jagd encounters are all
0.  The day's law list is still built there; nothing enforces it.

What a card is worth: at the card keeper, the card you take costs
2 x rank points (4 x if its market category is the hot one, 1 x if the cold
one; antilaw cards R1..Allmighty: 4 x, 8 x or 2 x by category 9), and each
card you hand over pays its rank.  No change is given (080CC218, 080CCA20,
the gate at 080531AC).

Card ids (save data 0x02001F3C, 20 x u16): 1..85 law card n, 86..170 antilaw
card for law n-85, 171..176 R1..R6 Antilaw, 177 Allmighty.

Layouts were read off fftadecomp (unlicensed: facts only, no code taken) and
disassembly: func_081343C8 (the test), func_0802DA00 (today's laws),
func_08134A10 (handing out cards), func_08128FC4 (penalties), func_0802F040
(using a card), func_08092784 and func_080BAB90 (the judge), func_080CC218
and the screen at 0x08052870 (trading cards).
"""
import csv
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build import RomBuilder
from text import decode, pointer_table

B = 0x08000000
LAWS, STRIDE, COUNT = 0x08528F34, 0x10, 86
NAME_BASE = 625
SETS, SET_ROWS, SET_LEN = 0x08528E1C, 7, 20
STOCK, STOCK_ROWS, STOCK_LEN = 0x08528C86, 7, 58
EXTRA_CARDS = 0x0839475C            # 7 x 4 bytes: cards 171..177, byte 0 rank
COMMAND = 0x08527244                # 4-byte records, u16 'ui' string first
ITEM, ITEM_STRIDE = 0x0851D180, 0x20
UI_NAMES, UNIT_NAMES, MISSIONS = 0x085567F0, 0x08526680, 0x0855A64C
STATUS_LIST, STATUS_COUNT = 0x083A8C3C, 21
STAT_DIVISORS = 0x083A8260          # by tier; also divides the gil fine
CARD_FINE = 0x083A8264              # cards lost, by tier
ITEM_FINE = [(0x083A8268, 6), (0x083A8268, 6), (0x083A8274, 5),
             (0x083A827E, 3)]       # item ids, by tier
GIL_FINE = 20000
OUT = 'assets/laws'

ENC, ENC_STRIDE, ENC_COUNT = 0x0854CD54, 0x28, 442     # records 1..442
ENC_JUDGE = 0x21
JUDGE_TEMPLATES = 4                                    # units of encounter 29
LOC_TYPE, LOCATIONS, JAGD = 0x08391CA4, 30, 8
BATTLES, BATTLE_REF = 0x08563A70, 225                  # 12-byte records
JOB, JOB_STRIDE, JOB_COUNT = 0x08521A14, 0x34, 116
ITEM_COUNT = 376
EXTRA_COUNT, STOCK_USED = 7, 46                        # columns 046..057 unread
STOCK_RANGES = ((0, 20), (20, 40), (40, 45))
STATUS_BIT_COUNT = 48

TYPES = {
    1: 'action belongs to a listed command set',
    2: 'action has a listed element',
    3: 'action has a listed flag (unused rows)',
    4: 'combo attack',
    5: 'actor has at least param% HP',
    6: 'repeats the previous action',
    7: 'plain Fight command',
    8: 'action covers an area',
    9: 'action targets everyone',
    10: 'weapon-using action with a listed item type (0 bare hands)',
    12: 'damage over param',
    13: 'healing under param',
    14: 'healing over param',
    15: 'inflicts a listed status',
    16: 'inflicts any status in the list at 0x083A8C3C',
    17: 'damages a unit of a listed race',
    19: 'law cards forbidden (tested by the card menu, not here)',
    20: 'action outside the listed command sets',
}
PENALTIES = {
    1: 'one stat lowered by 1/10, 1/5, 1/2 or all of a job value (1..99)',
    2: 'a monster leaves the monster bank',
    3: 'one consumable item taken, from a better pool at higher tiers',
    4: '3, 5, 10 or 20 law cards taken at random',
    5: 'AP of one ability cut (halved, or cleared above tier 0)',
    6: 'one equipped item taken (all of them at tier 3)',
    7: 'next mission reward withheld: reward, AP, then both',
    8: '2000, 4000, 10000 or 20000 gil',
}
ELEMENTS = ['fire', 'wind', 'earth', 'water', 'ice', 'lightning', 'holy',
            'dark']
ITEM_TYPES = [
    'bare hands', 'sword', 'blade', 'saber', 'knightsword', 'greatsword',
    'broadsword', 'knife', 'rapier', 'katana', 'staff', 'rod', 'mace', 'bow',
    'greatbow', 'spear', 'instrument', 'knuckles', 'soul', 'gun']
RACES = {0: 'monster', 1: 'human', 2: 'bangaa', 3: 'nu mou', 4: 'viera',
         5: 'moogle',
         23: 'judge'}   # 23 is the race of the Judge jobs

# Bit n of the unit's status bytes, from the community EWRAM notes (bytes
# 0x168..0x16D, low bit first).  Used to test the reading of type 15.
STATUS_BITS = {
    6: 'Petrified', 7: 'Berserk', 8: 'Frogshape', 9: 'Poisoned', 10: 'Blind',
    11: 'Zombie', 20: 'Doom', 21: 'Haste', 22: 'Slow', 23: 'Stop',
    24: 'Shell', 25: 'Protect', 26: 'Sleep', 27: 'Silence', 28: 'Confuse',
    29: 'Charm', 30: 'Immobilize', 31: 'Disable', 32: 'Addle'}


def u16(rom, addr, n=1):
    return list(struct.unpack_from('<%dH' % n, rom, addr - B))


def clean(s):
    """Spell out the glyphs text.decode leaves as escapes.  F1 F7 F8 EE are in
    textcodec; 102 and 103 as < and > follow from what the tests do."""
    for a, b in (('{81:02}', '<'), ('{81:03}', '>'), ('{F1}', '/'),
                 ('{F7}', '('), ('{F8}', ')'), ('{EE}', ':')):
        s = s.replace(a, b)
    return s


def strings(rom, table):
    return [clean(decode(rom, p)) for p in pointer_table(rom, table)]


def describe(rom, ui, type_, params):
    ps = [p for p in params if p]
    if type_ in (1, 20):
        return [ui[u16(rom, COMMAND + 4 * p)[0]] for p in ps]
    if type_ == 2:
        return [ELEMENTS[p - 1] for p in ps]
    if type_ == 10:
        return [ITEM_TYPES[p] for p in (ps or [0])]
    if type_ == 15:
        return [STATUS_BITS.get(p, 'status %d' % p) for p in ps]
    if type_ == 16:
        return [STATUS_BITS.get(p, 'status %d' % p)
                for p in rom[STATUS_LIST - B:][:STATUS_COUNT]]
    if type_ == 17:
        return [RACES.get(p, 'race %d' % p) for p in (ps or [0])]
    return ps


def read_laws(rom, names, ui, base=LAWS):
    out = []
    for i in range(COUNT):
        r = rom[base - B + i * STRIDE:][:STRIDE]
        flags = r[2] | r[3] << 8
        type_ = r[4]
        try:
            meaning = describe(rom, ui, type_, r[5:12]) if i else []
        except (IndexError, KeyError, struct.error):
            meaning = None          # only a shifted control reads garbage
        out.append({
            'law': i, 'name': names[NAME_BASE + i] if i else '',
            'rank': r[0], 'recommended': r[1],
            'law_card': bool(flags & 0x80), 'antilaw_card': bool(flags & 0x40),
            'flags': flags, 'type': type_, 'test': TYPES.get(type_),
            'params': list(r[5:12]), 'targets': meaning,
            'escalation': r[12], 'penalty': r[13],
            'penalty_name': ui[716 + r[13]] if 1 <= r[13] <= 8 else None,
            'market_category': r[14], 'byte_0F': r[15], 'raw': r.hex(),
        })
    return out


def read_sets(rom, base=SETS):
    return [u16(rom, base + 2 * SET_LEN * r, SET_LEN) for r in range(SET_ROWS)]


def read_stock(rom):
    return [list(rom[STOCK - B + STOCK_LEN * r:][:STOCK_LEN])
            for r in range(STOCK_ROWS)]


def item_name(rom, names, i):
    return names[u16(rom, ITEM + ITEM_STRIDE * i)[0]]


def read_penalties(rom, names, ui):
    return {
        'kinds': {k: {'name': ui[716 + k], 'effect': v}
                  for k, v in PENALTIES.items()},
        'tier': 'yellow + 2*red: under 3, under 7, under 12, 12 or more',
        'stat_divisor': list(rom[STAT_DIVISORS - B:][:4]),
        'cards_taken': list(rom[CARD_FINE - B:][:4]),
        'items_taken_from': [[item_name(rom, names, i)
                              for i in u16(rom, a, n)] for a, n in ITEM_FINE],
        'gil': [GIL_FINE // d for d in rom[STAT_DIVISORS - B:][:4]],
        'prison_battles': '(yellow + 2*red) // 2 + 1',
    }


# --------------------------------------------------------------------------
# Checks.  Expectations are names and game facts typed in by hand or taken
# from a different table than the one under test.  Each has a control: the
# same test on a shifted or permuted reading, which has to do worse.

def check(label, got, want, control=None):
    ok = got == want and (control is None or control < got)
    extra = '' if control is None else '   (control %d)' % control
    print('  [%s] %-52s %s/%s%s' % ('ok' if ok else 'FAIL', label, got, want,
                                    extra))
    return ok


def names_match(laws, types, shift, key):
    """Laws of `types` whose own name agrees with record[law+shift]."""
    good = total = 0
    for law in laws[1:]:
        if law['type'] not in types:
            continue
        j = law['law'] + shift
        total += 1
        if 0 < j < COUNT and laws[j]['targets']:
            good += bool(key(law['name'], laws[j]['targets']))
    return good, total


# law name -> command sets it has to cover, where the two names differ
COMMAND_ALIAS = {
    'Elementals': {'Spirit Magic'}, 'Summon': {'Summon Magic'},
    'Items': {'Item'},
    'Color Magic': {'White Magic', 'Black Magic', 'Blue Magic', 'Red Magic'},
    'Skills': {'Ninja Skill', 'Phantasm Skill', 'Sagacity Skill',
               'Alchemy Skill'},
    'Techniques': {'Battle Tech', 'Fighter Tech', 'Dragon Tech',
                   'Sacred Tech', 'Lunge Tech', 'Spellblade Tech',
                   'Monk Tech'}}


def command_key(name, targets):
    return set(targets) == COMMAND_ALIAS.get(name, {name})


def weapon_key(name, targets):
    if name == 'Missile':
        return set(targets) == {'bow', 'greatbow', 'gun'}
    n = name.lower()
    n = {'staves': 'staff', 'knives': 'knife', 'knuckles': 'knuckles',
         'bare hands': 'bare hands'}.get(n, n[:-1] if n.endswith('s') else n)
    return targets == [n]


STATUS_WORD = {'Petrify': {'Petrified'}, 'Frog': {'Frogshape'},
               'Poison': {'Poisoned'}, 'Bind': {'Immobilize', 'Disable'}}


def status_key(name, targets):
    return set(targets) == STATUS_WORD.get(name, {name})


def run_checks(rom, laws, names, ui):
    r = []
    print('checks')
    for label, types, key in (
            ('command-set laws name their command sets', (1,), command_key),
            ('element laws name their element', (2,),
             lambda n, t: t == [n.lower()]),
            ('weapon laws name their item types', (10,), weapon_key),
            ('status laws name their status bits', (15,), status_key),
            ('race laws name their race', (17,),
             lambda n, t: n.lower().endswith(t[0].replace('monster',
                                                          'animal')))):
        good, total = names_match(laws, types, 0, key)
        ctl = names_match(laws, types, 1, key)[0]
        r.append(check(label, good, total, ctl))

    # Pairs that are opposites: taking one's partner twice returns it.
    pairs = [l for l in laws[1:] if l['recommended']]

    def mutual(rec):
        return sum(rec.get(rec.get(a)) == a for a in (21, 22, 23, 25))
    rec = {l['law']: l['recommended'] for l in pairs}
    rot = dict(zip(sorted(rec), [rec[k] for k in sorted(rec)[1:]] +
                   [rec[min(rec)]]))
    r.append(check('Fire/Ice and Lightning/Wind are each other\'s pair',
                   mutual(rec), 4, mutual(rot)))

    def card_fit(sets):
        ids = [i for row in sets for i in row]
        return sum(0 < i < COUNT and (laws[i]['law_card'] or
                                      laws[i]['antilaw_card']) and
                   laws[i]['type'] != 3 for i in ids)
    def calendar_fit(base):
        return sum(len(set(row)) == SET_LEN and all(
            0 < i < COUNT and (laws[i]['law_card'] or laws[i]['antilaw_card'])
            and laws[i]['type'] != 3 for i in row)
            for row in read_sets(rom, base))
    r.append(check('20-day sets: 20 different laws, each with a card',
                   calendar_fit(SETS), SET_ROWS, calendar_fit(SETS + 1)))

    def stock_fit(first):
        return sum(0 < i < COUNT for row in read_stock(rom)
                   for i in row[first:first + 45])
    r.append(check('card stock columns 0..44 are law ids', stock_fit(0),
                   STOCK_ROWS * 45, stock_fit(1)))

    pen = read_penalties(rom, names, ui)

    def card_strings(counts):
        return sum(ui[738 + t].startswith('%d Cards' % c)
                   for t, c in enumerate(counts[:3]))
    r.append(check('card fine counts equal the numbers in ui 738..740',
                   card_strings(pen['cards_taken']), 3,
                   card_strings(list(rom[CARD_FINE - B + 1:][:4]))))
    pools = [i for p in pen['items_taken_from'][1:] for i in p]
    healing = ('Potion', 'Hi-Potion', 'X-Potion', 'Ether', 'Elixir',
               'Antidote', 'Eye Drops', 'Echo Screen', 'Maiden Kiss', 'Soft',
               'Holy Water', 'Bandage', 'Cureall', 'Phoenix Down')

    def consumables(shift):
        return sum(item_name(rom, names, i + shift) in healing
                   for a, n in ITEM_FINE[1:] for i in u16(rom, a, n))
    r.append(check('item fine pools are consumables, all different',
                   consumables(0) if len(set(pools)) == len(pools) else 0,
                   len(healing), consumables(1)))
    kinds = ['Status Down', 'Monster Run', 'Item Fine', 'Card Fine',
             'AP Fine', 'EqpItem Fine', 'Volunteer', 'Gil Fine']
    r.append(check('penalty names are ui 717..724',
                   sum(ui[716 + k] == v for k, v in enumerate(kinds, 1)), 8,
                   sum(ui[717 + k] == v for k, v in enumerate(kinds, 1))))
    by = {l['name']: l for l in laws}

    def fines(key):
        want = [('Items', 'Item Fine')] + [
            (e, 'Card Fine')
            for e in ('Fire', 'Ice', 'Lightning', 'Holy', 'Wind')]
        return sum(ui[716 + by[n][key]] == w for n, w in want)
    r.append(check('the Items law fines items, element laws fine cards',
                   fines('penalty'), 6, fines('market_category')))

    def judge_rule(which):
        """Locations where 'no judge in clan battle' == 'area type jagd'."""
        good = 0
        for n in range(1, LOCATIONS + 1):
            enc = u16(rom, BATTLES + 12 * (BATTLE_REF + n) + which)[0]
            good += (judge_of(rom, enc) == 0) == \
                (rom[LOC_TYPE - B + 4 * (n - 1)] == JAGD)
        return good
    r.append(check('clan battle has no judge exactly in the three jagds',
                   judge_rule(2), LOCATIONS, judge_rule(4)))
    return all(r)


def judge_of(rom, encounter):
    return rom[ENC - B + ENC_STRIDE * encounter + ENC_JUDGE]


def card_worth(rank, category, hot=0, cold=0, extra=False):
    """Rank points the card keeper asks for a card (func_080CC218)."""
    if extra:
        return rank * (8 if hot == 9 else 2 if cold == 9 else 4)
    return rank * (4 if category == hot else 1 if category == cold else 2)


# --------------------------------------------------------------------------
# Spreadsheets out, and changed cells back into the ROM.

FILES = ('law_table', 'law_cards', 'law_sets', 'law_stock', 'law_fines',
         'law_status', 'law_judges')
READ_ONLY = {'name', 'test', 'targets', 'map', 'worth', 'worth_hot',
             'worth_cold', 'item_names'}
# column -> (byte, shift, width)
LAW_FIELDS = dict(
    [('rank', (0, 0, 8)), ('recommended', (1, 0, 8)),
     ('law_card', (2, 7, 1)), ('antilaw_card', (2, 6, 1)),
     ('type', (4, 0, 8))]
    + [('p%d' % k, (4 + k, 0, 8)) for k in range(1, 8)]
    + [('escalation', (12, 0, 8)), ('penalty', (13, 0, 8)),
       ('market_category', (14, 0, 8))])


def sheets(rom):
    """{file: (key column, [rows])} - everything `dump` writes."""
    names = strings(rom, UNIT_NAMES)
    ui = strings(rom, UI_NAMES)
    laws = read_laws(rom, names, ui)
    out = {}

    rows = []
    for law in laws[1:]:
        rec = bytes.fromhex(law['raw'])
        row = {'id': law['law'], 'name': law['name']}
        for col, (at, shift, width) in LAW_FIELDS.items():
            row[col] = rec[at] >> shift & ((1 << width) - 1)
        row['test'] = law['test'] or ''
        row['targets'] = ', '.join(map(str, law['targets'] or []))
        rows.append(row)
    out['law_table'] = ('id', rows)

    rows = []
    for k in range(EXTRA_COUNT):
        rank = rom[EXTRA_CARDS - B + 4 * k]
        rows.append({'card': 171 + k, 'name': names[NAME_BASE + COUNT + k],
                     'rank': rank,
                     'worth': card_worth(rank, 0, extra=True),
                     'worth_hot': card_worth(rank, 0, hot=9, extra=True),
                     'worth_cold': card_worth(rank, 0, cold=9, extra=True)})
    out['law_cards'] = ('card', rows)

    out['law_sets'] = ('set', [
        dict([('set', s)] + [('day%d' % (d + 1), i) for d, i in enumerate(row)])
        for s, row in enumerate(read_sets(rom))])
    out['law_stock'] = ('row', [
        dict([('row', r)] + [('c%d' % c, i)
                             for c, i in enumerate(row[:STOCK_USED])])
        for r, row in enumerate(read_stock(rom))])

    rows = []
    for tier in range(4):
        addr, n = ITEM_FINE[tier]
        items = u16(rom, addr, n)
        rows.append({'tier': tier,
                     'stat_divisor': rom[STAT_DIVISORS - B + tier],
                     'cards_taken': rom[CARD_FINE - B + tier],
                     'items': ' '.join(map(str, items)),
                     'item_names': ', '.join(item_name(rom, names, i)
                                             for i in items)})
    out['law_fines'] = ('tier', rows)

    out['law_status'] = ('slot', [
        {'slot': k, 'status': rom[STATUS_LIST - B + k],
         'name': STATUS_BITS.get(rom[STATUS_LIST - B + k], '')}
        for k in range(STATUS_COUNT)])

    out['law_judges'] = ('encounter', [
        {'encounter': e, 'map': rom[ENC - B + ENC_STRIDE * e + 2],
         'judge': judge_of(rom, e)} for e in range(1, ENC_COUNT + 1)])
    return out


def dump(rom, outdir):
    os.makedirs(outdir, exist_ok=True)
    for name, (_, rows) in sheets(rom).items():
        path = os.path.join(outdir, name + '.tsv')
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, list(rows[0]), delimiter='\t',
                               lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
        print('%-11s %3d rows -> %s' % (name, len(rows), path))


def need(ok, message):
    if not ok:
        raise ValueError(message)


def changed_cells(path, key, current):
    """[(line, row id, {column: text})] for the cells that differ."""
    by_id = {r[key]: r for r in current}
    seen, out = set(), []
    # utf-8-sig: spreadsheets like to add a byte order mark
    with open(path, encoding='utf-8-sig', newline='') as f:
        for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
            try:
                ident = int(row.pop(key), 0)
                need(ident in by_id, '%s %d does not exist' % (key, ident))
                need(ident not in seen, '%s %d appears twice' % (key, ident))
                seen.add(ident)
                diff = {}
                for col, text in row.items():
                    if col in READ_ONLY:
                        continue
                    need(col in by_id[ident], 'unknown column %r' % col)
                    need(text is not None, 'column %r is missing' % col)
                    old = by_id[ident][col]
                    if col == 'items':
                        value = [int(v, 0) for v in text.split()]
                        old = [int(v) for v in old.split()]
                    else:
                        value = int(text, 0)
                    if value != old:
                        diff[col] = value
            except (ValueError, KeyError, TypeError) as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
            if diff:
                out.append((line, ident, diff))
    return out


def within(col, value, lo, hi):
    need(lo <= value <= hi, '%s: %d is outside %d..%d' % (col, value, lo, hi))


def put(builder, addr, data):
    builder.write(addr, bytes(data))


def apply_law(builder, ident, diff, command_sets):
    addr = LAWS + STRIDE * ident
    rec = bytearray(builder.buf[addr - B:addr - B + STRIDE])
    limits = {'rank': (1, 7), 'recommended': (0, COUNT - 1),
              'law_card': (0, 1), 'antilaw_card': (0, 1), 'type': (0, 20),
              'penalty': (1, 9), 'market_category': (1, 9),
              'escalation': (0, 3)}
    for col, value in diff.items():
        within(col, value, *limits.get(col, (0, 255)))
        at, shift, width = LAW_FIELDS[col]
        mask = ((1 << width) - 1) << shift
        rec[at] = rec[at] & ~mask | value << shift
    if any(c == 'type' or c[0] == 'p' and c[1:].isdigit() for c in diff):
        # parameters mean different things by type: check the pair
        hi = {1: command_sets, 20: command_sets, 2: len(ELEMENTS),
              10: len(ITEM_TYPES) - 1, 15: STATUS_BIT_COUNT - 1,
              17: max(RACES)}.get(rec[4], 255)
        for k in range(1, 8):
            within('p%d (law %d, type %d)' % (k, ident, rec[4]),
                   rec[4 + k], 0, hi)
    put(builder, addr, rec)


def apply(builder, indir):
    """Apply every DIR/law_*.tsv present.  Returns how many cells changed."""
    rom = bytes(builder.buf)
    current = sheets(rom)
    command_sets = max(rom[JOB - B + JOB_STRIDE * j + 0x10]
                       for j in range(JOB_COUNT))
    total = seen = 0
    stock_edits = []
    for name in FILES:
        path = os.path.join(indir, name + '.tsv')
        if not os.path.exists(path):
            continue
        seen += 1
        key, rows = current[name]
        edits = changed_cells(path, key, rows)
        if name == 'law_fines':
            check_shared_pool(path, edits, rows)
        for line, ident, diff in edits:
            try:
                if name == 'law_table':
                    apply_law(builder, ident, diff, command_sets)
                elif name == 'law_cards':
                    within('rank', diff['rank'], 1, 31)
                    put(builder, EXTRA_CARDS + 4 * (ident - 171),
                        [diff['rank']])
                elif name == 'law_sets':
                    for col, v in diff.items():
                        within(col, v, 0, COUNT - 1)
                        put(builder, SETS + 2 * (SET_LEN * ident
                                                 + int(col[3:]) - 1),
                            struct.pack('<H', v))
                elif name == 'law_stock':
                    for col, v in diff.items():
                        c = int(col[1:])
                        within(col, v, *((1, 177) if c == 45
                                         else (0, COUNT - 1)))
                        put(builder, STOCK + STOCK_LEN * ident + c, [v])
                        stock_edits.append((path, line, col, c, v))
                    base = STOCK - B + STOCK_LEN * ident
                    for lo, hi in STOCK_RANGES:
                        need(any(builder.buf[base + lo:base + hi]),
                             'columns c%d..c%d are all 0: the game would '
                             'draw from them for ever' % (lo, hi - 1))
                elif name == 'law_fines':
                    if 'stat_divisor' in diff:
                        within('stat_divisor', diff['stat_divisor'], 1, 255)
                        put(builder, STAT_DIVISORS + ident,
                            [diff['stat_divisor']])
                    if 'cards_taken' in diff:
                        within('cards_taken', diff['cards_taken'], 0, 20)
                        put(builder, CARD_FINE + ident, [diff['cards_taken']])
                    if 'items' in diff:
                        addr, n = ITEM_FINE[ident]
                        need(len(diff['items']) == n,
                             'items: tier %d holds exactly %d ids' % (ident, n))
                        for v in diff['items']:
                            within('items', v, 1, ITEM_COUNT - 1)
                        put(builder, addr,
                            struct.pack('<%dH' % n, *diff['items']))
                elif name == 'law_status':
                    within('status', diff['status'], 0, STATUS_BIT_COUNT - 1)
                    put(builder, STATUS_LIST + ident, [diff['status']])
                elif name == 'law_judges':
                    within('judge', diff['judge'], 0, JUDGE_TEMPLATES)
                    put(builder, ENC + ENC_STRIDE * ident + ENC_JUDGE,
                        [diff['judge']])
            except ValueError as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
            builder.log.append(('laws', name, ident, diff))
            total += len(diff)
    if not seen:
        raise SystemExit('no law_*.tsv in %s' % indir)
    # after every table is in: a law in the card stock needs a card to sell
    for path, line, col, c, v in stock_edits:
        if c < 45 and v and not builder.buf[LAWS - B + STRIDE * v + 2] & 0xC0:
            raise SystemExit('%s line %d: %s: law %d has neither a law card '
                             'nor an antilaw card' % (path, line, col, v))
    return total


def check_shared_pool(path, edits, rows):
    """Tiers 0 and 1 are one list in the ROM."""
    new = {r['tier']: [int(v) for v in r['items'].split()] for r in rows}
    for _, ident, diff in edits:
        if 'items' in diff:
            new[ident] = diff['items']
    if new[0] != new[1]:
        raise SystemExit('%s: tiers 0 and 1 share one item list in the ROM; '
                         'give both rows the same items' % path)


def main():
    argv = sys.argv[1:]
    verb = argv[1] if len(argv) > 1 else None
    if not argv or verb == 'dump' and len(argv) != 3 \
            or verb == 'apply' and len(argv) != 4:
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    if verb == 'dump':
        dump(rom, argv[2])
        return 0
    if verb == 'apply':
        out = argv[3]
        if os.path.exists(out) and os.path.samefile(out, argv[0]):
            raise SystemExit('refusing to overwrite the source ROM')
        builder = RomBuilder(rom)
        n = apply(builder, argv[2])
        with open(out, 'wb') as f:
            f.write(builder.result())
        print('%d cell(s) changed -> %s' % (n, out))
        return 0
    out_dir = argv[1] if len(argv) > 1 else OUT
    names = strings(rom, UNIT_NAMES)
    ui = strings(rom, UI_NAMES)
    missions = strings(rom, MISSIONS)
    laws = read_laws(rom, names, ui)
    ok = run_checks(rom, laws, names, ui)

    sets = read_sets(rom)
    doc = {
        'table': '0x%08X' % LAWS, 'stride': STRIDE, 'test_types': TYPES,
        'laws': laws,
        'calendar': {
            'address': '0x%08X' % SETS,
            'rule': 'row by story flags 0x206 0x209 0x20C 0x211 0x215 0x36; '
                    'column (day-1) % 20; a second law after flag 0x206 and a '
                    'third after 0x211 come from the next columns',
            'sets': [[{'law': i, 'name': laws[i]['name']} for i in row]
                     for row in sets]},
        'forced_laws': {
            missions[m]: [laws[i]['name'] for i in ids]
            for m, ids in ((43, [83]), (44, [83, 84]), (45, [83, 36]),
                           (46, [83]))},
        'cards': {
            'ids': '1..85 law, 86..170 antilaw of law id-85, 171..177 below',
            'extra': [{'card': 171 + k, 'name': names[NAME_BASE + 86 + k],
                       'rank': rom[EXTRA_CARDS - B + 4 * k]}
                      for k in range(7)],
            'stock_rows': read_stock(rom)},
        'penalties': read_penalties(rom, names, ui),
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'laws.json'), 'w') as f:
        json.dump(doc, f, indent=1)
    cols = ['law', 'name', 'rank', 'recommended', 'law_card', 'antilaw_card',
            'type', 'targets', 'escalation', 'penalty_name',
            'market_category']
    with open(os.path.join(out_dir, 'laws.tsv'), 'w', encoding='utf-8') as f:
        f.write('\t'.join(cols) + '\n')
        for law in laws[1:]:
            row = dict(law, recommended=laws[law['recommended']]['name'],
                       targets=', '.join(map(str, law['targets'] or [])))
            f.write('\t'.join(str(row[c]) for c in cols) + '\n')
    print('%d laws -> %s' % (COUNT - 1, out_dir))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
