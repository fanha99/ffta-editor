#!/usr/bin/env python3
"""Combos and thrown items (stats.py): the sheets round-trip, an edit changes
only its bytes, and what the game cannot take is refused.

    python tests/combos_test.py

With the mGBA core the game's own routines then run on edited images, and
--boot plays the two tables in a battle.

    python tests/combos_test.py --boot
"""
import csv
import ctypes
import os
import shutil
import sys

import testlib as t
from ffta.core.build import B, RomBuilder
from ffta import savefile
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


THROW_ROUTINE = 0x080D2F78
POWER_ROUTINE = 0x081304E0
RANGE_ROUTINE = 0x0812E3B0
UNIT_AT = 0x0203E000
RACE, LEVEL, HP, EQUIPPED, AP, JP = 0x06, 0x09, 0x18, 0x3C, 0x40, 0xD6
HUMAN = 1
ROWS = 34
COMBO_ENTRY, THROW_ENTRY = 11, 47
MASTERED = 0x8A
LEADER_JP, PARTNER_JP = 3, 10
LEADER = 5
ROSTER = (0x02000080, 24)
FOES = 0x02002FC4
EWRAM_IN_STATE = 0x21000
SWORD_SLOT, THROWN_EDIT, SECOND_EDIT = 0, 49, 121
MENU = 18600
FULL_HP = 34
DAMAGE_FRAMES = (23000, 23100)


def edited(edits):
    d = folder()
    for table, row, values in edits:
        change(d, table, row, **values)
    return applied(d)


def every_combo(**values):
    return [('combos', i, values) for i in range(ROWS)]


def every_thrown(item):
    columns = {'item%d' % (k + 1): item for k in range(stats.THROWN_ITEMS)}
    return [('thrown_items', i, columns) for i in range(stats.THROWN_ROWS)]


def image_file(name, data):
    path = t.work('combos', name + '.gba')
    with open(path, 'wb') as f:
        f.write(data)
    return path


def answers(name, edits):
    data = edited(edits)
    m = t.Machine(image_file(name, data), data)
    unit = bytearray(savefile.UNIT_STRIDE)
    unit[RACE], unit[EQUIPPED] = HUMAN, COMBO_ENTRY
    m.put(UNIT_AT, bytes(unit))
    return {'level1': m.call(THROW_ROUTINE, 1) & 0xFFFF,
            'level50': m.call(THROW_ROUTINE, 50) & 0xFFFF,
            'power': m.call(POWER_ROUTINE, UNIT_AT) & 0xFF,
            'range': m.call(RANGE_ROUTINE, UNIT_AT) & 0xFF}


def routines():
    rows = stats.rows(rom, 'thrown_items')
    combo = stats.rows(rom, 'combos')[1]
    low = every_thrown(THROWN_EDIT)[0][2]
    high = every_thrown(SECOND_EDIT)[0][2]
    was = answers('shipped', [])
    now = answers('routines',
                  [('thrown_items', 0, low), ('thrown_items', 9, high)]
                  + every_combo(power=4, range=9))
    for level, row, item in ((1, 0, THROWN_EDIT), (50, 9, SECOND_EDIT)):
        key = 'level%d' % level
        listed = [rows[row]['item%d' % (k + 1)]
                  for k in range(stats.THROWN_ITEMS)]
        t.check('routine: level %d throws from its row' % level,
                was[key] in listed and now[key] == item, [was[key], now[key]])
    for key, shipped, set_to in (
            ('power', stats.COMBO_PERCENT[combo['power']], stats.COMBO_PERCENT[4]),
            ('range', combo['range'], 9)):
        t.check('routine: combo %s' % key,
                [was[key], now[key]] == [shipped, set_to],
                [was[key], now[key]])


def booted():
    import newbattle_test as nb
    import worldmap_data_boot as wm
    from ffta.battle import newbattle
    from ffta.core import mgba, png

    with open(t.new_game_save(), 'rb') as f:
        world = wm.world_save(f.read())
    stride = savefile.UNIT_STRIDE

    def save(units, spare=0):
        s = world
        for i, writes in units.items():
            for off, data in writes:
                s = wm.poke(s, savefile.UNIT + i * stride + off, data)
        if spare:
            at = savefile.ITEMS + 4 * SWORD_SLOT + 2
            have = savefile.newest(s)[0].data[at]
            s = wm.poke(s, at, [have + spare])
        return s

    def built(edits, goblin, deploy):
        spec = dict(nb.SPEC['battles'][0])
        spec['encounter'] = dict(
            spec['encounter'], deploy=[list(d) for d in deploy],
            deploy_limit=len(deploy),
            units=[dict(nb.GOBLIN, x=goblin[0], y=goblin[1],
                        level=goblin[2])])
        out = bytearray(newbattle.build(rom, {'battles': [spec]})[0].result())
        if edits:
            new = edited(edits)
            for at in t.diff_offsets(rom, new[:len(rom)]):
                out[at] = new[at]
        return bytes(out)

    def play(name, data, sram, presses):
        core = mgba.Core(mgba.CORE, image_file(name, data))
        address, size = core.save_memory()
        ctypes.memmove(address, sram, min(size, len(sram)))
        script = {}
        for at, key in presses:
            script[at] = 0x3FF & ~key
            script[at + 6] = 0x3FF
        shots = []
        for frame in range(1, max(script) + 4500):
            core.keys = script.get(frame, core.keys)
            core.want = frame in DAMAGE_FRAMES
            core.lib.retro_run()
            if core.want:
                shots.append(core.rgb()[2])

        state = core.state()

        def ram(at, n):
            start = EWRAM_IN_STATE + at - 0x02000000
            return int.from_bytes(state[start:start + n], 'little')

        return {'hp': ram(FOES + HP, 2),
                'jp': ram(ROSTER[0] + LEADER * stride + JP, 2),
                'swords': ram(0x02000000 + savefile.ITEMS
                              + 4 * SWORD_SLOT + 2, 1),
                'shots': shots}

    a, down, left, right = wm.A, wm.DOWN, wm.LEFT, wm.RIGHT
    before = [k for k in nb.keys() if k[0] < MENU]
    leader = [(RACE, [HUMAN]), (0x07, [6]), (0x05, [6]), (0x08, [0]),
              (EQUIPPED, [COMBO_ENTRY]), (0x34, [142, 16]),
              (AP + THROW_ENTRY, [MASTERED]), (AP + COMBO_ENTRY, [MASTERED])]

    def jp(n):
        return (JP, n.to_bytes(2, 'little'))

    throw = before + [(18700, down), (18800, a), (18950, down), (19050, a),
                      (19250, a), (19500, a), (19800, left), (19950, a),
                      (20200, a), (20500, a)]
    sram = save({LEADER: leader + [jp(10)]}, spare=1)
    held = savefile.newest(sram)[0].data[savefile.ITEMS + 4 * SWORD_SLOT + 2]
    got = [play(name, built(edits, (10, 6, 1), ((11, 6),)), sram, throw)
           for name, edits in (('throw', []),
                               ('throw49', every_thrown(THROWN_EDIT)))]
    seen = [(r['hp'], r['swords']) for r in got]
    t.check("booted: the player's Throw does not read thrown_items",
            seen[0] == seen[1] and seen[0][0] < FULL_HP
            and seen[0][1] == held - 1, seen)

    open_combo = before + [(18700, down), (18800, a), (18950, down),
                           (19050, down), (19150, down), (19250, a)]
    far = open_combo + [(19500, left), (19580, left), (19660, left),
                        (19800, a), (20100, a), (20400, a)]
    sram = save({LEADER: leader + [jp(10)]})
    got = [play(name, built(edits, (8, 6, 1), ((11, 6),)), sram, far)
           for name, edits in (
               ('alone', []),
               ('alone0', every_combo(range=0, accuracy=0)))]
    seen = [(r['hp'], r['jp']) for r in got]
    alone = FULL_HP - got[0]['hp']
    t.check('booted: the leader hits at any accuracy and combo range',
            seen[0] == seen[1] and alone > 0 and seen[0][1] == 0, seen)

    other = [(JP, PARTNER_JP.to_bytes(2, 'little')),
             (EQUIPPED, [COMBO_ENTRY]), (AP + COMBO_ENTRY, [MASTERED])]
    units = {i: other for i in range(4)}
    units[LEADER] = leader + [jp(LEADER_JP)]
    sram = save(units)
    two = [k for k in before if k[0] < 16400]
    two += [(16420, right), (16500, right), (16580, right), (16700, a),
            (17000, a), (17300, a), (17700, wm.START), (18150, a),
            (18800, a), (21000, down), (21100, a), (21250, down),
            (21350, down), (21450, down), (21550, a), (21800, left),
            (22000, a), (22300, a), (22600, a)]

    def joined(power):
        return alone * (LEADER_JP * 4 + 10) * (100 + stats.COMBO_PERCENT[power]) // 1000

    shots = []
    for name, edits, damage in (
            ('pair', [], alone),
            ('reach', every_combo(range=9), joined(2)),
            ('power0', every_combo(range=9, power=0), joined(0)),
            ('power4', every_combo(range=9, power=4), joined(4)),
            ('accuracy0', every_combo(range=9, accuracy=0), alone)):
        r = play(name, built(edits, (10, 6, 1), ((11, 6), (11, 7))), sram,
                 two)
        t.check('booted: two units, %s' % name,
                FULL_HP - r['hp'] == damage,
                [FULL_HP - r['hp'], damage])
        shots.append(r['shots'])

    wide = 240 * len(DAMAGE_FRAMES)
    lines = []
    for row in shots:
        for y in range(160):
            lines.append(b''.join(s[y * 720:y * 720 + 720] for s in row))
    png.write_png(t.work('combos', 'boot.png'), wide, len(lines), lines)


def main():
    t.check('unedited sheets apply byte-identically', applied(folder()) == rom)
    combo = stats.COMBO - B + 2 * stats.COMBO_STRIDE
    thrown = stats.THROWN - B + 2 * (stats.THROWN_ITEMS + 2)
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
    if os.path.isfile(t.mgba.CORE):
        routines()
        if '--boot' in sys.argv:
            booted()
    return t.finish()


if __name__ == '__main__':
    sys.exit(main())
