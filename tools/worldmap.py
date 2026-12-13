#!/usr/bin/env python3
"""FFTA world map: slots, paths, locations and what hangs off them.

    python tools/worldmap.py <rom> [outdir]   # read-only; writes assets/worldmap/

Two different index spaces, and mixing them up is the easy mistake:

  slot      1..30, a fixed place on the world map picture (x, y, paths)
  location  1..30, Bervenia Palace .. Ambervale (units string 717 + n)

The ROM holds the slots and the locations.  Which location sits in which slot
is save data: 30 records of 12 bytes at 0x02002CC0 (+1 flags: 1 placed,
2 freed, 4 treasure, 8 under attack; +3 slot; +8..+0xB treasure codes).

Code read off the ROM and fftadecomp (unlicensed: facts only, no code taken):
func_0803616C (cursor -> slot), func_0803AD08 / func_0803A958 (neighbours and
treasure), func_0804BD4C and 0x0804BC20 (path points, route search),
func_0803D290 (names), func_0803CDAC (town menu), func_080CFAD4 (turf
attacks), func_080CF7F4 (wandering clans), func_080CEC78 (mission fee),
func_080D1E70 (mission effects).
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from literals import pointers_to
from messages import read_bank
from text import decode, pointer_table

B = 0x08000000
OUT = 'assets/worldmap'
N = 30                                      # locations, and slots

SLOT, SLOT_STRIDE = 0x08391E40, 20          # x, y, 4 x (path, slot-1, 0, 0)
PATH, PATHS = 0x083931B0, 45                # {u32 points, u32 ptr to s8 dx,dy}
CRC_TABLE = 0x08393318                      # what follows the path table
TYPE = 0x08391CA4                           # u32 per location
LABEL_WIDTH = 0x08391DE4                    # u8 per location, tiles - 5
LABEL_TILE = 0x08391E02                     # u16 per location
DESC_ID = 0x0839191C                        # u16[1 + 30] global message ids
MSG_RANGES = 0x0836DA1C                     # 11 x {u8 kind,u8,u16 lo,u16 hi,2}
MSG_BANKS = 0x0836D6A0                      # bank pointer = [(kind - 10) * 4]
TREASURE = [(0x08391BBC, 5, 'four neighbours of one type', 8),
            (0x08391BD0, 6, 'three of one type', 9),
            (0x08391BE8, 8, 'two of one type', 10)]
TREASURE_PAIRS, PAIRS = 0x08391C08, 28      # two of one type and two of another
TREASURE_POOL, POOL = 0x08391C78, 22        # u16; random codes 0x81..0x95
FACILITY = 0x08391D1C                       # 8 bytes per town, locations 2..6
FACILITIES = ['pub', 'shop', 'prison', 'card keeper', 'monster bank']
TOWN = 0x08528984                           # 96 bytes, row = location
TURF, TURF_STRIDE = 0x085653F0, 38          # row = location
CLAN_CHANCE, CLAN_WEIGHT = 0x08563A4C, 0x08563A50
REF, REF_STRIDE = 0x08563A70, 12            # +0 location
LOC_REF = 225                               # record 225 + location
MISSION, MISSION_STRIDE, MISSIONS = 0x0855AE4C, 0x46, 512
ENC, ENC_STRIDE = 0x0854CD54, 0x28
ITEM, ITEM_STRIDE, ITEMS = 0x0851D180, 0x20, 376
UNIT_NAMES, MISSION_NAMES = 0x08526680, 0x0855A64C
NAME_BASE = 717                             # units string of location n

# instructions that hold constants: (address, halfword)
NEWGAME = [(0x08030126, 0x2000), (0x08030128, 0x2100),     # movs r0, r1
           (0x08030130, 0x2000), (0x08030132, 0x2100)]
NEWGAME_AWARD = 0x080306D4                                 # movs r1, #loc

# mission effect ids
VAR_SYMBOL = 0x680                          # variable 0x80 = location awarded
FLAG_AREA = 0x580                           # flag 0x580 + location

TYPE_NAMES = {1: 'plains', 2: 'forest', 3: 'desert', 4: 'water/bog',
              5: 'mountain', 6: 'cave', 7: 'town', 8: 'jagd'}   # our labels


def at(rom, addr, n):
    return rom[addr - B:addr - B + n]


def u8(rom, a):
    return rom[a - B]


def u16(rom, a):
    return struct.unpack_from('<H', rom, a - B)[0]


def u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def read_slots(rom):
    out = []
    for i in range(N):
        r = at(rom, SLOT + SLOT_STRIDE * i, SLOT_STRIDE)
        links = [{'path': r[2 + 4 * k], 'slot': r[3 + 4 * k] + 1}
                 for k in range(4) if r[2 + 4 * k]]
        out.append({'slot': i + 1, 'x': r[0] * 8, 'y': r[1] * 8,
                    'links': links, 'tail': r[18:20].hex()})
    return out


def read_paths(rom):
    out = []
    for i in range(PATHS):
        n, ptr = u32(rom, PATH + 8 * i), u32(rom, PATH + 8 * i + 4)
        raw = at(rom, ptr, 2 * n)
        pts = [list(struct.unpack_from('bb', raw, 2 * k)) for k in range(n)]
        out.append({'path': i + 1, 'length': n, 'addr': ptr, 'points': pts})
    return out


def descriptions(rom):
    """({location: (message id, text)}, the range row that covers them)."""
    ids = [u16(rom, DESC_ID + 2 * i) for i in range(N + 1)]
    ranges = [(u8(rom, MSG_RANGES + 8 * i), u16(rom, MSG_RANGES + 8 * i + 2),
               u16(rom, MSG_RANGES + 8 * i + 4)) for i in range(11)]
    hit = next((r for r in ranges if r[1] <= ids[1] <= r[2]), None)
    out = {}
    if hit:
        _, msgs = read_bank(rom, u32(rom, MSG_BANKS + 4 * (hit[0] - 10)))
        for loc in range(1, N + 1):
            m = msgs[ids[loc] - hit[1]]
            m = msgs[m['duplicate_of']] if 'duplicate_of' in m else m
            text = m.get('text', '').replace('@a@c', '').replace('@p@c', '\n')
            out[loc] = (ids[loc], ' '.join(text.split()))
    return out, hit


def read_ref(rom, i):
    loc, ident, first, second = struct.unpack_from(
        '<BBHH', rom, REF - B + REF_STRIDE * i)
    return {'location': loc, 'identifier': ident,
            'encounters': [e for e in (first, second) if e],
            'selector': u8(rom, REF + REF_STRIDE * i + 6)}


def read_missions(rom, names):
    out = []
    for i in range(MISSIONS):
        a = MISSION + MISSION_STRIDE * i
        eff = [struct.unpack_from('<HBb', rom, a - B + 0x12 + 4 * k)
               for k in range(4)]
        ref = u8(rom, a + 0x45)
        out.append({'id': i, 'name': names[i] if i < len(names) else '',
                    'ref': ref, 'location': read_ref(rom, ref)['location'],
                    'success': eff[:2], 'failure': eff[2:]})
    return out


def read_turf(rom, loc):
    a = TURF + TURF_STRIDE * loc
    return {'interval': u8(rom, a + 1), 'days_to_respond': u16(rom, a + 2),
            'help_mission': u16(rom, a + 4), 'unknown_06': u8(rom, a + 6),
            # index = number of freed areas; 100 - value is the attack %
            'safe_percent': list(at(rom, a + 7, 31))}


def read_town(rom, loc):
    a = TOWN + 96 * loc
    mask = u32(rom, a)
    stock = [u16(rom, a + 4 + 2 * k) for k in range(30)]
    return {'discount_item_types': [t + 1 for t in range(32) if mask >> t & 1],
            'items_by_freed_areas': {k + 1: v for k, v in enumerate(stock) if v},
            'fee_surcharge_percent_unfreed': u16(rom, a + 64),
            'fee_discount_percent_by_freed': list(at(rom, a + 66, 30))}


def new_game(rom):
    ops = [u16(rom, a) for a, _ in NEWGAME]
    ok = all(u16(rom, a) & 0xFF00 == want for a, want in NEWGAME)
    placed = {(ops[0] & 0xFF) + 1: (ops[1] & 0xFF) + 1,
              (ops[2] & 0xFF) + 1: (ops[3] & 0xFF) + 1}
    op = u16(rom, NEWGAME_AWARD)
    return placed, op & 0xFF, ok and op & 0xFF00 == 0x2100


def decode_all(rom):
    names = [decode(rom, p) for p in pointer_table(rom, UNIT_NAMES)]
    mnames = [decode(rom, p) for p in pointer_table(rom, MISSION_NAMES)]
    missions = read_missions(rom, mnames)
    desc, desc_range = descriptions(rom)
    placed, first_award, newgame_ok = new_game(rom)

    def item(i):
        if not 0 < i < ITEMS:
            return 'mission item %d' % (i - ITEMS + 1) if i >= ITEMS else ''
        return names[u16(rom, ITEM + ITEM_STRIDE * i)]

    locations = []
    for loc in range(1, N + 1):
        ref = read_ref(rom, LOC_REF + loc)
        row = {
            'location': loc,
            'name': names[NAME_BASE + loc],
            'type': u32(rom, TYPE + 4 * (loc - 1)),
            'label_tiles': u8(rom, LABEL_WIDTH + loc - 1) + 5,
            'label_tile_offset': u16(rom, LABEL_TILE + 2 * (loc - 1)),
            'description_id': desc.get(loc, (0, ''))[0],
            'description': desc.get(loc, (0, ''))[1],
            'battle_record': LOC_REF + loc,
            'encounters': ref['encounters'],
            'maps': [u8(rom, ENC + ENC_STRIDE * e + 2)
                     for e in ref['encounters']],
            'clan_weight': u8(rom, CLAN_WEIGHT + loc - 1),
            'turf': read_turf(rom, loc),
            'awarded_by': [m['id'] for m in missions
                           if (VAR_SYMBOL, 3, loc) in m['success']],
            'area_enabled_by': [m['id'] for m in missions
                                if (FLAG_AREA + loc, 3, 1) in m['success']],
            'area_cleared_by': [m['id'] for m in missions
                                if (FLAG_AREA + loc, 3, 0) in m['success']],
            'missions_referring': [m['id'] for m in missions
                                   if m['location'] == loc],
        }
        if row['type'] == 7:
            f = at(rom, FACILITY + 8 * (loc - 2), 8) if loc >= 2 else bytes(8)
            row['facilities'] = {n: f[1 + k] for k, n in enumerate(FACILITIES)
                                 if f[1 + k]}
            if loc >= 2:
                row['town'] = read_town(rom, loc)
        locations.append(row)

    treasure = []
    for base, count, rule, byte in TREASURE:
        for k in range(count):
            t, pad, it = struct.unpack_from('<BBH', rom, base - B + 4 * k)
            treasure.append({'record_byte': byte, 'code': k + 1, 'rule': rule,
                             'types': [t], 'pad': pad, 'reward': it,
                             'reward_name': item(it)})
    for k in range(PAIRS):
        a, b, it = struct.unpack_from('<BBH', rom,
                                      TREASURE_PAIRS - B + 4 * k)
        treasure.append({'record_byte': 11, 'code': k + 1,
                         'rule': 'two and two', 'types': [a, b], 'pad': 0,
                         'reward': it, 'reward_name': item(it)})
    pool = [u16(rom, TREASURE_POOL + 2 * k) for k in range(POOL)]

    return {
        'slots': read_slots(rom),
        'paths': read_paths(rom),
        'locations': locations,
        'treasure': treasure,
        'treasure_pool': [{'code': 0x81 + k, 'reward': v, 'name': item(v)}
                          for k, v in enumerate(pool) if v],
        'locked_slots': {'9': 'Ambervale', '28': 'Bervenia Palace'},
        'clan_spawn_percent_by_count': list(at(rom, CLAN_CHANCE, 4)),
        'new_game': {'placed_location_to_slot': placed,
                     'first_award': first_award, 'constants_ok': newgame_ok},
    }, {'missions': missions, 'desc_range': desc_range, 'pool': pool}


# ----------------------------------------------------------------- checks

class Checks:
    def __init__(self):
        self.failed = 0

    def row(self, label, ok, detail):
        self.failed += not ok
        print('  [%s] %-60s %s' % ('ok' if ok else 'FAIL', label, detail))


def reciprocal(rom, bias):
    """Paths named by exactly two slots that also name each other."""
    links = {}
    for i in range(N):
        r = at(rom, SLOT + SLOT_STRIDE * i, SLOT_STRIDE)
        for k in range(4):
            if r[2 + 4 * k]:
                links.setdefault(r[2 + 4 * k], []).append(
                    (i + 1, r[3 + 4 * k] + bias))
    return sum(1 for v in links.values()
               if len(v) == 2 and v[0] == v[1][::-1])


def geometry(data, shift):
    """(exact, within one pixel): polyline end against the two slots."""
    slots, paths = data['slots'], data['paths']
    exact = near = 0
    for p in paths:
        ends = [s for s in slots
                if any(l['path'] == p['path'] for l in s['links'])]
        if len(ends) != 2:
            continue
        a, b = ends
        last = paths[(p['path'] - 1 + shift) % len(paths)]['points'][-1]
        dx, dy = b['x'] - a['x'] - last[0], b['y'] - a['y'] - last[1]
        exact += dx == 0 and dy == 0
        near += abs(dx) <= 1 and abs(dy) <= 1
    return exact, near


def run_checks(rom, data, extra):
    c = Checks()
    locs = data['locations']
    missions = extra['missions']
    by_name = {l['name']: l['location'] for l in locs}

    print('slots and paths')
    got, ctl = reciprocal(rom, 1), reciprocal(rom, 0)
    c.row('45 paths, each in two slots naming each other', got == PATHS
          and ctl == 0, '%d/45; control (neighbour not 0-based) %d' % (got, ctl))
    ex, near = geometry(data, 0)
    cex, cnear = geometry(data, 1)
    c.row('polyline ends on the other slot (1 px tolerance)',
          near == PATHS and cnear <= 2,
          '%d/45 (%d exact); control (next path) %d' % (near, ex, cnear))
    p = data['paths']
    abut = sum(a['addr'] + 2 * a['length'] == b['addr'] for a, b in zip(p, p[1:]))
    c.row('point lists abut and end at the path table', abut == PATHS - 1
          and p[-1]['addr'] + 2 * p[-1]['length'] == PATH
          and PATH + 8 * PATHS == CRC_TABLE,
          '%d/44, last ends 0x%08X' % (abut, p[-1]['addr'] + 2 * p[-1]['length']))

    print('locations')
    rng = extra['desc_range']
    c.row('description ids fill one message range exactly', rng is not None
          and rng[2] - rng[1] + 1 == N
          and [l['description_id'] for l in locs] == list(range(rng[1], rng[2] + 1)),
          str(rng))
    for word, fac in (('prison', 'prison'), ('monster bank', 'monster bank')):
        said = [l['name'] for l in locs
                if word in l['description'].lower().replace('\n', ' ')]
        has = [l['name'] for l in locs if fac in l.get('facilities', {})]
        c.row('town menu %s = the town whose text says so' % fac,
              said == has and len(has) == 1, '%s / %s' % (has, said))
    towns = [l['location'] for l in locs if l['type'] == 7]
    jagd = [l['location'] for l in locs if l['name'].startswith('Jagd ')]
    c.row('type 7 = the six towns, type 8 = the three "Jagd" places',
          towns == [1, 2, 3, 4, 5, 6]
          and jagd == [l['location'] for l in locs if l['type'] == 8],
          '%s %s' % (towns, jagd))
    w = [l['label_tiles'] for l in locs]
    off = [l['label_tile_offset'] for l in locs]
    fit = sum(off[i + 1] - off[i] == 2 * w[i] for i in range(N - 1))
    ctl = sum(off[i + 1] - off[i] == 2 * w[i + 1] for i in range(N - 1))
    c.row('name banner offsets step by twice the width', fit == N - 1
          and ctl < N - 1, '%d/29; control (next width) %d' % (fit, ctl))

    print('battles')
    good = sum(read_ref(rom, LOC_REF + i)['location'] == i
               and read_ref(rom, LOC_REF + i)['selector'] == i
               for i in range(1, N + 1))
    ctl = sum(read_ref(rom, i)['location'] == i for i in range(1, N + 1))
    c.row('record 225+n of 0x08563A70 belongs to location n', good == N
          and ctl < 5, '%d/30; control (record n) %d' % (good, ctl))
    enc = [e for l in locs for e in l['encounters']]
    c.row('their encounter ids are 60 consecutive distinct ids',
          len(set(enc)) == 60 and max(enc) - min(enc) == 59,
          '%d..%d, %d distinct' % (min(enc), max(enc), len(set(enc))))
    helps = [l for l in locs if l['turf']['help_mission']]

    def help_hits(step):
        n = 0
        for l in helps:
            loc = (l['location'] - 7 + step) % 24 + 7
            m = missions[locs[loc - 1]['turf']['help_mission']]
            n += m['name'].startswith('Help') and m['location'] == l['location']
        return n
    c.row('turf row -> "Help" mission -> reference record -> same place',
          len(helps) == 23 and help_hits(0) == 23 and help_hits(1) == 0,
          '%d/%d; control (next row) %d' % (help_hits(0), len(helps),
                                            help_hits(1)))

    print('missions that change the map')
    ng = data['new_game']
    awarded = {l['location'] for l in locs if l['awarded_by']}
    start = set(ng['placed_location_to_slot']) | {ng['first_award']}
    c.row('new-game instructions are the expected movs', ng['constants_ok'],
          'placed %s, first award %d' % (ng['placed_location_to_slot'],
                                         ng['first_award']))
    c.row('new game + mission awards cover all 30, no overlap',
          awarded | start == set(range(1, N + 1)) and not awarded & start,
          '%d awarded, start %s' % (len(awarded), sorted(start)))
    free = [l for l in locs if l['area_cleared_by']
            and missions[l['area_cleared_by'][-1]]['id'] >= 255]
    ids = sorted(l['area_cleared_by'][-1] for l in free)
    c.row('one area mission for each of locations 7..30',
          [l['location'] for l in free] == list(range(7, 31))
          and ids == list(range(255, 279)), '%d, missions %d..%d'
          % (len(free), ids[0], ids[-1]))
    named = [(by_name[n], l['location']) for l in free for n in by_name
             if n == missions[l['area_cleared_by'][-1]]['name']]
    c.row('area missions named as a place clear that place',
          len(named) >= 12 and all(a == b for a, b in named),
          '%d/%d' % (sum(a == b for a, b in named), len(named)))

    print('treasure')
    pairs = {frozenset(t['types']) for t in data['treasure']
             if t['record_byte'] == 11 and len(set(t['types'])) == 2}
    c.row('the two-and-two table is every pair of the 8 types',
          len(pairs) == PAIRS and set().union(*pairs) == set(range(1, 9)),
          '%d distinct pairs' % len(pairs))
    one = sorted(t['types'][0] for t in data['treasure']
                 if t['record_byte'] == 10)
    c.row('the two-of-a-kind table has each type once', one == list(range(1, 9)),
          str(one))
    pool = extra['pool']
    c.row('random pool: 21 rewards then zero (codes are rand % 21)',
          all(pool[:21]) and pool[21] == 0, '%d' % sum(map(bool, pool)))

    print('code loads each table')
    tables = [SLOT, PATH, TYPE, LABEL_WIDTH, LABEL_TILE, DESC_ID, TREASURE_PAIRS,
              TREASURE_POOL, FACILITY, TURF, CLAN_CHANCE, CLAN_WEIGHT,
              TREASURE[0][0], TREASURE[1][0], TREASURE[2][0]]
    loaded = sum(bool(pointers_to(rom, t, t + 1)[0]) for t in tables)
    c.row('a PC-relative load holds each table base', loaded == len(tables),
          '%d/%d' % (loaded, len(tables)))
    return c.failed


# ----------------------------------------------------------------- output

def write(data, extra, out):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'worldmap.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1)

    def tsv(name, head, rows):
        with open(os.path.join(out, name), 'w', encoding='utf-8') as f:
            for r in [head] + rows:
                f.write('\t'.join(str(x) for x in r) + '\n')

    mn = [m['name'] for m in extra['missions']]

    def ms(ids):
        return ', '.join('%d %s' % (i, mn[i]) for i in ids)

    tsv('locations.tsv',
        ['location', 'name', 'type', 'type label', 'encounters', 'maps',
         'facilities', 'awarded by', 'area enabled by', 'area cleared by',
         'help mission', 'days', 'attack interval', 'missions referring',
         'description'],
        [[l['location'], l['name'], l['type'], TYPE_NAMES.get(l['type'], '?'),
          l['encounters'], l['maps'], ', '.join(l.get('facilities', {})),
          ms(l['awarded_by']), ms(l['area_enabled_by']),
          ms(l['area_cleared_by']), l['turf']['help_mission'],
          l['turf']['days_to_respond'], l['turf']['interval'],
          len(l['missions_referring']), l['description'].replace('\n', ' ')]
         for l in data['locations']])
    tsv('slots.tsv', ['slot', 'x', 'y', 'neighbours (slot:path)'],
        [[s['slot'], s['x'], s['y'],
          ' '.join('%d:%d' % (l['slot'], l['path']) for l in s['links'])]
         for s in data['slots']])
    tsv('paths.tsv', ['path', 'length', 'points (dx,dy from lower slot)'],
        [[p['path'], p['length'],
          ' '.join('%d,%d' % tuple(q) for q in p['points'])]
         for p in data['paths']])
    tsv('treasure.tsv', ['record byte', 'code', 'rule', 'types', 'reward', 'name'],
        [[t['record_byte'], t['code'], t['rule'], t['types'], t['reward'],
          t['reward_name']] for t in data['treasure']]
        + [['any', t['code'], 'random', '', t['reward'], t['name']]
           for t in data['treasure_pool']])


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    out = argv[1] if len(argv) > 1 else OUT
    data, extra = decode_all(rom)
    failed = run_checks(rom, data, extra)
    write(data, extra, out)
    print('%d locations, %d slots, %d paths -> %s'
          % (len(data['locations']), len(data['slots']), len(data['paths']), out))
    if failed:
        print('%d check(s) FAILED' % failed)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
