#!/usr/bin/env python3
"""Cross-reference FFTA's story flags and variables.

    python tools/flags.py <rom> [outdir]            # default build/D5
    python tools/flags.py <rom> --show flag 0x265
    python tools/flags.py <rom> --show var 8
    python tools/flags.py <rom> --unresolved

Read only; needs capstone.  Takes a few minutes, nearly all of it in the code
pass (flags_thumb.py).

Storage (the save is a copy of EWRAM from 0x02000000)
    flag n   bit n&7 of byte 0x02001F70 + n//8    n < 0x600
    var n    byte 0x02002030 + n                  n < 0x100 as far as seen
In mission records and the other condition tables a u16 >= 0x600 means var
(u16 - 0x600).

Where numbers come from
    code     every BL to the six accessors, with r0 propagated (flags_thumb.py)
    scene    cutscene ops 0x1A (set flag) 0x1B (set var) 0x65 (branch if flag)
    trigger  the small VM at 0x08A1A908: ops 02 03 04
    mission  three conditions, four effects, the done flag 0x2FF+id
    table    other ROM tables that hold flag numbers (see TABLES)
"""
import collections
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cutscenes as cs                                        # noqa: E402
import missions                                               # noqa: E402
from flags_rules import RULES, TABLES                         # noqa: E402
from flags_thumb import Const, Phi, Rom, Sym, B               # noqa: E402
from text import pointer_table, decode                        # noqa: E402

FLAGS_AT, VARS_AT = 0x02001F70, 0x02002030
NFLAGS, NVARS = 0x600, 0x100

# address -> (space, how, register of the number, register of the value)
ACCESSORS = {
    0x080C9540: ('flag', 'read', 0, None),
    0x080C9574: ('flag', 'write', 0, 1),
    0x080C95A8: ('var', 'read', 0, None),
    0x080C95C0: ('var', 'write', 0, 1),
    0x080C95D8: ('flag', 'read', 0, None),      # same, on a save buffer
    0x080C960C: ('flag', 'write', 0, 1),
}

SMALL_TABLE, SMALL_ARCHIVE = 0x0836D5A4, 0x08A1A908
SMALL_BANKS, SMALL_SCRIPTS = 8, 63


class Ref(object):
    def __init__(self, space, number, how, source, where, detail=''):
        self.space, self.number, self.how = space, number, how
        self.source, self.where, self.detail = source, where, detail

    def key(self):
        return (self.space, self.number, self.source, self.where, self.how,
                self.detail)


def split(u16):
    """A condition table's number: (space, n)."""
    return ('var', u16 - 0x600) if u16 > 0x5FF else ('flag', u16)


# ------------------------------------------------------------------- code

class Code(object):
    def __init__(self, data):
        self.rom = Rom(data)
        self.cache = {}

    def calls(self, fn):
        """{site: (target, registers)} for one function."""
        if fn not in self.cache:
            out = {}

            def hook(kind, pc, *rest):
                if kind == 'call':
                    out[pc] = (rest[0], list(rest[1]))
            self.rom.analyse(fn, hook)
            self.cache[fn] = out
        return self.cache[fn]

    def at(self, site):
        fn = self.rom.function_of(site)
        got = self.calls(fn).get(site)
        if got:
            return got, False
        out = {}

        def hook(kind, pc, *rest):
            if kind == 'call':
                out[pc] = (rest[0], list(rest[1]))
        self.rom.linear(site, hook)
        return out.get(site), True

    def through_callers(self, fn, value, depth=0):
        """A number that is just an argument: ask the callers.  Returns
        (set of ints, [unresolved descriptions])."""
        if isinstance(value, Const):
            return set(value.v), []
        if isinstance(value, Phi):
            nums, rest = set(), []
            for a in value.alts:
                n, r = self.through_callers(fn, a, depth)
                nums |= n
                rest += r
            return nums, rest
        tag = value.tag
        if (tag.startswith('arg') and len(tag) == 4 and not value.shift
                and depth < 3):
            reg = int(tag[3])
            nums, rest = set(), []
            sites = self.rom.bl.get(fn, [])
            if not sites:
                return set(), ['%s of %08X, no BL callers' % (tag, fn)]
            for s in sites:
                got, _ = self.at(s)
                if not got:
                    rest.append('unreached caller %08X' % s)
                    continue
                v = got[1][reg]
                n, r = self.through_callers(self.rom.function_of(s), v,
                                            depth + 1)
                nums |= {(x + value.add) & 0xFFFF for x in n}
                rest += r
            return nums, rest
        return set(), [value.text()]

    def accesses(self):
        out = []
        for target, (space, how, reg, vreg) in sorted(ACCESSORS.items()):
            for site in self.rom.bl.get(target, []):
                fn = self.rom.function_of(site)
                got, linear = self.at(site)
                value = got[1][reg]
                nums, rest = self.through_callers(fn, value)
                arg = got[1][vreg] if vreg is not None else None
                if isinstance(arg, Const):
                    arg = '/'.join('%d' % x for x in sorted(arg.v)[:4])
                elif arg is not None:
                    arg = '?'
                out.append({'site': site, 'fn': fn, 'space': space,
                            'how': how, 'numbers': sorted(nums),
                            'open': rest, 'value': arg, 'linear': linear,
                            'expr': value.text()})
        return sorted(out, key=lambda a: a['site'])

    def direct(self):
        """Loads and stores that reach the two arrays without an accessor."""
        out = []
        end = 0x20D0            # where the battle structure begins
        words = set(range(FLAGS_AT, 0x02000000 + end)) | set(range(0x1F70, end))
        rom = self.rom
        fns = set()
        for off in range(0, 0x149000, 4):
            if struct.unpack_from('<I', rom.data, off)[0] in words:
                for a in range(B + off - 1024, B + off, 2):
                    h = rom.u16(a)
                    if ((h & 0xF800) == 0x4800
                            and ((a + 4) & ~3) + (h & 0xFF) * 4 == B + off):
                        fns.add(rom.function_of(a))
        for fn in sorted(fns):
            hits = {}

            def hook(kind, pc, *rest):
                if kind == 'call':
                    return
                addr = rest[0]
                if isinstance(addr, Const):
                    vals = [v for v in addr.v if FLAGS_AT <= v < 0x020020D0]
                    if vals:
                        hits[pc] = (kind, '0x%08X' % min(vals))
                elif (isinstance(addr, Sym)
                      and FLAGS_AT <= addr.add < 0x020020D0):
                    hits[pc] = (kind, addr.text()[:90])
            rom.analyse(fn, hook)
            for pc, (kind, addr) in sorted(hits.items()):
                out.append((pc, fn, kind, addr))
        return out


# ------------------------------------------------------------------ scenes

def scenes(rom):
    """Cutscene operands, per extent.  An extent is walked from its head; where
    the walk desynchronises, the rest is reported as not read."""
    lengths = cs.opcode_lengths(rom)
    raw = cs.raw_scripts(rom)
    seen = {}
    for s in raw:
        seen.setdefault(s['addr'], s)
    refs, desync = [], []
    ends = cs.extent_ends(rom)
    for addr, s in sorted(seen.items()):
        where = 'scene %d:%d' % (s['group'], s['script'])
        ins, ok = cs.disassemble(rom, addr, lengths, ends[addr])
        for x in ins:
            op, a = x['op'], bytes.fromhex(x['operands'])
            i = int(x['addr'], 16) - addr
            if op in (0x1A, 0x1B, 0x65):
                num = a[0] | a[1] << 8
                if op == 0x1A:
                    refs.append(Ref('flag', num, 'write', 'scene', where,
                                    '=%d @%04X' % (a[2], i)))
                elif op == 0x1B:
                    refs.append(Ref('var', num, 'write', 'scene', where,
                                    '=%d @%04X' % (a[2], i)))
                else:
                    refs.append(Ref('flag', num, 'read', 'scene', where,
                                    'branch if set @%04X' % i))
        if not ok:
            end = int(ins[-1]['addr'], 16) + lengths[ins[-1]['op']] - addr if ins else 0
            desync.append((addr, where, end, len(s['bytes'])))
    return refs, desync, len(seen)


def scan_desync(rom, desync):
    """Byte patterns that could be a flag or var op, at every offset of the
    extents whose walk fails.  The walk may have gone wrong well before the
    byte that stopped it, so the whole extent is searched, not the rest."""
    out = []
    raw = {s['addr']: s['bytes'] for s in cs.raw_scripts(rom)}
    for addr, where, _, length in desync:
        buf = raw[addr]
        for i in range(length - 3):
            num = buf[i + 1] | buf[i + 2] << 8
            if buf[i] == 0x1A and buf[i + 3] <= 1 and num < NFLAGS:
                out.append(('flag', num, where, i))
            elif buf[i] == 0x1B and num < NVARS:
                out.append(('var', num, where, i))
            elif buf[i] == 0x65 and i + 5 <= length and num < NFLAGS:
                out.append(('flag', num, where, i))
    return out


# ---------------------------------------------------------------- triggers

def triggers(rom):
    """The small VM.  Bank = moment, index = event group.  Every instruction
    reachable from a script's head is decoded; an unknown byte is reported."""
    a = SMALL_ARCHIVE - B
    lengths = [struct.unpack_from('<H', rom, SMALL_TABLE - B + 6 * k)[0]
               for k in range(17)]
    refs, scripts, bad = [], [], []
    for bank in range(SMALL_BANKS):
        base = a + struct.unpack_from('<H', rom, a + 2 * bank)[0]
        # Offsets are not in order, so the table's size is its smallest
        # offset, not its first.  Bank 2 is run with index 0 only.
        count = 1 if bank == 2 else SMALL_SCRIPTS
        offs = struct.unpack_from('<%dH' % count, rom, base)
        assert min(offs) == 2 * count, (bank, min(offs))
        for index in range(count):
            start = base + struct.unpack_from('<H', rom, base + 2 * index)[0]
            todo, done, ins = [start], set(), {}
            while todo:
                p = todo.pop()
                if p in done:
                    continue
                done.add(p)
                op = rom[p]
                if op == 0:
                    continue
                if op >= 17:
                    bad.append((bank, index, p - start, op))
                    continue
                n = lengths[op]
                ins[p - start] = (op, bytes(rom[p + 1:p + n]))
                disp = struct.unpack_from('<H', rom, p + n - 2)[0]
                if op == 0x01:
                    todo.append(p + n + disp)
                    continue
                todo.append(p + n)
                if op >= 0x04 and op != 0x05:
                    todo.append(p + n + disp)
            events = [o[0] | o[1] << 8 for _, (op, o) in sorted(ins.items())
                      if op == 5]
            scripts.append({'bank': bank, 'index': index, 'ins': ins,
                            'events': events})
            where = 'trigger %d/%d' % (bank, index)
            pushes = 'events ' + ','.join(map(str, events)) if events else ''
            for off, (op, o) in sorted(ins.items()):
                if op in (2, 3, 4):
                    num = o[0] | o[1] << 8
                    space = 'var' if op == 3 else 'flag'
                    how = 'read' if op == 4 else 'write'
                    what = ('branch if set' if op == 4 else '=%d' % o[2])
                    refs.append(Ref(space, num, how, 'trigger', where,
                                    ('%s @%02X; %s' % (what, off,
                                                       pushes)).strip('; ')))
    return refs, scripts, bad


# ---------------------------------------------------------------- missions

def mission_refs(rom):
    refs = []
    for m in missions.read(rom):
        i = m['id']
        if not i:
            continue
        # func_080CFCD0 skips rank 0, so such a record is never listed
        listed = '' if m['rank'] else ' (rank 0: never listed)'
        where = 'mission %d %s' % (i, m['name'])
        for k in (1, 2, 3):
            num, val = m['cond%d_flag' % k], m['cond%d_value' % k]
            if not num:
                continue
            space, n = split(num)
            if space == 'var':
                text = 'needs >= %d' % val
            else:
                text = {0: 'needs clear', 1: 'needs set'}.get(
                    val, 'no constraint (value %d)' % val)
            refs.append(Ref(space, n, 'read', 'mission', where,
                            text + listed))
        for name in ('win1', 'win2', 'lose1', 'lose2'):
            num, op, amount = (m[name + '_target'], m[name + '_op'],
                               m[name + '_amount'] & 0xFF)
            if not op:
                continue
            space, n = split(num)
            if op in (1, 2) and space == 'flag':
                continue        # the code ignores add/sub on a flag
            verb = {1: '+= %d', 2: '-= %d', 3: '= %d'}[op] % amount
            refs.append(Ref(space, n, 'write', 'mission', where,
                            '%s %s%s' % (name, verb, listed)))
        if 0x2FF + i < NFLAGS:
            named = bool(m['rank'] or m['type'])
            if named:
                refs.append(Ref('flag', 0x2FF + i, 'write', 'mission-done',
                                where, 'set on success' + listed))
                if not m['flags'] & 8 and m['rank']:
                    refs.append(Ref('flag', 0x2FF + i, 'read',
                                    'mission-done', where,
                                    'not listed again once set'))
    return refs


def table_refs(rom):
    refs = []
    for t in TABLES:
        for space, num, how, where, detail in t(rom):
            refs.append(Ref(space, num, how, 'table', where, detail))
    return refs


# ------------------------------------------------------------------ report

def code_refs(acc):
    refs, unresolved = [], []
    for a in acc:
        rule = RULES.get(a['fn'])
        where = '%08X (%08X)' % (a['site'], a['fn'])
        value = '' if a['value'] is None else '=%s' % a['value']
        nums = a['numbers']
        note = rule[1] if rule else ''
        if a['open'] or not nums or len(nums) > 80:
            if rule is None:
                unresolved.append(a)
                continue
            extra = rule[0]
            nums = sorted(set(nums if len(nums) <= 80 else []) |
                          set(n for s, n in extra if s == a['space']))
        limit = NFLAGS if a['space'] == 'flag' else NVARS
        for n in nums:
            if n < limit:
                detail = value + (' ' + note if note else '')
                refs.append(Ref(a['space'], n, a['how'], 'code', where,
                                detail.strip()))
    return refs, unresolved


def collect(rom):
    code = Code(rom)
    acc = code.accesses()
    refs, unresolved = code_refs(acc)
    s, desync, extents = scenes(rom)
    t, scripts, bad = triggers(rom)
    refs += s + t + mission_refs(rom) + table_refs(rom)
    seen, out = set(), []
    for r in refs:
        if r.key() not in seen:
            seen.add(r.key())
            out.append(r)
    return {'code': code, 'accesses': acc, 'refs': out,
            'unresolved': unresolved, 'desync': desync, 'extents': extents,
            'tails': scan_desync(rom, desync), 'scripts': scripts,
            'bad': bad}


def by_number(refs):
    out = {'flag': collections.defaultdict(list),
           'var': collections.defaultdict(list)}
    for r in refs:
        out[r.space][r.number].append(r)
    return out


def runs(numbers):
    out = []
    for n in sorted(numbers):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def fmt_runs(numbers):
    return ', '.join('0x%03X' % a if a == b else '0x%03X..0x%03X (%d)'
                     % (a, b, b - a + 1) for a, b in runs(numbers))


def scene_lines(rom):
    """event group -> first line of dialogue of its first script."""
    try:
        import messages
        story = messages.story(rom)
    except Exception:
        return {}
    return story


def address(space, n):
    if space == 'flag':
        return '0x%08X.%d' % (FLAGS_AT + n // 8, n % 8), \
               '0x%04X.%d' % (0x1F70 + n // 8, n % 8)
    return '0x%08X' % (VARS_AT + n), '0x%04X' % (0x2030 + n)


def summary(space, n, rs):
    def pick(how, limit=6):
        seen = []
        for r in rs:
            if r.how != how:
                continue
            w = r.where if r.source != 'code' else r.where.split()[1][1:-1]
            label = w if r.source != 'code' else 'code ' + w
            if label not in seen:
                seen.append(label)
        more = ' +%d' % (len(seen) - limit) if len(seen) > limit else ''
        return '; '.join(seen[:limit]) + more
    ram, save = address(space, n)
    return ['0x%03X' % n, ram, save,
            str(sum(r.how == 'write' for r in rs)),
            str(sum(r.how == 'read' for r in rs)), pick('write'), pick('read')]


def write(path, header, rows):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\t'.join(header) + '\n')
        for row in rows:
            f.write('\t'.join(str(x) for x in row) + '\n')


def free_lists(data):
    table = by_number(data['refs'])
    open_space = {a['space'] for a in data['unresolved']}
    tails = {(s, n) for s, n, _, _ in data['tails']}
    out = {}
    for space, limit in (('flag', NFLAGS), ('var', 0x80 + 0x10)):
        unused = [n for n in range(limit) if n not in table[space]]
        out[space] = {
            'unused': [n for n in unused if (space, n) not in tails],
            'only_in_unwalked_bytes': [n for n in unused
                                       if (space, n) in tails],
            'read_never_written': sorted(
                n for n, rs in table[space].items()
                if all(r.how == 'read' for r in rs)),
            'written_never_read': sorted(
                n for n, rs in table[space].items()
                if all(r.how == 'write' for r in rs)),
            'open_sites': space in open_space,
        }
    return out


def report(rom, data, outdir):
    os.makedirs(outdir, exist_ok=True)
    refs = data['refs']
    table = by_number(refs)
    order = lambda r: (r.space, r.number, r.source, r.where, r.how)
    write(os.path.join(outdir, 'xref.tsv'),
          ['space', 'number', 'how', 'source', 'where', 'detail'],
          [[r.space, '0x%03X' % r.number, r.how, r.source, r.where, r.detail]
           for r in sorted(refs, key=order)])
    head = ['number', 'ram', 'save', 'writes', 'reads', 'set by', 'tested by']
    for space in ('flag', 'var'):
        write(os.path.join(outdir, space + 's.tsv'), head,
              [summary(space, n, table[space][n])
               for n in sorted(table[space])])
    write(os.path.join(outdir, 'code_sites.tsv'),
          ['site', 'function', 'space', 'how', 'numbers', 'value',
           'expression', 'not resolved'],
          [['%08X' % a['site'], '%08X' % a['fn'], a['space'], a['how'],
            ' '.join('0x%X' % n for n in a['numbers'][:40]), a['value'] or '',
            a['expr'][:120], ' / '.join(sorted(set(a['open'])))[:160]]
           for a in data['accesses']])
    rows = []
    for s in data['scripts']:
        if not s['ins']:
            continue
        flags = lambda op: ' '.join(sorted({
            '0x%X' % (o[0] | o[1] << 8)
            for _, (k, o) in s['ins'].items() if k == op}))
        rows.append([s['bank'], s['index'], ' '.join(map(str, s['events'])),
                     flags(4), flags(2), flags(3), len(s['ins'])])
    write(os.path.join(outdir, 'triggers.tsv'),
          ['moment', 'group', 'events', 'tests flags', 'sets flags',
           'sets vars', 'instructions'], rows)
    free = free_lists(data)
    with open(os.path.join(outdir, 'free.txt'), 'w', encoding='utf-8',
              newline='\n') as f:
        for space in ('flag', 'var'):
            d = free[space]
            f.write('== %ss\n' % space)
            for k in ('unused', 'only_in_unwalked_bytes',
                      'read_never_written', 'written_never_read'):
                f.write('%s (%d): %s\n' % (k, len(d[k]), fmt_runs(d[k])))
            f.write('\n')
    counts = collections.Counter(r.source for r in refs)
    print('%d references: %s' % (len(refs), ', '.join(
        '%s %d' % kv for kv in sorted(counts.items()))))
    print('%d accessor call sites, %d read outside the walk, %d unresolved '
          'without a rule' % (len(data['accesses']),
                              sum(a['linear'] for a in data['accesses']),
                              len(data['unresolved'])))
    print('cutscene extents %d, %d desynchronised; %d byte patterns in them '
          'that look like flag/var ops' % (data['extents'], len(data['desync']),
                                       len(data['tails'])))
    print('trigger scripts %d, bad opcodes %d' % (len(data['scripts']),
                                                  len(data['bad'])))
    for space in ('flag', 'var'):
        print('%ss used %d, unused %d' % (space, len(table[space]),
                                         len(free[space]['unused'])))
    print('-> %s' % outdir)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    rest = argv[1:]
    data = collect(rom)
    if rest[:1] == ['--show']:
        space, n = rest[1], int(rest[2], 0)
        ram, save = address(space, n)
        print('%s 0x%X  RAM %s  save %s' % (space, n, ram, save))
        for r in sorted(data['refs'], key=lambda r: (r.how, r.source)):
            if r.space == space and r.number == n:
                print('  %-5s %-12s %-40s %s' % (r.how, r.source, r.where,
                                                 r.detail))
        return 0
    if rest[:1] == ['--unresolved']:
        for a in data['unresolved']:
            print('%08X %08X %s %s %s | %s' % (
                a['site'], a['fn'], a['space'], a['how'],
                ' '.join('%X' % n for n in a['numbers'][:12]),
                ' / '.join(sorted(set(a['open'])))[:130]))
        return 0
    if rest[:1] == ['--direct']:
        for pc, fn, kind, addr in data['code'].direct():
            print('%08X in %08X %-8s %s' % (pc, fn, kind, addr))
        return 0
    report(rom, data, rest[0] if rest else 'build/D5')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
