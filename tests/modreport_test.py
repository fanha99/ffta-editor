#!/usr/bin/env python3
"""The report of what a modded image changes, on a mod made here.

    python tests/modreport_test.py
"""
import struct

import testlib as t
from ffta import modreport
from ffta.core.build import B, RomBuilder
from ffta.gamedata import stats

rom = t.rom()
t.check('the ROM against itself differs nowhere',
        modreport.runs(rom, rom) == [])

# a mod with one change of each kind the report tells apart
builder = RomBuilder(rom)
stats.edit(builder, 'jobs', 2, move=7)
mod = bytearray(builder.buf)
mod += bytes(len(rom) - len(mod)) if len(mod) < len(rom) else b''
CODE, LITERAL, REQ, TO = 0x0802DA02, 0x0806209C, 0x085231A4, 0x08A39940
mod[CODE - B] ^= 1                                  # a routine
struct.pack_into('<I', mod, LITERAL - B, TO)        # a table moved
mod[TO - B:TO - B + 160] = rom[REQ - B:REQ - B + 160]
path = t.work('modreport', 'mod.gba')
with open(path, 'wb') as f:
    f.write(mod)

out = t.work('modreport', 'report.txt')
code, said = t.tool('ffta.modreport', path, '-o', out, '--rom', t.ROM)
t.check('it runs', code == 0, said[-600:])
text = ''
if code == 0:
    with open(out, encoding='utf-8') as f:
        text = f.read()


def section(title):
    return text.split('== %s' % title, 1)[-1].split('\n== ')[0]


t.check('the edited job, cell by cell',
        '2 Soldier: move 4 -> 7' in section('stats/jobs.tsv'),
        section('stats/jobs.tsv'))
t.check('no other sheet', section('Records changed').count('.tsv') == 1,
        section('Records changed'))
t.check('the changed routine, by its name in the code map',
        "routine 0802DA00  build today's law list" in section('Code changed')
        and ': 1 routines' in text, section('Code changed'))
t.check('the moved table, as an address and not as code',
        '%08X: %08X -> %08X' % (LITERAL, REQ, TO) in section('Addresses'),
        section('Addresses'))
t.check('a warning that the tools read its old place',
        'jobs.py REQ' in section('Warnings'), section('Warnings'))
t.check('the block written over free space, and what points at it',
        '%08X' % TO in section('New blocks')
        and '%08X' % LITERAL in section('New blocks'), section('New blocks'))
t.finish()
