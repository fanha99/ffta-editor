#!/usr/bin/env python3
"""Constant propagation over Thumb code, enough to say what a call passes.

Used by flags.py to find the flag or variable number behind every call of the
accessor routines.  It reads only the ROM; it needs capstone.

A register holds one of
    Const(set of ints)          a known value, or a small set of them
    Sym(tag, add, shift)        "something" + add, `tag` saying what
Function bodies are explored from their entry along branches, with compare-and-
branch refinement so that `for (i = 0x244; i <= 0x24D; i++)` comes out as that
range.  What it cannot follow it reports as a Sym: nothing is guessed.
"""
import struct
import sys

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

B = 0x08000000
CODE_END = 0x08149000
LIMIT = 96                      # widest constant set before giving up

_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
_REG = {'r0': 0, 'r1': 1, 'r2': 2, 'r3': 3, 'r4': 4, 'r5': 5, 'r6': 6,
        'r7': 7, 'r8': 8, 'sb': 9, 'sl': 10, 'fp': 11, 'ip': 12, 'sp': 13,
        'lr': 14, 'pc': 15}


class Const(object):
    __slots__ = ('v',)

    def __init__(self, v):
        self.v = frozenset(v)

    def __eq__(self, o):
        return isinstance(o, Const) and o.v == self.v

    def __hash__(self):
        return hash(self.v)

    def text(self):
        v = sorted(self.v)
        if len(v) > 3 and v[-1] - v[0] == len(v) - 1:
            return '0x%X..0x%X' % (v[0], v[-1])
        return ','.join('0x%X' % x for x in v)


class Sym(object):
    __slots__ = ('tag', 'add', 'shift')

    def __init__(self, tag, add=0, shift=0):
        self.tag = tag[:160]
        self.add = add
        self.shift = shift          # pending left shift (zero-extension)

    def __eq__(self, o):
        return (isinstance(o, Sym) and o.tag == self.tag
                and o.add == self.add and o.shift == self.shift)

    def __hash__(self):
        return hash((self.tag, self.add, self.shift))

    def text(self):
        t = self.tag
        if self.shift:
            t = '(%s)<<%d' % (t, self.shift)
        if self.add:
            t = '%s + 0x%X' % (t, self.add)
        return t


def const(x):
    return Const([x & 0xFFFFFFFF])


class Phi(Sym):
    """One of a few alternatives, kept apart so they can be read."""
    __slots__ = ('alts',)

    def __init__(self, alts):
        self.alts = frozenset(alts)
        Sym.__init__(self, 'phi(%s)' % ' | '.join(
            sorted(x.text() for x in self.alts)))


def join(a, b):
    if a is None:
        return b
    if b is None or a == b:
        return a
    consts, syms = set(), set()
    for x in (a, b):
        for y in (x.alts if isinstance(x, Phi) else (x,)):
            if isinstance(y, Const):
                consts |= y.v
            else:
                syms.add(y)
    if len(consts) > LIMIT or len(syms) > 4 or Sym('mixed') in syms:
        return Sym('mixed')
    if consts:
        if not syms:
            return Const(consts)
        syms.add(Const(consts))
    return syms.pop() if len(syms) == 1 else Phi(syms)


def add(a, b):
    if isinstance(a, Const) and isinstance(b, Const):
        u = {(x + y) & 0xFFFFFFFF for x in a.v for y in b.v}
        return Const(u) if len(u) <= LIMIT else Sym('many')
    if isinstance(a, Const):
        a, b = b, a
    if isinstance(b, Const) and len(b.v) == 1 and not a.shift:
        k = next(iter(b.v))
        return Sym(a.tag, (a.add + k) & 0xFFFFFFFF)
    return Sym('%s + %s' % (a.text(), b.text()))


class Rom(object):
    def __init__(self, data):
        self.data = data
        self.bl = self._bl_graph()
        self.starts = self._function_starts()

    def u16(self, a):
        return struct.unpack_from('<H', self.data, a - B)[0]

    def u32(self, a):
        return struct.unpack_from('<I', self.data, a - B)[0]

    def bl_target(self, a):
        hi = self.u16(a)
        if (hi & 0xF800) != 0xF000:
            return None
        lo = self.u16(a + 2)
        if (lo & 0xF800) != 0xF800:
            return None
        off = ((hi & 0x7FF) << 12) | ((lo & 0x7FF) << 1)
        if off & 0x400000:
            off -= 0x800000
        return a + 4 + off

    def _bl_graph(self):
        out = {}
        for a in range(B, CODE_END - 2, 2):
            t = self.bl_target(a)
            if t is not None and B <= t < CODE_END:
                out.setdefault(t, []).append(a)
        return out

    def _function_starts(self):
        """BL targets, plus odd ROM words that point at a `push {.., lr}`."""
        starts = set(self.bl)
        self.pointed = {}
        for off in range(0, len(self.data) - 3, 4):
            v = struct.unpack_from('<I', self.data, off)[0]
            if v & 1 and B <= v - 1 < CODE_END:
                t = v - 1
                if (self.u16(t) & 0xFF00) == 0xB500:
                    starts.add(t)
                    self.pointed.setdefault(t, []).append(B + off)
        # the two opcode tables are packed {u16, u32}, so their handler
        # pointers are not word aligned
        for base, n in ((0x083A7EE4, 114), (0x0836D5A4, 17)):
            for k in range(n):
                v = self.u32(base + 6 * k + 2)
                starts.add(v & ~1)
                self.pointed.setdefault(v & ~1, []).append(base + 6 * k + 2)
        # functions reached only through state tables we do not parse
        starts.update(a for a in range(B, CODE_END, 4)
                      if self.data[a - B + 1] == 0xB5)
        # the compiler aligns functions to 4; other hits are literal pools
        return sorted(t for t in starts if not t & 3)

    def function_of(self, a):
        import bisect
        i = bisect.bisect_right(self.starts, a) - 1
        return self.starts[i] if i >= 0 else B

    # -------------------------------------------------------------- analysis

    def analyse(self, start, hook, args=None):
        """Run the function at `start`; hook(kind, addr, ...) sees every call
        and every load or store with a known address."""
        regs = [Sym('saved%d' % i) for i in range(16)]
        for i in range(4):
            regs[i] = Sym('arg%d' % i)
        if args:
            for i, v in args.items():
                regs[i] = v
        regs[13] = Sym('sp')
        states = {start: (regs, {}, None)}
        work = [start]
        visits = {}
        end = self._end(start)
        while work:
            pc = work.pop()
            visits[pc] = visits.get(pc, 0) + 1
            if visits[pc] > 140:
                continue
            regs, stack, flags = states[pc]
            regs, stack = list(regs), dict(stack)
            for succ, r, s, f in self._step(pc, regs, stack, flags, hook):
                if not (start <= succ < end):
                    continue
                if succ not in states:
                    states[succ] = (r, s, f)
                    work.append(succ)
                    continue
                or_, os_, of = states[succ]
                nr = [join(x, y) for x, y in zip(or_, r)]
                ns = {k: join(os_[k], s[k]) for k in os_ if k in s}
                nf = of if of == f else None
                if nr != or_ or ns != os_ or nf != of:
                    states[succ] = (nr, ns, nf)
                    work.append(succ)
        return states

    def linear(self, site, hook, back=0x30):
        """Fallback for code the walk does not reach: read the instructions in
        front of `site` straight through, from an unknown state."""
        regs = [Sym('?') for _ in range(16)]
        regs[13] = Sym('sp')
        stack, pc = {}, site - back
        while pc <= site:
            h = self.u16(pc)
            wide = ((h & 0xF800) == 0xF000 and self.bl_target(pc) is not None)
            self._step(pc, regs, stack, None, hook)
            pc += 4 if wide else 2

    def _end(self, start):
        import bisect
        i = bisect.bisect_right(self.starts, start)
        nxt = self.starts[i] if i < len(self.starts) else CODE_END
        return min(nxt, start + 0x8000)

    def _step(self, pc, r, s, flags, hook):
        h = self.u16(pc)
        out = []

        def fall(n=2):
            out.append((pc + n, r, s, flags))
            return out

        t = self.bl_target(pc) if (h & 0xF800) == 0xF000 else None
        if t is not None:
            hook('call', pc, t, r)
            ret = self._return_tag(t, r)
            r[0] = ret
            for i in (1, 2, 3, 12):
                r[i] = Sym('clobbered')
            flags = None
            return fall(4)

        ins = next(_md.disasm(self.data[pc - B:pc - B + 2], pc), None)
        if ins is None:
            return out
        m, ops = ins.mnemonic, ins.op_str
        parts = [p.strip() for p in ops.split(',')]

        def val(x):
            if x.startswith('#'):
                return const(int(x[1:], 0))
            if x == 'pc':
                return const((pc + 4) & ~3)
            return r[_REG[x]]

        def mem(x):
            inner = x[x.index('[') + 1:x.index(']')]
            ps = [p.strip() for p in inner.split(',')]
            a = val(ps[0])
            if len(ps) > 1:
                a = add(a, val(ps[1]))
            return ps[0], a

        if m == 'bx' or (m == 'pop' and 'pc' in ops):
            return out
        if m == 'push':
            return fall()
        if m == 'pop':
            for p in ops.strip('{}').split(','):
                r[_REG[p.strip()]] = Sym('popped')
            return fall()
        if m == 'b':
            out.append((int(parts[0][1:], 0), r, s, flags))
            return out
        if m.startswith('b') and m[1:] in ('eq', 'ne', 'hs', 'lo', 'mi', 'pl',
                                           'vs', 'vc', 'hi', 'ls', 'ge', 'lt',
                                           'gt', 'le'):
            target = int(parts[0][1:], 0)
            cond = m[1:]
            for succ, c in ((target, cond), (pc + 2, _NEG[cond])):
                nr = self._refine(list(r), flags, c)
                if nr is not None:
                    out.append((succ, nr, dict(s), flags))
            return out
        if m == 'mov' and parts[0] == 'pc':
            for succ in self._switch(pc):
                out.append((succ, list(r), dict(s), None))
            return out
        if m.startswith('cmp') or m == 'tst' or m == 'cmn':
            if m == 'cmp':
                b = val(parts[1])
                if isinstance(b, Const) and len(b.v) == 1:
                    flags = (_REG[parts[0]], next(iter(b.v)))
                else:
                    flags = None
            else:
                flags = None
            return fall()

        if m.startswith('ldr'):
            d = _REG[parts[0]]
            rest = ops[ops.index(',') + 1:].strip()
            if not rest.startswith('['):
                r[d] = Sym('?')
                return fall()
            base, a = mem(rest)
            size = {'ldr': 4, 'ldrh': 2, 'ldrsh': 2, 'ldrb': 1,
                    'ldrsb': 1}[m]
            if base == 'pc' and isinstance(a, Const):
                r[d] = const(self.u32(next(iter(a.v))))
            elif base == 'sp':
                r[d] = s.get(a.text(), Sym('stack %s' % a.text()))
            else:
                if isinstance(a, Const):
                    hook('load', pc, a, size)
                elif isinstance(a, Sym):
                    hook('symload', pc, a, size)
                r[d] = Sym('u%d[%s]' % (size * 8, a.text()))
            return fall()
        if m.startswith('str'):
            d = _REG[parts[0]]
            base, a = mem(ops[ops.index(',') + 1:].strip())
            size = {'str': 4, 'strh': 2, 'strb': 1}[m]
            if base == 'sp':
                s[a.text()] = r[d]
            else:
                hook('store' if isinstance(a, Const) else 'symstore',
                     pc, a, size)
            return fall()

        if m in ('stm', 'stmia', 'ldm', 'ldmia'):
            base = _REG[parts[0].rstrip('!')]
            regs = ops[ops.index('{') + 1:ops.index('}')].split(',')
            if m.startswith('ldm'):
                for p in regs:
                    r[_REG[p.strip()]] = Sym('ldm')
            r[base] = add(r[base], const(4 * len(regs)))
            return fall()

        if parts and parts[0] in _REG:
            d = _REG[parts[0]]
            srcs = [val(p) for p in parts[1:]
                    if p in _REG or p.startswith('#')]
            a, b = None, None
            if len(srcs) == 2:
                a, b = srcs
            elif len(srcs) == 1:
                a, b = r[d], srcs[0]
            base = m[:-1] if m.endswith('s') and m not in ('bics',) else m
            if m in ('mov', 'movs'):
                r[d] = srcs[0]
            elif base == 'add':
                r[d] = add(a, b)
            elif base == 'sub':
                if isinstance(b, Const) and len(b.v) == 1:
                    r[d] = add(a, const(-next(iter(b.v))))
                else:
                    r[d] = Sym('%s - %s' % (a.text(), b.text()))
            elif base in ('lsl', 'lsr', 'asr'):
                r[d] = _shift(base, a, b)
            elif m == 'rsbs':
                v = srcs[0]
                r[d] = (Const({(-x) & 0xFFFFFFFF for x in v.v})
                        if isinstance(v, Const) else Sym('-' + v.text()))
            elif m in ('ands', 'orrs', 'muls', 'bics', 'eors'):
                if isinstance(a, Const) and isinstance(b, Const):
                    f = {'ands': lambda x, y: x & y,
                         'orrs': lambda x, y: x | y,
                         'muls': lambda x, y: x * y,
                         'bics': lambda x, y: x & ~y,
                         'eors': lambda x, y: x ^ y}[m]
                    u = {f(x, y) & 0xFFFFFFFF for x in a.v for y in b.v}
                    r[d] = Const(u) if len(u) <= LIMIT else Sym('many')
                else:
                    x, y = a.text(), b.text()
                    r[d] = Sym('%s %s %s' % (x, m[:-1], y))
            else:
                r[d] = Sym(m)
            if m.endswith('s') and m not in ('muls',):
                flags = None
                if base in ('add', 'sub', 'mov', 'lsl', 'lsr'):
                    flags = (d, 0)
            return fall()
        return fall()

    def _return_tag(self, t, r):
        a = [r[i].text() for i in (0, 1) if not (
            isinstance(r[i], Sym) and r[i].tag in ('clobbered',))]
        return Sym('func_%08X(%s)' % (t, ', '.join(x[:40] for x in a)))

    def _refine(self, r, flags, cond):
        if flags is None:
            return r
        reg, k = flags
        v = r[reg]
        if not isinstance(v, Const):
            return r
        sgn = lambda x: x - (1 << 32) if x >> 31 else x
        test = {'eq': lambda x: x == k, 'ne': lambda x: x != k,
                'hi': lambda x: x > k, 'ls': lambda x: x <= k,
                'hs': lambda x: x >= k, 'lo': lambda x: x < k,
                'gt': lambda x: sgn(x) > sgn(k),
                'le': lambda x: sgn(x) <= sgn(k),
                'ge': lambda x: sgn(x) >= sgn(k),
                'lt': lambda x: sgn(x) < sgn(k)}.get(cond)
        if test is None:
            return r
        keep = [x for x in v.v if test(x)]
        if not keep:
            return None
        r[reg] = Const(keep)
        return r

    def _switch(self, pc):
        """`mov pc, rX` after `ldr rT, [pc]; adds; ldr`: the word table that
        follows in the literal pool."""
        for a in range(pc - 2, pc - 24, -2):
            h = self.u16(a)
            if (h & 0xF800) == 0x4800:
                lit = ((a + 4) & ~3) + (h & 0xFF) * 4
                table = self.u32(lit)
                if not (B <= table < CODE_END):
                    continue
                out = []
                while len(out) < 256:
                    w = self.u32(table + 4 * len(out))
                    if not (pc - 0x400 <= w < pc + 0x8000) or w & 1:
                        break
                    out.append(w)
                return out
        return []


_NEG = {'eq': 'ne', 'ne': 'eq', 'hs': 'lo', 'lo': 'hs', 'mi': 'pl',
        'pl': 'mi', 'vs': 'vc', 'vc': 'vs', 'hi': 'ls', 'ls': 'hi',
        'ge': 'lt', 'lt': 'ge', 'gt': 'le', 'le': 'gt'}


def _shift(kind, a, b):
    if not (isinstance(b, Const) and len(b.v) == 1):
        return Sym('%s %s %s' % (a.text(), kind, b.text()))
    n = next(iter(b.v))
    if isinstance(a, Const):
        if kind == 'lsl':
            return Const({(x << n) & 0xFFFFFFFF for x in a.v})
        if kind == 'lsr':
            return Const({x >> n for x in a.v})
        return Const({((x - (1 << 32) if x >> 31 else x) >> n)
                      & 0xFFFFFFFF for x in a.v})
    if kind == 'lsl':
        # `adds r0, #1; lsls r0, #24` narrows a symbol with a pending add
        return Sym(a.text() if a.shift else a.tag,
                   0 if a.shift else a.add, n)
    if a.shift:
        rest = n - a.shift
        if rest == 0:
            return Sym(a.tag, a.add)
        if rest > 0:
            return Sym('(%s)>>%d' % (a.tag, rest), 0)
        return Sym('(%s)<<%d' % (a.tag, -rest), 0)
    return Sym('(%s)>>%d' % (a.text(), n))


if __name__ == '__main__':
    rom = Rom(open(sys.argv[1], 'rb').read())
    for arg in sys.argv[2:]:
        fn = int(arg, 16)

        def show(kind, pc, *rest):
            if kind == 'call':
                print('%08X call %08X r0=%s r1=%s' % (
                    pc, rest[0], rest[1][0].text(), rest[1][1].text()))
        rom.analyse(fn, show)
