#!/usr/bin/env python3
"""The Python world map screen: drawn from exported files alone, and an edit
of one of them shows where it should.  No emulator needed; the comparison with
mGBA is research/worldmap_compare.py.

    python tests/worldmap_view_check.py <rom> [workdir]
"""
import random
import shutil
import sys

import testlib as t
from ffta import export_assets
from ffta.gamedata import worldview as v
from ffta.gamedata import missionflow, worldmenu, worldmission, worldwalk
from ffta.gfx.screens_gba import read_indexed, write_indexed


def changed(a, b):
    return {(x, y) for y in range(v.H) for x in range(v.W) if a[y][x] != b[y][x]}


def days_of_missions(rom, work):
    """The list after a day, as mGBA had it for the same entries."""
    export_assets.export(rom, work, only='data tables')
    export_assets.export(rom, work, only='battle tables')
    world = v.World(work)
    listed = [(28, 0), (336, 0), (29, 0), (30, 2), (31, 3), (123, 0),
              (124, 0), (128, 0)]
    days = {28: 1, 336: 1, 29: 9, 30: 5, 31: 1}
    count = {123: 3, 124: 1, 128: 2}
    listed, days = worldmission.expire(world, listed, days)
    back = worldmission.dispatches(world, listed, count, set())
    t.check('a day runs off the list: dropped, or waiting',
            listed == [(28, 3), (29, 0), (30, 2), (123, 0), (124, 0),
                       (128, 0)]
            and days == {28: 20, 29: 8, 30: 4}, '%s %s' % (listed, days))
    t.check('a day runs off the dispatches that count days',
            count == {123: 2, 124: 0, 128: 2} and back == [124],
            '%s %s' % (count, back))


    ids = [65, 336, 18, 128, 30, 79, 123, 3, 45, 46]
    listed = [(i, 0 if i == 65 else 2) for i in ids]
    shown, after = worldmission.pub_board(world, listed, 5, {2, 3, 5, 8})
    t.check('the pub lists the story battle first, then by icon in turn',
            shown[:2] == [3, 79] and 65 not in shown
            and all((i in shown) == (s == 1) for i, s in after), shown)


def taken_missions(rom, work, world):
    """Mission 128 lost and won by a dispatch of grade 4, as mGBA had it."""
    def state():
        return {'missions': [(128, 0)], 'days': {128: 255}, 'funds': 5000,
                'units': [], 'clan_levels': [[1, 0]] * 9, 'flags': {0x203},
                'places': {}, 'accepted': {128: {'grade': 4}},
                'mission_items': [], 'variables': {}}

    walked = {'menu': {'kind': 'info', 'place': 5}, 'places': {5: (18, 1)},
              'missions': [(65, 0), (78, 0)], 'days': {65: 5}}
    rows = worldmenu.items(world, walked)
    t.check('the held missions of a walk are listed at their place',
            [(w[0], w[2], x) for w, x in rows if w[2] == 'mission']
            == [(5, 'mission', 'Oasis Frogs'),
                (0xFF, 'mission', 'Cadoan Watch')], rows)

    for step in ('laws', 'engine data', 'dialogue', 'font', 'names'):
        export_assets.export(rom, work, only=step)
    law = {'kind': 'law', 'set': 0, 'row': 0, 'first': 0, 'day': 1}
    first = worldmenu.help_pages(world, worldmenu.law_message(world, law))
    other = worldmenu.law_message(world, dict(law, column=1))
    town = worldmenu.help_pages(world, worldmenu.place_message(world, 2))
    t.check('the HELP of a law has its pages, a place one',
            len(first) > 1 and worldmenu.help_pages(world, other)
            and len(town) == 1
            and worldmenu.law_message(world, law) - world.rules['law_help']
            == other - world.rules['law_recommend_help'],
            (len(first), other, len(town)))

    lost = state()
    lost['accepted'][128]['grade'] = 0
    missionflow.report(world, lost, 128, random.Random(1))
    t.check('a failed dispatch waits and gives nothing',
            lost['missions'] == [(128, 3)] and lost['days'] == {128: 20}
            and lost['funds'] == 5000)
    won = state()
    got = missionflow.report(world, won, 128, random.Random(1))
    t.check('a won one pays with its grade bonus and trains the clan',
            won['missions'] == [] and won['funds'] == 9200
            and got['ap'] == 140 and 0x2FF + 128 in won['flags']
            and won['clan_levels'][2] == [1, 60], '%s %s' % (got, won))


def main(argv):
    rom = t.rom() if not argv else open(argv[0], 'rb').read()
    work = argv[1] if len(argv) > 1 else t.work('d3', 'view', 'x')[:-2]
    shutil.rmtree(work, ignore_errors=True)
    for step in ('world map', 'screens', 'piece banks'):
        export_assets.export(rom, work, only=step)
    state = v.new_state()
    before = v.World(work).draw(state)
    t.check('a new game draws', len(before) == v.H and len(before[0]) == v.W
            and len({c for row in before for c in row}) > 50)
    for rel, area in (('world/banners/02.png', (100, 102, 140, 118)),
                      ('world/months/1.png', (156, 145, 204, 161)),
                      ('world/digits.png', (224, 144, 240, 160))):
        path = work + '/' + rel
        rows, pal = read_indexed(path)
        kept = open(path, 'rb').read()
        rows = [bytearray(3 if p == 1 else p for p in r) for r in rows]
        write_indexed(path, rows, pal[:16], [0])
        got = changed(before, v.World(work).draw(state))
        x0, y0, x1, y1 = area
        t.check('an edited %s shows in its place only' % rel,
                got and all(x0 <= x < x1 and y0 <= y < y1 for x, y in got))
        with open(path, 'wb') as f:
            f.write(kept)
    other = dict(state, day=20, funds=123456)
    got = changed(before, v.World(work).draw(other))
    t.check('day and funds change the two panels only',
            got and all(y >= 136 for _, y in got))

    world = v.World(work)
    walk = worldwalk.Walk(world, dict(state, party=18))
    route = walk.route(18, 20)
    frames = list(walk.journey(20))
    points = sum(len(walk.paths[walk.path_between(a, b)])
                 for a, b in zip(route, route[1:]))
    t.check('a walk of %d paths takes a frame a point, a day a path'
            % (len(route) - 1),
            walk.party.slot == 20 and walk.day == len(route)
            and len(frames) == points + (len(route) - 1)
            + worldwalk.PAUSE * (len(route) - 2))
    clan = {'slot': route[1], 'looks': 0, 'behaviour': 0, 'goal': 1,
            'home': route[1], 'days': 5, 'hidden': 0}
    walk = worldwalk.Walk(world, dict(state, party=18, markers=[clan]))
    frames = list(walk.journey(20))
    t.check('a clan on the way stops the walk and loses a day',
            walk.party.slot == route[1] and walk.stopped is not None
            and walk.stopped.marker['days'] == 4)
    t.check('a frame of the walk draws',
            len(world.draw(frames[len(frames) // 2])) == v.H)
    days_of_missions(rom, work)
    export_assets.export(rom, work, only='clan rules')
    taken_missions(rom, work, v.World(work))
    t.finish()


if __name__ == '__main__':
    main(sys.argv[1:])
