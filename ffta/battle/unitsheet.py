"""The units of the shipped encounters as one TSV: edit them, or add some.

One row per unit, keyed by (encounter, unit).  A row that is left out changes
nothing; a unit number one past the end of a list adds a unit, a copy of the
one before it with the row's values.  A row whose kind is `-` deletes its unit;
the other rows keep their numbers.  An empty cell changes nothing.

Record layout: docs/formats/battles.md.
"""
import csv
import struct

from ffta.battle.encounters import B, UNIT

# column: (offset in the record, struct format).  New columns go at the end.
AT = {'kind': (0x00, 'B'), 'job': (0x01, 'B'), 'level': (0x03, 'B'),
      'x': (0x05, 'B'), 'y': (0x06, 'B'), 'facing': (0x07, 'B'),
      **{'equip%d' % i: (0x08 + 2 * i, 'H') for i in range(5)},
      'job2': (0x02, 'B'), 'level_random': (0x04, 'B'),
      'hidden_item': (0x12, 'H'), 'reaction': (0x28, 'B'),
      'support': (0x29, 'B'), 'flags': (0x2A, 'H'), 'name_id': (0x2C, 'B'),
      'title_id': (0x2D, 'B')}
MASK = slice(0x14, 0x28)            # mastered abilities
OLD = (['kind', 'job', 'level', 'x', 'y', 'facing']
       + ['equip%d' % i for i in range(5)] + ['abilities'])
EXTRA = [c for c in AT if c not in OLD]
COLUMNS = ['encounter', 'unit'] + OLD + EXTRA
LIMITS = {'facing': 3}
GONE = '-'                          # the kind of a deleted unit
JUDGES = 29                         # encounter whose units are used by number


def fields(record):
    row = {c: struct.unpack_from('<' + f, record, at)[0]
           for c, (at, f) in AT.items()}
    row['abilities'] = record[MASK].hex()
    return row


def dump(rom, path):
    from ffta.core.build import RomBuilder
    b = RomBuilder(rom)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, COLUMNS, delimiter='\t', lineterminator='\n')
        w.writeheader()
        for e in range(1, b.enc_count + 1):
            for k, record in enumerate(b.get_units(e)):
                w.writerow(dict(fields(record), encounter=e, unit=k))


def set_field(record, column, text, job_end):
    """Put one cell's text into a unit record (a bytearray)."""
    if column == 'abilities':
        value = bytes.fromhex(text)
        if len(value) != 20:
            raise ValueError('abilities is 40 hex digits')
        record[MASK] = value
        return
    value = int(text, 0)
    at, form = AT[column]
    top = LIMITS.get(column, (1 << 8 * struct.calcsize(form)) - 1)
    if column in ('job', 'job2'):
        top = job_end - 1
    if not 0 <= value <= top:
        raise ValueError('%s is 0..%d, not %d' % (column, top, value))
    struct.pack_into('<' + form, record, at, value)


def apply(builder, path):
    """Write what differs from the ROM.  Returns the units changed, added or
    deleted."""
    lists, grown, seen, total = {}, set(), set(), 0
    gone = {}                       # encounter -> numbers of deleted units
    with open(path, encoding='utf-8-sig', newline='') as f:
        for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
            try:
                e, k = int(row.pop('encounter')), int(row.pop('unit'))
                if (e, k) in seen:
                    raise ValueError('encounter %d unit %d appears twice'
                                     % (e, k))
                seen.add((e, k))
                if e not in lists:
                    lists[e] = builder.get_units(e)
                units = lists[e]
                if not 0 <= k <= len(units) or not units:
                    raise ValueError('encounter %d has units 0..%d'
                                     % (e, len(units) - 1))
                new = k == len(units)
                if (row.get('kind') or '').strip() == GONE:
                    if e == JUDGES:
                        raise ValueError('the judges are used by number: a unit '
                                         'of encounter %d cannot be deleted' % e)
                    if new:
                        raise ValueError('there is no unit %d to delete' % k)
                    gone.setdefault(e, set()).add(k)
                    total += 1
                    continue
                record = bytearray(units[-1] if new else units[k])
                old = fields(record)
                for column, text in row.items():
                    if column not in old:
                        raise ValueError('unknown column %r' % column)
                    if text is None:
                        raise ValueError('column %r is missing' % column)
                    if text.strip() not in ('', str(old[column])):
                        set_field(record, column, text.strip(), builder.job_end)
                if new:
                    units.append(bytes(record))
                    grown.add(e)
                    total += 1
                elif bytes(record) != units[k]:
                    units[k] = bytes(record)
                    total += 1
            except (ValueError, KeyError, IndexError, TypeError) as err:
                raise ValueError('%s line %d: %s' % (path, line, err))
    for e, units in sorted(lists.items()):
        if e in gone:
            # newbattle names a unit to copy by its number before this
            builder.units_before[e] = list(units)
            units = [u for k, u in enumerate(units) if k not in gone[e]]
            if not units:
                raise ValueError('%s: encounter %d would have no unit'
                                 % (path, e))
            builder.set_units(e, units)
            continue
        if e in grown:
            builder.set_units(e, units)
            continue
        address = builder.u32(builder._enc(e) + 4)
        for k, (now, was) in enumerate(zip(units, builder.get_units(e))):
            if now != was:
                builder.write(address + k * UNIT, now)
    builder.commit_units()
    return total
