#!/usr/bin/env python3
"""Check the world map rules and the TSV write path.  No emulator needed.

    python tests/worldmap_data_check.py <rom> [workdir]   # default build/test/worldmap_check

Part 1 asserts that the instructions each rule in docs/formats/game-data.md ("World map") was read
from are where the note says, with the value the note says.  That shows the
note quotes the ROM correctly, not that the reading of the code is right;
worldmap_data_boot.py is the test of that.

Part 2 dumps, applies unedited (must be byte-identical), then edits one cell
of every kind and requires exactly the expected bytes to change.
"""
import csv
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffta.gamedata import worldmap as w
from ffta.core.build import RomBuilder
from ffta.core.find_callers import thumb_bl_graph

# (claim, [(address, halfword)])
INSTRUCTIONS = [
    ('the calendar is 20 days by 5 months',
     [(0x08036102, 0x2813), (0x08036110, 0x2804)]),
    ('clans stay put when the day is odd (day & 1)',
     [(0x08044E6A, 0x2001), (0x08044E6E, 0x2800)]),
    ('behaviour jump table takes 0..5', [(0x08044E88, 0x2805)]),
    ('clans spawn only past story step 4, with at most 3 about',
     [(0x080CF802, 0x2804), (0x080CF826, 0x2F03)]),
    ('a spawned clan lasts 6 days', [(0x080CFA38, 0x200C)]),
    ('shop rank steps at 10 and 20 (halfword 0x02001F6C)',
     [(0x080CC8BA, 0x2809), (0x080CC8C2, 0x2813)]),
    ('shop rank selects item flag 0x10 / 0x20 / 0x40',
     [(0x0806ED54, 0x2210), (0x0806ED5C, 0x2320), (0x0806ED82, 0x2240)]),
    ('card refill: 10..20 cards, cut at 65, 90 and 95 percent',
     [(0x080CBF48, 0x210B), (0x080CBF4E, 0x300A), (0x080CBF84, 0x2840),
      (0x080CBFC8, 0x2859), (0x080CC008, 0x295E)]),
    ('facility entry: the u16 at +2 is what is stored for the screen',
     [(0x0803C5F2, 0x8840)]),
]
# callers: the claims that something happens in one place only
CALLERS = [
    ('the calendar advances only when a path has been walked',
     0x080360F8, [0x08044B22]),
    ('the daily step runs there, on new game, and in one other screen',
     0x080D2E60, [0x08030142, 0x08044B6C, 0x080578C8]),
    ('clan ageing and spawning are part of the daily step',
     0x080CF7F4, [0x080CFCF0]),
    ('card stock is refilled from two places',
     0x080CBF34, [0x08035F70, 0x08124F68]),
]


class Report:
    failed = 0

    def row(self, label, ok, detail=''):
        self.failed += not ok
        print('  [%s] %-60s %s' % ('ok' if ok else 'FAIL', label, detail))


def diff(a, b):
    return {w.B + i for i in range(len(a)) if a[i] != b[i]} \
        if a != b else set()


def read_tsv(path):
    with open(path, encoding='utf-8', newline='') as f:
        r = csv.DictReader(f, delimiter='\t')
        return r.fieldnames, list(r)


def write_tsv(path, cols, rows):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        out = csv.DictWriter(f, cols, delimiter='\t', lineterminator='\n')
        out.writeheader()
        out.writerows(rows)


def apply(rom, indir):
    b = RomBuilder(rom)
    w.apply_tables(b, indir)
    return b.result()


def span(a, n=1):
    return set(range(a, a + n))


def edits(rom):
    """[(file, key columns, column, new text, addresses that must differ)]."""
    card = w.CARD_STOCK + w.CARD_STRIDE * 2 + 40
    old_card = list(w.at(rom, card, 5))
    path1 = next(p for p in w.read_paths(rom) if p['path'] == 1)['points']
    pts = [list(p) for p in path1]
    pts[1][0] += 1
    return [
        ('slots', {'slot': '18'}, 'x', str(w.u8(rom, w.SLOT + 17 * 20) * 8 + 8),
         span(w.SLOT + 17 * 20)),
        ('paths', {'path': '1'}, 'points',
         ' '.join('%d,%d' % tuple(p) for p in pts),
         span(w.u32(rom, w.PATH + 4) + 2)),
        ('locations', {'location': '8'}, 'clan_weight', '9',
         span(w.CLAN_WEIGHT + 7)),
        ('locations', {'location': '8'}, 'days_to_respond', '41',
         span(w.TURF + 8 * w.TURF_STRIDE + 2)),
        ('facilities', {'location': '2'}, 'prison', '1',
         span(w.FACILITY + 3)),
        ('towns', {'location': '2'}, 'fee_surcharge_percent_unfreed', '7',
         span(w.TOWN + 2 * 96 + 64)),
        # behaviour is bits 2..4 of byte 1 of the record
        ('clans', {'location': '8'}, 'behaviour', '3',
         span(w.clan_address(rom, 8) + 1)),
        # goal 's5' = 0x85: bits 5..7 of byte 1 and 0..4 of byte 2
        ('clans', {'location': '9'}, 'goal', 's5',
         span(w.clan_address(rom, 9) + 1, 2)),
        ('clan_chance', {'active_clans': '0'}, 'percent_minus_1', '99',
         span(w.CLAN_CHANCE)),
        ('clan_rules', {'rule': 'clan_lifetime_days'}, 'value', '9',
         span(0x080CFA38)),
        ('treasure', {'record_byte': '8', 'code': '1'}, 'reward', '1',
         span(w.TREASURE[0][0] + 2, 2)),
        ('cards', {'stage': '2'}, 'rare_5pct',
         ' '.join(map(str, [1] + old_card[1:])), span(card)),
    ]


# (file, key, column, text, what is wrong with it)
REFUSED = [
    ('slots', {'slot': '18'}, 'x', '9', 'not a multiple of 8'),
    ('slots', {'slot': '18'}, 'link1', '', 'breaks a path'),
    ('facilities', {'location': '2'}, 'prison', '2', 'no second prison entry'),
    ('clans', {'location': '8'}, 'behaviour', '6', 'past the jump table'),
    ('cards', {'stage': '0'}, 'common_65pct', ' '.join(['0'] * 20),
     'the refill would loop'),
    ('paths', {'path': '1'}, 'points', ' '.join(['0,0'] * 200), 'no room'),
]


def edited_dir(work, name, table, key, column, text):
    """A directory holding the one TSV, with one cell changed."""
    d = os.path.join(work, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    cols, rows = read_tsv(os.path.join(work, 'dump', table + '.tsv'))
    row = next(r for r in rows if all(r[k] == v for k, v in key.items()))
    assert column in cols, (table, column)
    row[column] = text
    write_tsv(os.path.join(d, table + '.tsv'), cols, rows)
    return d


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    work = argv[1] if len(argv) > 1 else 'build/test/worldmap_check'
    r = Report()

    print('instructions the rules were read from')
    for claim, words in INSTRUCTIONS:
        r.row(claim, all(w.u16(rom, a) == v for a, v in words))
    graph = thumb_bl_graph(rom[:0x200000])
    for claim, target, sites in CALLERS:
        got = sorted(graph.get(target, []))
        r.row(claim, got == sites, ' '.join('%08X' % s for s in got))

    print('write path')
    dump = os.path.join(work, 'dump')
    shutil.rmtree(dump, ignore_errors=True)
    w.dump_tables(rom, dump)
    r.row('unedited dump applies byte-identical', apply(rom, dump) == rom)

    every = set()
    for i, (table, key, column, text, want) in enumerate(edits(rom)):
        d = edited_dir(work, 'edit', table, key, column, text)
        got = diff(rom, apply(rom, d))
        # a multi-byte value need not change in every byte
        r.row('%s %s %s' % (table, '/'.join(key.values()), column),
              bool(got) and got <= want,
              ' '.join('%08X' % a for a in sorted(got)))
        every |= got
    r.row('edits touch %d bytes, each inside its own field' % len(every),
          len(every) >= len(edits(rom)))

    for table, key, column, text, why in REFUSED:
        d = edited_dir(work, 'bad', table, key, column, text)
        try:
            apply(rom, d)
            refused = False
        except SystemExit:
            refused = True
        r.row('refused: %s %s (%s)' % (table, column, why), refused)

    with open(argv[0], 'rb') as f:
        r.row('the input ROM is unchanged', f.read() == rom)
    print('%d check(s) FAILED' % r.failed if r.failed else 'all passed')
    return 1 if r.failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
