#!/usr/bin/env python3
"""Reading the stats tables of a modded ROM (ffta/gamedata/index.py).

A build with a changed cell and a new job, ability, item and special unit is
patched to BPS, applied again, dumped, and the dump applied to the shipped ROM:
every record must come out as in the modded image.
"""
import os

import testlib as t

from ffta.core import patch
from ffta.core.build import B, RomBuilder
from ffta.gamedata import index, stats

SWORD_ROW = 1


def records(rom, table):
    """The raw bytes of every record, wherever the image keeps the table."""
    _, stride = stats.TABLES[table][:2]
    base = index.address(rom, table) - B
    count = index.counts(rom)[0].get(table, stats.TABLES[table][2])
    ids = list(range(count))
    if table == 'items':
        ids += index.new_items(rom)
    return [rom[base + i * stride:][:stride] for i in ids]


def modded(rom):
    b = RomBuilder(rom)
    stats.edit(b, 'items', SWORD_ROW, buy_price=1234)
    job, = stats.add_jobs(b, [(44, {'move': 7})])
    ability, = stats.add_abilities(b, [(5, {'power': 77})])
    stats.add_items(b, [(SWORD_ROW, {'attack': 99})])
    special = {f[0]: 0 for f in stats.SPECIAL_FIELDS}
    special.update(name_id=4, job=job, start_job=job, sprite=3)
    stats.add_specials(b, [special])
    stats.edit(b, 'missions', 1, reward_item1=1000)
    stats.newitems.finish(b)
    return b.result()


def main():
    rom = t.rom()
    shipped = {n: (s[0], s[1], s[2]) for n, s in stats.TABLES.items()}
    for name, (base, _, _) in shipped.items():
        t.check('%s: found in the shipped ROM' % name,
                index.address(rom, name) == base)
    t.check('the shipped ROM has no problem to report',
            not index.check(rom, rom, shipped)
            and not index.counts(rom)[1] and not index.new_items(rom))

    out = modded(rom)
    out = patch.apply_bps(rom, patch.make_bps(rom, out))
    problems = index.check(out, rom, shipped)
    t.check('every pointer of the modded image agrees', not problems,
            problems[:3])
    counts, doubt = index.counts(out)
    t.check('the counts are read', not doubt and counts == {
        'jobs': 117, 'abilities': 348, 'items': 376, 'specials': 96},
        (counts, doubt))

    d = t.work('index', 'stats')
    stats.dump(out, d)
    item, = [r for r in stats.rows(out, 'items') if r['id'] == 1000]
    t.check('the new item is read', item['attack'] == 99)
    t.check('its mission reward is named as the files name it',
            stats.rows(out, 'missions')[1]['reward_item1'] == 1000)

    b = RomBuilder(rom)
    stats.apply(b, d)
    stats.newitems.finish(b)
    again = b.result()
    for table in stats.TABLES:
        was, now = records(out, table), records(again, table)
        differ = [i for i, (x, y) in enumerate(zip(was, now)) if x != y]
        t.check('%s: rebuilt from the dump, every record the same' % table,
                len(was) == len(now) and not differ,
                (len(was), len(now), differ[:5]))
    t.finish()


if __name__ == '__main__':
    main()
