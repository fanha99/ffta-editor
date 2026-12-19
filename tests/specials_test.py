#!/usr/bin/env python3
"""The special-unit table of stats.py: edited, and grown past its last record.

    python tests/specials_test.py [--boot]

--boot adds unit 95 to the opening scene twice, with two sprite sets: the two
screens must differ, so the game read the new record from the moved table.
It also makes unit 95, a copy of record 40, the target of a new battle: the
mission is done once that unit falls.
"""
import csv
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

import bootjobs
import newbattle_test as nb
import worldmap_data_boot as wm
from ffta import campaign, savefile
from ffta.scene import scriptasm
from ffta.gamedata import specials
from ffta.gamedata import stats
from ffta.core.build import B, RomBuilder

NEW = specials.END
MOOGLE, KID = 38, 44


def folder(rom, name='dump'):
    """A fresh dump holding only the specials sheet."""
    d = os.path.dirname(t.work('specials', name, 'x'))
    shutil.rmtree(d, ignore_errors=True)
    stats.dump(rom, d)
    for name in os.listdir(d):
        if name != 'specials.tsv':
            os.remove(os.path.join(d, name))
    return d


def rows(d):
    with open(os.path.join(d, 'specials.tsv'), encoding='utf-8',
              newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def save(d, data):
    with open(os.path.join(d, 'specials.tsv'), 'w', encoding='utf-8',
              newline='') as f:
        w = csv.DictWriter(f, list(data[0]), delimiter='\t',
                           lineterminator='\n')
        w.writeheader()
        w.writerows(data)


def applied(rom, d):
    b = RomBuilder(rom)
    stats.apply(b, d)
    return b.result()


def refused(rom, data):
    d = folder(rom)
    save(d, data)
    try:
        applied(rom, d)
    except SystemExit:
        return True
    return False


def with_new(rom, **values):
    """A builder where unit 95 is a copy of unit 15 with `values` changed."""
    d = folder(rom)
    data = rows(d)
    row = dict(next(r for r in data if r['id'] == '15'), id=NEW, **values)
    save(d, data + [row])
    b = RomBuilder(rom)
    stats.apply(b, d)
    return b


def boot(rom):
    doc = scriptasm.dump_archive(rom)
    head, rest = doc.split('[script 1:0 ', 1)
    at = rest.index('load_units') + len('load_units')
    at = rest.index('\n', at) + 1
    script = (head + '[script 1:0 ' + rest[:at]
              + 'place %d 6/4 0 0/2 0\n' % NEW + rest[at:])
    images = {}
    for name, sprite in (('kid', KID), ('moogle', MOOGLE)):
        b = with_new(rom, sprite=str(sprite))
        scriptasm.apply(rom, script, builder=b)
        images[name] = b.result()
    keys = t.work('specials', 'keys')
    with open(keys, 'w', newline='\n') as f:
        f.write('gba-input v1\n')
        for at, mask in ((1500, t.KEY_START), (1900, t.KEY_START),
                         (2200, t.KEY_A)):
            f.write('%d %03x\n%d 3ff\n' % (at, mask, at + 6))
    sav = bootjobs.erased_save('specials')
    seen = bootjobs.run('specials', images,
                        {n: (n, keys, 3600, sav) for n in images})
    t.check('a unit added past the table is drawn from its own record',
            seen['kid'] != seen['moogle'], 'build/test/specials/moogle.png')


def boot_battle(rom):
    """Unit 95 fights: defeating it wins; with no such goal it does not."""
    d = folder(rom, 'battledump')
    data = rows(d)
    save(d, data + [dict(next(r for r in data if r['id'] == '40'), id=NEW)])
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('specials', 'battle', 'x')))
    sav = wm.world_save(open(t.new_game_save(), 'rb').read())
    for i in range(6):
        for off in (0x18, 0x1A, 0x20, 0x22, 0x26):     # a party that one-shots
            sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + off,
                          nb.ATTACK.to_bytes(2, 'little'))

    def done(case):
        name, ending = case
        one = dict(nb.SPEC['battles'][0], **ending)
        one['encounter'] = dict(one['encounter'], units=[
            dict(nb.GOBLIN, id=NEW), dict(nb.GOBLIN, x=3, y=3)])
        built = campaign.build(
            rom, {'stats': d, 'new_battles': {'battles': [one]}}, d)[0]
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(built.result())
        ram = game.peek(name, path, sav, nb.keys(), 24000)
        flag = savefile.MISSION_DONE_FLAG + nb.FIRST
        return None if ram is None else (
            ram[savefile.FLAGS + flag // 8] >> (flag % 8) & 1)

    with ThreadPoolExecutor(2) as pool:
        won, control = pool.map(done, (('defeat', {'defeat': NEW}),
                                       ('control', {})))
    t.check('a battle is won by defeating the new unit', won == 1)
    t.check('and is not when that is not its goal', control == 0)


def main():
    rom = t.rom()
    d = folder(rom)
    t.check('an unedited sheet changes nothing', applied(rom, d) == rom)
    data = rows(d)
    data[0]['portrait'] = '57'
    save(d, data)
    out = applied(rom, d)
    t.check('one cell is one byte', t.diff_offsets(rom, out)
            == [specials.TABLE - B + 2 * specials.REC + 0x0B])

    out = with_new(rom, sprite=str(MOOGLE)).result()
    base = specials.table_base(out)
    got = specials.read_specials(out, base)
    old = specials.read_specials(rom)
    t.check('a new row moves the table and every pointer to it',
            base != specials.TABLE and all(
                int.from_bytes(out[a - B:a - B + 4], 'little') == base
                for a in specials.LITERALS))
    b = base - B
    t.check('the old records are carried over',
            got == old and out[b:b + NEW * specials.REC]
            == rom[specials.TABLE - B:][:NEW * specials.REC])
    rec = specials.unpack(out[b + NEW * specials.REC:][:specials.REC])
    t.check('the new record is the row', rec == dict(old[15], sprite=MOOGLE))

    fresh = rows(folder(rom))
    row = dict(fresh[13], id=NEW)
    t.check('a gap in the new ids is refused',
            refused(rom, fresh + [dict(row, id=NEW + 1)]))
    t.check('a new row without every column is refused',
            refused(rom, [{'id': NEW, 'sprite': '38'}]))
    t.check('an id past 127 is refused', refused(
        rom, fresh + [dict(row, id=i) for i in range(NEW, 129)]))
    t.check('record 0 is refused', refused(rom, [dict(row, id=0)]))
    t.check('a portrait that does not exist is refused',
            refused(rom, [dict(fresh[0], portrait='103')]))

    if '--boot' in sys.argv:
        with ThreadPoolExecutor(2) as pool:
            for job in [pool.submit(f, rom) for f in (boot, boot_battle)]:
                job.result()
    t.finish()


if __name__ == '__main__':
    main()
