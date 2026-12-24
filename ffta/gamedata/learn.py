"""The race learn lists as one spreadsheet, one row per entry.

`name_id` is a row of names/ui.tsv and `text_id` the message id of the
description; `ref` is an ability id for types 1 and 4; `ap` is in steps of
10.  Only what differs from the ROM is written.  A list keeps its
length.  docs/formats/game-data.md.

    learn.dump(rom, path)      learn.apply(builder, path)
"""
import csv
import struct

from ffta.core.build import B
from ffta.gamedata.abilities import RACE_LISTS, RACES, race_counts
from ffta.strings.text import decode, pointer_table

UI_NAMES = 0x085567F0
FIELDS = ('name_id', 'text_id', 'ref', 'type', 'ap')
ENTRY = struct.Struct('<HHHBB')


def _lists(rom):
    """[(address, entries)] per race."""
    ptrs = list(struct.unpack_from('<%dI' % RACES, rom, RACE_LISTS - B))
    counts = race_counts(rom)
    counts[0] = (ptrs[1] - ptrs[0]) // ENTRY.size
    return [(ptrs[r], counts[r]) for r in range(RACES)]


def _row(rom, address, i):
    row = dict(zip(FIELDS, ENTRY.unpack_from(rom, address - B + i * ENTRY.size)))
    row['ap'] *= 10
    return row


def pack(row):
    """The 8 bytes of an entry, `row` as the sheet has it (numbers, ap in
    points); ValueError if it does not fit."""
    if row['ap'] % 10:
        raise ValueError('ap is a multiple of 10')
    row = dict(row, ap=row['ap'] // 10)
    try:
        return ENTRY.pack(*[row[k] for k in FIELDS])
    except struct.error as e:
        raise ValueError(str(e))


def dump(rom, path):
    ui = pointer_table(rom, UI_NAMES)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, ('race', 'entry', 'name') + FIELDS,
                           delimiter='\t', lineterminator='\n')
        w.writeheader()
        for race, (address, count) in enumerate(_lists(rom)):
            for i in range(count):
                row = _row(rom, address, i)
                name = (decode(rom, ui[row['name_id']])
                        if row['name_id'] < len(ui) else '')
                w.writerow(dict(row, race=race, entry=i, name=name))


def apply(builder, path):
    """Returns how many entries changed."""
    lists, total = _lists(builder.src), 0
    with open(path, encoding='utf-8-sig', newline='') as f:
        for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
            try:
                race, i = int(row['race']), int(row['entry'])
                if not 0 <= race < RACES or not 0 <= i < lists[race][1]:
                    raise ValueError('race %d has no entry %d' % (race, i))
                old = _row(builder.src, lists[race][0], i)
                new = {k: int(row[k], 0) for k in FIELDS}
                if new == old:
                    continue
                builder.write(lists[race][0] + i * ENTRY.size, pack(new))
                total += 1
            except (ValueError, KeyError, TypeError) as e:
                raise ValueError('%s line %d: %s' % (path, line, e))
    return total
