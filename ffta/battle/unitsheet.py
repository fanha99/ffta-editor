"""The units of the shipped encounters as one TSV: edit them, or add some.

One row per unit, keyed by (encounter, unit).  A row that is left out changes
nothing; a unit number one past the end of a list adds a unit, a copy of the
one before it with the row's values.

Record layout: docs/formats/battles.md.
"""
import csv
import struct

from ffta.battle.encounters import B, UNIT

COLUMNS = (['encounter', 'unit', 'kind', 'job', 'level', 'x', 'y', 'facing']
           + ['equip%d' % i for i in range(5)] + ['abilities'])
BYTES = {'kind': 0, 'job': 1, 'level': 3, 'x': 5, 'y': 6, 'facing': 7}
LIMITS = {'facing': 3}


def fields(record):
    row = {k: record[at] for k, at in BYTES.items()}
    for i, v in enumerate(struct.unpack_from('<5H', record, 8)):
        row['equip%d' % i] = v
    row['abilities'] = record[0x14:0x28].hex()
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


def _set(record, column, text, job_end):
    if column == 'abilities':
        value = bytes.fromhex(text)
        if len(value) != 20:
            raise ValueError('abilities is 40 hex digits')
        record[0x14:0x28] = value
        return
    value = int(text, 0)
    top = LIMITS.get(column, 0xFFFF if column.startswith('equip') else 0xFF)
    if column == 'job':
        top = job_end - 1
    if not 0 <= value <= top:
        raise ValueError('%s is 0..%d, not %d' % (column, top, value))
    if column.startswith('equip'):
        struct.pack_into('<H', record, 8 + 2 * int(column[5:]), value)
    else:
        record[BYTES[column]] = value


def apply(builder, path):
    """Write what differs from the ROM.  Returns the units changed or added."""
    lists, grown, seen, total = {}, set(), set(), 0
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
                record = bytearray(units[-1] if new else units[k])
                old = fields(record)
                for column, text in row.items():
                    if column not in old:
                        raise ValueError('unknown column %r' % column)
                    if text is None:
                        raise ValueError('column %r is missing' % column)
                    if text.strip() != str(old[column]):
                        _set(record, column, text.strip(), builder.job_end)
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
        if e in grown:
            builder.set_units(e, units)
            continue
        address = builder.u32(builder._enc(e) + 4)
        for k, (now, was) in enumerate(zip(units, builder.get_units(e))):
            if now != was:
                builder.write(address + k * UNIT, now)
    builder.commit_units()
    return total
