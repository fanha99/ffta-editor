#!/usr/bin/env python3
"""Jobs, abilities, items, missions, special units and the recruit and clan tables,
to a spreadsheet and back.

    python -m ffta.gamedata.stats <rom> dump  DIR
    python -m ffta.gamedata.stats <rom> apply DIR OUT.gba

`dump` writes DIR/jobs.tsv, abilities.tsv, items.tsv, missions.tsv,
specials.tsv, recruits.tsv, story_recruits.tsv, named_recruits.tsv, clan_levels.tsv, clan_gifts.tsv, combos.tsv, thrown_items.tsv and grants.tsv
(which jobs learn which learn-list entry from an item's `grant`), one row per
record.  Edit any
cell and `apply`.  Only the bits of fields that differ from the ROM are
written, so an unedited dump applies to a byte-identical image, and the parts
of a record nobody has decoded are never touched.  The `name` column is there
to read by; it is not written.

What a value may be is checked here only as far as the field is understood:
it must fit the field, and an index must point inside its table.  Whether the
game *likes* a value is what a boot test is for.

The layouts are the ones ffta/gamedata/jobs.py, abilities.py, items.py and missions.py
verify; the last three tables are in docs/formats/game-data.md.

recruits.tsv: a pool is the run of rows up to one of type 0 (read only), and a
mission's `recruit_pool` is the id of its first row.  `weight` is a chance in
100; the rest of the 100 is that nobody joins, so a pool's weights may not
exceed 100, and the running totals are recomputed.  A joiner's level is the
clan average + `level_plus_3` - 3.

story_recruits.tsv and named_recruits.tsv are immediates in the recruit code:
the job Ezel, Babus, Ritz, Shara and Cid join with (`job`, of the same race;
their level and weight stay recruits.tsv's, row `id`) and the fixed name of
the named generic recruits (`name_id`, a characters name; `id` is the type).

abilities.tsv: an added column `copy` takes another ability's whole record
first; cells you changed in the row are written over it.

New records: rows numbered past the last one, without a gap, with `copy` naming
the record to start from; blank cells keep its value.  jobs.tsv from 116 (for
enemies and special units: the job-change menu does not list them), abilities
from 347 (learned through a learn.tsv entry's `ref`), items.tsv from 1000 (at
most 12; newitems.py says which ids they get).

specials.tsv: the named characters, ids 2..94.  Rows with ids 95..127 (no gap)
add characters: the table then moves to free space.  A new row starts from
zero, so give it every column.  The code knows some ids by number (flags,
judges), and none of that follows to a new one.
"""
import csv
import os
import struct
import sys


from ffta.gamedata.abilities import ABILITY, ABILITY_COUNT, ABILITY_STRIDE, EFFECT_COUNT
from ffta.gamedata import index, newitems
from ffta.core.arcfmt import A7Archive
from ffta.gamedata.abilities import UI_NAMES, UNIT_NAMES
from ffta.core.build import B, RomBuilder
from ffta.gamedata.items import FIELDS as ITEM_LAYOUT, ITEM, ITEM_COUNT, ITEM_STRIDE
from ffta.gamedata.jobs import COUNT as JOB_COUNT, JOB, STRIDE as JOB_STRIDE
from ffta.gamedata.missions import COUNT as MISSION_COUNT, FIELDS as MISSION_FIELDS
from ffta.gamedata.missions import MISSION, NAMES as MISSION_NAMES
from ffta.gamedata.missions import STRIDE as MISSION_STRIDE
from ffta.gamedata.specials import END as SPECIAL_END, FIRST as SPECIAL_FIRST, LITERALS
from ffta.gamedata.specials import MAX_INDEX, PORTRAIT_PALETTES, REC as SPECIAL_STRIDE
from ffta.gamedata.specials import TABLE as SPECIAL, read_names
from ffta.gamedata.specials import NAME_COUNT, NAMED_GENERICS, STORY_RECRUITS, movs
from ffta.gfx.sprites import bases, sprite_sets
from ffta.strings.text import decode, pointer_table


def u8(name, off, lo=0, hi=255, scale=1):
    return (name, off, 0, 8, lo, hi, scale)


def u16(name, off, hi=0xFFFF):
    return (name, off, 0, 16, 0, hi, 1)


def bits(name, off, bit, width, hi=None):
    return (name, off, bit, width, 0, (1 << width) - 1 if hi is None else hi, 1)


ELEMENTS = ['fire', 'wind', 'earth', 'water', 'ice', 'lightning', 'holy',
            'dark']

JOB_FIELDS = (
    [u8('race', 0x04, 0, 23), u16('sprite', 0x07, 255), u8('portrait', 0x0D),
     u8('command_set', 0x10), u8('innate_element', 0x11, 0, 8),
     u8('redirect', 0x05), u8('innate_ability', 0x2C)]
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
    u16('name_id', 0x00), u8('element', 0x02, 0, 8), u8('ap', 0x03, 0, 2550, scale=10),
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


# recruit records, clan level rewards and the one-time clan skill gifts
RECRUIT, RECRUIT_STRIDE, RECRUIT_COUNT = 0x08529764, 12, 160
CLAN_LEVEL, CLAN_LEVEL_STRIDE, CLAN_LEVELS = 0x08527E62, 10, 100
CLAN_GIFT, CLAN_GIFT_STRIDE, CLAN_GIFTS = 0x08528256, 12, 64
SKILLS = ['combat', 'magic', 'smithing', 'craft', 'appraise', 'gather',
          'negotiate', 'track']
RECRUIT_FIELDS = [u8('weight', 0, 0, 100), u8('level_plus_3', 1),
                  u8('job', 3, 0, JOB_COUNT - 1), u16('ability1', 4),
                  u16('ability2', 6)]
CLAN_LEVEL_FIELDS = ([u8(n, i, 0, 99) for i, n in enumerate(SKILLS)]
                     + [u8('discount', 8, 0, 100)])
# item: an item id, or 375 + a mission item
CLAN_GIFT_FIELDS = ([u16('item', 1, newitems.FIRST + len(newitems.IDS) - 1), u8('count', 3, 0, 99)]
                    + [u8('need_' + n, 4 + i, 0, 99)
                       for i, n in enumerate(SKILLS)])


# combos, indexed by the `ref` of a learn-list entry of type 5 (row 0: none)
COMBO, COMBO_STRIDE, COMBOS = 0x0852736C, 4, 34
# `power` 0..4 is 5, 8, 10, 12 or 15 percent: immediates of 081304E0, which
# gives 0 for any other value
COMBO_PERCENT = (5, 8, 10, 12, 15)
# `range` is read by 0812E3B0, `accuracy` (a chance in percent) by 0812E130;
# nothing reads `byte2_high`
COMBO_FIELDS = [bits('power', 1, 0, 5, len(COMBO_PERCENT) - 1),
                bits('range', 1, 5, 5), bits('byte2_high', 2, 2, 6),
                u8('accuracy', 3, 0, 100)]

# what Throw and Hurl throw: 080D2F78 takes row min(level / 5, 9) of the
# thrower and one of the columns at random
THROWN, THROWN_ROWS = newitems.THROWN, newitems.THROWN_ROWS
THROWN_ITEMS = newitems.THROWN_ITEMS
THROWN_FIELDS = [u16('item%d' % (k + 1), 2 * k,
                     newitems.FIRST + len(newitems.IDS) - 1)
                 for k in range(THROWN_ITEMS)]


SPECIAL_FIELDS = [
    u8('name_id', 0x00, 0, 106), u8('job', 0x01, 0, JOB_COUNT - 1),
    u8('start_job', 0x02, 0, JOB_COUNT - 1),
    u8('second_job', 0x03, 0, JOB_COUNT - 1), u16('sprite', 0x04, 255),
    u16('water_sprite', 0x06, 255), bits('palette_bank', 0x08, 0, 4),
    bits('custom_palette', 0x08, 4, 8),
    bits('enemy_palette_bank', 0x08, 12, 4), u8('enemy_custom_palette', 0x0A),
    u8('portrait', 0x0B, 0, 102),
    u8('portrait_palette', 0x0C, 0, PORTRAIT_PALETTES - 1),
    u8('portrait_palette_enemy', 0x0D, 0, PORTRAIT_PALETTES - 1)]


# equipment grant records: who learns what from an item
GRANT, GRANT_STRIDE, GRANTS = 0x08520080, 0x14, 225
GRANT_FIELDS = [u8('count', 0, 0, 9)] + [
    u8('%s%d' % (n, i), 2 + 2 * i + k)
    for i in range(9) for k, n in enumerate(['job', 'entry'])]


# table -> (base, stride, count, fields, string table of the u16 name at +0,
# or None where a record has no name)
TABLES = {
    'jobs': (JOB, JOB_STRIDE, JOB_COUNT, JOB_FIELDS, UNIT_NAMES),
    'abilities': (ABILITY, ABILITY_STRIDE, ABILITY_COUNT, ABILITY_FIELDS,
                  UI_NAMES),
    'items': (ITEM, ITEM_STRIDE, ITEM_COUNT, ITEM_FIELDS, UNIT_NAMES),
    'missions': (MISSION, MISSION_STRIDE, MISSION_COUNT, MISSION_FIELDS,
                 MISSION_NAMES),
    'specials': (SPECIAL, SPECIAL_STRIDE, SPECIAL_END, SPECIAL_FIELDS, None),
    'recruits': (RECRUIT, RECRUIT_STRIDE, RECRUIT_COUNT, RECRUIT_FIELDS, None),
    'clan_levels': (CLAN_LEVEL, CLAN_LEVEL_STRIDE, CLAN_LEVELS,
                    CLAN_LEVEL_FIELDS, None),
    'clan_gifts': (CLAN_GIFT, CLAN_GIFT_STRIDE, CLAN_GIFTS, CLAN_GIFT_FIELDS,
                   None),
    'combos': (COMBO, COMBO_STRIDE, COMBOS, COMBO_FIELDS, None),
    'thrown_items': (THROWN, 2 * THROWN_ITEMS, THROWN_ROWS, THROWN_FIELDS,
                     None),
    'grants': (GRANT, GRANT_STRIDE, GRANTS, GRANT_FIELDS, None),
}


# recruits the game writes as code, not as records (specials.py).  table ->
# (column, [(id, address of its 'movs r0,#value', what else the row says)])
CODE_TABLES = {
    'story_recruits': ('job', [(pool, job, {'unit': unit})
                               for pool, unit, job, *_ in STORY_RECRUITS]),
    'named_recruits': ('name_id', [(kind, at, {})
                                   for kind, at in NAMED_GENERICS.items()]),
}


def code_rows(rom, table):
    """[{id, name, [unit], column}] of a CODE_TABLES table; a place whose
    instruction is not the one expected (a modded image) is left out."""
    column, places = CODE_TABLES[table]
    out, names = [], read_names(rom)
    for ident, at, more in places:
        value = movs(rom, at)
        if value is None:
            continue
        row = {'id': ident}
        row.update((k, movs(rom, a)) for k, a in more.items())
        who = value
        if table == 'story_recruits':
            base = index.address(rom, 'specials') - B
            who = rom[base + row['unit'] * SPECIAL_STRIDE]
        row['name'] = names[who] if who < len(names) else ''
        row[column] = value
        out.append(row)
    return out


def _apply_code(builder, table, path):
    """Write the changed immediates of one CODE_TABLES file."""
    column, places = CODE_TABLES[table]
    at_of = {ident: at for ident, at, _ in places}
    jobs = index.address(builder.src, 'jobs') - B
    race = lambda job: builder.src[jobs + job * JOB_STRIDE + 4]
    total = 0
    with open(path, encoding='utf-8-sig', newline='') as f:
        for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
            try:
                at = at_of[int(row['id'])]
                value, old = int(row[column], 0), movs(builder.src, at)
                if old is None:
                    raise ValueError('this image writes the recruit another '
                                     'way')
                if value == old:
                    continue
                if column == 'job' and not (0 < value < JOB_COUNT
                                            and race(value) == race(old)):
                    raise ValueError('job: one of 1..%d of the race of job %d'
                                     % (JOB_COUNT - 1, old))
                if column == 'name_id' and not 0 < value < NAME_COUNT:
                    raise ValueError('name_id: a characters name, 1..%d'
                                     % (NAME_COUNT - 1))
                builder.set_u8(at, value)
                builder.log.append(('stat', table, int(row['id']), column,
                                    value))
                total += 1
            except (ValueError, KeyError, TypeError) as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
    return total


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


def _file_item(ident, added):
    """newitems.game_id backwards: a game id as the files name it."""
    if ident in added:
        return newitems.FIRST + newitems.IDS.index(ident)
    if added and newitems.NEW_LAST < ident <= newitems.NEW_LAST + 255:
        return ident - newitems.BLOCK
    return ident


# table -> fields that hold a reward code or item id
REWARD_FIELDS = {'missions': ('reward_item1', 'reward_item2'),
                 'clan_gifts': ('item',),
                 'thrown_items': tuple(f[0] for f in THROWN_FIELDS)}


def rows(rom, table):
    """[{id, name, field: value}] for every record of a table, where the game
    reads it in this image (index.py)."""
    _, stride, count, fields, strings = TABLES[table]
    base = index.address(rom, table)
    count = index.counts(rom)[0].get(table, count)
    added = index.new_items(rom)
    names = ([] if strings is None
             else [decode(rom, p) for p in pointer_table(rom, strings)])
    out = []
    special_names = read_names(rom) if table == 'specials' else None
    ids = list(range(SPECIAL_FIRST if table == 'specials' else 0, count))
    if table == 'items':
        ids += added
    for i in ids:
        rec = rom[base - B + i * stride:base - B + i * stride + stride]
        n = struct.unpack_from('<H', rec, 0)[0]
        row = {'id': i, 'name': names[n] if n < len(names) else ''}
        if special_names and rec[0] < len(special_names):
            row['name'] = special_names[rec[0]]
        if table == 'recruits':
            row['type'] = rec[2]
        row.update((f[0], read_field(rec, f)) for f in fields)
        for name in REWARD_FIELDS.get(table, ()):
            row[name] = _file_item(row[name], added)
        if table == 'items' and i in added:
            row['id'] = _file_item(i, added)
        out.append(row)
    return out


def _copy_of(rom, table, ident):
    """For a record past the shipped ones: the shipped record closest to it,
    which `apply` then starts from."""
    base = index.address(rom, table) - B
    stride = TABLES[table][1]
    shipped = {'jobs': JOB_COUNT, 'abilities': ABILITY_COUNT,
               'items': ITEM_COUNT}[table]
    candidates = range(1, shipped)
    if table == 'items':
        # the copy also gives the icon
        icons = A7Archive(rom, struct.unpack_from(
            '<I', rom, newitems.ICON_LITERAL - B)[0])
        icon = icons.entry(ident)
        candidates = [i for i in candidates if icons.entry(i) == icon] \
            or candidates
    rec = rom[base + ident * stride:base + ident * stride + stride]
    return min(candidates, key=lambda i: sum(
        a != b for a, b in zip(rec, rom[base + i * stride:base + i * stride + stride])))


def _upto(field, table, job_end):
    """The field, with a job id allowed up to the jobs the build has."""
    if (table in ('specials', 'recruits')
            and field[0] in ('job', 'start_job', 'second_job')):
        return field[:5] + (job_end - 1,) + field[6:]
    return field


def edit(builder, table, index, **values):
    """Set fields of one record on a RomBuilder.  Returns how many changed."""
    base, stride, count, fields, _ = TABLES[table]
    first = SPECIAL_FIRST if table == 'specials' else 0
    if not first <= index < count:
        raise IndexError('%s %d out of range %d..%d'
                         % (table, index, first, count - 1))
    known = {f[0]: _upto(f, table, builder.job_end) for f in fields}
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
            if table == 'thrown_items' and not (
                    0 < value < ITEM_COUNT or newitems.FIRST <= value
                    < newitems.FIRST + builder.new_items):
                raise ValueError('%s: there is no item %d' % (name, value))
            if name in ('sprite', 'water_sprite') and value >= 248 \
                    and value >= len(sprite_sets(builder.buf,
                                                 bases(builder.buf))):
                raise ValueError('%s: there is no sprite set %d; make it '
                                 'first (spritewrite.py)' % (name, value))
            builder.log.append(('stat', table, index, name, value))
            changed += 1
    if changed:
        builder.write(addr, bytes(rec))
    return changed


def dump(rom, outdir):
    os.makedirs(outdir, exist_ok=True)
    _dump_code(rom, outdir)
    for table, spec in TABLES.items():
        path = os.path.join(outdir, table + '.tsv')
        cols = (['id', 'name'] + ['type'] * (table == 'recruits')
                + [f[0] for f in spec[3]])
        found = rows(rom, table)
        shipped = {'jobs': JOB_COUNT, 'abilities': ABILITY_COUNT,
                   'items': ITEM_COUNT}.get(table)
        new = [r for r in found if shipped and r['id'] >= shipped]
        if new:
            cols.append('copy')
            if 'name_id' not in cols:
                cols.append('name_id')
        for row in new:
            ident = row['id']
            if table == 'items':
                ident = newitems.IDS[ident - newitems.FIRST]
            row['copy'] = _copy_of(rom, table, ident)
            at = index.address(rom, table) - B + ident * spec[1]
            row['name_id'] = struct.unpack_from('<H', rom, at)[0]
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, cols, delimiter='\t',
                               lineterminator='\n')
            w.writeheader()
            w.writerows(found)
        print('%-10s %4d rows, %2d editable columns -> %s'
              % (table, len(found),
                 len(spec[3]), path))


def _dump_code(rom, outdir):
    for table, (column, places) in CODE_TABLES.items():
        path = os.path.join(outdir, table + '.tsv')
        cols = (['id', 'name'] + ['unit'] * (table == 'story_recruits')
                + [column])
        found = code_rows(rom, table)
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, cols, delimiter='\t', lineterminator='\n')
            w.writeheader()
            w.writerows(found)
        print('%-10s %4d rows,  1 editable columns -> %s'
              % (table, len(found), path))


def _changed(rom, table, index, values):
    """The values that differ from the source ROM, so that a dumped but
    unedited cell does not undo an earlier step of the same build."""
    base, stride, count, fields, _ = TABLES[table]
    if not 0 <= index < count:
        return values                       # edit() reports it
    rec = rom[base - B + index * stride:base - B + index * stride + stride]
    known = {f[0]: f for f in fields}
    return {k: v for k, v in values.items()
            if k not in known or read_field(rec, known[k]) != v}


def _pools(rom):
    """(first record, terminator) of every recruit pool.  Record 0 is itself a
    terminator, of an empty one."""
    first = 0
    for i in range(RECRUIT_COUNT):
        if not rom[RECRUIT - B + i * RECRUIT_STRIDE + 2]:
            yield first, i
            first = i + 1


def _balance_pools(builder, edited):
    """Recompute the running totals of the pools whose weights changed."""
    for first, end in _pools(builder.src):
        if end in edited:
            raise SystemExit('recruits: row %d ends a pool and is not edited'
                             % end)
        if not edited & set(range(first, end)):
            continue
        left = 100
        for i in range(first, end + 1):
            a = RECRUIT + i * RECRUIT_STRIDE
            builder.set_u8(a + 8, left)
            if i == end:
                builder.set_u8(a, left)
                break
            left -= builder.u8(a)
            if left < 0:
                raise SystemExit('recruits: the weights of the pool starting '
                                 'at row %d add up to more than 100' % first)


# the code that reads the job table by its address
JOB_LITERALS = [0x080C8598, 0x080C8D88, 0x080C8DE4, 0x080C953C, 0x0812FEF4,
                0x0812FF28, 0x08130830, 0x08134158]
JOB_LIMIT = index.JOB_LIMIT
MAX_JOB = 255               # a job id is one byte


# the code that reads the ability table by its address
ABILITY_LITERALS = [0x08023320, 0x080236AC, 0x08025998, 0x08026C9C,
                    0x08026D3C, 0x08026E18, 0x08027048, 0x08027170,
                    0x080279A0, 0x08027A94, 0x080A784C, 0x080B5D18,
                    0x080C3080, 0x080C3474, 0x080CCD84, 0x08133E70,
                    0x0813416C]
MAX_ABILITY = 0xFFFF        # a learn-list entry names one with a u16


def add_abilities(builder, records):
    """Append abilities: [(ability to copy, {field: value})], the first
    becoming id 347.  A field may also be 'name_id', a 'ui' string.  A unit
    learns one through a learn-list entry whose `ref` is its id.  Returns the
    ids.  Call once per builder, after any edit of the other abilities."""
    if ABILITY_COUNT + len(records) - 1 > MAX_ABILITY:
        raise ValueError('an ability id is at most %d' % MAX_ABILITY)
    known = {f[0]: f for f in ABILITY_FIELDS}
    at = ABILITY - B
    table = bytearray(builder.buf[at:at + ABILITY_COUNT * ABILITY_STRIDE])
    for source, values in records:
        if not 0 < source < ABILITY_COUNT:
            raise ValueError('copy: no ability %d' % source)
        rec = bytearray(table[source * ABILITY_STRIDE:source * ABILITY_STRIDE + ABILITY_STRIDE])
        for name, value in values.items():
            write_field(rec, 0, known[name], value)
        table += rec
    address = builder.alloc(bytes(table))
    for literal in ABILITY_LITERALS:
        builder.repoint(literal, address, expect=ABILITY)
    builder.ability_end = ABILITY_COUNT + len(records)
    index.note(builder)
    return list(range(ABILITY_COUNT, ABILITY_COUNT + len(records)))


def add_items(builder, records):
    """[(source item, {field: value})] as new items, numbered from
    newitems.FIRST.  A field may also be 'name_id', a 'units' string."""
    known = {f[0]: f for f in ITEM_FIELDS + [u16('name_id', 0x00)]}
    made = []
    for source, values in records:
        if not 0 < source < ITEM_COUNT:
            raise ValueError('copy: no item %d' % source)
        rec = bytearray(builder.buf[ITEM - B + source * ITEM_STRIDE:]
                        [:ITEM_STRIDE])
        for name, value in values.items():
            write_field(rec, 0, known[name], value)
        made.append((source, bytes(rec)))
    newitems.add(builder, made)
    index.note(builder)


def add_jobs(builder, records):
    """Append jobs: [(job to copy, {field: value})], the first becoming id 116.
    A field may also be 'name_id', a 'units' string.  Returns the ids.  Such a
    job can be worn by enemies and special units.  Call once per builder, after
    any edit of the other jobs."""
    if JOB_COUNT + len(records) - 1 > MAX_JOB:
        raise ValueError('a job id is at most %d' % MAX_JOB)
    known = {f[0]: f for f in JOB_FIELDS + [u16('name_id', 0x00)]}
    table = bytearray(builder.buf[JOB - B:JOB - B + JOB_COUNT * JOB_STRIDE])
    for source, values in records:
        if not 0 <= source < JOB_COUNT:
            raise ValueError('copy: no job %d' % source)
        rec = bytearray(table[source * JOB_STRIDE:source * JOB_STRIDE + JOB_STRIDE])
        for name, value in values.items():
            write_field(rec, 0, known[name], value)
        table += rec
    address = builder.alloc(bytes(table))
    for literal in JOB_LITERALS:
        builder.repoint(literal, address, expect=JOB)
    builder.job_end = JOB_COUNT + len(records)
    builder.write(JOB_LIMIT, bytes([builder.job_end - 1]))
    index.note(builder)
    return list(range(JOB_COUNT, builder.job_end))


def add_specials(builder, records):
    """Append special units: [{field: value}], the first becoming id 95.
    Returns their ids.  Call once per builder, after any edit of the others."""
    if SPECIAL_END + len(records) - 1 > MAX_INDEX:
        raise ValueError('a script can name no special unit past %d'
                         % MAX_INDEX)
    known = {f[0]: _upto(f, 'specials', builder.job_end)
             for f in SPECIAL_FIELDS}
    table = bytearray(builder.buf[SPECIAL - B:SPECIAL - B + SPECIAL_END * SPECIAL_STRIDE])
    for values in records:
        rec = bytearray(SPECIAL_STRIDE)
        for name, value in values.items():
            write_field(rec, 0, known[name], value)
        table += rec
    address = builder.alloc(bytes(table))
    for literal in LITERALS:
        builder.repoint(literal, address, expect=SPECIAL)
    builder.special_end = SPECIAL_END + len(records)
    index.note(builder)
    return list(range(SPECIAL_END, SPECIAL_END + len(records)))


def apply(builder, indir):
    """Apply every DIR/<table>.tsv present.  Returns how many fields changed."""
    total = seen = 0
    recruits, new, jobs, items, abilities = set(), {}, {}, {}, {}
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
                    if table == 'recruits' and 'type' in row:
                        kind = builder.src[RECRUIT - B + index
                                           * RECRUIT_STRIDE + 2]
                        if int(row.pop('type'), 0) != kind:
                            raise ValueError('type is read only')
                    if table == 'jobs' and index >= JOB_COUNT:
                        source = (row.pop('copy', None) or '').strip()
                        if not source or index in jobs:
                            raise ValueError('a new job is one row with a '
                                             'job to copy')
                        jobs[index] = (int(source, 0), {
                            k: int(v, 0) for k, v in row.items()
                            if (v or '').strip()})
                        continue
                    if table == 'abilities' and index >= ABILITY_COUNT:
                        source = (row.pop('copy', None) or '').strip()
                        if not source or index in abilities:
                            raise ValueError('a new ability is one row with '
                                             'an ability to copy')
                        abilities[index] = (int(source, 0), {
                            k: int(v, 0) for k, v in row.items()
                            if (v or '').strip()})
                        continue
                    if table == 'items' and index >= newitems.FIRST:
                        source = (row.pop('copy', None) or '').strip()
                        if not source or index in items:
                            raise ValueError('a new item is one row with an '
                                             'item to copy')
                        items[index] = (int(source, 0), {
                            k: int(v, 0) for k, v in row.items()
                            if (v or '').strip()})
                        continue
                    if table == 'items' and (row.pop('copy', None)
                                             or '').strip():
                        raise ValueError('copy is for new items')
                    if table == 'jobs' and (row.pop('copy', None)
                                            or '').strip():
                        raise ValueError('copy is for new jobs')
                    # abilities: start from another ability's record; the
                    # cells edited in this row then go on top
                    copy = ((row.pop('copy', None) or '').strip()
                            if table == 'abilities' else '')
                    if copy:
                        source = int(copy, 0)
                        if not (0 <= source < ABILITY_COUNT
                                and 0 <= index < ABILITY_COUNT):
                            raise ValueError('copy: no ability %s' % copy)
                        at = ABILITY - B + source * ABILITY_STRIDE
                        builder.write(ABILITY + index * ABILITY_STRIDE,
                                      builder.src[at:at + ABILITY_STRIDE])
                        total += 1
                    # an added row brings the name_id column to every row
                    if (table in ('jobs', 'items')
                            and not (row.get('name_id') or '').strip()):
                        row.pop('name_id', None)
                    values = {k: int(v, 0) for k, v in row.items()}
                    if table == 'specials' and index >= SPECIAL_END:
                        wanted = {f[0] for f in SPECIAL_FIELDS}
                        if set(values) != wanted or index in new:
                            raise ValueError('a new unit is one row with '
                                             'every column')
                        new[index] = values
                        continue
                    changed = _changed(builder.src, table, index, values)
                    total += edit(builder, table, index, **changed)
                    if table == 'recruits' and changed:
                        recruits.add(index)
                except (ValueError, KeyError, IndexError, TypeError) as e:
                    raise SystemExit('%s line %d: %s' % (path, line, e))
        if table == 'jobs' and jobs:
            if sorted(jobs) != list(range(JOB_COUNT, JOB_COUNT + len(jobs))):
                raise SystemExit('jobs.tsv: new ids run from %d without a gap'
                                 % JOB_COUNT)
            try:
                add_jobs(builder, [jobs[i] for i in sorted(jobs)])
            except (ValueError, KeyError) as e:
                raise SystemExit('jobs.tsv: %s' % e)
            total += len(jobs)
        if table == 'abilities' and abilities:
            if sorted(abilities) != list(range(
                    ABILITY_COUNT, ABILITY_COUNT + len(abilities))):
                raise SystemExit('abilities.tsv: new ids run from %d without '
                                 'a gap' % ABILITY_COUNT)
            try:
                add_abilities(builder, [abilities[i]
                                        for i in sorted(abilities)])
            except (ValueError, KeyError) as e:
                raise SystemExit('abilities.tsv: %s' % e)
            total += len(abilities)
        if table == 'items' and items:
            if sorted(items) != list(range(newitems.FIRST,
                                           newitems.FIRST + len(items))):
                raise SystemExit('items.tsv: new ids run from %d without a '
                                 'gap' % newitems.FIRST)
            try:
                add_items(builder, [items[i] for i in sorted(items)])
            except (ValueError, KeyError) as e:
                raise SystemExit('items.tsv: %s' % e)
            total += len(items)
    _balance_pools(builder, recruits)
    for table in CODE_TABLES:
        path = os.path.join(indir, table + '.tsv')
        if os.path.exists(path):
            seen += 1
            total += _apply_code(builder, table, path)
    if new:
        if sorted(new) != list(range(SPECIAL_END, SPECIAL_END + len(new))):
            raise SystemExit('specials.tsv: new ids run from %d without a gap'
                             % SPECIAL_END)
        try:
            add_specials(builder, [new[i] for i in sorted(new)])
        except ValueError as e:
            raise SystemExit('specials.tsv: %s' % e)
        total += len(new) * len(SPECIAL_FIELDS)
    if not seen:
        raise SystemExit('no %s in %s'
                         % (' or '.join(t + '.tsv' for t in [*TABLES, *CODE_TABLES]),
                            indir))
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
