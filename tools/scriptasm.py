#!/usr/bin/env python3
"""Cutscene scripts out to text and back, byte for byte.

This is to the script archive what dialogue.py is to the message archive: the
readable form is authored, not just inspected, and `assemble(disassemble(x))`
is required to return `x` exactly for every extent in the archive.

Three rules keep it honest.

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


def load_archive(text, lens):
    """The document -> {addr: bytes}, refusing any length change."""
    out, addr, want, body = {}, None, None, []

    def flush():
        if addr is None:
            return
        got = loads('\n'.join(body), lens)
        if len(got) != want:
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


def apply(rom, text):
    """A ROM with the document's scripts written back. Returns (bytes, changed).

    Only extents named in the document are touched, and only at their own
    address, so an unedited document reproduces the input byte for byte.  A
    length change is refused by load_archive() rather than relocated.
    """
    out = bytearray(rom)
    changed = 0
    for addr, body in load_archive(text, lengths(rom)).items():
        o = addr - B
        if not (0 <= o and o + len(body) <= len(out)):
            raise AsmError('0x%08X: outside the ROM' % addr)
        if bytes(out[o:o + len(body)]) != body:
            changed += 1
        out[o:o + len(body)] = body
    return bytes(out), changed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('rom')
    ap.add_argument('command', choices=('dump', 'check', 'apply'))
    ap.add_argument('-o', '--out', default='assets/scripts/cutscenes.txt')
    ap.add_argument('-i', '--input', default='assets/scripts/cutscenes.txt',
                    help='the edited document, for apply')
    ap.add_argument('--rom-out', default='build/script.gba')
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
        built, changed = apply(rom, text)
        os.makedirs(os.path.dirname(a.rom_out) or '.', exist_ok=True)
        with open(a.rom_out, 'wb') as f:
            f.write(built)
        diff = sum(x != y for x, y in zip(rom, built))
        print('wrote %s: %d extents changed, %d bytes differ'
              % (a.rom_out, changed, diff))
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
