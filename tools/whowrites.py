#!/usr/bin/env python3
"""What writes a given RAM address?  usage: whowrites.py <rom> 02002170

The question this answers is the one that blocked row 13c of
docs/progress.md: a 443rd encounter record can exist and be read, but nothing
was known to *name* it, because nothing was known to write the encounter id.

Every store in Thumb is `ST{,H,B} Rs, [Rn, #imm]`, and the immediate is tiny -
5 bits scaled by the access width, so 62 bytes for a halfword.  A global at
+0xA0 into a struct is therefore out of reach of the immediate, and the base
register has to be built first.  That is the lever: find each store, walk
backwards to where its base register came from, and if the chain ends at a
PC-relative literal, the target address is known exactly.

    LDR  Rn, [PC, #imm8*4]      the literal: the only way to get a 32-bit
                                constant into a register on this core
    ADD  Rn, #imm8              any number of these, which accumulate
    ADD  Rd, Rn, #0             a register copy - see below
    STRH Rs, [Rn, #imm5*2]      the store

Follow the register copy, or find nothing
-----------------------------------------
The first version of this did not follow `ADD Rd, Rn, #0`, which is how the
compiler spells a register copy, and it reported **zero** writers of
0x02002170 - a clean, confident, wrong answer.  The writer was sitting at
0x08009C04 all along:

    ldr  r2, [pc, #0xc]     ; r2 = 0x020020D0
    adds r3, r2, #0         ; r3 = r2          <- the chain broke here
    adds r3, #0xa0          ; r3 = 0x02002170
    strh r0, [r3]           ; the encounter id
    adds r2, #0xa2
    strh r1, [r2]
    bx   lr

What saved it was running the scan over the whole struct as a control.  It
found 25 written addresses including +0x9C, +0xA2, +0xA4 and +0xA7 - every
neighbour of +0xA0 but not +0xA0 itself.  A field that nothing writes while
all its neighbours have writers is not a finding, it is a bug in the reader,
and the project has made that mistake enough times to recognise the shape of
it.  Run with no target to get that control.

What this cannot see
--------------------
Register-indexed stores (`STRH Rs, [Rn, Rm]`), stores through a pointer held
in memory, and anything written by a DMA or a block copy.  So "0 sites" from
this tool means "no literal-based store", never "nothing writes it".
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

B = 0x08000000
CODE_END = 0x08200000
#: store width by opcode family
STORES = ((0x6000, 4, 'STR'), (0x8000, 2, 'STRH'), (0x7000, 1, 'STRB'))
BACK = 14           # instructions to walk back; longer chains are rare


def _halfwords(rom):
    return struct.unpack_from('<%dH' % ((CODE_END - B) // 2), rom, 0)


def base_of(rom, hw, i, rn):
    """Where did r`rn` come from, just before instruction `i`?

    Returns (literal_value, added, literal_address) or None.
    """
    add = 0
    reg = rn
    for j in range(i - 1, max(-1, i - BACK), -1):
        p = hw[j]
        if (p & 0xF800) == 0x3000 and ((p >> 8) & 7) == reg:        # ADD r,#imm
            add += p & 0xFF
            continue
        if (p & 0xF800) == 0x3800 and ((p >> 8) & 7) == reg:        # SUB r,#imm
            add -= p & 0xFF
            continue
        if (p & 0xFE00) == 0x1C00 and (p & 7) == reg:               # ADD rd,rs,#0
            if (p >> 6) & 7:
                return None                                        # not a copy
            reg = (p >> 3) & 7
            continue
        if (p & 0xF800) == 0x4800 and ((p >> 8) & 7) == reg:        # LDR r,[PC]
            lit = (((B + j * 2 + 4) & ~3) + (p & 0xFF) * 4)
            if lit - B + 4 > len(rom):
                return None
            return struct.unpack_from('<I', rom, lit - B)[0], add, lit
        if touches(p, reg):
            return None        # the register is rebuilt some other way
    return None


def touches(op, r):
    """Could `op` change low register `r`, or is it control flow?

    Walking backwards means stepping over instructions that have nothing to
    do with the base register, and the first draft of this stopped at every
    one of them. That halved the control: 25 written addresses in the struct
    became 13. The fix is to step over an instruction only when it provably
    writes neither `r` nor the flow of control.
    """
    top = op & 0xF800
    # branches, BL, BX: flow merges or r0-r3 and lr are clobbered
    if top in (0xD000, 0xD800, 0xE000, 0xE800, 0xF000, 0xF800):
        return True
    if (op & 0xFF00) == 0x4700:
        return True
    if top in (0xB000, 0xB800):                      # PUSH/POP/ADD sp
        if (op & 0xFE00) == 0xBC00:                  # POP: its mask writes
            return bool(op & (1 << r))
        return (op & 0xFF00) == 0xB000
    if top in (0xC000,):                             # STMIA writes only base
        return ((op >> 8) & 7) == r
    if top in (0xC800,):                             # LDMIA writes its mask
        return bool(op & (1 << r)) or ((op >> 8) & 7) == r
    if (op & 0xFC00) == 0x4400:                      # ADD/CMP/MOV high regs
        if (op & 0xFF00) == 0x4500:                  # CMP: no write
            return False
        return ((op & 7) | ((op >> 4) & 8)) == r
    if (op & 0xFC00) == 0x4000:                      # ALU, rd = op & 7
        if (op & 0xFFC0) in (0x4200, 0x4280, 0x42C0):   # TST, CMP, CMN
            return False
        return (op & 7) == r
    if top in (0x2800,):                             # CMP #imm
        return False
    if top in (0x2000, 0x3000, 0x3800, 0x4800, 0x9800, 0xA000, 0xA800):
        return ((op >> 8) & 7) == r                  # rd in bits 8-10
    if top in (0x9000,):                             # STR sp-relative
        return False
    if (op & 0xF000) in (0x6000, 0x7000, 0x8000):    # LDR/STR imm
        return bool(op & 0x0800) and (op & 7) == r   # load bit set = writes
    if (op & 0xF000) == 0x5000:                      # register-offset form
        return bool(op & 0x0800) and (op & 7) == r
    if (op & 0xE000) == 0x0000:                      # shifts, ADD/SUB
        return (op & 7) == r
    return True                                      # unknown: be cautious


def writers(rom, lo, hi):
    """Every literal-based store landing in [lo, hi), by target address."""
    hw = _halfwords(rom)
    out = {}
    for i, op in enumerate(hw):
        for mask, width, name in STORES:
            if (op & 0xF800) != mask:
                continue
            got = base_of(rom, hw, i, (op >> 3) & 7)
            if got is None:
                break
            val, add, lit = got
            target = val + add + ((op >> 6) & 0x1F) * width
            if lo <= target < hi:
                out.setdefault(target, []).append(
                    (B + i * 2, name, op & 7, val, add, lit))
            break
    return out


def main(argv):
    rom = open(argv[1], 'rb').read()
    if len(argv) > 2:
        t = int(argv[2], 16)
        lo, hi = t, t + 1
    else:
        lo, hi = 0x02000000, 0x02040000
    w = writers(rom, lo, hi)
    print('literal-based stores landing in 0x%08X..0x%08X: %d address(es)'
          % (lo, hi, len(w)))
    for t in sorted(w):
        print('  0x%08X  %d site(s)' % (t, len(w[t])))
        for a, name, rs, val, add, lit in w[t][:8]:
            print('     0x%08X  %-4s r%d, [0x%08X + %d]  literal 0x%08X'
                  % (a, name, rs, val, add, lit))
    if not w:
        print('  none - which means no literal-based store, not "nothing '
              'writes it". See the docstring.')
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv))
