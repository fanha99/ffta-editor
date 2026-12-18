#!/usr/bin/env python3
"""Jobs, abilities, items and missions out to a spreadsheet, and back into the ROM.

    python tools/stats.py <rom> dump  DIR
    python tools/stats.py <rom> apply DIR OUT.gba

`dump` writes DIR/jobs.tsv, abilities.tsv, items.tsv and missions.tsv, one row
per record.  Edit any cell and `apply`.  Only the bits of fields that differ from the ROM are
written, so an unedited dump applies to a byte-identical image, and the parts
of a record nobody has decoded are never touched.  The `name` column is there
to read by; it is not written.

What a value may be is checked here only as far as the field is understood:
it must fit the field, and an index must point inside its table.  Whether the
game *likes* a value is what a boot test is for.

The layouts are the ones tools/jobs.py, abilities.py, items.py and missions.py
verify.
"""
import csv
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from abilities import ABILITY, ABILITY_COUNT, ABILITY_STRIDE, EFFECT_COUNT
from abilities import UI_NAMES, UNIT_NAMES
from build import B, RomBuilder
from items import FIELDS as ITEM_LAYOUT, ITEM, ITEM_COUNT, ITEM_STRIDE
from jobs import COUNT as JOB_COUNT, JOB, STRIDE as JOB_STRIDE
from missions import COUNT as MISSION_COUNT, FIELDS as MISSION_FIELDS
from missions import MISSION, NAMES as MISSION_NAMES
from missions import STRIDE as MISSION_STRIDE
from text import decode, pointer_table


def u8(name, off, lo=0, hi=255, scale=1):
    return (name, off, 0, 8, lo, hi, scale)


def u16(name, off, hi=0xFFFF):
    return (name, off, 0, 16, 0, hi, 1)


def bits(name, off, bit, width, hi=None):
    return (name, off, bit, width, 0, (1 << width) - 1 if hi is None else hi, 1)


ELEMENTS = ['fire', 'wind', 'earth', 'water', 'ice', 'lightning', 'holy',
            'dark']

JOB_FIELDS = (
    [u8('race', 0x04, 0, 23), u16('sprite', 0x07, 247), u8('portrait', 0x0D),
     u8('command_set', 0x10), u8('innate_element', 0x11, 0, 8)]
    # 0 weak, 1 normal, 2 and 3 stronger
    + [bits('resist_' + e, 0x12, 3 + 3 * i, 3, 3)
       for i, e in enumerate(ELEMENTS)]
    + [bits('status_resist', 0x16, 0, 7),
       u8('hp', 0x17), u8('mp', 0x18), u8('speed', 0x19),
       bits('attack', 0x1A, 0, 12), bits('defence', 0x1B, 4, 12),
       bits('power', 0x1D, 0, 12), bits('resistance', 0x1E, 4, 12)]
    + [u8('grow_' + n, 0x20 + i) for i, n in enumerate(
        ['hp', 'mp', 'speed', 'attack', 'defence', 'power', 'resistance'])]
    + [u8('move', 0x28), u8('jump', 0x29), u8('evade', 0x2A),
       u8('equip_set', 0x2D), u8('first_ability', 0x2E),
       u8('last_ability', 0x2F), u8('requirement', 0x30, 0, 19),
       u8('unarmed_attack', 0x33)])

ABILITY_FIELDS = [
    u8('element', 0x02, 0, 8), u8('ap', 0x03, 0, 2550, scale=10),
    u8('mp', 0x04), u8('weapon_use', 0x05, 0, 3), u8('range', 0x06),
    u8('range_vertical', 0x07), u8('range_shape', 0x08, 0, 7),
    u8('area', 0x09), u8('area_vertical', 0x0A), u8('power', 0x0B),
    u8('effect1', 0x0C, 0, EFFECT_COUNT - 1),
    u8('effect2', 0x0D, 0, EFFECT_COUNT - 1),
    u8('effect3', 0x0E, 0, EFFECT_COUNT - 1),
    ('flags', 0x10, 0, 32, 0, 0xFFFFFFFF, 1),
    u16('animation', 0x14), u8('ai_class', 0x19, 0, 3),
    u8('ai_percent', 0x1A, 0, 100)]

def _item_field(name, off, fmt):
    code = fmt[-1]
    width = {'b': 8, 'B': 8, 'h': 16, 'H': 16}[code]
    lo = -(1 << width - 1) if code.islower() else 0
    hi = (1 << width - 1) - 1 if code.islower() else (1 << width) - 1
    return (name, off, 0, width, lo, hi, 1)


# The text ids and the bytes that are zero in every record are left out.
ITEM_FIELDS = [_item_field(*f) for f in ITEM_LAYOUT
               if f[0] not in ('name_id', 'description_id')
               and not f[0].startswith('byte_')]


# table -> (base, stride, count, fields, string table of the u16 name at +0)
TABLES = {
    'jobs': (JOB, JOB_STRIDE, JOB_COUNT, JOB_FIELDS, UNIT_NAMES),
    'abilities': (ABILITY, ABILITY_STRIDE, ABILITY_COUNT, ABILITY_FIELDS,
                  UI_NAMES),
    'items': (ITEM, ITEM_STRIDE, ITEM_COUNT, ITEM_FIELDS, UNIT_NAMES),
    'missions': (MISSION, MISSION_STRIDE, MISSION_COUNT, MISSION_FIELDS,
                 MISSION_NAMES),
}


def _span(bit, width):
    return (bit + width + 7) // 8


def read_field(rec, field):
    _, off, bit, width, _, _, scale = field
    raw = int.from_bytes(rec[off:off + _span(bit, width)], 'little')
    value = raw >> bit & ((1 << width) - 1)
    if field[4] < 0 and value >> (width - 1):     # two's complement
        value -= 1 << width
    return value * scale


def write_field(buf, start, field, value):
    name, off, bit, width, lo, hi, scale = field
    if not lo <= value <= hi:
        raise ValueError('%s: %d is outside %d..%d' % (name, value, lo, hi))
    if value % scale:
        raise ValueError('%s: %d is not a multiple of %d' % (name, value,
                                                             scale))
    at, n = start + off, _span(bit, width)
    raw = int.from_bytes(buf[at:at + n], 'little')
    mask = ((1 << width) - 1) << bit
    stored = (value // scale & ((1 << width) - 1)) << bit
    buf[at:at + n] = (raw & ~mask | stored).to_bytes(n, 'little')


def rows(rom, table):
    """[{id, name, field: value}] for every record of a table."""
    base, stride, count, fields, strings = TABLES[table]
    names = [decode(rom, p) for p in pointer_table(rom, strings)]
    out = []
    for i in range(count):
        rec = rom[base - B + i * stride:][:stride]
        n = struct.unpack_from('<H', rec, 0)[0]
        row = {'id': i, 'name': names[n] if n < len(names) else ''}
        row.update((f[0], read_field(rec, f)) for f in fields)
        out.append(row)
    return out


def edit(builder, table, index, **values):
    """Set fields of one record on a RomBuilder.  Returns how many changed."""
    base, stride, count, fields, _ = TABLES[table]
    if not 0 <= index < count:
        raise IndexError('%s %d out of range 0..%d' % (table, index, count - 1))
    known = {f[0]: f for f in fields}
    addr = base + index * stride
    rec = bytearray(builder.buf[addr - B:addr - B + stride])
    changed = 0
    for name, value in values.items():
        if name not in known:
            raise KeyError('%s has no field %r' % (table, name))
        # compared first, so a value the ROM already holds is never
        # range-checked against what we believe the field may be
        if read_field(rec, known[name]) != value:
            write_field(rec, 0, known[name], value)
            builder.log.append(('stat', table, index, name, value))
            changed += 1
    if changed:
        builder.write(addr, bytes(rec))
    return changed


def dump(rom, outdir):
    os.makedirs(outdir, exist_ok=True)
    for table, spec in TABLES.items():
        path = os.path.join(outdir, table + '.tsv')
        cols = ['id', 'name'] + [f[0] for f in spec[3]]
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, cols, delimiter='\t',
                               lineterminator='\n')
            w.writeheader()
            w.writerows(rows(rom, table))
        print('%-10s %4d rows, %2d editable columns -> %s'
              % (table, spec[2], len(spec[3]), path))


def _changed(rom, table, index, values):
    """The values that differ from the source ROM, so that a dumped but
    unedited cell does not undo an earlier step of the same build."""
    base, stride, count, fields, _ = TABLES[table]
    if not 0 <= index < count:
        return values                       # edit() reports it
    rec = rom[base - B + index * stride:][:stride]
    known = {f[0]: f for f in fields}
    return {k: v for k, v in values.items()
            if k not in known or read_field(rec, known[k]) != v}


def apply(builder, indir):
    """Apply every DIR/<table>.tsv present.  Returns how many fields changed."""
    total = seen = 0
    for table in TABLES:
        path = os.path.join(indir, table + '.tsv')
        if not os.path.exists(path):
            continue
        seen += 1
        # utf-8-sig: spreadsheets like to add a byte order mark
        with open(path, encoding='utf-8-sig', newline='') as f:
            for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
                try:
                    index = int(row.pop('id'))
                    row.pop('name', None)
                    values = {k: int(v, 0) for k, v in row.items()}
                    total += edit(builder, table, index,
                                  **_changed(builder.src, table, index, values))
                except (ValueError, KeyError, IndexError, TypeError) as e:
                    raise SystemExit('%s line %d: %s' % (path, line, e))
    if not seen:
        raise SystemExit('no %s in %s'
                         % (' or '.join(t + '.tsv' for t in TABLES), indir))
    return total


def main(argv):
    if len(argv) < 3 or argv[1] not in ('dump', 'apply') \
            or len(argv) != (3 if argv[1] == 'dump' else 4):
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    if argv[1] == 'dump':
        dump(rom, argv[2])
        return 0
    builder = RomBuilder(rom)
    out = argv[3]
    if os.path.exists(out) and os.path.samefile(out, argv[0]):
        raise SystemExit('refusing to overwrite the source ROM')
    n = apply(builder, argv[2])
    with open(out, 'wb') as f:
        f.write(builder.result())
    print('%d field(s) changed -> %s' % (n, out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
