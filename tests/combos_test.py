#!/usr/bin/env python3
"""Combos and thrown items (stats.py): the sheets round-trip, an edit changes
only its bytes, and what the game cannot take is refused.

    python tests/combos_test.py
"""
import csv
import os
import shutil
import sys

import testlib as t
from ffta.core.build import B, RomBuilder
from ffta.gamedata import newitems, stats

rom = t.rom()
TABLES = ('combos', 'thrown_items')


def folder():
    d = os.path.dirname(t.work('combos', 'dump', 'x'))
    shutil.rmtree(d, ignore_errors=True)
    stats.dump(rom, d)
    for name in os.listdir(d):
        if name[:-4] not in TABLES:
            os.remove(os.path.join(d, name))
    return d


def change(d, table, ident, **values):
    path = os.path.join(d, table + '.tsv')
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    rows[ident].update(values)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter='\t',
                           lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def applied(d):
    b = RomBuilder(rom)
    stats.apply(b, d)
    newitems.finish(b)
    return bytes(b.buf)


def refusal(table, ident, column, value):
    d = folder()
    change(d, table, ident, **{column: value})
    try:
        applied(d)
    except SystemExit as e:
        return 'line %d: %s' % (ident + 2, column) in str(e)
    return False


def main():
    t.check('unedited sheets apply byte-identically', applied(folder()) == rom)
    combo = stats.COMBO - B + 2 * stats.COMBO_STRIDE     # row 2
    thrown = stats.THROWN - B + 2 * (stats.THROWN_ITEMS + 2)     # row 1, item 3
    for table, row, column, value, at in (
            ('combos', 2, 'power', 4, {combo + 1}),
            ('combos', 2, 'range', 9, {combo + 1, combo + 2}),
            ('combos', 2, 'byte2_high', 9, {combo + 2}),
            ('combos', 2, 'accuracy', 55, {combo + 3}),
            ('thrown_items', 1, 'item3', 300, {thrown, thrown + 1})):
        d = folder()
        change(d, table, row, **{column: value})
        image = applied(d)
        got = stats.rows(image, table)[row]
        others = {k: v for k, v in stats.rows(rom, table)[row].items()
                  if k != column}
        stray = set(t.diff_offsets(rom, image)) - at
        t.check('%s %s: only its bytes change' % (table, column),
                got[column] == value and not stray
                and all(got[k] == v for k, v in others.items()),
                [got, [hex(o) for o in stray]])
    for table, column, value in (
            ('combos', 'power', 5), ('combos', 'range', 32),
            ('combos', 'byte2_high', 64), ('combos', 'accuracy', 101),
            ('thrown_items', 'item3', 0),
            ('thrown_items', 'item3', stats.ITEM_COUNT),
            ('thrown_items', 'item3', newitems.FIRST)):
        t.check('%s %s %d is refused' % (table, column, value),
                refusal(table, 1, column, value))

    # an added item is named by its file id and stored as the game's
    d = folder()
    stats.dump(rom, d)
    for name in os.listdir(d):
        if name[:-4] not in TABLES + ('items',):
            os.remove(os.path.join(d, name))
    with open(os.path.join(d, 'items.tsv'), encoding='utf-8', newline='') as f:
        r = csv.DictReader(f, delimiter='\t')
        cols, rows = r.fieldnames + ['copy'], list(r)
    rows.append(dict(rows[5], id=newitems.FIRST, copy=5))
    with open(os.path.join(d, 'items.tsv'), 'w', encoding='utf-8',
              newline='') as f:
        w = csv.DictWriter(f, cols, delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    change(d, 'thrown_items', 1, item3=newitems.FIRST)
    image = applied(d)
    t.check('a thrown list may name an added item',
            int.from_bytes(image[thrown:thrown + 2], 'little') == newitems.IDS[0]
            and stats.rows(image, 'thrown_items')[1]['item3'] == newitems.FIRST)
    return t.finish()


if __name__ == '__main__':
    sys.exit(main())
