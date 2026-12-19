#!/usr/bin/env python3
"""Which script opcodes end a task?  usage: probe_script_end.py <rom>

The task callback at 0x08121FB8 compares a handler's status with 0x11D and
0x11E and answers 3 (task finished) for both.  This lists every one of the
114 handlers that builds either constant: `ldr rN, =0x11D/0x11E`, or
`movs rN, #0x8F; lsls rN, rN, #1` (0x11E).  A handler is read up to its
first return, so a constant built on a later path would be missed.
"""
import struct
import sys

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

from ffta.scene import cutscenes as cs

B = 0x08000000


def statuses(rom, addr):
    found, last = set(), None
    for i in Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(rom[addr - B:addr - B + 0x100], addr):
        if i.mnemonic == 'ldr' and '[pc' in i.op_str:
            imm = int(i.op_str.split('#')[1].rstrip(']'), 0) if '#' in i.op_str else 0
            v = struct.unpack_from('<I', rom, ((i.address + 4) & ~3) + imm - B)[0]
            found |= {v} & {0x11D, 0x11E}
        if i.mnemonic == 'lsls' and last == ('movs', '#0x8f') and i.op_str.endswith('#1'):
            found.add(0x11E)
        last = (i.mnemonic, i.op_str.split(', ')[-1])
        if i.mnemonic == 'bx':
            break
    return found


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    for op in range(len(cs.opcode_lengths(rom))):
        h = struct.unpack_from('<I', rom, cs.OPCODES - B + op * 6 + 2)[0] & ~1
        s = statuses(rom, h)
        if s:
            print('op 0x%02X  handler 0x%08X  %s'
                  % (op, h, ' '.join('0x%X' % v for v in sorted(s))))
