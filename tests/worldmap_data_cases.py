#!/usr/bin/env python3
"""The boot cases worldmap_data_boot.py runs.  Each returns its failure count.

The world the cases start from is what a new-game save loads into: day 1, the
party at Cyril (location 2), Sprohm (location 3) one path below it.
"""
from concurrent.futures import ThreadPoolExecutor

import worldmap_data_boot as boot

A, DOWN = boot.A, boot.DOWN
CYRIL_MENU = boot.LOAD + [(6900, A)]
# walk the cursor down to Sprohm and go there
TRAVEL = boot.LOAD + [(f, DOWN) for f in range(6900, 7060, 20)] + [(7300, A)]
ARRIVED = 8600


class Report:
    def __init__(self):
        self.failed = 0

    def row(self, label, ok, detail=''):
        self.failed += not ok
        print('[%s] %s%s' % ('ok' if ok else 'FAIL', label,
                             '' if ok else ': %s' % (detail,)))


def calendar(data):
    return None if data is None else (data[boot.MONTH], data[boot.DAY])


def parallel(*jobs):
    """Each job is (function, args...); boots are independent processes."""
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return [f.result() for f in [pool.submit(*j) for j in jobs]]


def case_days(game, rom, sav):
    r = Report()
    late = boot.poke(sav, boot.DAY, [20])
    still, walked, rolled = parallel(
        (game.peek, 'days_still', rom, sav, boot.LOAD, ARRIVED),
        (game.peek, 'days_walked', rom, sav, TRAVEL, ARRIVED),
        (game.peek, 'days_rolled', rom, late, TRAVEL, ARRIVED))
    r.row('standing still keeps the date at day 1', calendar(still) == (1, 1),
          calendar(still))
    r.row('walking one path advances one day', calendar(walked) == (1, 2),
          calendar(walked))
    r.row('the day after day 20 is day 1 of the next month',
          calendar(rolled) == (2, 1), calendar(rolled))
    return r.failed


def case_facility(game, rom, sav):
    r = Report()
    edited = boot.apply_edit(rom, game.out, 'facility', {
        'facilities': 'location\tprison\n2\t1\n'})
    null = boot.apply_edit(rom, game.out, 'facility_null', {
        'facilities': 'location\tprison\n2\t0\n'})
    a, b, c = parallel(*[
        (game.frame, name, image, sav, CYRIL_MENU, 7300) for name, image in
        (('facility_orig', rom), ('facility_null', null),
         ('facility_edit', edited))])
    r.row('an unchanged value draws the original town menu', a == b)
    r.row('adding a prison to Cyril changes its menu', a != c)
    return r.failed


def case_clans(game, rom, sav):
    """With the spawn chance at 100% and the story gate open, one day's walk
    puts a wandering clan on the map; its lifetime comes from clan_rules."""
    r = Report()
    jobs = []
    for days in (6, 9):
        name = 'clans_%d' % days
        image = boot.apply_edit(rom, game.out, name, {
            'clan_chance': 'active_clans\tpercent_minus_1\n0\t99\n',
            'clan_rules': 'rule\tvalue\nspawn_after_story_step\t0\n'
                          'clan_lifetime_days\t%d\n' % days})
        jobs.append((game.peek, name, image, sav, TRAVEL, ARRIVED))
    jobs.append((game.peek, 'clans_plain', rom, sav, TRAVEL, ARRIVED))
    six, nine, plain = parallel(*jobs)
    for days, data in ((6, six), (9, nine)):
        clans = [] if data is None else boot.clan_records(data)
        r.row('one clan spawns, lasting %d days' % days,
              [c['days_left'] for c in clans] == [days], clans)
    r.row('the unedited game spawns none this early',
          plain is not None and boot.clan_records(plain) == [], plain is None)
    return r.failed
