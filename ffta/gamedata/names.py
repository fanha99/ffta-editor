"""The name tables as spreadsheets: ui.tsv (abilities, menus), units.tsv
(jobs, items), characters.tsv (special units) and people.tsv (the random
names of units who join the clan).  Columns id, text.

Only a text that differs from the ROM is written.  Rows of ui.tsv past the end
or units.tsv add names: the table then moves to free space.  characters.tsv
and people.tsv have a fixed number of rows.

    names.dump(rom, folder)      names.apply(builder, folder)
"""
import csv
import os
import re
import struct

from ffta.core.build import B
from ffta.core.literals import pointers_to
from ffta.strings import textcodec as tc
from ffta.strings.text import decode, pointer_table

TABLES = {'ui': 0x085567F0, 'units': 0x08526680, 'characters': 0x085516D0,
          'people': 0x085680DC, 'misc': 0x08557E98}   # misc: rumour titles
GROWS = ('ui', 'units')
# pointers into the middle of a table: (literal, index it points at)
INSIDE = {'units': [(0x08035524, 406)]}
# tables with a fixed number of rows: once a name is changed the strings are
# out of address order, so the end cannot be found from the pointers
COUNTS = {'characters': 107, 'people': 725, 'misc': 92}
# the game picks a recruit's name from one of these runs of people.tsv, by race
# (func_080C9E00): (first id, key); race 4 is the second, above 5 the third
PEOPLE_GROUPS = ((0, 'men'), (310, 'viera'), (500, 'monsters'))


def _pointers(rom, table):
    at = TABLES[table]
    if table in COUNTS:
        return list(struct.unpack_from('<%dI' % COUNTS[table], rom, at - B))
    return pointer_table(rom, at)


def read(rom, table):
    return [decode(rom, p) for p in _pointers(rom, table)]


def dump(rom, outdir, tables=TABLES):
    os.makedirs(outdir, exist_ok=True)
    for table in tables:
        with open(os.path.join(outdir, table + '.tsv'), 'w', encoding='utf-8',
                  newline='\n') as f:
            f.write('id\ttext\n')
            for i, text in enumerate(read(rom, table)):
                f.write('%d\t%s\n' % (i, text))


def encode(text):
    """The bytes of a name as dump() writes it."""
    # dump() writes a glyph it has no character for as its bytes, {EE} or
    # {81:03}; the codec spells the same glyphs {bank:code}
    text = re.sub(r'\{([0-9A-Fa-f]{2})\}', r'{00:\1}', text)
    text = re.sub(r'\{81:([0-9A-Fa-f]{2})\}', r'{01:\1}', text)
    return tc.loads(text + '@0')


def _string(builder, text):
    return builder.alloc(encode(text))


def _grow(builder, table, texts):
    at, count = TABLES[table], len(_pointers(builder.src, table))
    block = bytearray(builder.buf[at - B:at - B + 4 * count])
    for text in texts:
        block += struct.pack('<I', _string(builder, text))
    moved = builder.alloc(bytes(block))
    for literal, _, _ in pointers_to(builder.src, at, at + 4)[0]:
        builder.repoint(literal, moved, expect=at)
    for literal, i in INSIDE.get(table, []):
        builder.repoint(literal, moved + 4 * i, expect=at + 4 * i)


def apply(builder, indir):
    """Returns how many names were changed or added."""
    total = 0
    for table, at in TABLES.items():
        path = os.path.join(indir, table + '.tsv')
        if not os.path.exists(path):
            continue
        old, new = read(builder.src, table), {}
        with open(path, encoding='utf-8-sig', newline='') as f:
            rows = csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
            for line, row in enumerate(rows, 2):
                try:
                    i, text = int(row['id']), row['text']
                    if i < 0 or i >= len(old) and table not in GROWS:
                        raise ValueError('there is no name %d; the table ends '
                                         'at %d' % (i, len(old) - 1))
                    if i >= len(old):
                        new[i] = text
                    elif text != old[i]:
                        builder.set_u32(at + 4 * i, _string(builder, text))
                        total += 1
                except (ValueError, KeyError, TypeError) as e:
                    raise ValueError('%s line %d: %s' % (path, line, e))
        if new:
            if sorted(new) != list(range(len(old), len(old) + len(new))):
                raise ValueError('%s: new ids run from %d without a gap'
                                 % (path, len(old)))
            _grow(builder, table, [new[i] for i in sorted(new)])
            total += len(new)
    return total
