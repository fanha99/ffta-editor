#!/usr/bin/env python3
"""A workspace made from a modded image of the ROM.

    python tests/modbase_test.py
"""
import os
import shutil
import stat

import testlib as t
from ffta.core.build import ARENA, B, FOUND_BY, allow_base

rom = t.rom()
W = t.work('modbase', 'ws', 'x')[:-2]
ROOT = os.path.dirname(W)
for name in ('ws', 'again', 'third', 'bad'):
    path = os.path.join(ROOT, name)
    if os.path.exists(path):        # this suite's own output
        shutil.rmtree(path, onexc=lambda call, p, e: (os.chmod(p, stat.S_IWRITE),
                                                      call(p)))


def at(rel):
    return os.path.join(W, *rel.split('/'))


def put(name, data):
    path = os.path.join(ROOT, name)
    with open(path, 'wb') as f:
        f.write(data)
    return path


def read(path):
    with open(path, 'rb') as f:
        return f.read()


# another tool's mod: a changed byte in a table, and data of its own where the
# free space of the shipped ROM starts
ITEM1 = 0x0851D180 + 0x20 - B
mod = bytearray(rom)
mod[ITEM1 + 8] ^= 1
mine = ARENA - B, ARENA - B + 0x1800
mod[mine[0]:mine[1]] = bytes(range(256)) * 24
MOD = put('mod.gba', mod)

# the extraction this suite is about is made for real; `open` below copies it
code, out = t.tool('ffta.workspace', 'create', MOD, W, extract='real')
t.check('create from a modded image', code == 0 and 'modded' in out, out[-600:])
code, out = t.tool('ffta.workspace', 'build', W)
t.check('an unedited workspace builds the modded image itself',
        code == 0 and read(at('build/mod.gba')) == mod, out[-600:])

with open(at('names/units.tsv'), encoding='utf-8') as f:
    rows = f.read().split('\n')
rows[1 + 1] = '1\tA Much Longer Name'
with open(at('names/units.tsv'), 'w', encoding='utf-8', newline='\n') as f:
    f.write('\n'.join(rows))
code, out = t.tool('ffta.workspace', 'build', W)
made = read(at('build/mod.gba'))
t.check('an edit allocates past what the mod keeps in the free space',
        code == 0 and made != mod and made[mine[0]:mine[1]] == mod[mine[0]:mine[1]]
        and made[mine[1]:mine[1] + 0x800] == b'\xFF' * 0x800, out[-600:])

code, out = t.tool('ffta.workspace', 'build', W, '--rom', t.ROM)
t.check('the shipped ROM is refused for it', code != 0 and 'not the ROM' in out,
        out[-600:])

saved, again = at('build/edits.fftamod'), os.path.join(ROOT, 'again')
code, out = t.tool('ffta.workspace', 'save', W, saved)
t.check('save the edits', code == 0, out[-600:])
code, out = t.tool('ffta.workspace', 'open', saved, again, '--rom', t.ROM)
t.check('the .fftamod does not open on the shipped ROM',
        code != 0 and 'another ROM' in out and not os.path.exists(again), out)
code, out = t.tool('ffta.workspace', 'open', saved, again, '--rom', MOD,
                   extract='kept')
t.check('it opens on the image it was made on', code == 0, out[-600:])
code, out = t.tool('ffta.workspace', 'build', again)
t.check('and builds the same image',
        code == 0 and read(os.path.join(again, 'build', 'mod.gba')) == made,
        out[-600:])

# the built image holds the edits, over the mod it was built on
third = os.path.join(ROOT, 'third')
code, out = t.tool('ffta.workspace', 'open', at('build/mod.gba'), third,
                   '--rom', MOD, extract='kept')
t.check('the built image opens on the modded image', code == 0, out[-600:])
code, out = t.tool('ffta.workspace', 'build', third)
t.check('and builds itself again',
        code == 0 and read(os.path.join(third, 'build', 'mod.gba')) == made,
        out[-600:])

# a mod that moved a table the tools find by address
moved = bytearray(mod)
moved[min(FOUND_BY) - B] ^= 4
try:
    allow_base(bytes(moved))
    said = ''
except ValueError as e:
    said = str(e)
t.check('a mod that moved a table is refused', 'moved' in said, said)
t.finish()
