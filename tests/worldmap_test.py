#!/usr/bin/env python3
"""D3 (world map data): static checks and write path, then the boot cases.

    python tests/worldmap_test.py [--boot]
"""
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

jobs = [('worldmap_data_check.py', t.ROM, t.work('d3', 'check', 'x')[:-2]),
        ('worldmap_pics_check.py', t.ROM, t.work('d3', 'pics', 'x')[:-2]),
        ('worldmap_view_check.py', t.ROM, t.work('d3', 'view', 'x')[:-2])]
if '--boot' in sys.argv:
    jobs.append(('worldmap_data_boot.py', t.ROM, t.RECOMP))

with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
    for (script, *_), (code, out) in zip(jobs, pool.map(
            lambda j: t.tool(*j), jobs)):
        print(out)
        if code:
            t.check('%s exits cleanly' % script, False, 'exit %d' % code)
t.finish()
