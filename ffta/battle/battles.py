#!/usr/bin/env python3
"""The three record types that decide what battle happens .

    python -m ffta.battle.battles <rom> dump  [dir]           # default assets/battles
    python -m ffta.battle.battles <rom> check                 # claims + controls
    python -m ffta.battle.battles <rom> apply <dir> <out.gba> # edited TSVs back
    python -m ffta.battle.battles <rom> roundtrip             # write-path proof

    entries.tsv     257 records of 12 bytes at 0x08563A70
    offers.tsv      128 records of 27 bytes at 0x08564670 (byte +6 of an entry)
    encounters.tsv  442 records of 0x28 bytes at 0x0854CD54, with their four
                    tile lists

Every column is a field of the record; docs/formats/battles.md ("Battle records") says for each one which
routine reads it and how sure we are.  Columns called unk_* have no known
reader.  Lines beginning with # and columns beginning with _ are information
only and are ignored by `apply`.

`apply` edits a copy of the ROM in place.  It never changes a pointer or moves
data: a tile list may get shorter but not longer, and unit_count is read-only.
An unedited dump applies to a byte-identical image (`roundtrip` checks it).
"""
import csv
import hashlib
import os
import struct
import sys
import tempfile


from ffta.scene import cutscenes
from ffta.strings import messages
from ffta.strings import text

B = 0x08000000
ROM_SHA1 = '4ac05441f4de70a4ec3dd932116346c61b8783d9'
ENTRY, ENTRY_SIZE, ENTRY_COUNT = 0x08563A70, 12, 257
OFFER, OFFER_SIZE, OFFER_COUNT = 0x08564670, 27, 128
ENC, ENC_SIZE, ENC_COUNT = 0x0854CD54, 0x28, 442       # records 1..442
UNIT = 0x30
LISTS_LO, LISTS_HI = 0x0854BB30, 0x0854CD7C
OFFER_NAMES = 0x08565F14            # pointer per name_index
CHOICE_BANK = 0x084B64A4            # u16 message archive
LINE_BANKS = 0x0836D678             # [12], [13], [14]: the three line banks
UNIT_STRINGS = 0x08526680
EVENTS, EVENT_COUNT = 0x08A19970, 234

# (column, bit offset, width, signed).  Together they cover every bit.
ENTRY_FIELDS = [
    ('location', 0, 8, False), ('event', 8, 8, False),
    ('encounter', 16, 16, False), ('roster', 32, 16, False),
    ('offer', 48, 8, False), ('no_escape', 56, 8, False),
    ('flags', 64, 16, False), ('unk_0A', 80, 16, False),
]
OFFER_FIELDS = [
    ('name_index', 0, 8, False), ('talk_first', 8, 1, False),
    ('no_gil', 9, 1, False), ('marker_type', 10, 3, False),
    ('marker_dest', 13, 8, False), ('unk_b2', 21, 3, False),
    ('unk_b3', 24, 5, False), ('choices', 29, 7, False),
    ('speaker1', 36, 8, False), ('line1', 44, 8, False),
    ('unk_b6', 52, 4, False), ('cost_item', 56, 16, False),
    ('cost_count', 72, 8, False), ('reward', 80, 16, False),
    ('reward_qty', 96, 8, True), ('result_a', 104, 2, False),
    ('result_b', 106, 2, False), ('result_c', 108, 2, False),
    ('result_d', 110, 2, False), ('speaker2', 112, 8, False),
    ('line2', 120, 8, False), ('speaker3', 128, 8, False),
    ('line3', 136, 8, False), ('set_flag', 144, 16, False),
    ('unk_b14', 160, 8, False), ('set_flag_value', 168, 8, True),
    ('unk_b16', 176, 32, False), ('unk_b1A', 208, 8, False),
]
ENC_FIELDS = [
    ('unit_count', 0, 16, False), ('map', 16, 8, False),
    ('unk_03', 24, 8, False), ('_units_ptr', 32, 32, False),
    ('facing0', 64, 8, False), ('facing1', 72, 8, False),
    ('facing2', 80, 8, False), ('facing3', 88, 8, False),
    ('_n0', 96, 8, False), ('_n1', 104, 8, False),
    ('_n2', 112, 8, False), ('_n3', 120, 8, False),
    ('_ptr0', 128, 32, False), ('_ptr1', 160, 32, False),
    ('_ptr2', 192, 32, False), ('_ptr3', 224, 32, False),
    ('deploy_limit', 256, 8, False), ('judge', 264, 8, False),
    ('objective', 272, 8, False), ('turns', 280, 8, False),
    ('defeat_check_off', 288, 8, False), ('unk_25', 296, 8, False),
    ('bgm', 304, 8, False), ('unk_27', 312, 8, False),
]
LISTS = ['deploy', 'enemy_spots', 'deploy_p2', 'judge_spot']
READ_ONLY = {'unit_count'}
OBJECTIVES = {0: 'Defeat @!', 1: 'Defeat all enemies!',
              2: 'Survive a few turns!', 3: 'Destroy all targets!'}


def u16(rom, a):
    return struct.unpack_from('<H', rom, a - B)[0]


def u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def entry_raw(rom, i):
    return bytes(rom[ENTRY - B + i * ENTRY_SIZE:ENTRY - B + i * ENTRY_SIZE + ENTRY_SIZE])


def offer_raw(rom, i):
    return bytes(rom[OFFER - B + i * OFFER_SIZE:OFFER - B + i * OFFER_SIZE + OFFER_SIZE])


def enc_raw(rom, i):
    return bytes(rom[ENC - B + i * ENC_SIZE:ENC - B + i * ENC_SIZE + ENC_SIZE])


def unpack(raw, fields):
    v = int.from_bytes(raw, 'little')
    out = {}
    for name, bit, width, signed in fields:
        x = v >> bit & ((1 << width) - 1)
        if signed and x >> (width - 1):
            x -= 1 << width
        out[name] = x
    return out


def pack(raw, values, fields):
    """`raw` with the named fields replaced; refuses values that do not fit."""
    v = int.from_bytes(raw, 'little')
    for name, bit, width, signed in fields:
        if name not in values:
            continue
        x = values[name]
        lo, hi = ((-(1 << width - 1), (1 << width - 1) - 1) if signed
                  else (0, (1 << width) - 1))
        if not lo <= x <= hi:
            raise ValueError('%s=%d does not fit (%d..%d)' % (name, x, lo, hi))
        mask = (1 << width) - 1
        v = v & ~(mask << bit) | (x & mask) << bit
    return v.to_bytes(len(raw), 'little')


def tile_list(rom, ptr, n):
    return [(rom[ptr - B + 2 * k], rom[ptr - B + 2 * k + 1]) for k in range(n)]


def format_tiles(tiles):
    return ' '.join('%d,%d' % t for t in tiles)


def parse_tiles(s):
    return [tuple(int(v) for v in pair.split(',')) for pair in s.split()]


def offer_name(rom, index):
    return text.decode(rom, u32(rom, OFFER_NAMES + 4 * index))


def bank(rom, addr):
    return [m.get('text', '') for m in messages.read_bank(rom, addr)[1]]


def unit_strings(rom):
    return [text.decode(rom, p)
            for p in text.pointer_table(rom, UNIT_STRINGS)]


def item_label(code, units):
    """cost_item / reward encoding, as func_0803E3B4 branches on it."""
    if code == 0:
        return ''
    if code == 0x8000:
        return 'gil (x200)'
    if code & 0x4000:
        return 'law card %d' % (code & 0xFFF)
    if code >= 376:
        k = 0x1F2 + code - 375
        return units[k] if k < len(units) else '?'
    return 'item %d' % code


# ----------------------------------------------------------------- dump

def entry_rows(rom):
    units = unit_strings(rom)
    for i in range(ENTRY_COUNT):
        row = {'index': i}
        row.update(unpack(entry_raw(rom, i), ENTRY_FIELDS))
        loc = row['location']
        row['_place'] = units[717 + loc] if loc else ''
        row['_offer_name'] = (offer_name(rom, offer_raw(rom, row['offer'])[0])
                              if row['offer'] else '')
        yield row


def offer_rows(rom):
    units = unit_strings(rom)
    choices = bank(rom, CHOICE_BANK)
    lines = [bank(rom, u32(rom, LINE_BANKS + 4 * k)) for k in (12, 13, 14)]
    for i in range(OFFER_COUNT):
        raw = offer_raw(rom, i)
        row = {'index': i}
        row.update(unpack(raw, OFFER_FIELDS))
        row['_name'] = offer_name(rom, row['name_index']) if any(raw) else ''
        row['_cost'] = item_label(row['cost_item'], units)
        row['_reward'] = item_label(row['reward'], units)
        for key, table, idx in (('_choices', choices, row['choices']),
                                ('_line1', lines[0], row['line1']),
                                ('_line2', lines[1], row['line2']),
                                ('_line3', lines[2], row['line3'])):
            row[key] = (table[idx].replace('\n', ' ')
                        if row['talk_first'] and idx < len(table) else '')
        yield row


def encounter_rows(rom):
    for i in range(1, ENC_COUNT + 1):
        row = {'index': i}
        row.update(unpack(enc_raw(rom, i), ENC_FIELDS))
        for k, name in enumerate(LISTS):
            p, n = row['_ptr%d' % k], row['_n%d' % k]
            row[name] = format_tiles(tile_list(rom, p, n)) if p else ''
        row['_objective_text'] = OBJECTIVES.get(row['objective'],
                                                'Defeat all enemies!')
        yield row


def columns(fields, extra=()):
    return (['index'] + [f[0] for f in fields if not f[0].startswith('_')]
            + list(extra))


TABLES = [
    ('entries.tsv', entry_rows,
     columns(ENTRY_FIELDS, ['_place', '_offer_name'])),
    ('offers.tsv', offer_rows,
     columns(OFFER_FIELDS, ['_name', '_cost', '_reward', '_choices', '_line1',
                            '_line2', '_line3'])),
    ('encounters.tsv', encounter_rows,
     columns(ENC_FIELDS, LISTS + ['_objective_text'])),
]


def dump(rom, out):
    os.makedirs(out, exist_ok=True)
    for name, rows, cols in TABLES:
        with open(os.path.join(out, name), 'w', encoding='utf-8',
                  newline='') as f:
            w = csv.writer(f, delimiter='\t', lineterminator='\n',
                           quoting=csv.QUOTE_NONE, escapechar='\\')
            w.writerow(cols)
            n = 0
            for row in rows(rom):
                w.writerow([str(row[c]).replace('\t', ' ').replace('\n', ' ')
                            for c in cols])
                n += 1
        print('%-16s %4d records  %2d columns' % (name, n, len(cols)))


def read_tsv(path):
    with open(path, encoding='utf-8', newline='') as f:
        lines = [ln for ln in f if not ln.startswith('#')]
    return list(csv.DictReader(lines, delimiter='\t', quoting=csv.QUOTE_NONE,
                               escapechar='\\'))


# ----------------------------------------------------------------- apply

def apply(rom, src, builder=None):
    """A new image with the TSVs in `src` written over a copy of `rom`.

    Only values that differ from `rom` are written, so with a `builder` the
    records keep what an earlier build step put in them.
    """
    out = bytearray(rom) if builder is None else builder.buf

    def numbers(row, fields, name):
        vals = {}
        for f in fields:
            if f[0].startswith('_') or f[0] not in row:
                continue
            try:
                vals[f[0]] = int(row[f[0]], 0)
            except ValueError:
                raise ValueError('%s index %s: %s is not a number: %r'
                                 % (name, row['index'], f[0], row[f[0]]))
        return vals

    def put(addr, raw):
        if builder is None:
            out[addr - B:addr - B + len(raw)] = raw
        else:
            builder.write(addr, raw)

    for name, fields, base, size, lo, hi in (
            ('entries.tsv', ENTRY_FIELDS, ENTRY, ENTRY_SIZE, 0, ENTRY_COUNT),
            ('offers.tsv', OFFER_FIELDS, OFFER, OFFER_SIZE, 0, OFFER_COUNT),
            ('encounters.tsv', ENC_FIELDS, ENC, ENC_SIZE, 1, ENC_COUNT + 1)):
        path = os.path.join(src, name)
        if not os.path.exists(path):
            continue
        for row in read_tsv(path):
            i = int(row['index'])
            if not lo <= i < hi:
                raise ValueError('%s: no record %d' % (name, i))
            old = bytes(rom[base - B + i * size:base - B + i * size + size])
            vals = numbers(row, fields, name)
            was = unpack(old, fields)
            vals = {k: v for k, v in vals.items() if was[k] != v}
            now = bytes(out[base - B + i * size:base - B + i * size + size])
            for key in READ_ONLY:
                if key in vals and vals[key] != unpack(old, fields)[key]:
                    raise ValueError('%s index %d: %s is read-only'
                                     % (name, i, key))
            if name == 'encounters.tsv':
                cur = unpack(old, fields)
                for k, col in enumerate(LISTS):
                    if col not in row:
                        continue
                    tiles = parse_tiles(row[col])
                    ptr, n = cur['_ptr%d' % k], cur['_n%d' % k]
                    if tiles == (tile_list(rom, ptr, n) if ptr else []):
                        continue
                    if not ptr or not 1 <= len(tiles) <= n:
                        raise ValueError(
                            'encounter %d %s: %d tiles given, room for %d and '
                            'at least one is needed' % (i, col, len(tiles), n))
                    if any(not (0 <= v <= 15) for t in tiles for v in t):
                        raise ValueError('encounter %d %s: coordinate outside '
                                         '0..15' % (i, col))
                    put(ptr, bytes(v for t in tiles for v in t))
                    vals['_n%d' % k] = len(tiles)
                wanted = [f for f in fields
                          if not f[0].startswith('_') or f[0][:2] == '_n']
                put(base + i * size, pack(now, vals, wanted))
            else:
                put(base + i * size, pack(now, vals, fields))
    return bytes(out)


# ----------------------------------------------------------------- checks

def checks(rom):
    """Each claim runs on the real layout and, where possible, a wrong one."""
    results = []

    def check(label, good, control=None):
        passed = good and control is not True
        note = '' if control is None else '  [control %s]' % (
            'passes too - no power' if control else 'fails')
        print('  %-4s %s%s' % ('ok' if passed else 'FAIL', label, note))
        results.append(passed)

    entries = [unpack(entry_raw(rom, i), ENTRY_FIELDS)
               for i in range(ENTRY_COUNT)]
    offers = [unpack(offer_raw(rom, i), OFFER_FIELDS)
              for i in range(OFFER_COUNT)]
    encs = {i: unpack(enc_raw(rom, i), ENC_FIELDS)
            for i in range(1, ENC_COUNT + 1)}

    for label, fields, size in (('entry', ENTRY_FIELDS, 12),
                                ('offer', OFFER_FIELDS, 27),
                                ('encounter', ENC_FIELDS, 40)):
        bits = [b for f in fields for b in range(f[1], f[1] + f[2])]
        check('%s fields cover all %d bits exactly once' % (label, size * 8),
              sorted(bits) == list(range(size * 8)))

    print('\nencounter records (442)')
    check('+0x0C..+0x0F are nonzero exactly when pointer +0x10..+0x1C is',
          all(bool(e['_n%d' % k]) == bool(e['_ptr%d' % k])
              for e in encs.values() for k in range(4)),
          all(bool(encs[i % ENC_COUNT + 1]['_n%d' % k])
              == bool(encs[i]['_ptr%d' % k]) for i in encs for k in range(4)))

    def tiling(count_of):
        spans = sorted((e['_ptr%d' % k], 2 * count_of(e, k))
                       for e in encs.values() for k in range(4)
                       if e['_ptr%d' % k])
        return (spans[0][0] == LISTS_LO
                and spans[-1][0] + spans[-1][1] == LISTS_HI
                and all(a + n == b for (a, n), (b, _) in zip(spans, spans[1:])))
    nlists = sum(1 for e in encs.values() for k in range(4) if e['_ptr%d' % k])
    check('the %d tile lists, sized by +0x0C+k, tile 0x%08X..0x%08X with no '
          'gap or overlap' % (nlists, LISTS_LO, LISTS_HI),
          tiling(lambda e, k: e['_n%d' % k]),
          tiling(lambda e, k: e['facing%d' % k]))
    check('every tile coordinate is 0..15',
          all(v <= 15 for e in encs.values() for k in range(4)
              if e['_ptr%d' % k]
              for t in tile_list(rom, e['_ptr%d' % k], e['_n%d' % k])
              for v in t))
    check('facing bytes +0x08..+0x0B are all 0..3',
          all(e['facing%d' % k] <= 3 for e in encs.values() for k in range(4)),
          all(e['_n%d' % k] <= 3 for e in encs.values() for k in range(4)))
    judges = unpack(enc_raw(rom, 29), ENC_FIELDS)['unit_count']
    check('judge +0x21 is 0 or a unit of encounter 29 (1..%d)' % judges,
          all(e['judge'] <= judges for e in encs.values()),
          all(e['deploy_limit'] <= judges for e in encs.values()))
    check('deploy limit +0x20 is 1..8 wherever there is a deploy list',
          all(1 <= e['deploy_limit'] <= 8
              for e in encs.values() if e['_n0']))
    check('turns +0x23 is nonzero exactly on objective 2 (one record: weak)',
          all(bool(e['turns']) == (e['objective'] == 2)
              for e in encs.values()))
    check('+0x24, +0x25, +0x27, +0x03 are zero everywhere',
          not any(e[k] for e in encs.values()
                  for k in ('defeat_check_off', 'unk_25', 'unk_27', 'unk_03')))

    print('\n12-byte entries (257)')
    check('bytes +0x0A..+0x0B are zero, +0 is a location 0..30',
          all(e['unk_0A'] == 0 and e['location'] <= 30 for e in entries))
    check('flags +8 use only bits 0..3', all(e['flags'] < 16 for e in entries))
    check('encounter and roster are 0..442, offer 0..127',
          all(e['encounter'] <= ENC_COUNT and e['roster'] <= ENC_COUNT
              and e['offer'] < OFFER_COUNT for e in entries))
    check('+1 is a row of the %d-entry event directory' % EVENT_COUNT,
          all(e['event'] < EVENT_COUNT for e in entries))

    lengths = cutscenes.opcode_lengths(rom)
    scripts = {(g, s): a for g, s, a in cutscenes.slots(rom)}

    ends = cutscenes.extent_ends(rom)

    def loads_units(event):
        a = EVENTS - B + 4 * event
        addr = scripts.get((rom[a], rom[a + 1]))
        if addr is None:
            return False
        ins = cutscenes.disassemble(rom, addr, lengths, ends[addr])[0]
        return any(x['op'] in (0x4A, 0x4E) for x in ins)

    fought = [e for e in entries if e['event'] and e['encounter']]
    good = sum(loads_units(e['event']) for e in fought)
    control = sum(loads_units(e['event'] + 1) for e in fought)
    print('       event script of an entry with an encounter loads units '
          '(op 4A/4E): %d of %d; with event+1: %d' % (good, len(fought), control))
    check('at least 90%% do, and under half with event+1',
          good >= 0.9 * len(fought), control >= 0.5 * len(fought))

    clan = range(226, 256)
    check('entries 226..255 are location n = index-225, offer n, event 168',
          all(entries[i]['location'] == i - 225 == entries[i]['offer']
              and entries[i]['event'] == 168 for i in clan),
          all(entries[i - 1]['location'] == i - 225 for i in clan))

    mis = [rom[0x55AE4C + 0x46 * m:0x55AE4C + 0x46 * m + 0x46] for m in range(512)]
    story = [(m, r[0x45]) for m, r in enumerate(mis)
             if r[2] & 7 in (4, 5) and r[0x45]]
    check('type 4/5 missions with an entry have mission id == entry (%d)'
          % len(story), all(m == e for m, e in story),
          all(m + 1 == e for m, e in story))

    print('\n27-byte offers (128)')
    used = sorted({e['offer'] for e in entries if e['offer']})
    check('every offer an entry names (%d of them) has a readable title'
          % len(used),
          all(offers[i]['name_index'] < 128 and
              '{' not in offer_name(rom, offers[i]['name_index'])
              for i in used))
    talk = [o for o in offers if o['talk_first']]
    lines = [bank(rom, u32(rom, LINE_BANKS + 4 * k)) for k in (12, 13, 14)]
    check('line ids of the %d talking offers are inside their three banks'
          % len(talk),
          all(o['line%d' % (k + 1)] < len(lines[k])
              for o in talk for k in range(3)))
    choices = bank(rom, CHOICE_BANK)

    def two_labels(i):
        return 0 < i < len(choices) and choices[i].count('@c') >= 2
    with_choice = [o for o in offers
                   if o['choices'] >= 32 and o['talk_first']
                   and offer_name(rom, o['name_index']) != 'dummy']
    check('choices +3..+4 name a message holding two labels (%d offers, the '
          "'dummy' rows left out)" % len(with_choice),
          all(two_labels(o['choices']) for o in with_choice),
          all(two_labels(o['name_index'] - 30) for o in with_choice))
    check('set_flag is 0 or a story flag above 0x500 with value 1',
          all(o['set_flag'] == 0 or
              (0x500 < o['set_flag'] < 0x600 and o['set_flag_value'] == 1)
              for o in offers))

    print('\ndialogue bank 61 (found on the way: it is a directory, not a bank)')
    story = 0x089C1484
    sub = story + u32(rom, story + 4 * 61)
    first = u32(rom, sub)

    def bank61(n):
        total = bad = 0
        for k in range(n):
            try:
                msgs = messages.read_bank(rom, story + u32(rom, sub + 4 * k))[1]
            except ValueError:
                return 0, 1
            total += sum('text' in m for m in msgs)
            bad += sum('error' in m for m in msgs)
        return total, bad
    total, bad = bank61(first and (first - (sub - story)) // 4)

    def flat():
        msgs = messages.read_bank(rom, sub)[1]
        return any('error' in m for m in msgs)
    try:
        control = not flat()
    except ValueError:
        control = False
    check('26 u32 offsets from the story archive base, each a u16 bank: '
          '%d messages, %d decode errors' % (total, bad),
          (first - (sub - story)) == 26 * 4 and bad == 0 and total > 6000,
          control)
    return all(results)


# ----------------------------------------------------------------- roundtrip

def roundtrip(rom):
    ok = True

    def check(label, passed):
        nonlocal ok
        ok = ok and passed
        print('  %-4s %s' % ('ok' if passed else 'FAIL', label))

    def diff(a, b):
        return [B + i for i in range(len(a)) if a[i] != b[i]]

    with tempfile.TemporaryDirectory() as d:
        dump(rom, d)
        check('unedited dump applies to a byte-identical image',
              apply(rom, d) == bytes(rom))

        def edit(table, index, column, value):
            dump_dir = tempfile.mkdtemp(dir=d)
            rows = read_tsv(os.path.join(d, table))
            for row in rows:
                if int(row['index']) == index:
                    row[column] = value
            with open(os.path.join(dump_dir, table), 'w', encoding='utf-8',
                      newline='') as f:
                w = csv.DictWriter(f, rows[0].keys(), delimiter='\t',
                                   lineterminator='\n', escapechar='\\',
                                   quoting=csv.QUOTE_NONE)
                w.writeheader()
                w.writerows(rows)
            return apply(rom, dump_dir)

        a = ENTRY + 1 * ENTRY_SIZE
        check('entry 1 encounter 30 -> 31 moves one byte, +2',
              diff(rom, edit('entries.tsv', 1, 'encounter', '31')) == [a + 2])
        a = OFFER + 33 * OFFER_SIZE
        check('offer 33 cost_count 15 -> 16 moves one byte, +9',
              diff(rom, edit('offers.tsv', 33, 'cost_count', '16')) == [a + 9])
        new = edit('offers.tsv', 33, 'speaker1', '6')
        check('a field that straddles bytes (speaker1) reads back alone',
              unpack(offer_raw(new, 33), OFFER_FIELDS)
              == dict(unpack(offer_raw(rom, 33), OFFER_FIELDS), speaker1=6))
        e = unpack(enc_raw(rom, 30), ENC_FIELDS)
        tiles = tile_list(rom, e['_ptr0'], e['_n0'])
        new = edit('encounters.tsv', 30, 'deploy',
                   format_tiles([(1, 1)] + tiles[1:-1]))
        got = unpack(enc_raw(new, 30), ENC_FIELDS)
        check('a shorter deploy list is written and its count follows',
              got['_n0'] == e['_n0'] - 1
              and tile_list(new, got['_ptr0'], got['_n0'])[0] == (1, 1)
              and set(diff(rom, new)) <= {ENC + 30 * ENC_SIZE + 12,
                                          e['_ptr0'], e['_ptr0'] + 1})
        for label, args in (
                ('a longer list', ('encounters.tsv', 30, 'deploy',
                                   format_tiles(tiles + [(0, 0)]))),
                ('a read-only unit_count',
                 ('encounters.tsv', 30, 'unit_count', '1')),
                ('an overlong value', ('entries.tsv', 1, 'offer', '256'))):
            try:
                edit(*args)
                check('%s is refused' % label, False)
            except ValueError as err:
                check('%s is refused (%s)' % (label, err), True)
    return ok


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    rom = open(argv[0], 'rb').read()
    if hashlib.sha1(rom).hexdigest() != ROM_SHA1 and argv[1] != 'dump':
        print('warning: not the pinned ROM; the checks expect the original')
    cmd = argv[1]
    if cmd == 'dump':
        dump(rom, argv[2] if len(argv) > 2 else 'assets/battles')
        return 0
    if cmd == 'check':
        return 0 if checks(rom) else 1
    if cmd == 'roundtrip':
        return 0 if roundtrip(rom) else 1
    if cmd == 'apply' and len(argv) == 4:
        if os.path.abspath(argv[3]) == os.path.abspath(argv[0]):
            raise SystemExit('refusing to write over the source ROM')
        new = apply(rom, argv[2])
        os.makedirs(os.path.dirname(os.path.abspath(argv[3])), exist_ok=True)
        open(argv[3], 'wb').write(new)
        print('%d byte(s) changed -> %s'
              % (sum(a != b for a, b in zip(rom, new)), argv[3]))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
