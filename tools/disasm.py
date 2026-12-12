#!/usr/bin/env python3
"""Disassemble a Thumb span of the ROM.  usage: disasm.py <rom> <addr> <len>"""
import sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

rom = open(sys.argv[1], 'rb').read()
addr = int(sys.argv[2], 16)
n = int(sys.argv[3], 16)
off = addr - 0x08000000
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
for ins in md.disasm(rom[off:off+n], addr):
    print(f"{ins.address:08X}  {ins.bytes.hex():<8}  {ins.mnemonic:<8} {ins.op_str}")
