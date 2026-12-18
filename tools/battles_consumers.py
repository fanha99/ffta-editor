#!/usr/bin/env python3
"""Who reads the battle record tables, and who writes the u16 at +0xA4.

    python tools/battles_consumers.py <rom>

1. every routine with a PC-relative load of an address inside the encounter,
   12-byte entry or 27-byte offer table (start found by walking back to the
   previous `push {..lr}`, so treat a start as a hint);
2. every `adds rX, #0xa4` followed within five instructions by `strh ?, [rX]`.
   That is a syntactic match: other structures also have a field at +0xA4.
   The ones between 0x0803197C and 0x08045000 are the world-map / pub window.

The decompilation (vendor/fftadecomp, read for facts only) was used to read
most of these routines; this script only needs the ROM and capstone.
"""
import contextlib
import io
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from disasm_range import dis
from literals import pointers_to

B = 0x08000000
TABLES = [('encounter records', 0x0854CD54, 443 * 0x28),
          ('12-byte entries', 0x08563A70, 257 * 12),
          ('27-byte offers', 0x08564670, 128 * 27)]


def function_start(rom, a):
    x = a & ~1
    while x > B:
        if struct.unpack_from('<H', rom, x - B)[0] & 0xFF00 == 0xB500:
            return x
        x -= 2
    return 0


def main(argv):
    rom = open(argv[0], 'rb').read()
    for name, base, size in TABLES:
        hits, _ = pointers_to(rom, base, base + size)
        owners = {}
        for _, value, sites in hits:
            for site, _ in sites:
                owners.setdefault(function_start(rom, site), []).append(
                    (site, value - base))
        print('%s (0x%08X): %d routines' % (name, base, len(owners)))
        for f in sorted(owners):
            print('  %08X  %s' % (f, ' '.join(
                '%08X:+0x%X' % s for s in sorted(set(owners[f])))))
        print()

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        dis(rom, B, 0x08150000)
    lines = buf.getvalue().splitlines()
    print('writers of a u16 at +0xA4:')
    for i, line in enumerate(lines):
        m = re.search(r'adds\s+(r\d), #0xa4$', line)
        if not m:
            continue
        for later in lines[i + 1:i + 6]:
            if re.search(r'strh\s+r\d, \[%s\]' % m.group(1), later):
                context = [x[10:] for x in lines[max(0, i - 3):i]]
                print('  %s  after: %s' % (later[:8], ' | '.join(context)))
                break
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
