#!/usr/bin/env python3
"""Find every call site of a ROM function, and what it passes in r0.

This is the technique that cracked the encounter-to-map link after statistics
had failed on it twice, so it is worth having as a tool rather than a one-off.

The problem it solves: fftadecomp is 94.79% matched, so a function you care
about may be absent from its `src/`. You cannot grep for callers of code that
has not been decompiled. But the ROM itself still has every call.

How it works
------------
A Thumb `BL` is two halfwords:

    hi: 11110 | offset[22:12]
    lo: 11111 | offset[11:1]
    target = address_of_hi + 4 + sign_extend(offset, 23)

Scanning all of a 16 MiB ROM at 2-byte alignment for that pattern takes a few
seconds and yields a complete call graph by target.  False positives are
possible - any two halfwords that happen to match - but they are rare and show
up immediately as targets that are not function starts.

`r0_at(site)` then disassembles backwards from a call site and reports the last
instruction that defines r0, which for a `(index, value)` setter is the index.
Walking back in Thumb is ambiguous in general, so this decodes forward from
`site - 2*n` and keeps what lands before the call; that is good enough to read
an argument and should not be trusted for control flow.

Worked example
--------------
state slot 7 holds the battle map id, written through func_080C95C0(index,
value).  There are 51 call sites; exactly two pass 7, both inside one
undecompiled function:

    $ python -m ffta.core.find_callers ROM 080C95C0
    ...
      08122D3E  <- movs   r0, #7
      08122D4C  <- movs   r0, #7

Reading that function gave the whole chain.  See docs/formats/battles.md, "How a battle
picks its map".
"""
import re
import sys

import numpy as np

from ffta.core.memo import of_rom

B = 0x08000000


@of_rom
def thumb_bl_graph(rom):
    """{target: [call sites]} for every Thumb BL pair in the ROM."""
    out = {}
    half = np.frombuffer(bytes(rom[:len(rom) & ~1]), '<u2')
    found = np.flatnonzero((half[:-1] & 0xF800 == 0xF000)
                           & (half[1:] & 0xF800 == 0xF800))
    for i, hi, lo in zip((found * 2).tolist(), half[found].tolist(),
                         half[found + 1].tolist()):
        off = ((hi & 0x7FF) << 12) | ((lo & 0x7FF) << 1)
        if off & 0x400000:
            off -= 0x800000
        out.setdefault(B + i + 4 + off, []).append(B + i)
    return out


def r0_at(rom, site, n=14):
    """The last instruction before `site` that defines r0, or None.

    Needs capstone. Decodes forward from site - 2*n, so it can mis-sync on
    data; read the result as a hint, not as truth.
    """
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    start = site - 2 * n
    code = bytes(rom[start - B:site - B + 4])
    ins = [i for i in md.disasm(code, start) if i.address < site]
    for i in reversed(ins):
        if re.match(r'^r0\b', i.op_str) or (i.op_str.startswith('{') and 'r0' in i.op_str):
            return i
    return None


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    graph = thumb_bl_graph(rom)
    for arg in sys.argv[2:]:
        fn = int(arg, 16)
        sites = sorted(graph.get(fn, []))
        print('0x%08X: %d Thumb BL call sites' % (fn, len(sites)))
        for s in sites:
            try:
                i = r0_at(rom, s)
            except ImportError:
                print('  %08X' % s)
                continue
            print('  %08X  <- %s' % (s, '%-6s %s' % (i.mnemonic, i.op_str) if i else '?'))
        print()
