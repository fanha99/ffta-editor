"""Taking a mission, what a dispatched unit brings back, and what a won or
lost mission changes, from exported files only (080D0B48, 080CF310,
080D1E70, 080CF118, 0805DF94).  docs/formats/game-data.md ("World map").

    why_not(world, state, ident, unit)           # None: it can be taken
    accept(world, state, ident, unit, rng)       # the grade of a dispatch
    report(world, state, ident, rng)             # a dispatch of the day back
    complete(world, state, ident, won)           # any other accepted mission

`unit` is a clan.Member.  `state` is worldwalk's, with what is read and
changed here: 'missions' [(id, status)], 'days' {id: left}, 'dispatch'
{id: count}, 'accepted' {id: {'unit': slot, 'grade': n}}, 'units' [Member],
'funds', 'mission_items' [codes of need_item], 'clan_levels' nine
[level, points], 'flags', 'variables', 'places' {location: (slot, flags)},
'party' (a slot).  Not ported: the map marker of a type 1 mission, freeing
an area by a mission, what mission 0x17F does to the clan, and the reward
cards.
"""
from ffta import savefile
from ffta.gamedata import worldmission as wm
from ffta.scene import clan

SPECIAL_AREA_MISSION = 0x6E     # 080D1E70: variable 0x81 picks flag 0x582/3
SPECIAL_FLAG_MISSION = 0x2E     # and this one clears flag 0x36D
# 080C841C: the job keys whose score takes the 'listed_job' weight
LISTED_JOBS = (1, 4, 6, 7, 10, 12, 16, 21, 24, 30)
BOOSTED_ITEM = 0x33             # 080CA7A4: +variable 1 unless variable 13
BOOST_VARIABLES = 1, 13
CONSUMES = 0x10, 0x20           # flags bits: a win keeps need_item1, 2
SCORE_ITEMS = 4                 # of the 5 a unit carries
FREED = 3                       # place flags: placed and freed
POOLED = 0xFFF1                 # reward_item from here: a random pool
ANY_POOL = 0xFFFF, 7


def _rows(world, table, key):
    return {int(r[key]): r for r in world.table(table)}


def mission(world, ident):
    missions, _ = wm.table(world)
    return {k: int(v) if str(v).lstrip('-').isdigit() else v
            for k, v in missions[ident].items()}


def job_key(world, job):
    return int(_rows(world, 'job_keys', 'job')[job]['key'])


def freed(state):
    return sum(1 for _, f in state['places'].values() if f & FREED == FREED)


def fee(world, state, ident):
    """The price of a mission in the pub under the party (080CEC78)."""
    value = mission(world, ident)['fee']
    here = next((n for n, (slot, _) in state['places'].items()
                 if slot == state['party']), None)
    town = _rows(world, 'towns', 'location').get(here)
    if not value or town is None:
        return value
    count = freed(state)
    if state['places'][here][1] & FREED == FREED:
        percent = int(town['fee_discount_percent_by_freed']
                      .split()[count - 1])
        return value - percent * value // 100
    return value + int(town['fee_surcharge_percent_unfreed']) * value // 100


def why_not(world, state, ident, unit=None):
    """Why `ident` cannot be taken (0805DF94), or None."""
    m = mission(world, ident)
    status = dict(state['missions']).get(ident)
    if status not in (wm.SEEN, wm.OFFERED):
        return 'not offered'
    if m['type'] == 0 and unit is None:
        return 'a dispatch needs a unit'
    if unit is not None:
        if any(a.get('unit') == unit.slot
               for a in state.get('accepted', {}).values()):
            return 'the unit is away'
        if m['need_job'] and job_key(world, unit.job) != m['need_job']:
            return 'the unit has another job'
    if fee(world, state, ident) > state.get('funds', 0):
        return 'not enough gil'
    held = list(state.get('mission_items', ()))
    for code in (m['need_item1'], m['need_item2']):
        if code:
            if code not in held:
                return 'a mission item is missing'
            held.remove(code)
    skill = m['need_skill']
    if skill and state['clan_levels'][skill][0] < m['need_skill_level']:
        return 'the clan skill is too low'
    return None


def score(world, state, ident, unit):
    """The grade a unit sent on `ident` would get before the dice (080CF310):
    1 to 5 from the best, 0 for a job or item the mission refuses."""
    m = mission(world, ident)
    key = job_key(world, unit.job)
    if m['fail_job'] and m['fail_job'] == key:
        return 0
    if m['fail_item'] and m['fail_item'] in (m['need_item1'],
                                             m['need_item2']):
        return 0
    tables = clan.tables(world)
    record = unit.record
    numbers = clan.panel(record, tables, unit.job)
    weights = {r['stat']: (int(r['divide_by']), int(r['times']))
               for r in world.table('dispatch_weights')}
    values = {'level': record['level'], 'hp': record['hp_max'],
              'mp': record['mp_max']}
    values.update((k, numbers[k]) for k in
                  ('attack', 'defence', 'power', 'resistance'))
    total = sum(v // weights[k][0] * weights[k][1] for k, v in values.items())
    total += weights['listed_job' if key in LISTED_JOBS else 'other_job'][1]
    if key == m['bonus_job']:
        total = total * world.screen['dispatch_job_percent'][0] // 100
    skill = m['bonus_skill']
    if skill and state['clan_levels'][skill][0] >= m['bonus_skill_level']:
        total = total * world.screen['dispatch_skill_percent'][0] // 100
    variables = state.get('variables', {})
    add, off = BOOST_VARIABLES
    attacks = [0]
    for item in record['items'][:SCORE_ITEMS]:
        if item:
            attack = tables.items.get(item, {}).get('attack', 0)
            if item == BOOSTED_ITEM and not variables.get(off):
                attack = min(255, attack + variables.get(add, 0))
            attacks.append(attack)
    total += max(attacks)
    short = m['dispatch_score'] - total
    if short < 0:
        return 1
    for grade in (2, 3, 4):
        if short <= world.rules['dispatch_margin_%d' % grade]:
            return grade
    return 5


def accept(world, state, ident, unit=None, rng=None):
    """Take a mission in a pub (080D0B48): it runs, at the end of the list.
    A dispatch's grade is rolled now.  Returns it, or None."""
    reason = why_not(world, state, ident, unit)
    if reason:
        raise ValueError(reason)
    m = mission(world, ident)
    state['funds'] = state.get('funds', 0) - fee(world, state, ident)
    state['missions'] = [e for e in state['missions'] if e[0] != ident] \
        + [(ident, 0)]
    state.setdefault('days', {})[ident] = m['days_limit'] or wm.NO_LIMIT
    taken = state.setdefault('accepted', {})[ident] = {}
    if unit is not None:
        taken['unit'] = unit.slot
    if m['type'] != 0:
        return None
    state.setdefault('dispatch', {})[ident] = m['done_amount']
    grade = score(world, state, ident, unit)
    if grade:
        chance = int(_rows(world, 'dispatch_grades',
                           'grade')[grade]['chance_in_256'])
        if rng.randrange(256) >= chance:
            grade = 0
    taken['grade'] = grade
    return grade


def complete(world, state, ident, won):
    """An accepted mission is won or lost (080D1E70): its flags and
    variables, the items and unit back, then the wait before it returns."""
    m = mission(world, ident)
    flags = set(state.get('flags', ()))
    variables = dict(state.get('variables', {}))
    if won:
        flags.add(wm.DONE_FLAG + ident)
    for k in ('win1', 'win2') if won else ('lose1', 'lose2'):
        target, op = m[k + '_target'], m[k + '_op']
        amount = m[k + '_amount']
        if target >= wm.VARIABLE:
            n = target - wm.VARIABLE
            now = variables.get(n, 0)
            if op == 1:
                variables[n] = min(255, now + amount)
            elif op == 2:
                variables[n] = max(0, now - amount)
            elif op == 3:
                variables[n] = amount & 0xFF
        elif op == 3:
            (flags.add if amount else flags.discard)(target)
    if ident == SPECIAL_AREA_MISSION:
        flags.add(0x582 if variables.get(0x81, 0) <= 3 else 0x583)
        variables[0x81] = 0
    elif ident == SPECIAL_FLAG_MISSION:
        flags.discard(0x36D)
    state['flags'], state['variables'] = flags, variables

    state.get('accepted', {}).pop(ident, None)
    state.get('dispatch', {}).pop(ident, None)
    if won:
        items = list(state.get('mission_items', ()))
        for bit, code in zip(CONSUMES, (m['need_item1'], m['need_item2'])):
            if m['flags'] & bit and code in items:
                items.remove(code)
        state['mission_items'] = items
    wait = m['wait_after_win' if won else 'wait_after_loss']
    listed, days = [], dict(state.get('days', {}))
    for other, status in state['missions']:
        if other == ident:
            if not wait:
                days.pop(ident, None)
                continue
            status, days[ident] = wm.WAITING, wait
        listed.append((other, status))
    state['missions'], state['days'] = listed, days


def teach(unit, tables, gain):
    """`gain` AP (in tens) on every ability the unit's items teach, up to
    what mastering takes."""
    record = unit.record
    entries = {e for item in record['items'] if item
               for e in tables.teaches(item, unit.job)[0]}
    for entry in entries:
        need = tables.entry(record['race'], entry)[1]
        byte = record['abilities'].get(entry, 0)
        have = byte & clan.AP
        if have < need:
            record['abilities'][entry] = byte & clan.TAUGHT \
                | min(need, have + gain)


def reward(world, state, ident, grade, unit, rng):
    """What a dispatch of `grade` brings (08047870): the gil and AP with the
    grade's bonus, the reward items and the clan's experience."""
    m = mission(world, ident)
    bonus = _rows(world, 'dispatch_grades', 'grade')[grade]
    gil = m['gil'] * (100 + int(bonus['gil_bonus_percent'])) // 100
    ap = m['ap'] // 10
    ap += ap * int(bonus['ap_bonus_percent']) // 100
    state['funds'] = state.get('funds', 0) + gil
    if unit is not None:
        teach(unit, clan.tables(world), ap)
    items = []
    pools = _rows(world, 'reward_pools', 'pool')
    for value in (m['reward_item1'], m['reward_item2']):
        if value >= POOLED:
            pool = ANY_POOL[1] if value == ANY_POOL[0] else value - POOLED
            value = int(pools[pool]['items'].split()[rng.randrange(20)])
        if value:
            items.append(value)
    numbers = clan.numbers(world)
    if numbers['flag_clan_experience'] in state.get('flags', ()):
        levels = {int(r['id']): bytes(int(r[s], 0) for s in savefile.SKILLS)
                  for r in world.files.rows('stats/clan_levels.tsv')}
        gains = bytes(m[k] for k in m if k.startswith('exp_'))
        state['clan_levels'] = clan.reward(state['clan_levels'], gains,
                                           levels.__getitem__)
    return {'gil': gil, 'ap': ap * 10, 'items': items}


def report(world, state, ident, rng):
    """A dispatch in state['returned'] is shown: won or lost by its grade,
    with the reward.  Returns the reward, None for a failure."""
    taken = state['accepted'][ident]
    unit = next((u for u in state['units'] if u.slot == taken.get('unit')),
                None)
    got = None
    if taken['grade']:
        got = reward(world, state, ident, taken['grade'], unit, rng)
    complete(world, state, ident, bool(taken['grade']))
    return got
