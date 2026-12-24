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
'funds', 'save' (a bytearray as savefile's records: the bag, the law cards
and the mission items), 'clan_levels' nine [level, points], 'flags',
'variables', 'places' {location: (slot, flags)}, 'party' (a slot).  'rolled'
{id: what cards.roll_rewards gave} is what the listing settled; without it
`reward` rolls then.

A type 1 mission taken puts a marker on the map (state['markers'], as
worldwalk's, with 'mission', and its record in 'save'); a mission's effects
may free an area ('places' flags, 'turf', variable 20 + location); taking
mission 0x17F ends the clan's other offers of its kind (end_others).  Not
ported: the turf battles of an attacked area, and what a mission that runs out
of days takes back.

    left = hand_over(state, queue(rewards..))   # what did not fit
    exchange(state, left, i, place)             # the discard screen
    leave(state)                                # and its end
"""
from ffta import savefile
from ffta.gamedata import cards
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
FIRST_MISSION_ITEM = 376        # reward ids from here are mission items
ITEM, MISSION_ITEM, CARD = 0, 1, 2  # kinds of the report's queue
CARD_FLAG = 0x207               # no reward cards until it (08045DF4)
GOT_MISSION_ITEM = 0x5AA        # set when one is handed over (0803890C)
# 0803890C: a second one of these raises a variable instead
RAISES = {0x33: 1, 0x94: 2, 0x12E: 3, 0x11E: 4}
PLACED = 8                      # entries of the queue it looks at
# effects that clear one of these free that area (080D1E70)
WAITING_AREA = 0x580            # + location: waiting to be freed
AREA_FLAGS = range(0x587, 0x59F)
ALL_FREED = 0x59F               # set when all 30 places are freed
TURF_VARIABLE = 20              # + location: days to its next attack
ATTACKED = 8                    # place flags bit
MARKER_DAYS = 120               # a mission's marker stays
ENDS_OTHERS = 0x17F             # 0805EF7C
ENDS_FLAG = 0x36                # it clears this one
ENDED = range(0x184, 0x18D)     # and ends these (080D2D54)
ENDED_BIT = 0x1000              # and those with this flags bit
TOP_FUNDS = 99999999            # 080482B2
FREED = 3                       # place flags: placed and freed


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


def holdings(state):
    """state['save'], made empty when there is none."""
    if 'save' not in state:
        state['save'] = bytearray(savefile.SLOT_SIZE[0])
    return state['save']


def queue(items, cards, flags):
    """What the report hands over, as [(id or code, kind)] in its order
    (08045DF4): the reward items, then, with story flag 0x207, the cards."""
    out = [(v - FIRST_MISSION_ITEM + 1, MISSION_ITEM)
           if v >= FIRST_MISSION_ITEM else (v, ITEM) for v in items if v]
    if CARD_FLAG in flags:
        out += [(v, CARD) for v in cards if v]
    return out


def hand_over(state, entries):
    """Put the queue into the clan's hands (0803890C).  Returns what does
    not fit, for the discard screen: mission items past 64 and cards past
    20.  An item never waits: over 99 it is lost."""
    d = holdings(state)
    flags, variables = set(state.get('flags', ())), state.get('variables', {})
    left = list(entries[PLACED:])
    waiting = []
    for ident, kind in entries[:PLACED]:
        if kind == ITEM:
            if ident in RAISES and savefile.item_count(d, ident):
                n = RAISES[ident]
                variables[n] = min(255, variables.get(n, 0) + 1)
            else:
                savefile.add_item(d, ident)
        elif kind == MISSION_ITEM:
            flags.add(GOT_MISSION_ITEM)
            if not savefile.add_mission_item(d, ident):
                waiting.append((ident, kind))
        elif savefile.add_card(d, ident):
            savefile.sort_cards(d)              # after every card
        else:
            waiting.append((ident, kind))
    state['flags'], state['variables'] = flags, variables
    return waiting + left


def exchange(state, left, index, place):
    """On the discard screen: entry `index` of `left` for what is held at
    `place` (0804B488), which is then the one waiting."""
    ident, kind = left[index]
    swap = {MISSION_ITEM: savefile.swap_mission_item,
            CARD: savefile.swap_card}[kind]
    left[index] = swap(holdings(state), ident, place), kind


def leave(state):
    """The discard screen ends: what still waits is lost, the hand is put
    in order (0804B786)."""
    savefile.sort_cards(holdings(state))


def free_area(world, state, location, rng):
    """Area `location` is freed (080CFA48): no longer attacked, and some
    days of peace, its attack interval and up to half as much again."""
    places = state.get('places', {})
    if location in places:
        slot, flags = places[location]
        places[location] = slot, flags & ~ATTACKED | 2
    row = _rows(world, 'locations', 'location')[location]
    base = int(row['attack_interval'])
    extra = cards.below(rng, base >> 1) if base >> 1 else 0
    days = max(1, (base + extra) & 0xFF)
    state.setdefault('turf', {})[location] = days
    state.setdefault('variables', {})[TURF_VARIABLE + location] = days
    if freed(state) == savefile.PLACE_COUNT:
        state.setdefault('flags', set()).add(ALL_FREED)


def place_marker(world, state, ident):
    """The marker of type 1 mission `ident` (080D0B48): the first free
    record, the last one when none is."""
    d = holdings(state)
    missions, entries = wm.table(world)
    entry = int(missions[ident]['encounter_entry'])
    offer = next(int(r['offer']) for r in
                 world.files.rows('battles/entries.tsv', ('index',))
                 if int(r['index']) == entry)
    looks = next(r for r in world.files.rows('battles/offers.tsv', ('index',))
                 if int(r['index']) == offer)
    index = next((i for i in range(savefile.MARKER_COUNT)
                  if not savefile.marker(d, i)['figure']), None)
    figure = 6 if index is None else index + 1
    if index is None:
        index = savefile.MARKER_COUNT - 1
    slot = state['places'].get(entries[entry], (0, 0))[0]
    # the game works the goal out as a slot and then writes the record's own
    # number over it
    record = {'figure': figure, 'set': 1,
              'looks': int(looks['talk_first']),
              'behaviour': int(looks['marker_type']),
              'goal': int(looks['marker_dest']) & 0x1F, 'slot': slot,
              'announce': 1, 'entry': entry, 'mission': ident,
              'days': MARKER_DAYS}
    savefile.put_marker(d, index, record)
    # hidden where someone stands: a figure on the screen, or a shown record
    stood = {state.get('party')} | {m['slot'] for m in state.get('markers', ())
                                    if not m.get('hidden')}
    others = (savefile.marker(d, i) for i in range(savefile.MARKER_COUNT)
              if i != index)
    if slot and slot in stood or any(
            o['figure'] and o['slot'] == slot and not o['hidden']
            for o in others):
        record['hidden'] = 1
        savefile.put_marker(d, index, record)
    state.setdefault('markers', []).append(
        {'slot': slot, 'home': slot, 'looks': record['looks'],
         'behaviour': record['behaviour'], 'goal': record['goal'],
         'days': MARKER_DAYS, 'hidden': bool(record.get('hidden')),
         'mission': ident})


def remove_marker(state, ident):
    """A type 1 mission ends (080CF118): its record, else the last one, is
    told to leave, and emptied if it was not yet announced."""
    d = holdings(state)
    index = next((i for i in range(savefile.MARKER_COUNT)
                  if savefile.marker(d, i)['mission'] == ident),
                 savefile.MARKER_COUNT - 1)
    record = savefile.marker(d, index)
    record.update(leaving=1, mission=0)
    savefile.put_marker(d, index, {} if record['announce'] else record)
    if 'markers' in state:
        state['markers'] = [m for m in state['markers']
                            if m.get('mission') != ident]


def _release(world, state, ident, m, won):
    """What mission `ident` holds comes back (080CF118): items, the unit and
    the marker."""
    taken = state.get('accepted', {}).pop(ident, {})
    state.get('dispatch', {}).pop(ident, None)
    consumed = tuple(code if won and m['flags'] & bit else 0 for bit, code in
                     zip(CONSUMES, (m['need_item1'], m['need_item2'])))
    savefile.release_mission_items(holdings(state), ident,
                                   taken.get('holds', ()), consumed)
    if m['type'] == 1:
        remove_marker(state, ident)


def _retire(world, state, ident, m, won):
    """An ended mission waits to be offered again, or leaves the list."""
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


def end_others(world, state):
    """What taking mission 0x17F does (0805EF7C): story flag 0x36 is
    cleared, and every listed mission 0x184..0x18C or with flags bit 0x1000
    that is not waiting ends as lost, without its lose effects."""
    state.setdefault('flags', set()).discard(ENDS_FLAG)
    while True:
        found = next((i for i, status in state['missions']
                      if status != wm.WAITING
                      and (i in ENDED or mission(world, i)['flags']
                           & ENDED_BIT)), None)
        if found is None:
            return
        m = mission(world, found)
        _release(world, state, found, m, False)
        _retire(world, state, found, m, False)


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
    free = [code for code, _, holder
            in savefile.mission_items(holdings(state)) if code and not holder]
    for code in (m['need_item1'], m['need_item2']):
        if code:
            if code not in free:
                return 'a mission item is missing'
            free.remove(code)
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
    taken['holds'] = tuple(
        savefile.reserve_mission_item(holdings(state), code, ident)
        if code else 0 for code in (m['need_item1'], m['need_item2']))
    if unit is not None:
        taken['unit'] = unit.slot
    if m['type'] == 1:
        place_marker(world, state, ident)
    if ident == ENDS_OTHERS:
        end_others(world, state)
    if m['type'] != 0:
        return None
    state.setdefault('dispatch', {})[ident] = m['done_amount']
    grade = score(world, state, ident, unit)
    if grade:
        chance = int(_rows(world, 'dispatch_grades',
                           'grade')[grade]['chance_in_256'])
        if cards.below(rng, 256) >= chance:
            grade = 0
    taken['grade'] = grade
    return grade


def complete(world, state, ident, won, rng=None):
    """An accepted mission is won or lost (080D1E70): its flags and
    variables, areas freed, the items, unit and marker back, then the wait
    before it returns.  `rng` is needed when an area is freed."""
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
            if target in AREA_FLAGS and target not in flags:
                state['flags'], state['variables'] = flags, variables
                free_area(world, state, target - WAITING_AREA, rng)
    if ident == SPECIAL_AREA_MISSION:
        flags.add(0x582 if variables.get(0x81, 0) <= 3 else 0x583)
        variables[0x81] = 0
    elif ident == SPECIAL_FLAG_MISSION:
        flags.discard(0x36D)
    state['flags'], state['variables'] = flags, variables
    _release(world, state, ident, m, won)
    _retire(world, state, ident, m, won)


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
    grade's bonus, the reward items and cards, put into the clan's hands, and
    the clan's experience.  'left' is what did not fit (hand_over)."""
    m = mission(world, ident)
    bonus = _rows(world, 'dispatch_grades', 'grade')[grade]
    gil = m['gil'] * (100 + int(bonus['gil_bonus_percent'])) // 100
    ap = m['ap'] // 10
    ap += ap * int(bonus['ap_bonus_percent']) // 100
    state['funds'] = min(TOP_FUNDS, state.get('funds', 0) + gil)
    if unit is not None:
        teach(unit, clan.tables(world), ap)
    rolled = state.get('rolled', {}).get(ident) or cards.roll_rewards(
        world, ident, state.get('flags', ()), rng)
    numbers = clan.numbers(world)
    if numbers['flag_clan_experience'] in state.get('flags', ()):
        levels = {int(r['id']): bytes(int(r[s], 0) for s in savefile.SKILLS)
                  for r in world.files.rows('stats/clan_levels.tsv')}
        gains = bytes(m[k] for k in m if k.startswith('exp_'))
        state['clan_levels'] = clan.reward(state['clan_levels'], gains,
                                           levels.__getitem__)
    got = queue(rolled['items'], rolled['cards'], state.get('flags', ()))
    return {'gil': gil, 'ap': ap * 10,
            'items': [v for v in rolled['items'] if v],
            'cards': [v for v, kind in got if kind == CARD],
            'left': hand_over(state, got)}


def report(world, state, ident, rng):
    """A dispatch in state['returned'] is shown: won or lost by its grade,
    with the reward.  Returns the reward, None for a failure."""
    taken = state['accepted'][ident]
    unit = next((u for u in state['units'] if u.slot == taken.get('unit')),
                None)
    got = None
    if taken['grade']:
        got = reward(world, state, ident, taken['grade'], unit, rng)
    complete(world, state, ident, bool(taken['grade']), rng)
    return got
