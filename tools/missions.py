#!/usr/bin/env python3
"""FFTA missions: the 512 records of 0x46 bytes at 0x0855AE4C.

    python tools/missions.py <rom> [outdir]      # read-only; assets/missions/

The table runs straight into the next one at 0x08563A4C, and record n holds the
number n in its first two bytes and is named by string n of the mission-name
table.  Editing goes through the spreadsheet tool: `stats.py dump` writes
missions.tsv from FIELDS below.

Where each reading comes from (fftadecomp is unlicensed: facts only)
    func_080CE4DC   getter; selectors 0..64 give the field boundaries
    func_080CFCD0   what appears in a pub: rank, pub, month, encounter,
                    three conditions, pub lifetime, completion, rewards
    func_080D1E70   four effects applied on success (first two) or failure
    func_080CF310   dispatch: the score a unit needs, job and skill bonuses
    func_080CF118   mission items, consumed or returned
    0x08046200      clan experience: +0x2A is added to the clan level bar
    0x08047890      gil reward, +0x33 in units of 200 with a percentage bonus

Field names ending in a hex offset are read by the game but not understood.
Names said to be "inferred" in docs/formats/game-data.md have one reader and no proof.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from text import decode, pointer_table

B = 0x08000000
MISSION, STRIDE, COUNT = 0x0855AE4C, 0x46, 512
NAMES = 0x0855A64C                  # one pointer per mission
UNIT_STRINGS = 0x08526680
ENTRY, ENTRY_SIZE = 0x08563A70, 12  # +1 op_53 identifier, +2 encounter id
JOB_KEYS = 0x085231F4               # 43 x {job, key}
ITEM_COUNT = 376
CLAN_SKILLS = ['combat', 'magic', 'smithing', 'craft', 'appraise', 'gather',
               'negotiate', 'track']


def _u8(name, off, hi=0xFF, scale=1):
    return (name, off, 0, 8, 0, hi, scale)


def _u16(name, off):
    return (name, off, 0, 16, 0, 0xFFFF, 1)


def _bits(name, base, start, width):
    """A field `start` bits into the run that begins at byte `base`."""
    return (name, base + start // 8, start % 8, width, 0, (1 << width) - 1, 1)


FIELDS = (
    [_bits('type', 2, 0, 3), _bits('icon', 2, 3, 3), _bits('unk_02', 2, 6, 6),
     _bits('rank', 2, 12, 3), _bits('pub', 2, 15, 3)]
    + [f for n, off in ((1, 0x05), (2, 0x08), (3, 0x0B))
       for f in (_u16('cond%d_flag' % n, off), _u8('cond%d_value' % n, off + 2))]
    + [_bits('month', 0x0E, 0, 3), _bits('days_listed', 0x0E, 3, 8),
       _bits('unk_0F', 0x0E, 11, 8), _bits('done_mode', 0x0E, 19, 3),
       _bits('done_amount', 0x0E, 22, 8)]
    + [f for k, n in enumerate(['win1', 'win2', 'lose1', 'lose2'])
       for f in (_u16(n + '_target', 0x12 + 4 * k),
                 _u8(n + '_op', 0x14 + 4 * k),
                 (n + '_amount', 0x15 + 4 * k, 0, 8, -128, 127, 1))]
    + [_u16('reward_item1', 0x22), _u16('reward_item2', 0x24),
       _u16('reward_card1', 0x26), _u16('reward_card2', 0x28),
       _u8('exp_clan', 0x2A)]
    + [_u8('exp_' + s, 0x2B + i) for i, s in enumerate(CLAN_SKILLS)]
    + [_u8('gil', 0x33, 0xFF * 200, scale=200), _u8('unk_34', 0x34),
       _u8('recruit_pool', 0x35), _u8('need_item1', 0x36), _u8('need_item2', 0x37),
       _bits('need_skill', 0x38, 0, 4), _bits('need_skill_level', 0x38, 4, 7),
       _bits('need_job', 0x38, 11, 6), _bits('bonus_skill', 0x38, 17, 4),
       _bits('bonus_skill_level', 0x38, 21, 7),
       _bits('bonus_job', 0x38, 28, 6), _bits('fail_job', 0x38, 34, 6),
       _u8('fail_item', 0x3D), _u8('fee', 0x3E, 0xFF * 200, scale=200),
       _u8('wait_after_win', 0x3F), _u8('wait_after_loss', 0x40),
       _u16('flags', 0x41), _u16('dispatch_score', 0x43),
       _u8('encounter_entry', 0x45)])


def read_field(rec, field):
    _, off, bit, width, lo, _, scale = field
    raw = int.from_bytes(rec[off:off + (bit + width + 7) // 8], 'little')
    value = raw >> bit & ((1 << width) - 1)
    if lo < 0 and value >> (width - 1):
        value -= 1 << width
    return value * scale


def records(rom, base=MISSION, stride=STRIDE):
    return [rom[base - B + i * stride:][:stride] for i in range(COUNT)]


def strings(rom, table):
    return [decode(rom, p) for p in pointer_table(rom, table)]


def mission_item_name(units, code):
    """Code c in need_item/fail_item is item id 375 + c, name 0x1F2 + c."""
    return units[0x1F2 + code] if code and 0x1F2 + code < len(units) else ''


def job_name(rom, units, key):
    for i in range(43):
        job, k = rom[JOB_KEYS - B + 2 * i:][:2]
        if k == key:
            n = struct.unpack_from('<H', rom, 0x521A14 + job * 0x34)[0]
            return units[n]
    return ''


def encounter_of(rom, entry):
    return struct.unpack_from('<H', rom, ENTRY - B + entry * ENTRY_SIZE + 2)[0]


def read(rom):
    names, units = strings(rom, NAMES), strings(rom, UNIT_STRINGS)
    out = []
    for i, rec in enumerate(records(rom)):
        m = {'id': i, 'name': names[i] if i < len(names) else ''}
        m.update((f[0], read_field(rec, f)) for f in FIELDS)
        m['encounter'] = (encounter_of(rom, m['encounter_entry'])
                          if m['encounter_entry'] else 0)
        for k in ('need_item1', 'need_item2', 'fail_item'):
            if m[k]:
                m[k + '_name'] = mission_item_name(units, m[k])
        for k in ('need_job', 'bonus_job', 'fail_job'):
            if m[k]:
                m[k + '_name'] = job_name(rom, units, m[k])
        out.append(m)
    return out


def checks(rom):
    """Each claim is run on the real layout and on a shifted one."""
    by = {f[0]: f for f in FIELDS}
    recs = records(rom)
    ok = []

    def check(label, good, control):
        passed = good and not control
        print('  %-4s %s' % ('ok' if passed else 'FAIL', label))
        ok.append(passed)

    def own_id(rs):
        return all(struct.unpack_from('<H', r, 0)[0] == i
                   for i, r in enumerate(rs[1:], 1))

    check('record n holds the number n', own_id(recs),
          own_id(records(rom, stride=STRIDE + 1)))
    check('table ends where the next one starts (0x08563A4C)',
          MISSION + COUNT * STRIDE == 0x08563A4C, False)

    def linked(off):
        for r in recs[1:]:
            kind, entry = r[2] & 7, r[off]
            if kind == 0 and entry:
                return False
            if kind in (1, 2, 3) and not 1 <= encounter_of(rom, entry) <= 442:
                return False
            if kind in (1, 2, 3) and not entry:
                return False
        return True

    check('types 1-3 name an encounter, type 0 never does', linked(0x45),
          linked(0x44))

    def small_ops(shift):
        return all(r[0x14 + 4 * k + shift] <= 3 for r in recs for k in range(4))

    check('effect operations are 0..3', small_ops(0), small_ops(1))

    def skills(shift):
        f = by['need_skill']
        g = (f[0], f[1], f[2] + shift) + f[3:]
        return all(read_field(r, g) <= 8 for r in recs)

    check('required clan skill is 0..8', skills(0), skills(2))

    keys = {rom[JOB_KEYS - B + 2 * i + 1] for i in range(43)} | {0}

    def jobs(shift):
        out = True
        for name in ('need_job', 'bonus_job', 'fail_job'):
            f = by[name]
            g = (f[0], f[1], f[2] + shift) + f[3:]
            out = out and all(read_field(r, g) in keys for r in recs)
        return out

    check('job conditions are keys of the job-key table', jobs(0), jobs(1))

    def rewards(shift):
        units = len(pointer_table(rom, UNIT_STRINGS))
        top = ITEM_COUNT + (units - 0x1F3)
        vals = [struct.unpack_from('<H', r, off + shift)[0]
                for r in recs for off in (0x22, 0x24)]
        return all(v < top or v >= 0xFFF1 for v in vals)

    check('reward items are items, mission items or random picks',
          rewards(0), rewards(1))

    def exp(shift):
        return all(r[o + shift] <= 120 and r[o + shift] % 5 == 0
                   for r in recs for o in range(0x2A, 0x33))

    check('clan experience is a multiple of 5', exp(0), exp(4))

    # Two fields read independently have to agree: the skill that helps a
    # dispatch is the skill the mission trains most.
    def trains(rotate):
        hit = total = 0
        for r in recs:
            skill = read_field(r, by['bonus_skill'])
            gains = list(r[0x2B:0x33])
            if not 1 <= skill <= 8 or not any(gains):
                continue
            total += 1
            hit += gains[(skill - 1 + rotate) % 8] == max(gains)
        return total, hit / max(total, 1)

    total, share = trains(0)
    check('the bonus skill is the most trained one (%d missions, %.0f%%)'
          % (total, 100 * share), share > 0.9, trains(1)[1] > 0.5)
    return all(ok)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    rom = open(sys.argv[1], 'rb').read()
    outdir = sys.argv[2] if len(sys.argv) > 2 else 'assets/missions'
    os.makedirs(outdir, exist_ok=True)
    data = read(rom)
    with open(os.path.join(outdir, 'missions.json'), 'w',
              encoding='utf-8') as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    counts = [sum(1 for m in data[1:] if m['type'] == t) for t in range(8)]
    print('%d records, by type %s, %d naming an encounter -> %s'
          % (COUNT, counts, sum(1 for m in data if m['encounter']), outdir))
    sys.exit(0 if checks(rom) else 1)


if __name__ == '__main__':
    main()
