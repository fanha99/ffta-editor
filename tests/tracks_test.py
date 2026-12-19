#!/usr/bin/env python3
"""Track events: every song decodes, and the tracks fit their boundaries.

    python tests/tracks_test.py
"""
import testlib as t
from ffta.sound import tracks

rom = t.rom()
rows = tracks.layout(rom)
t.check('454 songs, 1610 tracks decode',
        (len(rows), sum(r['tracks'] for r in rows)) == (454, 1610))

gapped = {r['index'] for r in rows if r['gaps']}
t.check('only 8 songs leave bytes between tracks',
        gapped == {214, 222, 223, 344, 402, 418, 443, 609}, sorted(gapped))
# spare FINE bytes, zero padding, or a whole track no header points at
t.check('every gap ends in FINE or is padding',
        all(g.rstrip(b'\0').endswith(b'\xb1') or not g.strip(b'\0')
            for r in rows for g in r['gaps']))

# control: a wrong command width must break the fit
saved = tracks.ONE_BYTE.pop(0xBD)
try:
    broken = sum(1 for r in tracks.layout(rom) if r['gaps'])
except ValueError:
    broken = len(rows)
tracks.ONE_BYTE[0xBD] = saved
t.check('without the voice command the fit breaks', broken > 100, broken)
t.finish()
