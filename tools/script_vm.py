#!/usr/bin/env python3
"""FFTA's small script VM.

The interpreter is func_0800A154:

    opcode = script[position]
    if opcode == 0: stop
    entry = table[opcode]            # {u16 length, u32 handler}
    handler(context, instruction)
    position += entry.length

Its context is `{u8 bank; u8 index; s16 position; const u8 *script;}` and
func_0800A10C resolves it from a two-level self-relative archive:

    bank   = base + base_u16[bank]
    script = bank + bank_u16[index]

**Solid:** the opcode table at 0x0836D5A4 - 17 entries, `{u16 length, u32
handler}`, read straight out of the interpreter, lengths 1/3/4/5.
Opcode 0x02 sets a flag bit (func_080C9574), opcode 0x03 sets a state byte
(func_080C95C0).

**Not solid:** the per-bank script table length. The archive at 0x08A1A908 has
a clean 8-entry bank header (first offset 16 = header size), but inside a bank
the first u16 is not the smallest offset, so the usual implied-count trick
fails. Every length rule tried so far yields nonsense - 1,546 scripts inside
3.6 KB, and only 52.5% of them ending on opcode 0. Treat `read_archive` as a
probe, not a decoder.
"""
import struct
import sys

B = 0x08000000
OPCODE_TABLE = 0x0836D5A4
N_OPCODES = 17
ARCHIVE = 0x08A1A908

HANDLER_NOTES = {
    0x01: 'advance context->value by imm16',
    0x02: 'set flag bit [imm16] = imm8   (func_080C9574)',
    0x03: 'set state byte [imm16] = imm8 (func_080C95C0)',
}


def opcode_table(rom):
    """The VM's opcode table: (length, handler) per opcode."""
    o = OPCODE_TABLE - B
    out = []
    for k in range(N_OPCODES):
        length = struct.unpack_from('<H', rom, o + k * 6)[0]
        handler = struct.unpack_from('<I', rom, o + k * 6 + 2)[0] - 1
        out.append((length, handler))
    return out


def disassemble(rom, addr, table, limit=4096):
    """Walk one script. Returns (instructions, ok) - ok means it ended on 0."""
    out = []
    pos = addr - B
    for _ in range(limit):
        if pos >= len(rom):
            return out, False
        op = rom[pos]
        if op == 0:
            out.append((B + pos, 0, b'', 'end'))
            return out, True
        if op >= N_OPCODES:
            return out, False
        length = table[op][0]
        out.append((B + pos, op, bytes(rom[pos + 1:pos + length]),
                    HANDLER_NOTES.get(op, f'func_{table[op][1]:08X}')))
        pos += length
    return out, False


def banks(rom):
    """The archive's bank addresses. The header is trustworthy; what is
    inside a bank is not - see the module docstring."""
    a = ARCHIVE - B
    n = struct.unpack_from('<H', rom, a)[0] // 2
    return [ARCHIVE + struct.unpack_from('<H', rom, a + i * 2)[0]
            for i in range(n)]


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    table = opcode_table(rom)
    print(f"opcode table at 0x{OPCODE_TABLE:08X}, {N_OPCODES} opcodes\n")
    for k, (length, handler) in enumerate(table):
        note = HANDLER_NOTES.get(k, '')
        print(f"  0x{k:02X}  len {length}  func_{handler:08X}  {note}")
    bs = banks(rom)
    print(f"\narchive 0x{ARCHIVE:08X}: {len(bs)} banks")
    for i, b in enumerate(bs):
        print(f"  bank {i}: 0x{b:08X}")
