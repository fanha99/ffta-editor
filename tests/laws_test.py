#!/usr/bin/env python3
"""D2 (laws and judges): read checks, write round trip, refusals, boot test.

    python tests/laws_test.py [--boot]
"""
import csv
import os
import shutil
import sys

import testlib as t
from ffta.battle import laws

R = t.ROM


def edit(name, rows_edit):
    """A fresh dump with one file changed; returns the directory."""
    d = t.work('laws', name, 'x')[:-2]
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(DUMP, d)
    for fname, fn in rows_edit.items():
        path = os.path.join(d, fname + '.tsv')
        with open(path, encoding='utf-8', newline='') as f:
            rows = list(csv.DictReader(f, delimiter='\t'))
        rows = fn(rows) or rows
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, list(rows[0]), delimiter='\t',
                               lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
    return d


def apply(indir, out):
    if os.path.exists(out):
        os.remove(out)
    return t.tool('ffta.battle.laws', R, 'apply', indir, out)


def setcol(index, **values):
    def fn(rows):
        rows[index].update({k: str(v) for k, v in values.items()})
    return fn


rom = t.rom()
code, out = t.tool('ffta.battle.laws', R, t.work('laws', 'read', 'x')[:-2])
t.check('all table checks pass', code == 0 and '[FAIL' not in out, out[-600:])

DUMP = t.work('laws', 'dump', 'x')[:-2]
code, out = t.tool('ffta.battle.laws', R, 'dump', DUMP)
t.check('dump writes %d sheets' % len(laws.FILES), code == 0 and all(
    os.path.exists(os.path.join(DUMP, n + '.tsv')) for n in laws.FILES), out)

null = t.work('laws', 'null.gba')
code, out = apply(DUMP, null)
t.check('unedited dump applies byte-identically',
        code == 0 and open(null, 'rb').read() == rom, out)

# one edit per sheet: exactly the named byte changes
LAW1 = laws.LAWS - laws.B + laws.STRIDE
cases = [
    ('law_table', setcol(0, rank=3), LAW1),
    ('law_cards', setcol(0, rank=9), laws.EXTRA_CARDS - laws.B),
    ('law_sets', setcol(0, day1=1), laws.SETS - laws.B),
    ('law_stock', setcol(0, c45=5), laws.STOCK - laws.B + 45),
    ('law_fines', setcol(0, stat_divisor=99), laws.STAT_DIVISORS - laws.B),
    ('law_status', setcol(0, status=1), laws.STATUS_LIST - laws.B),
    ('law_judges', setcol(0, judge=3),
     laws.ENC - laws.B + laws.ENC_STRIDE + laws.ENC_JUDGE),
]
for name, fn, at in cases:
    image = t.work('laws', name + '.gba')
    code, out = apply(edit(name, {name: fn}), image)
    got = t.diff_offsets(rom, open(image, 'rb').read()) if not code else None
    t.check('%s edit changes only its byte' % name, got == [at],
            out.strip() if code else got)


def refused(label, sheets):
    image = t.work('laws', 'refused.gba')
    code, out = apply(edit('refused', sheets), image)
    t.check('refuses ' + label, code != 0 and not os.path.exists(image)
            and 'Traceback' not in out, out[-400:])


refused('an out-of-range value', {'law_table': setcol(0, rank=8)})
refused('a duplicate row', {'law_judges': lambda r: r + [dict(r[0])]})
refused('different lists for the two tiers that share one',
        {'law_fines': setcol(0, items='1 1 1 1 1 1')})
refused('an empty card stock range',
        {'law_stock': setcol(0, **{'c%d' % c: 0 for c in range(20)})})

same = t.work('laws', 'same.gba')
shutil.copy(R, same)
code, out = t.tool('ffta.battle.laws', same, 'apply', DUMP, same)
t.check('refuses to overwrite the source ROM', code != 0, out)

if '--boot' in sys.argv:
    # Every day of every set forbids law 1, then open the Law list (L) on the
    # world map of a new game.  The unedited image must draw the same frame.
    def all_one(rows):
        for row in rows:
            row.update({k: '1' for k in row if k.startswith('day')})
    image = t.work('laws', 'allone.gba')
    apply(edit('allone', {'law_sets': all_one}), image)
    shots = t.screens({'laws_orig': R, 'laws_null': null, 'laws_edit': image},
                      [(7600, t.KEY_L)], 8200, t.new_game_save())
    t.check('boot: unedited apply draws the original Law list',
            shots['laws_null'][0] == shots['laws_orig'][0])
    t.check('boot: editing law_sets changes the Law list on screen',
            shots['laws_edit'][0] != shots['laws_orig'][0],
            'same frame %s' % shots['laws_edit'][0])

t.finish()
