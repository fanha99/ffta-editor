#!/usr/bin/env python3
"""FFTA abilities: the action table, what each action does, and who learns it.

    python -m ffta.gamedata.abilities <rom>          # read-only; writes assets/abilities/

Layouts: docs/formats/game-data.md ("Abilities"), read off fftadecomp
(unlicensed: facts only, no code taken) and disassembly.

The checks at the end compare independent tables against each other, then run
the same comparisons on deliberately shifted tables.  A check that still passes
when shifted is not evidence, so both numbers are printed.
"""
import collections
import json
import os
import struct
import sys


from ffta.battle.encounters import COUNT as ENC_COUNT, _ptr, _u16, table_base
from ffta.strings.text import decode, pointer_table

B = 0x08000000

ABILITY, ABILITY_STRIDE, ABILITY_COUNT = 0x0855187C, 0x1C, 347
EFFECT, EFFECT_COUNT = 0x08553E70, 209
ROUTINE, ROUTINE_COUNT = 0x083A87B0, 93
TARGET_FN, TARGET_COUNT = 0x083A8604, 29
HIT_FN, HIT_COUNT = 0x083A8678, 32
POWER_FN, POWER_COUNT = 0x083A86F8, 46
RACE_LISTS, RACES = 0x0851BA84, 24
RACE_COUNT_FN = 0x080C9ED8          # switch giving each list's length
ITEM, ITEM_STRIDE, ITEM_COUNT = 0x0851D180, 0x20, 376
GRANT, GRANT_STRIDE, GRANT_COUNT = 0x08520080, 0x14, 225
JOB, JOB_STRIDE, JOB_COUNT = 0x08521A14, 0x34, 116
SPECIAL, SPECIAL_STRIDE = 0x085273D8, 0x0E
UI_NAMES, UNIT_NAMES = 0x085567F0, 0x08526680

ELEMENTS = ['none', 'fire', 'wind', 'earth', 'water', 'ice', 'lightning',
            'holy', 'dark']
# type 4 entries repeat an action that another job's range already lists
ENTRY_TYPES = {0: 'empty', 1: 'action', 2: 'reaction', 3: 'support',
               4: 'action (type 4)', 5: 'combo'}
# +0x05: what the ability needs in hand (func_08133E18, damage at 0x0812FEC4)
WEAPON_USE = {0: 'none - uses its own power', 1: 'uses the weapon',
              2: 'item type 0x0F only', 3: 'item type 0x0D or 0x0E only'}
# bits of the u32 at +0x10, named by the code that tests them
# (docs/formats/game-data.md); 1..4 no ability has
FLAGS = {
    0: 'can_target_self', 5: 'offensive', 6: 'ignores_reaction',
    7: 'reflectable', 8: 'usable_with_doublecast', 9: 'usable_when_silenced',
    10: 'usable_while_controlling',
    11: 'blue_magic',           # exactly the Blue Mage list (checked below)
    12: 'blocked_by_cover',     # the covering unit takes the hit
    13: 'usable_when_confused', 14: 'stealable', 15: 'return_magic',
    16: 'thrown_item',          # Throw and Hurl only
    17: 'absorb_mp',
    18: 'physical',             # selects the weapon attack/defence stats
    19: 'usable_when_morphed',
    20: 'usable_in_link_battle',    # story variable 13 is 1: inferred
}


def u8(rom, a):
    return rom[a - B]


def u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def names_of(rom, table):
    return [decode(rom, p) for p in pointer_table(rom, table)]


def label(names, i):
    return names[i] if 0 <= i < len(names) else None


def read_abilities(rom, ui, base=ABILITY):
    out = []
    for i in range(ABILITY_COUNT):
        r = rom[base - B + i * ABILITY_STRIDE:base - B + i * ABILITY_STRIDE + ABILITY_STRIDE]
        name, flags = struct.unpack_from('<H', r, 0)[0], \
            struct.unpack_from('<I', r, 0x10)[0]
        anim, msg = struct.unpack_from('<HH', r, 0x14)
        out.append({
            'id': i, 'addr': '0x%08X' % (base + i * ABILITY_STRIDE),
            'name_id': name, 'name': label(ui, name),
            'element_id': r[2], 'element': label(ELEMENTS, r[2]),
            'ap_cost': r[3] * 10, 'mp_cost': r[4],
            'weapon_use': r[5],
            'range': r[6], 'range_vertical': r[7],
            'range_shape': r[8],
            'area': r[9], 'area_vertical': r[10],
            'power': r[11],
            'effects': list(r[0x0C:0x0F]), 'byte_0F': r[0x0F],
            'flags': flags,
            'flag_names': [FLAGS.get(b, 'bit%d' % b)
                           for b in range(32) if flags >> b & 1],
            'animation': anim,
            'word_16': msg,             # nonzero id read at 0x080B5CF2
            'special_result': r[0x18],
            'ai_class': r[0x19], 'ai_percent': r[0x1A], 'byte_1B': r[0x1B],
        })
    return out


# The four indices of an effect record that have a name, read from the code
# of their table entries (docs/formats/game-data.md). The names are keys of
# ffta/ui/i18n.py; an index not listed is shown as its number.
EFFECT_ROUTINES = {
    0: 'none', 1: 'delay', 2: 'quicken', 3: 'all_up', 5: 'swap', 6: 'hp', 7:
    'jp', 8: 'mp', 9: 'restore_mp', 10: 'astra', 11: 'esuna', 12: 'frog', 13:
    'unfrog', 14: 'cover', 15: 'toss', 16: 'draw', 17: 'advice', 18: 'shift',
    19: 'stop', 20: 'speed_down', 21: 'damage', 22: 'disable', 23:
    'undisable', 24: 'immobilize', 25: 'unimmobilize', 26: 'knockback', 27:
    'berserk', 28: 'unhaste', 29: 'random', 30: 'random2', 31: 'regen', 32:
    'reflect', 33: 'auto_life', 34: 'reveal', 35: 'blind', 36: 'unblind', 37:
    'speed_down2', 38: 'heal', 39: 'revive', 40: 'gil', 41: 'confuse', 42:
    'doom', 43: 'bad_breath', 44: 'leave', 45: 'sleep', 46: 'petrify', 47:
    'unpetrify', 48: 'def_res_down', 49: 'break_armor', 50: 'ko', 51: 'slow',
    52: 'haste', 53: 'dispel', 55: 'guard', 56: 'silence', 57: 'unsilence',
    58: 'hibernate', 59: 'steal', 60: 'conceal', 61: 'poison', 62: 'unpoison',
    63: 'zombie', 64: 'unzombie', 65: 'break_weapon', 66: 'break_random', 67:
    'drop', 68: 'revive2', 69: 'atk_down', 70: 'boost', 71: 'addle', 72:
    'def_down', 73: 'def_up', 74: 'capture', 75: 'hurl', 76: 'mag_down', 77:
    'res_down', 78: 'res_up', 79: 'cureall', 80: 'charm', 81: 'laws', 82:
    'protect', 83: 'shell', 84: 'defend', 85: 'none', 86: 'control', 87:
    'morph', 88: 'abate', 89: 'bind', 90: 'give_jp', 91: 'unyellow', 92:
    'yellow'}
EFFECT_TARGETS = {
    2: 'sword', 3: 'side', 4: 'side_living', 5: 'ko', 6: 'self', 7:
    'ally_any', 9: 'digit', 10: 'undead_digit', 11: 'level3', 12: 'level5',
    13: 'undead5', 14: 'day', 15: 'foe', 16: 'foe_human', 17: 'same', 18:
    'others', 19: 'living', 20: 'not_monster', 21: 'not_dragon', 22: 'undead',
    23: 'monster', 24: 'dragon', 25: 'cover', 26: 'own_kind', 27: 'not_judge',
    28: 'judge'}
EFFECT_HITS = {
    4: 'if1', 5: 'if1b', 6: 'if1c', 7: 'if2', 8: 'talk', 9: 'gaze', 10:
    'roll', 11: 'double', 12: 'half', 13: 'thrown', 14: 'steal', 15: 'steal2',
    16: 'break', 18: 'drop', 19: 'capture', 21: 'status', 24: 'status1', 25:
    'status2', 26: 'status_half', 29: 'breath', 30: 'control', 31: 'immune'}
EFFECT_POWERS = {
    1: 'jp_part', 2: 'flat30', 3: 'flat999', 4: 'half_hp', 5: 'quarter_hp', 6:
    'one_jp', 10: 'x4', 11: 'mid_random', 12: 'random', 14: 'flat999b', 18:
    'dealt', 19: 'dealt_quarter', 20: 'max', 21: 'tenth_left', 22: 'all_mp',
    25: 'own_hp', 26: 'own_missing', 31: 'x2', 32: 'tenth', 33: 'to_mp', 34:
    'flat80', 36: 'throw', 38: 'hurl', 39: 'to_hp', 40: 'full', 41:
    'half_max', 42: 'recoil', 43: 'x3', 44: 'halved'}
EFFECT_LOOT = {
    7: 'accessory', 8: 'ability', 9: 'gil', 15: 'armor', 16: 'helm', 17:
    'exp', 27: 'shield', 37: 'weapon'}
# power formulas that say nothing: none, standard damage, standard healing
PLAIN_POWERS = (0, 30, 35)
ANY_TARGET = 8                          # any unit that is not KO'd
SURE_HITS = (0, 1, 2, 17, 20, 22, 23, 27, 28)     # no roll to speak of
STEAL_ROUTINE = 59


def effect_label(effect, tr):
    """A short name of one effect record: what it does, to whom, how sure."""
    def word(table, prefix, index, unknown):
        if index in table:
            return tr(prefix + table[index])
        return '%s %d' % (tr(unknown), index)

    routine, power = effect['routine'], effect['power']
    what = word(EFFECT_ROUTINES, 'efr_', routine, 'ef_routine')
    if routine == STEAL_ROUTINE and power in EFFECT_LOOT:
        what += ' ' + tr('efl_' + EFFECT_LOOT[power])
    elif power not in PLAIN_POWERS:
        what += ', ' + word(EFFECT_POWERS, 'efp_', power, 'ef_power')
    parts = [what]
    if effect['target'] not in (0, ANY_TARGET):
        parts.append(word(EFFECT_TARGETS, 'eft_', effect['target'],
                          'ef_target'))
    if effect['hit'] not in SURE_HITS:
        parts.append(word(EFFECT_HITS, 'efh_', effect['hit'], 'ef_hit'))
    return ' \u00b7 '.join(parts)


def read_effects(rom, base=EFFECT):
    out = []
    for i in range(EFFECT_COUNT):
        t, k, h, p = rom[base - B + i * 4:base - B + i * 4 + 4]
        out.append({'id': i, 'target': t, 'routine': k, 'hit': h, 'power': p})
    return out


def read_routines(rom):
    out = []
    for i in range(ROUTINE_COUNT):
        a = ROUTINE + i * 12
        out.append({'id': i, 'code': '0x%08X' % u32(rom, a),
                    'stat': u8(rom, a + 4),
                    'sign': struct.unpack_from('<b', rom, a + 8 - B)[0]})
    return out


def race_counts(rom):
    """The 23 list lengths, read out of the switch in func_080C9ED8."""
    a = RACE_COUNT_FN
    # the first literal that points just past itself is the jump table
    table = None
    for k in range(0, 0x40, 4):
        v = u32(rom, (a & ~3) + k)
        if a < v < a + 0x100:
            table = v
            break
    out = {}
    for sel in range(1, RACES):
        h = _u16(rom, u32(rom, table + (sel - 1) * 4))
        assert h & 0xFF00 == 0x2000, 'not a movs r0, #n'
        out[sel] = h & 0xFF
    return out


def read_race_lists(rom, ui, base=RACE_LISTS):
    counts = race_counts(rom)
    ptrs = [u32(rom, base + i * 4) for i in range(RACES)]
    counts[0] = (ptrs[1] - ptrs[0]) // 8 if ptrs[1] > ptrs[0] else 0
    out = []
    for race in range(RACES):
        entries = []
        p = ptrs[race]
        if B <= p < B + len(rom) - 8 * 256:
            for i in range(counts[race]):
                name, desc, ref, kind, ap = struct.unpack_from(
                    '<HHHBB', rom, p - B + i * 8)
                entries.append({'index': i, 'name_id': name,
                                'name': label(ui, name), 'word_2': desc,
                                'type': kind,
                                'type_name': ENTRY_TYPES.get(kind, '?'),
                                'ref': ref, 'ap_cost': ap * 10})
        out.append({'race': race, 'addr': '0x%08X' % p, 'entries': entries})
    return out


def job_field(rom, job, unit_job, off):
    """A job byte, following the +0x05 redirect as func_080C8570 does."""
    for _ in range(4):
        a = JOB + job * JOB_STRIDE
        redirect = u8(rom, a + 5)
        if redirect == 0xFF:
            job = unit_job
        elif redirect:
            job = redirect
        else:
            return u8(rom, a + off)
    return None


def read_grants(rom, unit_names, races, base=GRANT):
    """{item id: [(job id, index in that race's learn list)]}"""
    out = []
    for item in range(ITEM_COUNT):
        rec = ITEM + item * ITEM_STRIDE
        g = u8(rom, rec + 0x1D)
        a = base + g * GRANT_STRIDE
        n = u8(rom, a)
        if not n:
            continue
        teaches = []
        for k in range(min(n, 9)):
            job, idx = u8(rom, a + 2 + 2 * k), u8(rom, a + 3 + 2 * k)
            race = job_field(rom, job, job, 4) if job < JOB_COUNT else None
            lst = races[race]['entries'] if race is not None \
                and race < RACES else []
            teaches.append({'job': job, 'race': race, 'index': idx,
                            'name': lst[idx]['name'] if idx < len(lst)
                            else None})
        out.append({'item': item, 'name': label(unit_names, _u16(rom, rec)),
                    'grant_record': g, 'count': n, 'teaches': teaches})
    return out


def read_unit_abilities(rom, unit_names, races):
    """Decode the ability mask of every encounter unit.

    Bit b of the mask at +0x14 marks entry b+1 of the unit's race list as
    mastered (func_080C9F88).  +0x28 and +0x29 are the equipped reaction and
    support, as indices into the same list (0 = leave the default).
    """
    base = table_base(rom)
    out = []
    for enc in range(1, ENC_COUNT + 1):
        cnt = _u16(rom, base + enc * 0x28)
        units = _ptr(rom, base + enc * 0x28 + 4)
        if not units or not 0 < cnt <= 64:
            continue
        for k in range(cnt):
            r = rom[units - B + k * 0x30:units - B + k * 0x30 + 0x30]
            kind, job = r[0], r[1]
            if kind == 1:
                base_job = sub_job = job
            else:
                s = SPECIAL + kind * SPECIAL_STRIDE
                base_job = u8(rom, s + 1)
                sub_job = job if job else u8(rom, s + 2)
            race = job_field(rom, base_job, sub_job, 4)
            lst = races[race]['entries'] if race is not None \
                and 0 < race < RACES else []
            mask = int.from_bytes(r[0x14:0x28], 'little')
            bits = [b + 1 for b in range(160) if mask >> b & 1]
            out.append({
                'encounter': enc, 'unit': k, 'kind': kind, 'job': job,
                'race': race, 'list_length': len(lst),
                'mastered': bits,
                'mastered_names': [lst[i]['name'] for i in bits
                                   if i < len(lst)],
                'reaction_index': r[0x28], 'support_index': r[0x29],
                'items': list(struct.unpack_from('<5H', r, 8)),
            })
    return out


# ---------------------------------------------------------------- checks

def check_abilities(abil, effects, rom):
    named = sum(1 for a in abil[1:] if a['name'] is not None
                and a['name'] != 'Dummy' and a['element'] is not None)
    refs = [e for a in abil for e in a['effects']]
    good_eff = sum(1 for e in refs if e < len(effects)
                   and effects[e]['target'] < TARGET_COUNT
                   and effects[e]['routine'] < ROUTINE_COUNT
                   and effects[e]['hit'] < HIT_COUNT
                   and effects[e]['power'] < POWER_COUNT)
    ok_range = sum(1 for a in abil[1:]
                   if a['element_id'] <= 8 and a['weapon_use'] <= 3
                   and 1 <= a['range_shape'] <= 7 and a['ai_class'] <= 3
                   and a['ai_percent'] <= 100 and a['byte_1B'] == 0)
    return [('name and element resolve', named, len(abil) - 1),
            ('small fields inside their enums', ok_range, len(abil) - 1),
            ('effect slots reaching 4 valid functions', good_eff, len(refs))]


KNOWN_MP = {1: ('Cure', 6), 2: ('Cura', 10), 3: ('Curaga', 16),
            23: ('Fire', 6), 24: ('Fira', 12), 26: ('Thunder', 6),
            29: ('Blizzard', 6)}


def check_known(abil):
    got = sum(1 for i, (n, mp) in KNOWN_MP.items()
              if abil[i]['name'] == n and abil[i]['mp_cost'] == mp)
    return [('name and MP of seven well-known spells by id', got,
             len(KNOWN_MP))]


def check_lists(abil, races):
    """Learn lists and the ability table are separate; do they agree?"""
    name = ap = total = ap_total = 0
    for race in races:
        for e in race['entries']:
            if e['type'] not in (1, 4):
                continue
            total += 1
            # list 0 is the item commands: listed at 0 AP, never learned
            ap_total += race['race'] > 0
            if e['ref'] < len(abil):
                name += abil[e['ref']]['name_id'] == e['name_id']
                ap += race['race'] > 0 \
                    and abil[e['ref']]['ap_cost'] == e['ap_cost']
    return [('learn entry name == ability[ref] name', name, total),
            ('learn entry AP == ability[ref] AP (lists 1..23)', ap,
             ap_total)]


def check_jobs(rom, abil, races):
    """Jobs 2..43 own [+0x2E, +0x2F] of their race list; blue magic is one."""
    ok = 0
    blue = collections.defaultdict(set)
    for job in range(2, 44):
        race = job_field(rom, job, job, 4)
        lo = job_field(rom, job, job, 0x2E)
        hi = job_field(rom, job, job, 0x2F)
        if race and race < RACES and lo <= hi < len(races[race]['entries']):
            ok += 1
            refs = {e['ref'] for e in races[race]['entries'][lo:hi + 1]
                    if e['type'] == 1 and e['ref'] < len(abil)}
            blue[job] = refs
    flagged = {a['id'] for a in abil[1:] if a['flags'] >> 11 & 1}
    best = max(blue.values(), key=lambda s: len(s & flagged), default=set())
    return [('playable job ranges inside their race list', ok, 42),
            ('flag bit 11 == one job\'s whole list (Blue Mage)',
             len(best & flagged), max(len(best | flagged), 1))]


def check_units(units, races):
    bits = inside = 0
    r_ok = r_all = s_ok = s_all = 0
    for u in units:
        lst = races[u['race']]['entries'] if u['list_length'] else []
        for i in u['mastered']:
            bits += 1
            if i < len(lst):
                inside += 1
        for idx, want in ((u['reaction_index'], 2), (u['support_index'], 3)):
            if idx:
                good = idx < len(lst) and lst[idx]['type'] == want
                if want == 2:
                    r_all, r_ok = r_all + 1, r_ok + good
                else:
                    s_all, s_ok = s_all + 1, s_ok + good
    return [('encounter mask bits inside the race list', inside, bits),
            ('+0x28 names a reaction', r_ok, r_all),
            ('+0x29 names a support', s_ok, s_all)]


def check_grants(rom, grants, races):
    total = inside = in_job = 0
    for g in grants:
        for t in g['teaches']:
            if t['job'] == 0xFF:        # boots: sets the movement type (items.py)
                continue
            total += 1
            race, idx = t['race'], t['index']
            if race is None or not 0 < race < RACES or t['job'] >= JOB_COUNT:
                continue
            if 0 < idx < len(races[race]['entries']):
                inside += 1
                lo = job_field(rom, t['job'], t['job'], 0x2E)
                hi = job_field(rom, t['job'], t['job'], 0x2F)
                in_job += lo <= idx <= hi
    return [('equipment grants index a real entry', inside, total),
            ('... and one inside that job\'s own range', in_job, total)]


def show(title, rows):
    print(title)
    for what, got, of in rows:
        print('    %-52s %5d / %d' % (what, got, of))


def main(argv):
    with open(argv[0], 'rb') as f:
        rom = f.read()
    ui = names_of(rom, UI_NAMES)
    unit_names = names_of(rom, UNIT_NAMES)
    abil = read_abilities(rom, ui)
    effects = read_effects(rom)
    routines = read_routines(rom)
    races = read_race_lists(rom, ui)
    grants = read_grants(rom, unit_names, races)
    units = read_unit_abilities(rom, unit_names, races)

    for a in abil:
        a['effect_detail'] = [effects[e] for e in a['effects']
                              if e > 1 and e < len(effects)]

    os.makedirs('assets/abilities', exist_ok=True)
    functions = {
        key: ['0x%08X' % u32(rom, t + i * 4) for i in range(n)]
        for key, t, n in (('target', TARGET_FN, TARGET_COUNT),
                          ('hit', HIT_FN, HIT_COUNT),
                          ('power', POWER_FN, POWER_COUNT))}
    for fname, data in (('abilities', abil),
                        ('effects', {'effects': effects,
                                     'routines': routines,
                                     'functions': functions}),
                        ('race_abilities', races),
                        ('item_abilities', grants),
                        ('encounter_abilities', units)):
        with open('assets/abilities/%s.json' % fname, 'w',
                  encoding='utf-8') as f:
            json.dump(data, f, indent=1)

    print('%d abilities, %d effects, %d routines, %d learn lists (%d entries)'
          % (len(abil), len(effects), len(routines), len(races),
             sum(len(r['entries']) for r in races)))
    print('%d items teach abilities; %d encounter units decoded'
          % (len(grants), len(units)))
    print('\n  id name       element    MP  AP  power range area  effects'
          ' (target,routine,hit,power)')
    for i in (1, 2, 3, 23, 24, 25, 26, 29):
        a = abil[i]
        print('  %2d %-10s %-9s %3d %4d %5d %5d %4d  %s'
              % (i, a['name'], a['element'], a['mp_cost'], a['ap_cost'],
                 a['power'], a['range'], a['area'],
                 ' '.join('%02X,%02X,%02X,%02X' % (e['target'], e['routine'],
                                                   e['hit'], e['power'])
                          for e in a['effect_detail'])))

    counts = race_counts(rom)
    gaps = sum((u32(rom, RACE_LISTS + 4 * (r + 1))
                - u32(rom, RACE_LISTS + 4 * r)) // 8 == counts[r]
               for r in range(1, RACES - 1))
    print()
    real = ([('list length in code == gap between list pointers',
              gaps, RACES - 2)]
            + check_abilities(abil, effects, rom) + check_known(abil)
            + check_lists(abil, races) + check_jobs(rom, abil, races)
            + check_units(units, races) + check_grants(rom, grants, races))
    show('checks on the real tables', real)
    # one miss each is understood: race 22's list is shorter than its space,
    # and Doublecast has range shape 0
    short = {'list length in code == gap between list pointers': 1,
             'small fields inside their enums': 1}
    failed = [what for what, got, of in real
              if of - got != short.get(what, 0)]
    for what in failed:
        print('FAILED: ' + what)

    print('\ncontrols: the same checks on shifted tables (should fail)')
    for shift in (4, ABILITY_STRIDE):
        bad = read_abilities(rom, ui, ABILITY + shift)
        show('  ability table +0x%X' % shift,
             check_abilities(bad, effects, rom) + check_known(bad)
             + check_lists(bad, races))
    show('  effect table +1 byte',
         check_abilities(abil, read_effects(rom, EFFECT + 1), rom)[2:])
    bad = read_race_lists(rom, ui, RACE_LISTS + 4)
    # each list stays self-consistent under this shift, so only the checks
    # that tie a list to a unit's race can notice it
    show('  race pointer table +1 entry',
         check_units(read_unit_abilities(rom, unit_names, bad), bad))
    moved = [dict(g, teaches=[
        t if t['job'] == 0xFF else
        dict(t, job=t['job'] + 1,
             race=job_field(rom, t['job'] + 1, t['job'] + 1, 4))
        for t in g['teaches']]) for g in grants]
    show('  equipment grants read as the next job id',
         check_grants(rom, moved, races))
    print('\nwrote assets/abilities/*.json')
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
