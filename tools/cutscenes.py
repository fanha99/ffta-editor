#!/usr/bin/env python3
"""FFTA's cutscene script archive - the 114-opcode engine.

Two engines exist, both with `{u16 length, u32 handler}` opcode tables. The
small one (17 opcodes at 0x0836D5A4, archive 0x08A1A908) is a side show. This
module handles the real one.

    opcode table     0x083A7EE4   114 entries
    archive          0x089A5D54   62 groups, 233 slots, 199 real scripts
    event directory  0x08A19970   234 entries of 4 bytes, index 0 a dummy

Archive layout
--------------
Two levels, u32 offsets at both, and group numbers are **1-based**:

    group  = base + u32[base + (group_no - 1) * 4]
    script = group + u32[group + script_no * 4]

A group's script count is implied by its first offset divided by 4, the same
self-relative trick the map and text archives use. Scripts terminate on
**opcode 0x02**, not on 0 - opcode 0x00 is a valid jump here.

Event directory
---------------
`{u8 group; u8 script; u8 bank; u8 zero}` per entry, index 0 a dummy because
groups are 1-based. It enumerates every (group, script) pair in archive order.
The third byte is constant within a group and usually equals the group number,
and it stays inside the 63-bank range of the story dialogue archive, so it is
probably that group's dialogue bank - **but that is a lead, not a fact.**

How this was validated
----------------------
Three independent checks, none of them a curve fit:

1. All 227 operands of opcode 0x0C (select map) across the 199 real scripts
   land in 0..162, the exact map count, with 0 - "use the encounter record's
   map" - the most common single value. For random bytes the chance of that is
   (163/256)^227, which is zero to any precision worth printing.
2. 199 of 233 slots terminate on opcode 0x02. Of the 34 that do not, 32 walk
   into 0xFF filler (unused slots, exactly as the dialogue archive has 1,471),
   and the other 2 are group 59, whose table is [8, 8] - eight bytes pointing
   just past itself into group 60. The archive is fully accounted for.
3. The event directory's 233 entries reproduce the 233 (group, script) pairs
   derived from the two-level walk exactly and in order. Two unrelated
   structures agreeing pair for pair.

A wrong turn worth recording: scanning the whole ROM for byte runs that parse
under this opcode table pointed confidently at a 396 KB block around
0x08433000, which fftadecomp labels `asset_gfx`. It is 4bpp tile graphics -
only 17 distinct byte values, every nibble in 0..3. With 114 of 256 bytes being
valid opcodes, "it parses" is nearly vacuous; a shuffle control showed the
lift came from runs of transparent zeros, not from code. The archive was found
instead by reading the loader, func_0812237C.

Opcodes identified so far
-------------------------
    0x00  4  jump, target = length + i16(operand[1..2]), condition operand[0]
    0x01  3  spawn a sub-script at length + i16(operand[0..1])
    0x02  1  end (frees context+8)
    0x0C  2  select battle map: 0 = encounter record +0x02, else literal
    0x15  2  wait, operand in frames (0x3C = 60); the most common opcode
    0x20  5  place an actor (id, position, facing) - inferred from usage
    0x47  7  two u16 fields, a mode and an amount; indexes 0x083A8190
    0x49  2  decompresses a resource with the FFTA LZSS codec

The opcode that displays dialogue is **not** identified. No handler reaches
func_08013E9C within five calls, so cutscene text takes a different path.
"""
import json
import os
import struct
import sys

B = 0x08000000
ARCHIVE = 0x089A5D54
EVENTS = 0x08A19970
OPCODES = 0x083A7EE4
END = 0x02


def _u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def opcode_lengths(rom, base=OPCODES):
    """Opcode lengths, with the table's extent discovered rather than assumed."""
    out = []
    while True:
        o = base - B + len(out) * 6
        length = struct.unpack_from('<H', rom, o)[0]
        handler = struct.unpack_from('<I', rom, o + 2)[0]
        if not (1 <= length <= 32 and handler & 1
                and 0x08000000 <= handler < 0x08200000):
            return out
        out.append(length)


def groups(rom, base=ARCHIVE):
    """Group base addresses. Count is implied by the first offset."""
    return [base + _u32(rom, base + g * 4) for g in range(_u32(rom, base) // 4)]


def slots(rom, base=ARCHIVE):
    """Every (group_no, script_no, address) in the archive, in order."""
    out = []
    for gi, gb in enumerate(groups(rom, base), start=1):
        for k in range(_u32(rom, gb) // 4):
            out.append((gi, k, gb + _u32(rom, gb + k * 4)))
    return out


def events(rom, base=EVENTS, n_groups=None, counts=None):
    """The event directory, skipping the dummy at index 0."""
    out = []
    i = 1
    while True:
        a = base - B + i * 4
        g, s, bank, zero = rom[a], rom[a + 1], rom[a + 2], rom[a + 3]
        if n_groups is not None and not (1 <= g <= n_groups
                                         and s < counts[g - 1]):
            break
        out.append({'event': i, 'group': g, 'script': s, 'bank': bank})
        i += 1
    return out


def disassemble(rom, addr, lengths, limit=20000):
    """Walk one script. Returns (instructions, ok); ok means it ended on 0x02."""
    out = []
    p = addr - B
    for _ in range(limit):
        if p >= len(rom):
            return out, False
        op = rom[p]
        if op >= len(lengths):
            return out, False
        n = lengths[op]
        out.append({'addr': '0x%08X' % (B + p), 'op': op,
                    'operands': rom[p + 1:p + n].hex()})
        if op == END:
            return out, True
        p += n
    return out, False


def read_archive(rom):
    lengths = opcode_lengths(rom)
    gs = groups(rom)
    counts = [_u32(rom, gb) // 4 for gb in gs]
    out = []
    for gi, k, addr in slots(rom):
        ins, ok = disassemble(rom, addr, lengths)
        out.append({'group': gi, 'script': k, 'addr': '0x%08X' % addr,
                    'ok': ok, 'instructions': ins})
    return {'groups': len(gs), 'counts': counts, 'opcodes': len(lengths),
            'scripts': out,
            'events': events(rom, n_groups=len(gs), counts=counts)}


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    arc = read_archive(rom)
    good = [s for s in arc['scripts'] if s['ok']]
    print('opcode table 0x%08X: %d opcodes' % (OPCODES, arc['opcodes']))
    print('archive 0x%08X: %d groups, %d slots, %d real scripts'
          % (ARCHIVE, arc['groups'], len(arc['scripts']), len(good)))
    print('event directory 0x%08X: %d entries' % (EVENTS, len(arc['events'])))
    maps = {}
    for s in good:
        for i in s['instructions']:
            if i['op'] == 0x0C:
                v = int(i['operands'][:2], 16)
                maps[v] = maps.get(v, 0) + 1
    print('opcode 0x0C (select map): %d uses, operands %d..%d, %d are 0'
          % (sum(maps.values()), min(maps), max(maps), maps.get(0, 0)))
    os.makedirs('assets/scripts', exist_ok=True)
    json.dump(arc, open('assets/scripts/cutscenes.json', 'w'), indent=1)
    print('-> assets/scripts/cutscenes.json')
