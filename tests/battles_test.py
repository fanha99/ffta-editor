#!/usr/bin/env python3
"""Battle records (entries, offers, encounters): checks, write path, boot test.

    python tests/battles_test.py [--boot]
"""
import re
import sys

import testlib as t

for verb in ('check', 'roundtrip'):
    code, out = t.tool('ffta.battle.battles', t.ROM, verb)
    print(out)
    t.check('battles %s exits cleanly' % verb, code == 0, 'exit %d' % code)

if '--boot' in sys.argv:
    # Frame 7000 of a new game is in the opening scene.  Encounter 30 there is
    # the only boot-visible field known; see docs/formats/battles.md, "Battle records".
    sav = t.work('battles', 'blank.sav')
    with open(sav, 'wb') as f:
        f.write(b'\xff' * 0x10000)
    code, out = t.tool('battles_boot.py', t.ROM, '--recomp', t.RECOMP, '--sav',
                       sav, '--frames', '7000', '--only',
                       'original,null,entry1enc')
    h = dict(re.findall(r'^(\w+) +7000 +([0-9a-f]+)', out, re.M))
    t.check('boot: all three images ran', code == 0 and len(h) == 3, out[-400:])
    t.check('boot: rewriting the same value draws the original frame',
            h.get('null') == h.get('original'), h)
    t.check('boot: changing entry 1 encounter changes the opening',
            h.get('entry1enc') != h.get('original'), h)

t.finish()
