#!/usr/bin/env python3
"""Probe of FFTA's two script opcode tables.

The engines and their archives: docs/formats/scripts.md.  `banks()` is a probe,
not a decoder; flags.py decodes the small archive.
"""
import struct
import sys

B = 0x08000000

SMALL = 0x0836D5A4          # 17 opcodes, interpreter func_0800A154
ENGINE = 0x083A7EE4         # 114 opcodes, the cutscene engine
ARCHIVE = 0x08A1A908        # archive for SMALL only

NOTES = {
    SMALL: {
        0x01: 'advance context->value by imm16',
        0x02: 'set flag bit [imm16] = imm8   (func_080C9574)',
        0x03: 'set state byte [imm16] = imm8 (func_080C95C0)',
    },
    ENGINE: {
        0x00: 'jump:  target = len + i16(instr[2..3]), cond instr[1]',
        0x01: 'jump:  target = len + i16(instr[1..2])',
        0x02: 'end',
        0x0C: 'select battle map: 0 = encounter record +0x02, else literal',
    },
}


def _entry(rom, base, k):
    o = base - B + k * 6
    return (struct.unpack_from('<H', rom, o)[0],
            struct.unpack_from('<I', rom, o + 2)[0])


def _plausible(rom, base, k):
    length, handler = _entry(rom, base, k)
    return 1 <= length <= 32 and handler & 1 and 0x08000000 <= handler < 0x08200000


def opcode_table(rom, base=ENGINE):
    """(length, handler) per opcode. The extent is discovered, not assumed."""
    k = 0
    while _plausible(rom, base, k):
        k += 1
    return [(_entry(rom, base, i)[0], _entry(rom, base, i)[1] & ~1)
            for i in range(k)]


def disassemble(rom, addr, table, notes=None, limit=4096):
    """Walk one script. Returns (instructions, ok) - ok means it ended on 0."""
    notes = notes or {}
    out = []
    pos = addr - B
    for _ in range(limit):
        if pos >= len(rom):
            return out, False
        op = rom[pos]
        if op == 0:
            out.append((B + pos, 0, b'', notes.get(0, 'end')))
            return out, True
        if op >= len(table):
            return out, False
        length = table[op][0]
        out.append((B + pos, op, bytes(rom[pos + 1:pos + length]),
                    notes.get(op, 'func_%08X' % table[op][1])))
        pos += length
    return out, False


def banks(rom):
    """The small archive's bank addresses. The header is trustworthy; what is
    inside a bank is not - see the module docstring."""
    a = ARCHIVE - B
    n = struct.unpack_from('<H', rom, a)[0] // 2
    return [ARCHIVE + struct.unpack_from('<H', rom, a + i * 2)[0]
            for i in range(n)]


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    want = int(sys.argv[2], 16) if len(sys.argv) > 2 else ENGINE
    table = opcode_table(rom, want)
    label = {SMALL: 'small VM', ENGINE: 'cutscene engine'}.get(want, '')
    print('opcode table 0x%08X  %s  %d opcodes  (0x%08X..0x%08X)'
          % (want, label, len(table), want, want + len(table) * 6))
    print()
    notes = NOTES.get(want, {})
    for k, (length, handler) in enumerate(table):
        print('  0x%02X  len %2d  func_%08X  %s'
              % (k, length, handler, notes.get(k, '')))
    if want == SMALL:
        bs = banks(rom)
        print('\narchive 0x%08X: %d banks' % (ARCHIVE, len(bs)))
        for i, b in enumerate(bs):
            print('  bank %d: 0x%08X' % (i, b))
