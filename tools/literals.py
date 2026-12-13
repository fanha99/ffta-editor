#!/usr/bin/env python3
"""Find every pointer literal that reaches a region of the ROM.

    python -I tools/literals.py <rom> 0854CD54 0x28 442

The self-relative archives each hang off **one** literal, which is what made
relocating them a one-word patch.  The two big fixed-stride tables do not: the
encounter table is reached from 27 places and the map archive from 29, and
every one of them has to move together or the game reads half a table from the
old address and half from the new.

A word that happens to equal a table address is not a pointer
-------------------------------------------------------------
Scanning 4-aligned words for a value is cheap and wrong on its own - the code
region of this ROM is full of instruction pairs that read as plausible
addresses.  `pointers_to()` therefore keeps a word only if some Thumb
`LDR Rd, [PC, #imm8*4]` in range would actually load it:

    target = ((address_of_LDR + 4) & ~3) + imm8 * 4

That is the whole literal-pool addressing mode, so the test is exact rather
than statistical, and it is cheap because a literal can only be within 1,020
bytes after the instruction.  On the shipped ROM **all 27 and all 29 survive
it**, which is worth knowing: the word scan was not over-counting.

Pointers into the middle
------------------------
`pointers_to(rom, lo, hi)` takes a range, not an address, because a table is
also reached by pointers to rows inside it.  The encounter table has four:
two literals holding record 1's address and two holding record 29's.  Miss
those and a relocation leaves two accessors reading the old, now-wiped table -
which is exactly the failure a wipe control is designed to catch, and exactly
the kind of thing that boots fine until the one scene that uses it.

ARM-mode literal loads (`LDR Rd, [PC, #imm12]`) are checked too.  This ROM
uses none for these tables, but a scan that silently ignores half the
instruction set is not a scan.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

B = 0x08000000
CODE_END = 0x08200000       # real ARM/Thumb code; data begins after this
THUMB_REACH = 1024 + 4
ARM_REACH = 4096 + 8


def thumb_loads(rom, lit):
    """Thumb `LDR Rd,[PC,#imm]` instructions that would load the word at `lit`."""
    out = []
    lo = max(B, lit - THUMB_REACH)
    for a in range(lo, lit, 2):
        h = struct.unpack_from('<H', rom, a - B)[0]
        if (h & 0xF800) != 0x4800:
            continue
        if ((a + 4) & ~3) + (h & 0xFF) * 4 == lit:
            out.append((a, (h >> 8) & 7))
    return out


def arm_loads(rom, lit):
    """ARM `LDR Rd,[PC,#imm12]` instructions that would load the word at `lit`."""
    out = []
    lo = max(B, lit - ARM_REACH) & ~3
    for a in range(lo, lit, 4):
        w = struct.unpack_from('<I', rom, a - B)[0]
        if (w & 0x0FFFF000) != 0x059F0000 or (w >> 28) == 0xF:
            continue
        if a + 8 + (w & 0xFFF) == lit:
            out.append((a, (w >> 12) & 0xF))
    return out


def pointers_to(rom, lo, hi, code_end=CODE_END):
    """[(literal address, value, [load sites])] for every pointer into [lo,hi).

    A word is reported only if a PC-relative load would read it.  Words that
    merely happen to hold the value are dropped, and the caller is told how
    many were dropped so the difference is visible rather than silent.
    """
    out, rejected = [], []
    for off in range(0, code_end - B, 4):
        v = struct.unpack_from('<I', rom, off)[0]
        if not (lo <= v < hi):
            continue
        a = B + off
        sites = thumb_loads(rom, a) + arm_loads(rom, a)
        (out if sites else rejected).append((a, v, sites))
    return out, rejected


def table_pointers(rom, base, stride, count):
    """Pointers to a fixed-stride table, split into base and interior."""
    hits, rejected = pointers_to(rom, base, base + stride * count)
    at_base = [h for h in hits if h[1] == base]
    inside = [h for h in hits if h[1] != base]
    return at_base, inside, rejected


def main(argv):
    rom = open(argv[0], 'rb').read()
    base = int(argv[1], 16)
    stride = int(argv[2], 0)
    count = int(argv[3], 0)
    at_base, inside, rejected = table_pointers(rom, base, stride, count)
    print('table 0x%08X, %d records of 0x%X, ending 0x%08X'
          % (base, count, stride, base + stride * count))
    print('%d literal(s) hold the base, %d point inside it, %d word(s) held a '
          'value in range but nothing loads them'
          % (len(at_base), len(inside), len(rejected)))
    for a, v, sites in at_base:
        print('  base     0x%08X  <- %s' % (a, ', '.join(
            '0x%08X:r%d' % s for s in sites)))
    for a, v, sites in inside:
        print('  record %-3d 0x%08X -> 0x%08X  <- %s'
              % ((v - base) // stride, a, v,
                 ', '.join('0x%08X:r%d' % s for s in sites)))
    for a, v, _ in rejected:
        print('  (ignored) 0x%08X holds 0x%08X but no load reaches it' % (a, v))
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 5:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
