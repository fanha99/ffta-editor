"""Other ways for a battle to end.

    endings.add(builder, rules, battles) -> [event id of each rule]

A rule is a dict with any of

    survive  {'turns': n}: won once n turns have been taken, both sides
             counted; {'turns': n, 'unit': u}: once unit u has had n turns
    defeat   u: won when unit u falls; {'unit': u, 'hp': p}: won when u's HP
             is below p percent
    protect  u, or a list: the mission is lost when one of them falls

`battles` gives for each rule (deployment tiles, unit ids of the encounter).
A unit id is byte +0x00 of an encounter unit record; 2 is Marche, whose fall
the game already counts as a defeat.  A rule that needs a clan unit on the map
(survive by Marche's turns, protect of a unit the encounter lacks) puts it on a
deployment tile before the deploy screen, and it cannot be taken off.

Give the battle entry the returned event as its +1 byte.  `newbattle.py` does
both.  Each distinct rule takes one of the eight cutscene groups that no battle
uses: it gets copies of the generic battles' scripts (group 61), so that its own
trigger scripts touch no other battle.  Call once per builder.

Format: docs/formats/scripts.md, "The small VM (triggers)".
"""
import struct

from ffta.scene import scriptasm
from ffta.core.build import B, EVENT_COUNT, RELOCATABLE

GROUPS = (15, 33, 34, 36, 46, 48, 49, 54)   # no battle entry, no triggers
GENERIC = 61                                # the generic battles' group
SCRIPTS = 5                                 # 61:0..61:4
FIRST_EVENT = 173                           # event of 61:0; 61:n is this + n
WON = 2                                     # 61:2, the victory scene
MARCHE = 2
KEPT = 47                    # unit bit: cannot be taken off the deploy screen
BANK_ENDS = (5, 6, 7)                       # trigger banks that name 61's events
TURNS_BANK = 3                              # run as a turn starts

ARCHIVE, ARCHIVE_LITERAL = 0x08A1A908, 0x0800A148
LENGTHS = 0x0836D5A4                        # {u16 length, u32 handler} x 17
BANKS, INDICES = 8, 63
STOP, JUMP, EVENT, UNIT_TURN, TURN_SUM = 0x00, 0x01, 0x05, 0x07, 0x0B
STANDING, HP_AT_LEAST = 0x06, 0x09         # branch while the unit is so
LOST = 0xAA                            # event of a lost mission, as when Marche falls
KEYS = ('survive', 'defeat', 'protect')


def _length(rom, op):
    return struct.unpack_from('<H', rom, LENGTHS - B + 6 * op)[0]


def script_at(buf, start):
    """The bytes of one trigger script: its head to the last reachable byte."""
    todo, done, end = [start], set(), start + 1
    while todo:
        p = todo.pop()
        if p in done:
            continue
        done.add(p)
        op = buf[p]
        n = 1 if op == STOP else _length(buf, op)
        end = max(end, p + n)
        if op == STOP:
            continue
        if op == JUMP or (op >= 4 and op != EVENT):
            todo.append(p + n + struct.unpack_from('<H', buf, p + n - 2)[0])
        if op != JUMP:
            todo.append(p + n)
    return bytes(buf[start:end])


def read_triggers(buf, addr=ARCHIVE):
    """[bank][index] -> script bytes."""
    a = addr - B
    out = []
    for bank in range(BANKS):
        base = a + struct.unpack_from('<H', buf, a + 2 * bank)[0]
        count = 1 if bank == 2 else INDICES
        offs = struct.unpack_from('<%dH' % count, buf, base)
        out.append([script_at(buf, base + o) for o in offs])
    return out


def pack_triggers(banks):
    head, body = [], bytearray()
    for scripts in banks:
        head.append(2 * len(banks) + len(body))
        table, blob = [], bytearray()
        for s in scripts:
            table.append(2 * len(scripts) + len(blob))
            blob += s
        body += struct.pack('<%dH' % len(table), *table) + blob
        body += bytes(len(body) % 2)
    return struct.pack('<%dH' % len(head), *head) + bytes(body)


def turn_script(turns, unit, event):
    """Name `event` as the turn after the `turns`th starts."""
    if unit is None:
        test = bytes([TURN_SUM, turns + 1])
    else:
        test = bytes([UNIT_TURN, unit, turns + 1])
    # if the test passes, jump the stop
    return (test + struct.pack('<H', 1) + bytes([STOP, EVENT])
            + struct.pack('<H', event) + bytes([STOP]))


def guard(test, event):
    """Name `event` and stop unless `test` branches; else run what follows."""
    return (test + struct.pack('<H', 4) + bytes([EVENT])
            + struct.pack('<H', event) + bytes([STOP]))


def renamed(buf, script, events):
    """`script` with the event numbers in `events` replaced."""
    out = bytearray(script)
    p = 0
    while p < len(out):
        if out[p] == EVENT:
            old = struct.unpack_from('<H', out, p + 1)[0]
            struct.pack_into('<H', out, p + 1, events.get(old, old))
        p += 1 if out[p] == STOP else _length(buf, out[p])
    return bytes(out)


def _number(value, lo, hi, what):
    if not isinstance(value, int) or not lo <= value <= hi:
        raise ValueError('%s must be %d..%d, not %r' % (what, lo, hi, value))
    return value


def _known(value, keys, what):
    extra = set(value) - set(keys)
    if extra:
        raise ValueError('%s has unknown keys: %s'
                         % (what, ', '.join(sorted(extra))))


def check_rule(rule):
    """(survive (turns, unit), defeat (unit, hp), protected units)."""
    _known(rule, KEYS, 'an ending')
    survive = defeat = None
    if 'survive' in rule:
        v = rule['survive']
        _known(v, ('turns', 'unit'), 'survive')
        survive = (_number(v.get('turns'), 1, 254, 'survive.turns'),
                   _number(v['unit'], 1, 255, 'survive.unit')
                   if 'unit' in v else None)
    if 'defeat' in rule:
        v = rule['defeat']
        v = v if isinstance(v, dict) else {'unit': v}
        _known(v, ('unit', 'hp'), 'defeat')
        defeat = (_number(v.get('unit'), MARCHE + 1, 127, 'defeat.unit'),
                  _number(v['hp'], 10, 100, 'defeat.hp')
                  if 'hp' in v else None)
    protect = rule.get('protect', [])
    protect = protect if isinstance(protect, list) else [protect]
    if MARCHE in protect:
        raise ValueError('a fallen Marche already loses the battle')
    for u in protect:
        _number(u, MARCHE + 1, 127, 'protect')
    if defeat and defeat[0] in protect:
        raise ValueError('unit %d is both to defeat and to protect'
                         % defeat[0])
    return survive, defeat, tuple(protect)


def plan(rule, tiles, units):
    """One rule with what it has to put on the map: ((unit, tile), ...)."""
    survive, defeat, protect = check_rule(rule)
    if defeat and defeat[0] not in units:
        raise ValueError('defeat: the encounter has no unit %d' % defeat[0])
    placed = [MARCHE] if survive and survive[1] == MARCHE else []
    placed += [u for u in protect if u not in units]
    if len(placed) > len(tiles):
        raise ValueError('%d units to place and %d deployment tiles'
                         % (len(placed), len(tiles)))
    return (survive, defeat, protect,
            tuple((u, tuple(t)) for u, t in zip(placed, tiles)))


def placing(rom, script, unit, tile):
    """`script` with `unit` put on `tile` as soon as the units are loaded."""
    lens = scriptasm.lengths(rom)
    lines = scriptasm.dumps(script, lens)
    if isinstance(lines, str):
        lines = lines.split('\n')
    at = [i for i, line in enumerate(lines) if line.endswith('load_units')]
    if len(at) != 1:
        raise ValueError('the script does not load its units once')
    lines[at[0] + 1:at[0] + 1] = ['place %d %d/%d 0 0/2 0' % (unit, *tile),
                                  'set_unit_bit %d %d 1' % (unit, KEPT)]
    return scriptasm.loads('\n'.join(lines), lens)


def _cutscenes(builder):
    """The cutscene archive as it stands, as [group][script] bytes."""
    base, literal = RELOCATABLE['cutscenes']
    addr, end = builder.u32(literal), RELOCATABLE['dialogue'][0]
    for item in builder.log:
        if item[:2] == ('archive', 'cutscenes'):
            addr, end = item[2], item[2] + item[3]
    a, buf = addr - B, builder.buf
    first = struct.unpack_from('<I', buf, a)[0]
    tops = list(struct.unpack_from('<%dI' % (first // 4), buf, a))
    tops.append(end - addr)
    groups = []
    for g in range(len(tops) - 1):
        start, stop = a + tops[g], a + tops[g + 1]
        n = struct.unpack_from('<I', buf, start)[0] // 4
        offs = list(struct.unpack_from('<%dI' % n, buf, start))
        offs.append(stop - start)
        groups.append([bytes(buf[start + offs[k]:start + offs[k + 1]])
                       for k in range(n)])
    return addr, groups


def add(builder, rules, battles):
    if not rules:
        return []
    wanted = [plan(rule, *battle) for rule, battle in zip(rules, battles)]
    kinds = list(dict.fromkeys(wanted))
    count = getattr(builder, 'event_count', EVENT_COUNT)
    # an entry holds its event in one byte
    most = min(len(GROUPS), len(range(count, 256, SCRIPTS)))
    if len(kinds) > most:
        raise ValueError('at most %d different endings' % most)
    current, groups = _cutscenes(builder)
    ev_base, ev_literal = RELOCATABLE['events']
    at = builder.u32(ev_literal) - B
    events = bytearray(builder.buf[at:at + 4 * count])

    if builder.u32(ARCHIVE_LITERAL) != ARCHIVE:
        raise ValueError('the trigger archive was already moved')
    banks = read_triggers(builder.buf)

    made = {}
    for group, kind in zip(GROUPS, kinds):
        index = len(groups[group - 1])
        scripts = groups[GENERIC - 1][:SCRIPTS]
        survive, defeat, protect, placed = kind
        for unit, tile in reversed(placed):
            scripts[0] = placing(builder.src, scripts[0], unit, tile)
        groups[group - 1] += scripts
        new = {}
        for k in range(SCRIPTS):
            new[FIRST_EVENT + k] = len(events) // 4
            old = events[4 * (FIRST_EVENT + k):4 * (FIRST_EVENT + k) + 4]
            events += bytes([group, index + k, old[2], old[3]])
        won = new[FIRST_EVENT + WON]
        # defeats first: losing and winning at once is a loss
        guards = b''.join(guard(bytes([STANDING, u]), LOST)
                          for u in protect)
        if defeat:
            unit, hp = defeat
            test = (bytes([STANDING, unit]) if hp is None
                    else bytes([HP_AT_LEAST, unit, hp]))
            guards += guard(test, won)
        for bank in BANK_ENDS:
            banks[bank][group] = guards + renamed(builder.buf,
                                                  banks[bank][GENERIC], new)
        banks[TURNS_BANK][group] = guards + (
            turn_script(*survive, won) if survive else bytes([STOP]))
        made[kind] = new[FIRST_EVENT]
    builder.rebuild_two_level('cutscenes', groups, width=4, expect=current)
    builder.repoint(ev_literal, builder.alloc(bytes(events), align=4),
                    expect=builder.u32(ev_literal))
    builder.event_count = len(events) // 4
    builder.repoint(ARCHIVE_LITERAL,
                    builder.alloc(pack_triggers(banks), align=4),
                    expect=ARCHIVE)
    return [made[k] for k in wanted]
