#!/usr/bin/env python3
"""Linear-sweep Thumb disassembly that steps over literal pools and prints
what each PC-relative load reads.  usage: disasm_range.py <rom> <start> <end>
"""
import sys, struct
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

def dis(rom, a, b):
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    while a < b:
        for i in md.disasm(rom[a - 0x08000000:b - 0x08000000], a):
            s = '%08X  %-8s %s' % (i.address, i.mnemonic, i.op_str)
            if i.mnemonic == 'ldr' and '[pc' in i.op_str:
                imm = int(i.op_str.split('#')[1].rstrip(']'), 0) if '#' in i.op_str else 0
                t = ((i.address + 4) & ~3) + imm
                s += '   ; =0x%X' % struct.unpack_from('<I', rom, t - 0x08000000)[0]
            print(s)
            a = i.address + i.size
        if a < b:
            a += 2

if __name__ == '__main__':
    dis(open(sys.argv[1], 'rb').read(), int(sys.argv[2], 16), int(sys.argv[3], 16))
