#!/usr/bin/env python3
"""The AI's rule for each effect: when a computer unit wants a move that has it.

    python -m ffta.battle.ai dump  <rom> <dir>
    python -m ffta.battle.ai apply <rom> <dir> <out.gba>

dump writes three sheets.  ai_rules.tsv has one row per effect routine; edit
`judged_like` to give a routine another routine's rule (5 = always wanted,
14 = never).  ai_gates.tsv has one row per dice roll inside the rules; edit
`chance` (rolls of 101 that pass, 1..101).  A roll belongs to every rule
listed on its row.  ai_checks.tsv has one row per status test in the rules;
edit `status` to make the test look at another one.  Whether the rule then
wants the target with or without it stays as the sheet's `wants` says.

Format: docs/formats/battle-engine.md, "Enemy AI".
"""
import csv
import os
import struct
import sys

from ffta.gamedata.abilities import read_abilities, read_effects, names_of
from ffta.core.build import B, RomBuilder
from ffta.gamedata.stats import UI_NAMES

EVALUATOR = (0x080C32C0, 0x080C47A8)
TABLE, RULES = 0x080C3624, 92           # entry of routine r is at r - 1
ACCEPT, NEXT = 0x080C37B4, 0x080C477A   # want the move; try the next effect
STOP = (NEXT, 0x080C478C, 0x080C478E)
MODULO = 0x08142950                     # the game's signed remainder
CMP_SELF = 0x45C2                       # cmp sl, r8: is the target the actor
# the one-bit status readers, and what bit n of unit +0xE8 + i means
READERS = (0x080CD8B4, 0x080CDCA4)
STATUS = (
    (None, 'Quicken', 'Auto-Life', 'Regen', 'Astra', 'Reflect', 'Petrify',
     'Berserk'),
    ('Frog', 'Poison', 'Blind', 'Zombie', 'Conceal', 'Defending', 'Boost',
     'Hibernate'),
    ('Advice', 'Mow Down penalty', 'Morphed', 'Cover', 'Doom', 'Haste',
     'Slow', 'Stop'),
    ('Shell', 'Protect', 'Sleep', 'Silence', 'Confuse', 'Charm',
     'Immobilize', 'Disable'),
    ('Addle', 'Expert Guard', 'Speed down', 'Attack up', 'Attack down',
     'Magic up', 'Magic down', 'Defense up'),
    ('Defense down', 'Resistance up', 'Resistance down', 'Controlled'))
# the shared ends of a rule: which way the test just made has to come out
WANTS = {0x080C43DA: 'with', 0x080C4754: 'without'}


def read_table(rom):
    return list(struct.unpack_from('<%dI' % RULES, rom, TABLE - B))


def _half(rom, at):
    return struct.unpack_from('<H', rom, at - B)[0]


def _signed(value, bits):
    return value - (1 << bits) if value >> (bits - 1) else value


def readers(rom):
    """{status name: address of the function that reads it}."""
    out = {}
    for at in range(READERS[0], READERS[1], 4):
        head = [_half(rom, at + 2 * i) for i in range(4)]
        if head[0] != 0xB500 or head[3] != 0x7800:
            continue
        ops = {h >> 8: h & 0xFF for h in head[1:3]}
        if set(ops) != {0x30, 0x21} or not 0xE8 <= ops[0x30] <= 0xED:
            continue
        name = STATUS[ops[0x30] - 0xE8]
        bit = ops[0x21].bit_length() - 1
        if bit < len(name) and name[bit]:
            out[name[bit]] = at
    return out


def _call_target(rom, at):
    h, low = _half(rom, at), _half(rom, at + 2)
    return at + 4 + _signed((h & 0x7FF) << 12 | (low & 0x7FF) << 1, 23)


def _call(at, target):
    off = target - (at + 4)
    return struct.pack('<HH', 0xF000 | off >> 12 & 0x7FF,
                       0xF800 | off >> 1 & 0x7FF)


def walk(rom, entry, calls=None):
    """{(address of a gate's cmp, 'self' | 'other' | 'any')} reachable from a
    rule's first instruction.  Follows both ways of every branch."""
    gates, seen = set(), set()
    todo = [(entry, 'any')]
    while todo:
        at, who = todo.pop()
        while (at, who) not in seen and at not in STOP \
                and EVALUATOR[0] <= at < EVALUATOR[1]:
            seen.add((at, who))
            h = _half(rom, at)
            if h == CMP_SELF and _half(rom, at + 2) & 0xFE00 == 0xD000:
                branch = _half(rom, at + 2)
                taken = at + 6 + 2 * _signed(branch & 0xFF, 8)
                if branch & 0x100:          # bne: taken when not the actor
                    todo.append((taken, 'other'))
                    at, who = at + 4, 'self'
                else:
                    todo.append((taken, 'self'))
                    at, who = at + 4, 'other'
            elif 0xD000 <= h < 0xDE00:
                todo.append((at + 4 + 2 * _signed(h & 0xFF, 8), who))
                at += 2
            elif h & 0xF800 == 0xE000:
                at += 4 + 2 * _signed(h & 0x7FF, 11)
            elif h & 0xF800 == 0xF000:
                low = _half(rom, at + 2)
                target = at + 4 + _signed((h & 0x7FF) << 12
                                          | (low & 0x7FF) << 1, 23)
                if EVALUATOR[0] <= target < EVALUATOR[1]:
                    at = target             # a far jump inside the function
                    continue
                if target == MODULO:
                    # bl; lsls; asrs; cmp r0, #n; bgt or ble
                    cmp_at = at + 8
                    if _half(rom, cmp_at) & 0xFF00 != 0x2800 \
                            or _half(rom, at - 2) != 0x2165 \
                            and _half(rom, at - 6) != 0x2165:
                        raise ValueError('unexpected roll at 0x%08X' % at)
                    gates.add((cmp_at, who))
                elif calls is not None \
                        and READERS[0] <= target < READERS[1]:
                    calls.add(at)
                at += 4
            elif h & 0xFF00 == 0xBD00 or h & 0xFF80 == 0x4700 \
                    or h == 0x4687:
                break
            else:
                at += 2
    return gates


def read_rules(rom):
    """[{rule, address, gates}] and {gate address: {'who', 'chance', 'rules'}}"""
    rules, gates = [], {}
    for i, entry in enumerate(read_table(rom), 1):
        found = walk(rom, entry)
        rules.append({'rule': i, 'address': entry,
                      'gates': sorted({at for at, _ in found})})
        for at, who in found:
            g = gates.setdefault(at, {'who': set(), 'rules': set(),
                                      'chance': (_half(rom, at) & 0xFF) + 1})
            g['who'].add(who)
            g['rules'].add(i)
    return rules, gates


def _wants(rom, at):
    """'with' / 'without' for the test called at `at`, '' if it is not the
    last one of its rule."""
    at += 4
    while _half(rom, at) & 0xF800 == 0xE000:
        at += 4 + 2 * _signed(_half(rom, at) & 0x7FF, 11)
    if at not in WANTS and _half(rom, at) & 0xF800 == 0xF000:
        at = _call_target(rom, at)          # a far jump
    return WANTS.get(at, '')


def read_checks(rom):
    """{address of a call: {'status', 'wants', 'rules'}}"""
    names = {a: n for n, a in readers(rom).items()}
    out = {}
    for i, entry in enumerate(read_table(rom), 1):
        calls = set()
        walk(rom, entry, calls)
        for at in calls:
            c = out.setdefault(at, {'status': names[_call_target(rom, at)],
                                    'wants': _wants(rom, at), 'rules': set()})
            c['rules'].add(i)
    return out


def abilities_by_rule(rom):
    effects = read_effects(rom)
    out = {}
    for a in read_abilities(rom, names_of(rom, UI_NAMES)):
        for e in a['effects']:
            if e and e < len(effects) and a['name']:
                out.setdefault(effects[e]['routine'], []).append(a['name'])
    return out


def _first_alike(table, entry):
    return table.index(entry) + 1


def sheets(rom):
    used = abilities_by_rule(rom)
    table = read_table(rom)
    rules, gates = read_rules(rom)
    rows = [{'rule': r['rule'],
             'judged_like': _first_alike(table, r['address']),
             'gates': ' '.join('0x%08X' % g for g in r['gates']),
             'abilities': ', '.join(sorted(set(used.get(r['rule'], []))))}
            for r in rules]
    rolls = [{'gate': '0x%08X' % at, 'target': '/'.join(sorted(g['who'])),
              'chance': g['chance'],
              'rules': ' '.join(map(str, sorted(g['rules'])))}
             for at, g in sorted(gates.items())]
    checks = [{'check': '0x%08X' % at, 'status': c['status'],
               'wants': c['wants'],
               'rules': ' '.join(map(str, sorted(c['rules']))),
               'abilities': ', '.join(sorted({n for r in c['rules']
                                              for n in used.get(r, [])}))}
              for at, c in sorted(read_checks(rom).items())]
    return rows, rolls, checks


def dump(rom, outdir):
    os.makedirs(outdir, exist_ok=True)
    for name, rows in zip(SHEETS, sheets(rom)):
        path = os.path.join(outdir, name + '.tsv')
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, list(rows[0]), delimiter='\t',
                               lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
        print('%3d rows -> %s' % (len(rows), path))


SHEETS = ('ai_rules', 'ai_gates', 'ai_checks')


def _cells(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        yield from enumerate(csv.DictReader(f, delimiter='\t'), 2)


def apply(builder, indir):
    """Apply the sheets of DIR.  Returns the cells changed."""
    rom = builder.src
    table = read_table(rom)
    _, gates = read_rules(rom)
    checks, status = read_checks(rom), readers(rom)
    total = found = 0
    for name, key in zip(SHEETS, ('rule', 'gate', 'check')):
        path = os.path.join(indir, name + '.tsv')
        if not os.path.exists(path):
            continue
        found += 1
        seen = set()
        for line, row in _cells(path):
            try:
                ident = int(row[key], 0)
                if ident in seen:
                    raise ValueError('%s appears twice' % row[key])
                seen.add(ident)
                if key == 'rule':
                    like = int(row['judged_like'], 0)
                    if not (1 <= ident <= RULES and 1 <= like <= RULES):
                        raise ValueError('rules are 1..%d' % RULES)
                    if table[like - 1] != table[ident - 1]:
                        builder.write(TABLE + 4 * (ident - 1),
                                      struct.pack('<I', table[like - 1]))
                        total += 1
                elif key == 'check':
                    if ident not in checks:
                        raise ValueError('0x%08X is not a test' % ident)
                    want = row['status'].strip()
                    if want not in status:
                        raise ValueError('no test for status %r' % want)
                    if want != checks[ident]['status']:
                        builder.write(ident, _call(ident, status[want]))
                        total += 1
                else:
                    if ident not in gates:
                        raise ValueError('0x%08X is not a roll' % ident)
                    chance = int(row['chance'], 0)
                    if not 1 <= chance <= 101:
                        raise ValueError('chance: %d is outside 1..101'
                                         % chance)
                    if chance != gates[ident]['chance']:
                        builder.write(ident, bytes([chance - 1]))
                        total += 1
            except (ValueError, KeyError, TypeError) as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
    if not found:
        raise SystemExit('no ai_rules, ai_gates or ai_checks sheet in %s'
                         % indir)
    builder.log.append(('ai', indir, total))
    return total


def main(argv):
    verb = argv[0] if argv else None
    if (verb, len(argv)) not in (('dump', 3), ('apply', 4)):
        print(__doc__)
        return 2
    with open(argv[1], 'rb') as f:
        rom = f.read()
    if verb == 'dump':
        dump(rom, argv[2])
        return 0
    out = argv[3]
    if os.path.exists(out) and os.path.samefile(out, argv[1]):
        raise SystemExit('refusing to overwrite the source ROM')
    builder = RomBuilder(rom)
    n = apply(builder, argv[2])
    with open(out, 'wb') as f:
        f.write(builder.result())
    print('%d cell(s) changed -> %s' % (n, out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
