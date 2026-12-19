#!/usr/bin/env python3
"""Records added to the game's tables: jobs and items.

    python tests/records_test.py jobs|items [--boot]

--boot puts a unit of new job 116 into a new battle.  As a plain copy of the
Goblin's job it must look exactly like a Goblin; with another sprite it must
not; and the battle is won by defeating it.  Winning a battle that rewards new
item 1000 and a mission item puts both where they belong.
"""
import io
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

import testlib as t

import newbattle_test as nb
import worldmap_data_boot as wm
from ffta import campaign, savefile
from ffta.core.arcfmt import A7Archive
from ffta.core.build import B, RomBuilder
from ffta.gamedata import learn, newitems, stats
from ffta.gamedata.items import ITEM, ITEM_COUNT, ITEM_STRIDE
from ffta.gamedata.jobs import COUNT, JOB, STRIDE

GOBLIN_JOB, MOOGLE_JOB, TARGET = 44, 38, 40
STILL = 17300                           # the battle's first turn is up


def sheet(name, table, *lines):
    """A stats folder holding one table with these rows."""
    d = os.path.dirname(t.work('records', name, 'x'))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    with open(os.path.join(d, table + '.tsv'), 'w', encoding='utf-8',
              newline='') as f:
        f.writelines('\t'.join(map(str, line)) + '\n' for line in lines)
    return d


def applied(rom, d):
    b = RomBuilder(rom)
    stats.apply(b, d)
    return b


def refused(rom, table, *lines):
    try:
        applied(rom, sheet('refused_' + table, table, *lines))
    except SystemExit:
        return True
    return False


def static(rom):
    moogle = stats.rows(rom, 'jobs')[MOOGLE_JOB]['sprite']
    b = applied(rom, sheet('one', 'jobs', ['id', 'copy', 'sprite'],
                           [COUNT, GOBLIN_JOB, moogle]))
    out = b.result()
    at = int.from_bytes(out[stats.JOB_LITERALS[0] - B:][:4], 'little')
    t.check('a new job moves the table and every pointer to it',
            at != JOB and all(out[a - B:a - B + 4] == at.to_bytes(4, 'little')
                              for a in stats.JOB_LITERALS))
    new = out[at - B:]
    t.check('the old jobs are carried over',
            new[:COUNT * STRIDE] == rom[JOB - B:][:COUNT * STRIDE])
    want = bytearray(rom[JOB - B + GOBLIN_JOB * STRIDE:][:STRIDE])
    want[7:9] = moogle.to_bytes(2, 'little')
    t.check('the new one is its source with the cells given',
            new[COUNT * STRIDE:][:STRIDE] == want)
    t.check('the job search reaches it', out[stats.JOB_LIMIT - B] == COUNT)
    b = applied(rom, sheet('blank', 'jobs', ['id', 'copy', 'name_id'],
                           [GOBLIN_JOB, '', '']))
    t.check('empty copy and name cells on an old row change nothing',
            b.result() == rom)
    t.check('a gap in the new job ids is refused', refused(
        rom, 'jobs', ['id', 'copy'], [COUNT + 1, 1]))
    t.check('a new job without a source is refused', refused(
        rom, 'jobs', ['id', 'copy'], [COUNT, '']))
    t.check('a special unit cannot name a job that is not there', refused(
        rom, 'specials', ['id', 'job'], [15, COUNT]))


SWORD = 5                               # the item the new one copies
NAME = 753                              # first name past the 'units' table
TROPHY = 376 + 40                       # a mission item, by its code


def items_static(rom):
    d = sheet('item', 'items', ['id', 'copy', 'buy_price', 'name_id'],
              [newitems.FIRST, SWORD, 1234, NAME])
    b = applied(rom, d)
    out = b.result()
    at = int.from_bytes(out[0x08039F60 - B:][:4], 'little')
    table = out[at - B:]
    t.check('a new item moves the table and keeps the old records',
            at != ITEM
            and table[:ITEM_COUNT * ITEM_STRIDE]
            == rom[ITEM - B:][:ITEM_COUNT * ITEM_STRIDE])
    t.check('item 376 is the new one, the rest of the block is empty',
            table[ITEM_COUNT * ITEM_STRIDE:][:2] == NAME.to_bytes(2, 'little')
            and not any(table[(ITEM_COUNT + 1) * ITEM_STRIDE:]
                        [:(newitems.BLOCK - 1) * ITEM_STRIDE]))
    icons = A7Archive(out, int.from_bytes(
        out[newitems.ICON_LITERAL - B:][:4], 'little'))
    was = A7Archive(rom, newitems.ICONS)
    t.check('the new item has its source\'s icon and no other icon changes',
            icons.decode(376) == was.decode(SWORD)
            and all(icons.decode(i) == was.decode(i)
                    for i in range(was.count) if i != 376))
    t.check('mission items move up past the new ids',
            newitems.game_id(376, 1) == 376 + newitems.BLOCK
            and newitems.game_id(newitems.FIRST + 4, 5) == 381
            and newitems.game_id(newitems.FIRST, 1) == 376
            and newitems.game_id(0x8005, 1) == 0x8005
            and newitems.game_id(376, 0) == 376)
    full = applied(rom, sheet('full', 'items', ['id', 'copy'], *[
        [newitems.FIRST + k, SWORD] for k in range(len(newitems.IDS))]))
    t.check('every free id can be taken', full.new_items == len(newitems.IDS))
    t.check('one more is refused', refused(rom, 'items', ['id', 'copy'], *[
        [newitems.FIRST + k, SWORD] for k in range(len(newitems.IDS) + 1)]))
    built = campaign.build(rom, {'stats': sheet(
        'none', 'items', ['id', 'buy_price'], [SWORD, stats.rows(
            rom, 'items')[SWORD]['buy_price']])}, '.')[0]
    t.check('a build with nothing new is the game itself',
            built.result() == rom)
    t.check('a gap in the new item ids is refused', refused(
        rom, 'items', ['id', 'copy'], [newitems.FIRST + 1, SWORD]))
    t.check('a new item without a source is refused', refused(
        rom, 'items', ['id', 'copy'], [newitems.FIRST, '']))


def items_boot(rom):
    game, sav = party('items')

    def image(name, rewards, extra):
        one = dict(nb.SPEC['battles'][0])
        one['mission'] = dict(one['mission'], reward_item1=rewards[0],
                              reward_item2=rewards[1])
        inputs = dict({'new_battles': {'battles': [one]}}, **extra)
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(campaign.build(rom, inputs, game.out)[0].result())
        return path

    added = {'stats': sheet('boot_item', 'items', ['id', 'copy', 'name_id'],
                            [newitems.FIRST, SWORD, NAME]),
             'names': sheet('boot_name', 'units', ['id', 'text'],
                            [NAME, 'Testblade'])}
    images = [image('reward_old', (TROPHY, SWORD), {}),
              image('reward_new', (TROPHY, newitems.FIRST), added)]
    frames = list(range(21400, 23401, 400))
    presses = nb.keys()
    with ThreadPoolExecutor(4) as pool:
        rams = [pool.submit(game.peek, 'bag%d' % i, p, sav, presses, 24000)
                for i, p in enumerate(images)]
        shots = [pool.submit(game.frames, 'reward%d' % i, p, sav, presses,
                             frames) for i, p in enumerate(images)]
        old, new = [j.result() for j in rams]
        shots = [j.result() for j in shots]

    def panel(shot, y, right=232):      # a reward line of the results window
        return Image.open(io.BytesIO(shot)).crop((108, y, right, y + 16))

    last = 22200
    t.check('the mission item is shown as before',
            panel(shots[0][last], 89) == panel(shots[1][last], 89))
    t.check('the new item is shown with the icon of the one it copies',
            panel(shots[0][last], 104, 122) == panel(shots[1][last], 104, 122))

    def bag(ram):
        start, n = savefile.ITEMS, savefile.ITEM_SLOTS
        return {int.from_bytes(ram[start + 4 * i:][:2], 'little'):
                ram[start + 4 * i + 2] for i in range(n)}

    have_old, have_new = bag(old), bag(new)
    t.check('the new item is received',
            have_new.get(376) == 1 and 376 not in have_old,
            sorted(set(have_new) ^ set(have_old)))
    end = savefile.ITEMS + 4 * savefile.ITEM_SLOTS
    diff = [o for o in range(min(len(old), len(new))) if old[o] != new[o]]
    stray = [o for o in diff                  # 0..15: the save's checksum
             if o >= 16 and not savefile.ITEMS <= o < end]
    t.check('the mission item is stored as in the game without new items',
            not stray, ['0x%X' % o for o in stray[:12]])


def worn(rom):
    """A new item in a unit's hand fights like a shipped one with its stats."""
    game, _ = party('worn')
    base = wm.world_save(open(t.new_game_save(), 'rb').read())

    def holding(item):
        sav = base
        for i in range(6):
            sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + 0x2A,
                          item.to_bytes(2, 'little'))
        return sav

    def image(name, rows):
        path = game.path(name + '.gba')
        inputs = {'new_battles': {'battles': [nb.SPEC['battles'][0]]},
                  'stats': sheet(name, 'items', *rows)}
        with open(path, 'wb') as f:
            f.write(campaign.build(rom, inputs, game.out)[0].result())
        return path

    cases = {
        'shipped': (SWORD, [['id', 'attack'], [SWORD, 120]]),
        'new': (376, [['id', 'copy', 'attack'], [newitems.FIRST, SWORD, 120]]),
        'weak': (376, [['id', 'copy', 'attack'], [newitems.FIRST, SWORD, 1]]),
    }
    presses = [k for k in nb.keys() if k[0] <= 20100]
    marks = [20050, 20400, 20800]
    with ThreadPoolExecutor(3) as pool:
        shots = {n: pool.submit(game.frames, n, image(n, rows), holding(item),
                                presses, marks)
                 for n, (item, rows) in cases.items()}
        shots = {n: j.result() for n, j in shots.items()}
    t.check('a new item worn fights as the shipped one with its stats',
            shots['new'] == shots['shipped'],
            'build/test/records/worn/new_20050.png')
    t.check('its own stats are read', shots['new'] != shots['weak'])


ARCHER, AIM = 4, 54           # the save's Viera and the entry its bow teaches
FIRE, THUNDER_ENTRY, NEW = 23, 69, stats.ABILITY_COUNT


def abilities_static(rom):
    base = stats.ABILITY - stats.B
    size = stats.ABILITY_COUNT * stats.ABILITY_STRIDE
    literals = [stats.B + i for i in range(0, len(rom), 4)
                if rom[i:i + 4] == stats.ABILITY.to_bytes(4, 'little')]
    t.check('every pointer to the ability table is known',
            literals == stats.ABILITY_LITERALS)
    b = applied(rom, sheet('ability', 'abilities', ['id', 'copy', 'power'],
                           [NEW, FIRE, 200]))
    at = b.u32(stats.ABILITY_LITERALS[0]) - stats.B
    t.check('the table moves with every pointer to it',
            at != base and all(b.u32(a) == at + stats.B
                               for a in stats.ABILITY_LITERALS))
    record = bytearray(rom[base + FIRE * stats.ABILITY_STRIDE:]
                       [:stats.ABILITY_STRIDE])
    record[0x0B] = 200
    t.check('the new ability is the copied one with the edit',
            bytes(b.buf[at:at + size + stats.ABILITY_STRIDE])
            == rom[base:base + size] + bytes(record))
    t.check('a gap in the new ability ids is refused',
            refused(rom, 'abilities', ['id', 'copy'], [NEW + 1, FIRE]))
    t.check('a new ability without a source is refused',
            refused(rom, 'abilities', ['id', 'power'], [NEW, 5]))


def abilities_boot(rom):
    """A learn-list entry that names a new ability casts it."""
    game, _ = party('cast')
    sav = wm.world_save(open(t.new_game_save(), 'rb').read())
    learned = learn._row(rom, learn._lists(rom)[ARCHER][0], AIM)
    other = learn._row(rom, learn._lists(rom)[5][0], THUNDER_ENTRY)
    learned.update(name_id=other['name_id'], text_id=other['text_id'])

    def image(name, ref, power=None):
        folder = sheet(name, 'learn', ('race', 'entry') + learn.FIELDS,
                       [ARCHER, AIM] + [dict(learned, ref=ref)[k]
                                        for k in learn.FIELDS])
        inputs = {'new_battles': {'battles': [nb.SPEC['battles'][0]]},
                  'learn': os.path.join(folder, 'learn.tsv')}
        if power is not None:
            inputs['stats'] = sheet(name + '_stats', 'abilities',
                                    ['id', 'copy', 'power'],
                                    [NEW, FIRE, power])
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(campaign.build(rom, inputs, game.out)[0].result())
        return path

    a, down, left = wm.A, wm.DOWN, wm.LEFT
    presses = [k for k in nb.keys() if k[0] <= 18800]
    presses += [(19000, down), (19100, a), (19500, a), (19900, left),
                (20100, a)]
    marks = [19400, 20450]
    cases = {'shipped': (FIRE, None), 'new': (NEW, rom[
        stats.ABILITY - stats.B + FIRE * stats.ABILITY_STRIDE + 0x0B]),
        'strong': (NEW, 200)}
    with ThreadPoolExecutor(3) as pool:
        shots = {n: pool.submit(game.frames, n, image(n, *c), sav, presses,
                                marks) for n, c in cases.items()}
        shots = {n: j.result() for n, j in shots.items()}
    t.check('a new ability casts as the one it copies',
            shots['new'] == shots['shipped'],
            'build/test/records/cast/new_20450.png')
    t.check('its own power is read', shots['new'][20450]
            != shots['strong'][20450])


def party(part):
    """An emulator and a world-map save whose party one-shots."""
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('records', part, 'x')))
    sav = wm.world_save(open(t.new_game_save(), 'rb').read())
    for i in range(6):
        for off in (0x18, 0x1A, 0x20, 0x22, 0x26):     # a party that one-shots
            sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + off,
                          nb.ATTACK.to_bytes(2, 'little'))
    return game, sav


def boot(rom):
    moogle = stats.rows(rom, 'jobs')[MOOGLE_JOB]['sprite']
    game, sav = party('boot')

    def image(name, job, d, target=None):
        # a special unit wears its own record's sprite, so only the one that
        # has to be named as the goal is one
        one = dict(nb.SPEC['battles'][0])
        first = dict(nb.GOBLIN, job=job)
        if target:
            first['id'], one['defeat'] = target, target
        one['encounter'] = dict(one['encounter'], units=[
            first, dict(nb.GOBLIN, x=3, y=3)])
        inputs = {'new_battles': {'battles': [one]}}
        if d:
            inputs['stats'] = d
        built = campaign.build(rom, inputs, d or game.out)[0]
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(built.result())
        return path

    cols = ['id', 'copy', 'sprite']
    plain = sheet('plain', 'jobs', cols, [COUNT, GOBLIN_JOB, ''])
    other = sheet('other', 'jobs', cols, [COUNT, GOBLIN_JOB, moogle])
    images = {n: image(n, job, d) for n, job, d in (
        ('goblin', GOBLIN_JOB, None), ('copy', COUNT, plain),
        ('moogle', COUNT, other))}
    target = image('fought', COUNT, other, TARGET)
    presses = [k for k in nb.keys() if k[0] <= STILL]

    with ThreadPoolExecutor(3) as pool:
        shots = {n: pool.submit(game.frames, n, p, sav, presses, [STILL])
                 for n, p in images.items()}
        fought = pool.submit(game.peek, 'fought', target, sav,
                             nb.keys(), 24000)
        shots = {n: j.result()[STILL] for n, j in shots.items()}
        ram = fought.result()
    t.check('a plain copy of the job looks like the job',
            shots['copy'] == shots['goblin'])
    t.check('the new job is drawn with its own sprite',
            shots['moogle'] != shots['goblin'],
            'build/test/records/boot/moogle_%d.png' % STILL)
    flag = savefile.MISSION_DONE_FLAG + nb.FIRST
    t.check('a unit of the new job can be defeated to win', ram is not None
            and ram[savefile.FLAGS + flag // 8] >> (flag % 8) & 1 == 1)


def main():
    rom = t.rom()
    part = sys.argv[1]                  # 'jobs', 'items' or 'abilities'
    {'jobs': static, 'items': items_static,
     'abilities': abilities_static}[part](rom)
    if '--boot' in sys.argv:
        if part == 'jobs':
            boot(rom)
        elif part == 'abilities':
            abilities_boot(rom)
        else:
            items_boot(rom)
            worn(rom)
    t.finish()


if __name__ == '__main__':
    main()
