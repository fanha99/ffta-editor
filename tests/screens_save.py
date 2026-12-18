#!/usr/bin/env python3
"""Make a test save with all 30 locations placed (location i+1 in slot i+1),
for looking at the world-map marker art.  Test use only.

  python tests/screens_save.py IN.sav OUT.sav
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import savefile

src, dst = sys.argv[1], sys.argv[2]
sav = open(src, 'rb').read()
copy = savefile.newest(sav)[0]
data = bytearray(copy.data)
for i in range(30):
    data[0x2CC0 + 12 * i + 1] = 1          # placed
    data[0x2CC0 + 12 * i + 3] = i + 1      # slot
data[0x2E58] |= 3                          # Bervenia Palace and Ambervale
savefile.write_new(dst, savefile.rebuild(sav, copy, data), [src])
print('wrote', dst)
