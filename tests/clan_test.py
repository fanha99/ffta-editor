#!/usr/bin/env python3
"""The recruit and clan tables of stats.py: dumped, edited, applied.

    python tests/clan_test.py [--boot]

--boot sets the shop discount of every clan level to 50% and looks at the shop
in Cyril.  Recruit pools and clan skill gifts are not booted.
"""
import argparse
import csv
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

import newbattle_test as nb
from ffta import savefile
from ffta.core import files
from ffta.battle import newbattle
from ffta.core import mgba
from ffta.gamedata import clanrules, stats
from ffta.gamedata.missions import MISSION, STRIDE
from ffta.scene import clan as clans, preview, romdata, scriptasm
import worldmap_data_boot as wm
from ffta.core.build import B, RomBuilder

rom = t.rom()
TABLES = ('recruits', 'clan_levels', 'clan_gifts', 'story_recruits',
          'named_recruits')


def folder():
    d = os.path.dirname(t.work('clan', 'dump', 'x'))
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
    for row in rows:
        if ident is None or int(row['id']) == ident:
            row.update(values)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter='\t',
                           lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def applied(d):
    b = RomBuilder(rom)
    stats.apply(b, d)
    return b.result()


def refused(table, ident, **values):
    d = folder()
    change(d, table, ident, **values)
    try:
        applied(d)
    except SystemExit:
        return True
    return False


def static():
    t.check('unedited dumps apply byte-identically', applied(folder()) == rom)

    # row 3 starts the pool of 11: weights 4, 4, ... adding up to 50
    d = folder()
    change(d, 'recruits', 3, weight=24)
    change(d, 'clan_levels', 1, discount=30)
    change(d, 'clan_gifts', 0, item=1, count=5, need_magic=7)
    image = applied(d)
    rows = {n: stats.rows(image, n) for n in TABLES[:3]}
    t.check('edited cells read back',
            rows['recruits'][3]['weight'] == 24
            and rows['clan_levels'][1]['discount'] == 30
            and (rows['clan_gifts'][0]['item'], rows['clan_gifts'][0]['count'],
                 rows['clan_gifts'][0]['need_magic']) == (1, 5, 7))
    a = stats.RECRUIT - B
    left = [image[a + 12 * i + 8] for i in range(3, 15)]
    was = [rom[a + 12 * i + 8] for i in range(3, 15)]
    t.check('the running totals and the no-one weight follow',
            left == [was[0]] + [v - 20 for v in was[1:]]
            and image[a + 12 * 14] == left[-1], left)
    allowed = {a + 12 * i + 8 for i in range(3, 15)} | {a + 12 * 3,
                                                        a + 12 * 14}
    allowed |= {stats.CLAN_LEVEL - B + 10 + 8}
    allowed |= {stats.CLAN_GIFT - B + k for k in range(1, 12)}
    stray = [o for o in t.diff_offsets(rom, image) if o not in allowed]
    t.check('nothing else changes', not stray, [hex(o) for o in stray[:5]])

    t.check('a pool over 100 is refused', refused('recruits', 3, weight=60))
    t.check('editing a pool end is refused', refused('recruits', 14, weight=1))
    t.check('changing a type is refused', refused('recruits', 3, type=0))
    t.check('a skill level past 99 is refused',
            refused('clan_gifts', 0, need_track=100))


def record_edits():
    """savefile.py's unit edits against the game's rules, on made-up bytes."""
    assets = t.exported(rom, 'clan', 'sheets')
    data = bytearray(savefile.SLOT_SIZE[0])
    at = savefile.UNIT
    data[at + 4], data[at + 6], data[at + 7] = 1, 1, 2     # a human soldier
    data[savefile.ITEMS:savefile.ITEMS + 4] = bytes([1, 0, 1, 0])

    def edit(unit=(), ability=()):
        args = argparse.Namespace(unit=list(unit), ability=list(ability),
                                  data=assets)
        try:
            savefile.edit_unit(data, args)
        except SystemExit as e:
            return str(e)

    rules = clans.tables(romdata.RomData(t.rom()))

    def told():
        return clans.read_record(data[at:at + savefile.UNIT_STRIDE], rules)

    edit(['0.item1=1'])
    t.check('equipping teaches and counts the item',
            told()['abilities'] == {1: clans.TAUGHT}
            and data[savefile.ITEMS + 3] == 1)
    edit(['0.item1=0'])
    t.check('taking it off forgets what is not mastered',
            not told()['abilities'] and data[savefile.ITEMS + 3] == 0)
    edit(ability=['0.1=mastered'])
    edit(['0.item1=1'])
    edit(['0.item1=0'])
    t.check('a mastered ability stays', told()['abilities'][1] & clans.TAUGHT)
    for name, spec in (
            ('a level past 50', ['0.level=51']),
            ('999 is the top of a stat', ['0.hp=1000']),
            ('an item the bag does not hold', ['0.item2=2']),
            ('a reaction of the wrong type', ['0.reaction=1'])):
        t.check('refused: ' + name, edit(spec) is not None)
    t.check('refused: AP past what the ability needs',
            edit(ability=['0.2=9990']) is not None)


def code_tables():
    """The recruits written as code: one immediate each."""
    found = {r['id']: r for r in stats.code_rows(rom, 'story_recruits')}
    t.check('the five story recruits and their jobs',
            [(r['unit'], r['job']) for r in found.values()]
            == [(10, 84), (9, 83), (4, 28), (12, 35), (94, 115)], found)
    jobs = {r['id']: r for r in stats.rows(rom, 'jobs')}
    other = next(i for i, r in jobs.items()
                 if i != 28 and r['race'] == jobs[28]['race'])
    d = folder()
    change(d, 'story_recruits', 154, job=other)
    change(d, 'named_recruits', 138, name_id=27)
    image = applied(d)
    t.check('an edited job and name read back, two bytes change',
            stats.code_rows(image, 'story_recruits')[2]['job'] == other
            and stats.code_rows(image, 'named_recruits')[0]['name_id'] == 27
            and len(list(t.diff_offsets(rom, image))) == 2,
            list(t.diff_offsets(rom, image)))
    t.check('a job of another race is refused',
            refused('story_recruits', 154, job=2))
    t.check('a name past the table is refused',
            refused('named_recruits', 138, name_id=200))


# A alone once New Game is past (mgba.demo_keys until then), to take the offer
def recruit_ram(path, out):
    core = mgba.Core(mgba.CORE, path)
    for frame in range(1, 6001):
        if frame < 780:
            core.keys = mgba.demo_keys(frame)
        else:
            core.keys = 0x3FE if frame % 40 < 3 else 0x3FF
        core.want = False
        core.lib.retro_run()
    with open(out, 'wb') as f:
        f.write(core.state()[0x21000:0x29000])


def boot_story_recruit():
    """Ritz offered by a scene with an edited job, and taken."""
    d = folder()
    change(d, 'story_recruits', 154, job=33)
    data = romdata.RomData(rom)
    lines = ['set_flag 1408 1', 'set_flag 2 1',
             'set_battle %d' % preview.battle_for(data, 1), 'setmap scene',
             'maptype 1', 'brightness 19 60 100', 'wait 60', 'recruit 4']
    body = scriptasm.loads('\n'.join(lines + ['wait 250'] * 8), data.lens)
    old = preview.setup, preview.script_bytes
    preview.setup = lambda *a: []
    preview.script_bytes = lambda *a: body
    try:
        image = preview.image_of(applied(d), 1)
    finally:
        preview.setup, preview.script_bytes = old
    path, out = t.work('clan', 'recruit.gba'), t.work('clan', 'recruit.ram')
    with open(path, 'wb') as f:
        f.write(image)
    subprocess.run([sys.executable, __file__, '--ram', path, out],
                   check=True, cwd=t.ROOT)
    with open(out, 'rb') as f:
        ram = f.read()
    joined = [(m.slot, m.special, m.job)
              for m in clans.from_ram(data, ram).members if m.special == 4]
    t.check('game: Ritz joins in the first free slot with the edited job',
            joined == [(6, 4, 33)], joined)


# (name, the mission's nine exp_*, the save's nine (level, points), the clan
# level rows edited, story flag 515 set)
EXPERIENCE = [
    ('no level', [20, 0, 30, 99, 100, 50, 200, 5, 9],
     [(1, 10), (1, 0), (1, 50), (1, 0), (1, 99), (99, 40), (99, 0), (98, 10),
      (98, 99)], {}, True),
    ('level', [100, 0, 30, 100, 0, 50, 60, 0, 0],
     [(1, 10), (1, 0), (1, 90), (5, 5), (97, 7), (98, 10), (99, 3), (96, 60),
      (1, 99)], {2: [3, 0, 2, 1, 5, 4, 2, 0]}, True),
    ('to 99', [20, 10, 100, 0, 5, 0, 0, 0, 0],
     [(98, 90), (1, 0), (98, 0), (10, 10), (97, 99)] + [(1, 0)] * 4,
     {99: [1, 0, 0, 2, 0, 0, 0, 0]}, True),
    ('at 99', [100, 10, 100, 0, 5, 0, 0, 0, 0],
     [(99, 37), (1, 95), (98, 0), (10, 10), (99, 12)] + [(1, 0)] * 4, {},
     True),
    ('too early', [100] * 9, [(1, 10)] * 9, {}, False),
]


def boot_experience():
    """A battle won (newbattle_test's), the clan's bytes in the game's memory
    against what `savefile.py set --done` makes of the same save."""
    base = newbattle.build(rom, {'battles': nb.SPEC['battles'][:1]})[0].result()
    with open(t.new_game_save(), 'rb') as f:
        start = wm.world_save(f.read())
    for i in range(6):
        start = wm.poke(start, savefile.UNIT + i * savefile.UNIT_STRIDE + 0x20,
                        nb.ATTACK.to_bytes(2, 'little'))
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('clan', 'exp', 'x')))
    flag = savefile.MISSION_DONE_FLAG + nb.FIRST
    gate = clanrules.value(rom, 'flag_clan_experience')

    def done(d):
        return d[savefile.FLAGS + flag // 8] >> (flag % 8) & 1

    def pairs(d):
        return list(d[savefile.CLAN_LEVEL:savefile.CLAN_LEVEL + 18])

    def play(case):
        name, gains, before, rows, told_story = case
        image = bytearray(base)
        at = MISSION - B + nb.FIRST * STRIDE + 0x2A
        image[at:at + 9] = bytes(gains)
        for level, row in rows.items():
            at = stats.CLAN_LEVEL - B + 10 * level
            image[at:at + 8] = bytes(row)
        sav = wm.poke(start, savefile.CLAN_LEVEL,
                      bytes(v for pair in before for v in pair))
        data = bytearray(savefile.newest(sav)[0].data)
        savefile.set_flag(data, gate, told_story)
        sav = wm.poke(sav, savefile.FLAGS + gate // 8,
                      bytes([data[savefile.FLAGS + gate // 8]]))
        path = game.path(name.replace(' ', '') + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        ram = nb.won(game, name.replace(' ', ''), path, sav, nb.keys(), 24000,
                     nb.FIGHT, done)
        savefile.finish_mission(data, files.of(
            t.exported(bytes(image), 'clan', name.replace(' ', ''))), nb.FIRST)
        return (name, ram is not None and bool(done(ram)),
                ram and pairs(ram), pairs(data))

    with ThreadPoolExecutor(4) as pool:
        for name, won, got, want in pool.map(play, EXPERIENCE):
            t.check('game: clan experience, %s' % name, won and got == want,
                    (won, got, want))


# the Party menu: the sixth unit's equipment, its first item taken off (L),
# then item 163 put there from the weapons; the frame the result is read at
EQUIP_KEYS = ([(7000, wm.START), (7100, wm.A), (7400, wm.A), (7600, wm.A),
               (7800, wm.L), (8000, wm.A), (8200, wm.LEFT), (8400, wm.LEFT)]
              + [(f, wm.DOWN) for f in range(8600, 8900, 50)]
              + [(8900, wm.UP), (8950, wm.UP), (9100, wm.A)])
EQUIP_AT = 9300


def equipped(start, keys):
    """(the unit's record, the bag) of a save edited as the menu would."""
    args = argparse.Namespace(unit=keys, ability=[],
                              data=t.exported(rom, 'clan', 'sheets'))
    data = bytearray(savefile.newest(start)[0].data)
    savefile.edit_unit(data, args)
    return data


def unit_and_bag(data):
    at = savefile.UNIT + 5 * savefile.UNIT_STRIDE
    return (bytes(data[at:at + savefile.UNIT_STRIDE]),
            bytes(data[savefile.ITEMS:savefile.ITEMS
                       + 4 * savefile.ITEM_SLOTS]))


def boot_equip():
    """An item taken off and another put on in the game's Party menu, against
    `savefile.py set --unit 5.item1=...` of the same save."""
    with open(t.new_game_save(), 'rb') as f:
        start = wm.world_save(f.read())
    for slot, item in ((20, 163), (21, 164), (22, 215)):
        start = wm.poke(start, savefile.ITEMS + 4 * slot,
                        bytes([item, 0, 2, 0]))
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('clan', 'equip', 'x')))
    ram = game.peek('equip', t.ROM, start, list(wm.LOAD) + EQUIP_KEYS,
                    EQUIP_AT)
    want = equipped(start, ['5.item1=0', '5.item1=163'])
    t.check('game: the Party menu leaves the record and the bag as '
            'savefile.py does',
            ram is not None and unit_and_bag(ram) == unit_and_bag(want))


DISPATCH = 123                      # a dispatch counted down in days
# clan and skill points it is given, and the AP (/10): enough to master
DISPATCH_GAINS, DISPATCH_AP = (20, 100, 50, 0, 0, 0, 0, 40, 0), 99


def boot_dispatch():
    """Montblanc comes back from a dispatch after a day: the clan's bytes
    against `savefile.finish_mission`, what he masters against `--ability`."""
    image = bytearray(rom)
    at = MISSION - B + DISPATCH * STRIDE
    image[at + 0x2A:at + 0x33] = bytes(DISPATCH_GAINS)
    image[at + 0x34] = DISPATCH_AP
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    unit = savefile.UNIT + savefile.UNIT_STRIDE
    # held: a day left, grade 1; its list node and the head; Montblanc away
    record = ((DISPATCH | 1 << 10).to_bytes(3, 'little')
              + bytes([0xFF, 0, 0, 1, 0]))
    before = [1, 90, 1, 0, 99, 40] + [1, 0] * 6
    flag = clanrules.value(rom, 'flag_clan_experience')
    gate = savefile.FLAGS + flag // 8
    bit = 1 << flag % 8
    for offset, value in (
            (0x21C8, record + bytes(8)),
            (0x25C8, (0x020021C8).to_bytes(4, 'little') + bytes(8)),
            (0x28C8, (0x020025C8).to_bytes(4, 'little')),
            (unit + 0x16, DISPATCH.to_bytes(2, 'little')),
            (unit + 0x28, bytes([4])),
            (savefile.CLAN_LEVEL, bytes(before)),
            (gate, bytes([savefile.newest(sav)[0].data[gate] | bit]))):
        sav = wm.poke(sav, offset, value)
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('clan', 'dispatch', 'x')))
    path = game.path('dispatch.gba')
    with open(path, 'wb') as f:
        f.write(image)
    keys = wm.TRAVEL_KEYS[:-4] + [(f, wm.A) for f in range(8700, 10500, 200)]
    ram = game.peek('dispatch', path, sav, keys, 10800)
    want = bytearray(savefile.newest(sav)[0].data)
    savefile.finish_mission(want, files.of(
        t.exported(bytes(image), 'clan', 'dispatched')), DISPATCH)
    args = argparse.Namespace(
        unit=[], data=t.exported(rom, 'clan', 'sheets'),
        ability=['1.%d=mastered' % n for n in (66, 69, 72)])
    savefile.edit_unit(want, args)
    skills = slice(savefile.CLAN_LEVEL, savefile.CLAN_LEVEL + 18)
    learnt = slice(unit + clans.ABILITIES_AT, unit + 0xD0)
    t.check('game: a dispatch trains the clan as a battle does',
            ram is not None and ram[skills] == want[skills],
            ram and list(ram[skills]))
    t.check('game: its AP masters what Montblanc carries, as --ability does',
            ram is not None and ram[learnt] == want[learnt])


def boot():
    d = folder()
    change(d, 'clan_levels', None, discount=50)
    game = wm.Game(t.RECOMP, os.path.dirname(t.work('clan', 'boot', 'x')))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    # into Cyril, its second menu entry, then "buy"
    keys = list(wm.LOAD) + [(7300, wm.A), (7700, wm.DOWN), (7800, wm.A),
                            (8400, wm.A)]
    seen = {}
    for name, image in (('original', rom), ('discount', applied(d))):
        with open(game.path(name + '.gba'), 'wb') as f:
            f.write(image)
        seen[name] = game.frame(name, game.path(name + '.gba'), sav, keys,
                                9200)
    t.check('the shop discount reaches the screen',
            seen['original'] != seen['discount'])


if sys.argv[1:2] == ['--ram']:
    recruit_ram(sys.argv[2], sys.argv[3])
    sys.exit()
static()
record_edits()
code_tables()
if '--boot' in sys.argv:
    boot_story_recruit()
    boot_experience()
    boot_equip()
    boot_dispatch()
    boot()
t.finish()
