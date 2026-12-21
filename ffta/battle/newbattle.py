#!/usr/bin/env python3
"""Add a new battle mission: a mission, its battle entry and its encounter.

    python -m ffta.battle.newbattle <rom> <spec.json> <out.gba | out.bps | out.ips>

The pub offers the mission, accepting it lists it in the location's menu, and
choosing it there starts the battle.  Each battle takes a free mission record,
a spare battle entry and a new encounter; nothing shipped is replaced.  The
spec is documented in docs/tools.md, the chain in docs/formats/battles.md.
`dispatches` adds pub jobs that are not fought, e.g. handing in an item.
A battle with `survive`, `defeat` or `protect` ends in other ways (endings.py).
"""
import json
import os
import struct
import sys

from ffta.battle import endings, unitsheet
from ffta.gamedata import stats
from ffta.strings import textcodec as tc
from ffta.core.build import B, DEF_REC, DEFS, ENC_COUNT, ENC_REC, RomBuilder
from ffta.core.ffta_lzss import compress, decompress
from ffta.gamedata.missions import COUNT, FIELDS, MISSION, NAMES, STRIDE, read_field

FREE_MISSIONS = range(407, 487)         # all zero apart from their number
SPARE_ENTRIES = range(171, 201)
# mission n's description: entry n-201 of this table of u16 offsets
DESC, DESC_END, DESC_LITERAL = 0x084AADFC, 0x084B83A0, 0x08013CC0
DESC_FIRST = 201
TEMPLATE = 41                           # "Fire! Fire!": rank 1, at Cyril
BATTLE = 2                              # mission type: fought from the menu
DISPATCH = 0                            # mission type: a unit is sent away
DISPATCH_TEMPLATE = 123                 # "Human Wanted"
# keys of a unit that are unitsheet.py's columns
UNIT_KEYS = ('job', 'level', 'x', 'y', 'facing') + tuple(
    ['equip%d' % i for i in range(5)] + ['abilities'] + unitsheet.EXTRA)
CONDITIONS = {'cond%d_%s' % (n, k): 0
              for n in (1, 2, 3) for k in ('flag', 'value')}
FIELD = {f[0]: f for f in FIELDS}


def mission(b, i):
    a = MISSION + i * STRIDE - B
    return bytes(b.buf[a:a + STRIDE])


def entry(b, i):
    a = DEFS + i * DEF_REC - B
    return bytes(b.buf[a:a + DEF_REC])


def is_free(b, i):
    return not any(mission(b, i)[2:])


def spare_entries(b):
    named = {mission(b, i)[0x45] for i in range(COUNT)}
    return [i for i in SPARE_ENTRIES
            if i not in named and not any(entry(b, i))]


def only(given, allowed, where):
    extra = set(given) - set(allowed)
    if extra:
        raise ValueError('%s has unknown keys: %s'
                         % (where, ', '.join(sorted(extra))))


def check_range(value, lo, hi, what):
    if not isinstance(value, int) or not lo <= value <= hi:
        raise ValueError('%s must be %d..%d, not %r' % (what, lo, hi, value))
    return value


def plan_units(b, spec, template_enc):
    """The unit records of one new encounter."""
    base = b.get_units(template_enc)
    if 'units' not in spec:
        return base
    most = max(b.u16(b._enc(i)) for i in range(1, ENC_COUNT + 1))
    check_range(len(spec['units']), 1, most, 'the number of units')
    out = []
    for n, u in enumerate(spec['units']):
        only(u, ('copy', 'id') + UNIT_KEYS, 'unit %d' % n)
        if 'copy' in u:
            enc, k = u['copy']
            check_range(enc, 1, ENC_COUNT, 'copy encounter')
            units = b.units_before.get(enc) or b.get_units(enc)
            rec = units[check_range(k, 0, len(units) - 1, 'copy unit')]
        else:
            rec = base[n % len(base)]
        rec = bytearray(rec)
        if 'id' in u:                   # special unit it is; 1 generic
            rec[0] = check_range(u['id'], 1, 127, 'id')
        for key in UNIT_KEYS:
            if key not in u:
                continue
            if key == 'level':
                check_range(u[key], 0, 99, key)
            unitsheet.set_field(rec, key, str(u[key]), b.job_end)
        out.append(bytes(rec))
    return out


def plan_encounter(b, spec):
    """A new encounter record, still pointing at the template's lists."""
    only(spec, ('template', 'map', 'objective', 'bgm', 'deploy',
                'deploy_limit', 'units'), 'encounter')
    t = check_range(spec['template'], 1, ENC_COUNT, 'encounter template')
    a = b._enc(t) - B
    rec = bytearray(b.buf[a:a + ENC_REC])
    if 'map' in spec:
        rec[0x02] = check_range(spec['map'], 1, b.map_count, 'map')
    if 'objective' in spec:
        rec[0x22] = check_range(spec['objective'], 0, 3, 'objective')
    if 'bgm' in spec:
        rec[0x26] = check_range(spec['bgm'], 0, 255, 'bgm')
    if 'deploy' in spec:
        tiles = spec['deploy']
        check_range(len(tiles), 1, 255, 'the number of deployment tiles')
        flat = bytes(check_range(v, 0, 255, 'a tile') for xy in tiles
                     for v in xy)
        if len(flat) != 2 * len(tiles):
            raise ValueError('a deployment tile is [x, y]')
        rec[0x0C] = len(tiles)
        struct.pack_into('<I', rec, 0x10, b.alloc(flat))
        rec[0x20] = min(rec[0x20], len(tiles))
    if 'deploy_limit' in spec:
        rec[0x20] = check_range(spec['deploy_limit'], 1, rec[0x0C],
                                'deploy_limit')
    return bytes(rec), plan_units(b, spec, t)


def description_entry(rom, template, text):
    """The new message, with the template description's header."""
    if template < DESC_FIRST:
        table, index = 0x084A002C, template - 1
    else:
        table, index = DESC, template - DESC_FIRST
    at = table - B + struct.unpack_from('<H', rom, table - B + 2 * index)[0]
    header = struct.unpack_from('<H', rom, at)[0]
    if header & 1:
        raise ValueError('mission %d has no description to copy' % template)
    if not text.endswith('@0'):
        text += '@c@0'
    raw = tc.loads(text)
    return struct.pack('<H', header | 2) + compress(raw)


def write_descriptions(b, entries):
    """Move the description table and point the new missions' slots into it."""
    # the built image, so that an in-place text edit travels with the table
    block = bytearray(b.buf[DESC - B:DESC_END - B])
    for ident, data in entries.items():
        block += bytes(-len(block) % 4)
        if len(block) > 0xFFFF:
            raise ValueError('the description table is full (u16 offsets)')
        struct.pack_into('<H', block, 2 * (ident - DESC_FIRST), len(block))
        block += data
    b.repoint(DESC_LITERAL, b.alloc(bytes(block)), expect=DESC)


def build(rom, spec):
    """Returns (RomBuilder, [what was made for each battle])."""
    b = RomBuilder(rom)
    return b, add(b, spec)


def add_dispatch(b, s, ident, n):
    """One dispatch mission from a shipped one; returns its description."""
    template = check_range(s.get('template', DISPATCH_TEMPLATE), 1, COUNT - 1,
                           'template')
    rec = bytearray(mission(b, template))
    if read_field(rec, FIELD['type']) != DISPATCH:
        raise ValueError('mission %d is not a type %d (dispatch) mission'
                         % (template, DISPATCH))
    if not s.get('name'):
        raise ValueError('dispatch %d needs a name' % n)
    rec[0:2] = struct.pack('<H', ident)
    b.write(MISSION + ident * STRIDE, bytes(rec))
    values = dict(CONDITIONS, pub=0)
    values.update(s.get('mission', {}))
    if 'type' in s.get('mission', {}):
        raise ValueError('mission.type is set by this tool')
    stats.edit(b, 'missions', ident, **values)
    b.set_u32(NAMES + 4 * ident, b.alloc(tc.loads(s['name'] + '@0')))
    return description_entry(b.buf, template, s.get('description', ' '))


def add(b, spec):
    """Add the missions of `spec` to a RomBuilder.  Call once per builder."""
    only(spec, ('battles', 'dispatches'), 'the spec')
    free_entries = spare_entries(b)
    free_missions = [i for i in FREE_MISSIONS if is_free(b, i)]
    planned, encounters = [], []
    for n, s in enumerate(spec.get('battles', [])):
        only(s, ('name', 'description', 'template', 'location', 'id', 'entry',
                 'event', 'mission', 'encounter') + endings.KEYS, 'battle %d' % n)
        rule = {k: s[k] for k in endings.KEYS if k in s}
        if rule:
            if 'event' in s:
                raise ValueError('battle %d: %s sets the event itself'
                                 % (n, ', '.join(rule)))
            endings.check_rule(rule)
        template = check_range(s.get('template', TEMPLATE), 1, COUNT - 1,
                               'template')
        rec = mission(b, template)
        if read_field(rec, FIELD['type']) != BATTLE:
            raise ValueError('mission %d is not a type %d (battle) mission'
                             % (template, BATTLE))
        old = entry(b, rec[0x45])
        for pool, key, what in ((free_missions, 'id', 'mission record'),
                                (free_entries, 'entry', 'battle entry')):
            if not pool:
                raise ValueError('no free %s left' % what)
            if key in s and s[key] not in pool:
                raise ValueError('%s %r is not free' % (what, s[key]))
        ident = s.get('id', free_missions[0])
        slot = s.get('entry', free_entries[0])
        free_missions.remove(ident)
        free_entries.remove(slot)
        if not s.get('name'):
            raise ValueError('battle %d needs a name' % n)
        location = check_range(s.get('location', old[0]), 1, 30, 'location')
        enc = dict(s.get('encounter', {}))
        enc.setdefault('template', struct.unpack_from('<H', old, 2)[0])
        if 'survive' in s:
            enc.setdefault('objective', 2)      # "Survive a few turns!"
        encounters.append(plan_encounter(b, enc))
        planned.append((s, template, ident, slot, location, old))

    b.relocate_table('encounters', extra=[r for r, _ in encounters])
    first = ENC_COUNT + 1
    for n, (_, units) in enumerate(encounters):
        b.set_units(first + n, units)
    b.commit_units()

    ended, rules, battles = [], [], []
    for n, p in enumerate(planned):
        rule = {k: p[0][k] for k in endings.KEYS if k in p[0]}
        if rule:
            rec, units = encounters[n]
            at = struct.unpack_from('<I', rec, 0x10)[0] - B
            tiles = [(b.buf[at + 2 * k], b.buf[at + 2 * k + 1])
                     for k in range(rec[0x20])]     # no more than the limit
            ended.append(n)
            rules.append(rule)
            battles.append((tiles, {u[0] for u in units}))
    events = dict(zip(ended, endings.add(b, rules, battles)))

    made, descriptions = [], {}
    for n, (s, template, ident, slot, location, old) in enumerate(planned):
        rec = bytearray(mission(b, template))
        rec[0:2] = struct.pack('<H', ident)
        rec[0x45] = slot
        b.write(MISSION + ident * STRIDE, bytes(rec))
        values = dict(CONDITIONS, pub=0)
        values.update(s.get('mission', {}))
        for fixed in ('type', 'encounter_entry'):
            if fixed in s.get('mission', {}):
                raise ValueError('mission.%s is set by this tool' % fixed)
        stats.edit(b, 'missions', ident, **values)

        new = bytearray(old)
        new[0] = location
        if 'event' in s:
            new[1] = check_range(s['event'], 1, 255, 'event')
        if n in events:
            new[1] = events[n]
        struct.pack_into('<HH', new, 2, first + n, 0)    # no second roster
        b.write(DEFS + slot * DEF_REC, bytes(new))

        name = tc.loads(s['name'] + '@0')
        b.set_u32(NAMES + 4 * ident, b.alloc(name))
        descriptions[ident] = description_entry(b.buf, template,
                                                s.get('description', ' '))
        made.append({'mission': ident, 'entry': slot, 'encounter': first + n,
                     'location': location, 'name': s['name']})
    for n, s in enumerate(spec.get('dispatches', [])):
        only(s, ('name', 'description', 'template', 'id', 'mission'),
             'dispatch %d' % n)
        free = [i for i in FREE_MISSIONS if is_free(b, i)]
        ident = s.get('id', free[0] if free else None)
        if ident not in free:
            raise ValueError('mission record %r is not free' % ident)
        descriptions[ident] = add_dispatch(b, s, ident, n)
        made.append({'mission': ident, 'name': s['name']})
    write_descriptions(b, descriptions)
    return made


def main(argv):
    if len(argv) != 3:
        raise SystemExit(__doc__)
    rom_path, spec_path, out = argv
    with open(rom_path, 'rb') as f:
        rom = f.read()
    with open(spec_path, encoding='utf-8') as f:
        spec = json.load(f)
    b, made = build(rom, spec)
    ext = out.lower().rsplit('.', 1)[-1]
    if ext not in ('bps', 'ips', 'gba'):
        raise SystemExit('the output must be .gba, .bps or .ips')
    data = b.result() if ext == 'gba' else b.patch(ext)
    if os.path.exists(out) and os.path.samefile(out, rom_path):
        raise SystemExit('refusing to write over the ROM')
    with open(out, 'wb') as f:
        f.write(data)
    for m in made:
        where = ('entry %(entry)d, encounter %(encounter)d, location '
                 '%(location)d' % m) if 'entry' in m else 'dispatch'
        print('mission %d "%s": %s' % (m['mission'], m['name'], where))
    print(b.summary())


if __name__ == '__main__':
    main(sys.argv[1:])
