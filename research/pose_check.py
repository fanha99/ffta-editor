#!/usr/bin/env python3
"""Which attacker pose each ability animation asks for, which sprite sets cannot
give it, and which shipped job and ability pairs run into one.  The facts are in
docs/formats/battle-engine.md, "Attacker's pose".

    python research/pose_check.py [anim | sets | pairs]
"""
import os
import struct
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

from ffta.core import rompath
from ffta.gamedata import abilities, items, jobs
from ffta.gfx import sprites
from ffta.gfx.spell import Spell
from ffta.gfx.spells import assets

B = 0x08000000
CODE = (0x080D3000, 0x08120000)
POSE, DIRECT, WAIT = 0x080DDF68, (0x080DE12C, 0x080DE150, 0x080DE168,
                                  0x080DE188), 0x080DE4B0
WEAPON = 0x8007
ATTACK_POSE = {t: a for a, types in (
    (0x54, (1, 2, 3, 4, 5, 6, 7, 9)), (0x60, (8, 15)), (0x6C, (13, 14)),
    (0x70, (19,)), (0x78, (10, 11, 12, 16))) for t in types}
UNARMED = 0x34
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB)


def word(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def reg(name):
    return {'sb': 9, 'sl': 10, 'fp': 11, 'ip': 12}.get(name) or (
        int(name[1:]) if name[0] == 'r' and name[1:].isdigit() else None)


def imm(text):
    return int(text.strip().lstrip('#'), 0)


def merge(a, b):
    out = {k: a[k] | b[k] for k in a if k in b and k != 'sp'}
    out = {k: v for k, v in out.items() if len(v) <= 12}
    out['sp'] = a['sp']
    return out


def step(rom, i, s):
    op, args = i.mnemonic, [x.strip() for x in i.op_str.split(',')]
    if op == 'push':
        s['sp'] -= 4 * len(args)
        return
    if args[0] == 'sp' and op in ('sub', 'add'):
        s['sp'] += imm(args[-1]) * (1 if op == 'add' else -1)
        return
    if op.startswith('str'):
        if '[sp' in i.op_str:
            at = s['sp'] + (imm(args[-1].rstrip(']'))
                            if len(args) > 2 else 0)
            value = s.get(reg(args[0]))
            s.pop(('sp', at), None)
            if value is not None and op == 'str':
                s['sp', at] = value
        return
    d = reg(args[0])
    if d is None or op.startswith(('cmp', 'cmn', 'tst', 'b', 'pop')):
        return
    value = None
    if op.startswith('ldr'):
        if '[pc' in i.op_str:
            at = ((i.address + 4) & ~3) + imm(args[-1].rstrip(']'))
            value = frozenset([word(rom, at)])
        elif '[sp' in i.op_str:
            at = s['sp'] + (imm(args[-1].rstrip(']'))
                            if len(args) > 2 else 0)
            value = s.get(('sp', at))
    else:
        last = args[-1]
        right = frozenset([imm(last)]) if last[0] == '#' else s.get(reg(last))
        left = s.get(reg(args[-2])) if len(args) > 2 else s.get(d)
        if op in ('movs', 'mov', 'adds') and len(args) == 2 and op != 'adds':
            value = right
        elif op == 'adds' and len(args) == 3 and last == '#0':
            value = left
        elif left is not None and right is not None:
            f = {'adds': lambda x, y: x + y, 'add': lambda x, y: x + y,
                 'subs': lambda x, y: x - y, 'lsls': lambda x, y: x << y,
                 'lsrs': lambda x, y: x >> y, 'orrs': lambda x, y: x | y,
                 'ands': lambda x, y: x & y}.get(op)
            if f:
                value = frozenset(f(x, y) & 0xFFFFFFFF
                                  for x in left for y in right)
    if value is None or len(value) > 12:
        s.pop(d, None)
    else:
        s[d] = value


def walk(rom, start):
    """({called address}, {task address}, {call site: (target, state)})."""
    seen, todo, calls, tasks = {}, [(start, {'sp': 0})], {}, set()
    while todo:
        at, s = todo.pop()
        if not CODE[0] <= at < CODE[1] + 0x2000:
            continue
        if at in seen:
            new = merge(seen[at], s)
            if new == seen[at]:
                continue
            s = new
        seen[at] = s
        i = next(MD.disasm(rom[at - B:at - B + 4], at), None)
        if i is None:
            continue
        s = dict(s)
        op, nxt = i.mnemonic, at + i.size
        if op == 'bl':
            target = imm(i.op_str)
            calls[at] = target, dict(s)
            for r in (0, 1, 2, 3, 12):
                s.pop(r, None)
            todo.append((nxt, s))
        elif op == 'bx' or (op == 'pop' and 'pc' in i.op_str):
            pass
        elif op == 'b':
            todo.append((imm(i.op_str), s))
        elif op == 'mov' and i.op_str.startswith('pc'):
            for v in {v for k, vs in s.items() if k != 'sp' for v in vs} | {
                    word(rom, ((a + 4) & ~3) + 4 * (rom[a - B]) )
                    for a in range(max(start, at - 24), at, 2)
                    if rom[a - B + 1] & 0xF8 == 0x48}:
                k = v
                while start <= k < start + 0x3000 and not k & 3 and \
                        start <= word(rom, k) < start + 0x3000:
                    todo.append((word(rom, k) & ~1, s))
                    k += 4
        elif op[0] == 'b' and op[1:] in ('eq ne hs lo mi pl vs vc hi ls ge '
                                         'lt gt le').split():
            todo.append((imm(i.op_str), dict(s)))
            todo.append((nxt, s))
        else:
            step(rom, i, s)
            if op == 'ldr' and '[pc' in i.op_str:
                for v in s.get(reg(i.op_str.split(',')[0]), ()):
                    if v & 1 and CODE[0] <= v < CODE[1]:
                        tasks.add(v - 1)
            todo.append((nxt, s))
    return {t for t, _ in calls.values()}, tasks, calls


_walked = {}


def asked(rom, routine):
    """[(pose command or None, ((type, event),) or None, site)] of a routine
    and the tasks it starts, and the sites of bare event waits."""
    seen, todo, poses, waits = set(), [routine], [], []
    skip = {POSE, WAIT, 0x080D3508, *DIRECT}
    while todo:
        f = todo.pop()
        if f in seen or f in skip or not CODE[0] <= f < CODE[1]:
            continue
        seen.add(f)
        if f not in _walked:
            _walked[f] = walk(rom, f)
        called, tasks, calls = _walked[f]
        todo += called | tasks
        for site, (target, s) in calls.items():
            if target == WAIT:
                waits.append(site)
            if target != POSE:
                continue
            count, table = s.get(3), s.get(('sp', s['sp'] + 4))
            entries = None
            if table and all(B <= t < B + len(rom) for t in table):
                entries = tuple(sorted({
                    (rom[t - B + 4 * n], rom[t - B + 4 * n + 1])
                    for t in table for n in range(min(count) if count else 1)}))
            for command in s.get(2) or (None,):
                poses.append((None if command is None else command & 0xFFFF,
                              entries, site))
    return poses, waits


def events(spell, number, animation, layer):
    """The events of one sprite of a unit, None where it has no record."""
    index = word(spell.rom, sprites.SPRITE_INDEX_PTR)
    actions = word(spell.rom, index + 4 * number)
    record = (animation >> 2) * 2 + (animation & 3 in (1, 2))
    a = word(spell.rom, actions + 12 * record + 4 * layer)
    if not B <= a < B + len(spell.rom):
        return None
    return {v for _, c, v, _ in Spell.anim_steps(spell, number, animation, layer)
            if c == sprites.EVENT}


def held(found, kind, event):
    """Whether the sprites [body, layers] a wait reads can reach the event."""
    body, layers = found[0], [e for e in found[1:] if e is not None]
    def has(e):
        return bool(e) and (event == 0xFF or event in e)
    if kind == 0 or event == 0xFF:
        return has(layers[0] if layers else body)
    return all(has(e) for e in [body] + layers)


class Check:
    def __init__(self, rom):
        self.rom, self.spell = rom, SimpleNamespace(rom=rom)
        self.sets = sprites.sprite_sets(rom, sprites.bases(rom))
        self.weapons = {}
        for i in range(1, sprites.ITEM_COUNT):
            at = sprites.ITEMS - B + i * sprites.ITEM_REC
            number = struct.unpack_from('<H', rom, at + 0x0E)[0]
            kind = rom[at + 8]
            if number and kind < 20:
                self.weapons.setdefault(kind, set()).add(number)
        self._faults = {}

    def lacks(self, number, animation):
        return len(self.sets[number]['actions']) <= (animation >> 2) * 2 + 1

    def fault(self, number, command, entries, kinds):
        """'null' (no body record), 'event' (a wait that never ends) or
        None, over the four facings and the weapon types of `kinds`."""
        key = number, command, entries, kinds
        if key in self._faults:
            return self._faults[key]
        out = None
        for kind in (kinds or (0,)) if command & 0x8000 else (None,):
            anim = command if kind is None else ATTACK_POSE.get(kind, UNARMED)
            for facing in range(4):
                n = anim + facing
                if self.lacks(number, n) or \
                        events(self.spell, number, n, 0) is None:
                    out = 'null'
                    break
                found = [events(self.spell, number, n, k) for k in (0, 1, 2)]
                for w in sorted(self.weapons.get(kind, ())) if kind else (None,):
                    seen = found
                    if w is not None:
                        seen = [found[0],
                                events(self.spell, w, 4 + facing, 0)]
                    if not all(held(seen, t, e) for t, e in entries):
                        out = out or 'event'
        self._faults[key] = out
        return out


def name_of(command):
    return 'weapon' if command & 0x8000 else '0x%02X' % command


def main(argv):
    with open(rompath.default_rom(), 'rb') as f:
        rom = f.read()
    what = argv[0] if argv else None
    check = Check(rom)
    animations = assets.read_animations(rom)
    per, unknown, none, bare = {}, [], [], []
    for a in animations:
        poses, waits = asked(rom, a['code'])
        known = {(c, e) for c, e, _ in poses if c is not None and e}
        if any(c is None or not e for c, e, _ in poses):
            unknown.append(a['id'])
        elif not poses:
            (bare if waits else none).append(a['id'])
        per[a['id']] = known
    if what in (None, 'anim'):
        groups = {}
        for i, known in per.items():
            for c, e in known:
                key = name_of(c), ' '.join('%d:%d' % x for x in e)
                groups.setdefault(key, []).append(i)
        print('animations %d; with a pose %d; no pose call %d; wait without '
              'pose call %d; undetermined (some call unread) %d' % (
                  len(animations), sum(bool(v) for v in per.values()),
                  len(none), len(bare), len(unknown)))
        for (c, e), ids in sorted(groups.items()):
            print('  %-7s type:event %-12s %3d  %s' % (
                c, e, len(ids), ','.join(map(str, ids))))
        print('  undetermined:', ','.join(map(str, unknown)))
        print('  bare waits:', ','.join(map(str, bare)))
    kinds_all = tuple(sorted(check.weapons))
    if what in (None, 'sets'):
        wanted = sorted({k for v in per.values() for k in v},
                        key=lambda k: (k[0], k[1]))
        print('sets %d; weapon types with a picture %s' % (len(check.sets),
                                                            kinds_all))
        for c, e in wanted:
            bad = {}
            for n in range(len(check.sets)):
                fault = check.fault(n, c, e, ())
                if fault:
                    bad.setdefault(fault, []).append(n)
            print('  %s %s: ' % (name_of(c), e) + '; '.join(
                '%s %d sets' % (k, len(v)) for k, v in sorted(bad.items())))
    if what in (None, 'pairs'):
        ui = jobs.pointer_table(rom, jobs.UI_NAMES)
        ui = [jobs.decode(rom, p) for p in ui]
        lists = abilities.read_race_lists(rom, ui)
        table = abilities.read_abilities(rom, ui)
        hits, pairs, partial = [], 0, 0
        for j in jobs.read_jobs(rom, ui=ui):
            first, last = j['abilities']
            if not 0 < j['race'] < len(lists) or not first:
                continue
            kinds = tuple(t for t in kinds_all
                          if jobs.ITEM_TYPES[t] in j['equip_types'])
            for entry in lists[j['race']]['entries'][first:last + 1]:
                if not 0 < entry['ref'] < len(table) or entry['type'] not in (1, 4):
                    continue
                anim = table[entry['ref']]['animation']
                number = j['sprite']
                if not per.get(anim) or number >= len(check.sets):
                    continue
                pairs += 1
                faults = [(name_of(c), e, check.fault(number, c, e, kinds))
                          for c, e in sorted(per[anim])]
                head = (j['job'], j['name'], number, entry['ref'],
                        entry['name'], anim)
                if all(f for _, _, f in faults):
                    hits.append((head, faults))
                elif any(f for _, _, f in faults):
                    partial += 1
        print('shipped pairs checked %d; every alternative faults %d; some '
              'alternative faults %d' % (pairs, len(hits), partial))
        for head, faults in hits:
            print('  job %d %s set %d: ability %d %s anim %d' % head, faults)


if __name__ == '__main__':
    main(sys.argv[1:])
