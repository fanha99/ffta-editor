#!/usr/bin/env python3
"""Cutscene scripts out to text and back, byte for byte.

This is to the script archive what dialogue.py is to the message archive: the
readable form is authored, not just inspected, and `assemble(disassemble(x))`
is required to return `x` exactly for every extent in the archive.

Four rules keep it honest.

**Lengths come from the ROM, never from here.**  cutscenes.opcode_lengths()
reads the dispatch table at 0x083A7EE4, whose entries are a packed
{u16 length, handler} - see docs/formats.md.  OPERANDS below only *names* the
fields; check_spec() refuses to load if any named layout disagrees with the
width the ROM gives, so a wrong guess here is a startup error rather than a
silent corruption.

**An extent is not a script.**  A script does not end at its first 0x02, and
41% of this archive lies past those terminators (cutscenes.raw_scripts()).  So
the unit of work is the whole extent, sliced by pointer, and the walk continues
through `end` to whatever follows - usually another sub-script that a 0x01 or
0x00 jumps into.

**Nothing is guessed.**  A byte becomes a named mnemonic only where the opcode
is in the ROM table and docs/formats.md records what its operands mean.
Otherwise it becomes `op_XX` with its operands as hex, and a byte that cannot
begin any instruction becomes `.byte`.  Every byte is therefore accounted for,
and the round trip is exact over the whole archive - including the 31 extents
whose instruction walk desynchronises, which come back verbatim.

**A length change relocates, but only where that cannot break a jump.**
`apply` used to refuse any change in size.  It now rebuilds the whole archive
somewhere else and repoints 0x081223C0, the one literal that finds it - the
same mechanism `make_mod.py scriptgrow0` boot-tests, and `selftest.py` section
[7] checks that going through this module produces that exact image.

What it still refuses is the dangerous shape of a length change.  Opcodes 0x00
(jump) and 0x01 (spawn) take their target as a distance from their own
instruction, so **adding bytes at the start or the end of an extent is free** -
nothing inside it moves relative to anything else - while inserting in the
middle silently retargets every jump that spans the insertion point.  There is
no label pass here, so `growth_risk()` recognises the two safe shapes, lets an
extent with no relative jumps through regardless, and otherwise refuses unless
you pass `force`.

Two measurements behind that:  2,251 of the 2,258 jump and spawn targets in
the shipped archive land inside their own extent, which is what makes
per-extent growth meaningful at all.  The 7 that do not live in extents of 8,
8, 12 and 48 bytes - the sizes where our instruction walk is known to
desynchronise - so they are very likely misparses rather than real
cross-extent jumps.  Corroboration, not proof: `scriptgrow0` grew all 233
extents by 16 bytes each and played frame-identically to the original for
9,000 frames, which it could not do if a live jump crossed an extent boundary.
"""
import argparse
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cutscenes as cs                                       # noqa: E402

B = 0x08000000


class AsmError(Exception):
    """The text does not describe bytes this module can produce."""


# opcode -> (mnemonic, field types).  Field widths must add up to length - 1;
# check_spec() enforces that against the ROM.  Only opcodes whose operand
# meaning is recorded in docs/formats.md appear here.
OPERANDS = {
    0x00: ('jump',      ('u8', 'i16')),
    0x01: ('spawn',     ('i16',)),
    0x02: ('end',       ()),
    0x0C: ('setmap',    ('map',)),
    0x0F: ('message',   ('u8', 'u8', 'u8')),
    0x11: ('message_centered', ('u8',)),
    0x12: ('notice',    ('u8',)),
    0x15: ('wait',      ('u8',)),
    0x18: ('event',     ('u8',)),
    0x1F: ('place',     ('u8', 'nib', 'u8', 'nib', 'u8')),
    0x20: ('place5',    ('u8', 'nib', 'u8', 'u8')),
    0x25: ('facing',    ('u8', 'u8', 'u8')),
    0x26: ('lookat',    ('u8', 'u8')),
    0x2F: ('teleport',  ('u8', 'keep', 'keep')),
    0x48: ('maptype',   ('u8',)),
    0x49: ('decompress', ('u8',)),
    0x4B: ('bgm',       ('ff',)),
    0x4C: ('sfx',       ('u16', 'u8')),
    0x54: ('weather',   ('u8',)),
    0x5A: ('clip',      ('u8',)),
}

WIDTH = {'u8': 1, 'i16': 2, 'u16': 2, 'map': 1, 'keep': 1, 'ff': 1, 'nib': 1}

BY_NAME = {name: op for op, (name, _) in OPERANDS.items()}


def lengths(rom):
    """Opcode lengths, read from the ROM's own dispatch table."""
    return cs.opcode_lengths(rom)


def check_spec(lens):
    """Refuse a named layout that disagrees with the ROM's length."""
    bad = []
    for op, (name, fields) in sorted(OPERANDS.items()):
        if op >= len(lens):
            bad.append('0x%02X (%s) is not in the ROM table' % (op, name))
            continue
        want = lens[op] - 1
        got = sum(WIDTH[f] for f in fields)
        if want != got:
            bad.append('0x%02X (%s): ROM says %d operand bytes, spec names %d'
                       % (op, name, want, got))
    if bad:
        raise AsmError('operand spec disagrees with the ROM:\n  '
                       + '\n  '.join(bad))
    return True


def _render(fields, ops):
    out, i = [], 0
    for f in fields:
        if f == 'u8':
            out.append(str(ops[i]))
        elif f == 'u16':
            out.append(str(ops[i] | (ops[i + 1] << 8)))
        elif f == 'i16':
            out.append(str(struct.unpack_from('<h', bytes(ops), i)[0]))
        elif f == 'map':
            out.append('scene' if ops[i] == 0 else str(ops[i]))
        elif f == 'keep':
            out.append('keep' if ops[i] == 0xFF else str(ops[i]))
        elif f == 'ff':
            out.append('default' if ops[i] == 0xFF else str(ops[i]))
        elif f == 'nib':
            out.append('%d/%d' % (ops[i] & 0xF, ops[i] >> 4))
        i += WIDTH[f]
    return out


def _parse(fields, words):
    if len(words) != len(fields):
        raise AsmError('expected %d operands, got %d' % (len(fields), len(words)))
    out = bytearray()
    for f, w in zip(fields, words):
        if f == 'nib':
            if '/' not in w:
                raise AsmError('%r is not a lo/hi nibble pair' % w)
            lo, hi = w.split('/', 1)
            lo, hi = int(lo), int(hi)
            if not (0 <= lo <= 15 and 0 <= hi <= 15):
                raise AsmError('nibbles out of range in %r' % w)
            out.append(lo | (hi << 4))
            continue
        if f == 'map' and w == 'scene':
            out.append(0); continue
        if f == 'keep' and w == 'keep':
            out.append(0xFF); continue
        if f == 'ff' and w == 'default':
            out.append(0xFF); continue
        v = int(w, 0)
        if f == 'i16':
            out += struct.pack('<h', v)
        elif f == 'u16':
            out += struct.pack('<H', v)
        else:
            if not 0 <= v <= 0xFF:
                raise AsmError('%d does not fit in a byte' % v)
            out.append(v)
    return bytes(out)


def items(buf, lens):
    """Split an extent into ('op', opcode, operands) and ('raw', byte)."""
    out, i, n = [], 0, len(buf)
    while i < n:
        op = buf[i]
        ln = lens[op] if op < len(lens) else 0
        if ln >= 1 and i + ln <= n:
            out.append(('op', op, bytes(buf[i + 1:i + ln])))
            i += ln
        else:
            out.append(('raw', buf[i]))
            i += 1
    return out


def dumps(buf, lens):
    """One extent -> text.  Offsets are informative; loads() ignores them."""
    lines, off = [], 0
    for it in items(buf, lens):
        if it[0] == 'raw':
            lines.append('%04X: .byte 0x%02X' % (off, it[1]))
            off += 1
            continue
        _, op, ops = it
        if op in OPERANDS:
            name, fields = OPERANDS[op]
            text = ' '.join([name] + _render(fields, ops))
        else:
            text = 'op_%02X' % op + (' ' + ops.hex(' ') if ops else '')
        lines.append('%04X: %s' % (off, text))
        off += 1 + len(ops)
    return '\n'.join(lines)


OFFSET = re.compile(r'^\s*[0-9A-Fa-f]{1,8}:\s*')
HEXBYTE = re.compile(r'^(?:0x)?[0-9A-Fa-f]{2}$')


def loads(text, lens):
    """Text -> bytes.  The inverse of dumps()."""
    out = bytearray()
    for raw in text.splitlines():
        line = OFFSET.sub('', raw).strip()
        if not line or line.startswith('#'):
            continue
        words = line.split()
        head, rest = words[0], words[1:]
        if head == '.byte':
            for w in rest:
                if not HEXBYTE.match(w):
                    raise AsmError('.byte takes hex bytes, got %r' % w)
                out.append(int(w, 16))
            continue
        if head.startswith('op_'):
            try:
                op = int(head[3:], 16)
            except ValueError:
                raise AsmError('bad opcode in %r' % head)
            if op >= len(lens) or lens[op] < 1:
                raise AsmError('%s is not in the ROM opcode table' % head)
            ops = bytearray()
            for w in rest:
                if not HEXBYTE.match(w):
                    raise AsmError('%s takes hex operands, got %r' % (head, w))
                ops.append(int(w, 16))
            if len(ops) != lens[op] - 1:
                raise AsmError('%s takes %d operand bytes, got %d'
                               % (head, lens[op] - 1, len(ops)))
            out.append(op)
            out += ops
            continue
        if head not in BY_NAME:
            raise AsmError('unknown mnemonic %r' % head)
        op = BY_NAME[head]
        name, fields = OPERANDS[op]
        out.append(op)
        out += _parse(fields, rest)
    return bytes(out)


HEAD = re.compile(r'^\[script (\d+):(\d+) addr=0x([0-9A-Fa-f]{8}) '
                  r'len=(\d+)\]$')


def dump_archive(rom):
    """The whole archive as one editable document."""
    lens = lengths(rom)
    check_spec(lens)
    seen, parts = set(), []
    for s in cs.raw_scripts(rom):
        if s['addr'] in seen:
            continue
        seen.add(s['addr'])
        parts.append('[script %d:%d addr=0x%08X len=%d]\n%s'
                     % (s['group'], s['script'], s['addr'], len(s['bytes']),
                        dumps(s['bytes'], lens)))
    return '\n\n'.join(parts) + '\n'


def load_archive(text, lens, allow_growth=True):
    """The document -> {addr: bytes}.

    With `allow_growth` false an extent that no longer matches the length its
    header records is an error, which is what `apply(..., relocate='never')`
    wants.  With it true the length is still read and cross-checked against
    the ROM by `apply`, which is the stricter of the two tests - the header is
    only what the dump wrote down.
    """
    out, addr, want, body = {}, None, None, []

    def flush():
        if addr is None:
            return
        got = loads('\n'.join(body), lens)
        if len(got) != want and not allow_growth:
            raise AsmError('0x%08X: extent is %d bytes, assembled %d. '
                           'Scripts are sliced by pointer, so a length change '
                           'needs the archive relocated - refusing.'
                           % (addr, want, len(got)))
        out[addr] = got

    for line in text.splitlines():
        m = HEAD.match(line.strip())
        if m:
            flush()
            addr, want, body = int(m.group(3), 16), int(m.group(4)), []
        else:
            body.append(line)
    flush()
    return out


RELATIVE = (0x00, 0x01)     # target = own length + i16 operand, from itself


def relative_jumps(buf, lens):
    """Byte offsets of the instructions whose operand is a relative target."""
    out, i, n = [], 0, len(buf)
    while i < n:
        op = buf[i]
        ln = lens[op] if op < len(lens) else 0
        if ln < 1 or i + ln > n:
            i += 1
            continue
        if op in RELATIVE:
            out.append(i)
        i += ln
    return out


def growth_risk(old, new, lens):
    """None if resizing this extent cannot change what a jump means.

    Safe shapes, and the reason each is safe:

    * **the same length** - nothing moves;
    * **bytes added or removed at the end** - no instruction moves;
    * **bytes added or removed at the start** - every instruction moves by the
      same amount, and a relative target is a distance, so every distance
      inside the extent is unchanged;
    * **no relative jumps in it at all** - there is nothing to get wrong.

    Anything else is a change in the middle, which moves some instructions
    and not others.  That is exactly the case a label pass would handle and
    this module does not, so it returns a reason instead of a silent
    corruption.
    """
    if len(old) == len(new):
        return None
    short, long = (old, new) if len(old) < len(new) else (new, old)
    if long[:len(short)] == short or long[-len(short):] == short:
        return None
    n = len(relative_jumps(old, lens))
    if not n:
        return None
    return ('%d byte(s) changed somewhere other than the head or the tail, '
            'and this extent has %d relative jump(s) whose targets would move '
            'with it' % (abs(len(new) - len(old)), n))


def apply(rom, text, relocate='auto', wipe=False, force=False):
    """A ROM with the document's scripts written back.  (image, report).

    `relocate` is 'auto' (relocate only if some extent changed size),
    'always' or 'never'.  Written in place, only extents named in the
    document are touched and only at their own address, so an unedited
    document reproduces the input byte for byte.

    Relocated, the whole archive is rebuilt - every extent, edited or not,
    taken verbatim from `cutscenes.raw_scripts()` so that the 41% of it that
    lies past the first terminator comes along.  The archive carries 233 slots
    over 213 distinct addresses; slots that shared an extent get their own
    copy of it, which is what `scriptgrow0` did and played identically.

    `wipe` fills the original archive with 0xFF.  That is the control that
    makes a relocation mean something, not tidying up.
    """
    if relocate not in ('auto', 'always', 'never'):
        raise ValueError("relocate must be 'auto', 'always' or 'never'")
    lens = lengths(rom)
    check_spec(lens)
    want = load_archive(text, lens, allow_growth=relocate != 'never')
    raw = cs.raw_scripts(rom)
    orig = {}
    for r in raw:
        orig.setdefault(r['addr'], r['bytes'])

    rep = {'extents': len(orig), 'named': len(want), 'changed': 0, 'grew': 0,
           'resized': 0, 'risky': [], 'relocated': False}
    for addr, body in sorted(want.items()):
        if addr not in orig:
            raise AsmError('0x%08X is not a script extent in this ROM' % addr)
        if body != orig[addr]:
            rep['changed'] += 1
        d = len(body) - len(orig[addr])
        if d:
            rep['resized'] += 1
            rep['grew'] += d
            why = growth_risk(orig[addr], body, lens)
            if why:
                rep['risky'].append((addr, why))
    if rep['risky'] and not force:
        raise AsmError(
            'refusing %d extent(s) whose size changed in a way that moves '
            'instructions relative to each other:\n  '
            % len(rep['risky'])
            + '\n  '.join('0x%08X: %s' % r for r in rep['risky'][:10])
            + '\nThere is no label pass here, so the jump operands inside '
              'them would now point elsewhere.  Append or prepend instead, '
              'or pass force if you have checked the jumps yourself.')

    if not rep['resized'] and relocate != 'always':
        out = bytearray(rom)
        for addr, body in want.items():
            out[addr - B:addr - B + len(body)] = body
        return bytes(out), rep

    from build import RELOCATABLE, RomBuilder
    base, _ = RELOCATABLE['cutscenes']
    b = RomBuilder(rom)
    groups = [[] for _ in range(max(r['group'] for r in raw))]
    for r in raw:
        groups[r['group'] - 1].append(want.get(r['addr'], r['bytes']))
    rep['base'] = b.rebuild_two_level('cutscenes', groups, width=4)
    rep['relocated'] = True
    # the size, because nothing in a relocated archive records where it ends
    # and any reader that walks it needs to be told - see raw_scripts()
    rep['size'] = next(e[3] for e in reversed(b.log) if e[0] == 'archive')
    if wipe:
        b.write(base, b'\xFF' * (cs.ARCHIVE_END - base))
        rep['wiped'] = cs.ARCHIVE_END - base
    return b.result(), rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('rom')
    ap.add_argument('command', choices=('dump', 'check', 'apply'))
    ap.add_argument('-o', '--out', default='assets/scripts/cutscenes.txt')
    ap.add_argument('-i', '--input', default='assets/scripts/cutscenes.txt',
                    help='the edited document, for apply')
    ap.add_argument('--rom-out', default='build/script.gba')
    ap.add_argument('--relocate', choices=('auto', 'always', 'never'),
                    default='auto',
                    help="auto relocates only if an extent changed size")
    ap.add_argument('--wipe', action='store_true',
                    help='fill the original archive with 0xFF (a control)')
    ap.add_argument('--force', action='store_true',
                    help='accept a resize that is not an append or a prepend')
    a = ap.parse_args(argv)
    rom = open(a.rom, 'rb').read()
    lens = lengths(rom)
    check_spec(lens)
    if a.command == 'dump':
        os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
        text = dump_archive(rom)
        with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        print('wrote %s (%d bytes)' % (a.out, len(text.encode('utf-8'))))
        return 0
    if a.command == 'apply':
        text = open(a.input, encoding='utf-8').read()
        built, rep = apply(rom, text, relocate=a.relocate, wipe=a.wipe,
                           force=a.force)
        os.makedirs(os.path.dirname(a.rom_out) or '.', exist_ok=True)
        with open(a.rom_out, 'wb') as f:
            f.write(built)
        diff = sum(x != y for x, y in zip(rom, built))
        print('%d of %d extent(s) in the document changed, %d changed size '
              '(%+d bytes in all)'
              % (rep['changed'], rep['named'], rep['resized'], rep['grew']))
        if rep['relocated']:
            print('archive rebuilt at 0x%08X, literal 0x081223C0 repointed%s'
                  % (rep['base'],
                     '; original wiped (%d bytes)' % rep['wiped']
                     if a.wipe else ''))
        else:
            print('written in place; nothing moved')
        print('wrote %s: %d byte(s) differ' % (a.rom_out, diff))
        return 0
    bad = 0
    seen = set()
    for s in cs.raw_scripts(rom):
        if s['addr'] in seen:
            continue
        seen.add(s['addr'])
        if loads(dumps(s['bytes'], lens), lens) != s['bytes']:
            bad += 1
            print('0x%08X: does not round trip' % s['addr'])
    print('%d extents checked, %d failed' % (len(seen), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
