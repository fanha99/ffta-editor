"""The missions the game has on offer, from exported files only: the daily
step's list (080CFCD0) and what a place starts on arrival (080D17C4).

    listed = board(world, flags, variables, month, places, listed)
    start(world, listed, location)      # the mission that place starts, or None

`world` is a worldview.World on a workspace: stats/missions.tsv and
battles/entries.tsv.  `listed` is [(mission id, status)] in the game's order;
status 0 is running (a story or place mission, types 4 and 5), 2 offered in a
pub.  The days of each entry run out in expire (080CF51C) and a dispatched
unit's count in dispatches (080D1C94); accepting and finishing a mission are
in missionflow.py.  The 64-entry limit's evictions are not ported.  docs/formats/game-data.md ("World map").
"""
import os

from ffta.gamedata import cards

STORY_TYPES = (4, 5)
DONE_FLAG = 0x2FF               # this + id: the mission is done
REPEATS = 8                     # flags bit: offered again when done
HIDDEN = 0x400                  # flags bit: not listed at its place
NO_LIMIT = 0xFF                 # days left of an entry without a limit
SEEN, OFFERED, WAITING = 1, 2, 3    # status; 0 is running
PRIORITY = 2                    # the icon a pub always shows one of
BATTLE_FLAG = 0x45              # story flag the battle counts wait for
# 080D1218: ids it leaves out (080D2FB8), the types it lists, in this order
DUMMIES = range(0x150, 0x167)
AT_PLACE = ((4, 5), (2, 3))
FIRST_IN_LIST = 1               # flags bit
VARIABLE = 0x600                # condition targets from here are variables
SKIPPED = range(0x258, 0x25D)   # mission 0x17F waits while one is set


SHEETS = (('stats', 'missions.tsv'), ('battles', 'entries.tsv'))
ROLLS = (('laws', 'law_table.tsv'), ('laws', 'law_sets.tsv'),
         ('world', 'reward_pools.tsv'))


def table(world):
    """(missions by id, {entry: location}) as numbers."""
    missions = {int(r['id']): r
                for r in world.files.rows('stats/missions.tsv')}
    places = {int(r['index']): int(r['location'], 0) for r in
              world.files.rows('battles/entries.tsv', ('index',))}
    return missions, places


def met(flag, value, flags, variables):
    if flag >= VARIABLE:
        return variables.get(flag - VARIABLE, 0) >= value
    return not (flag in flags and value == 0
                or flag not in flags and value == 1)


def board(world, flags, variables, month, places, listed=(), rng=None,
          rolled=None):
    """The list after one daily step: `listed` with the missions that now
    meet their conditions.  `places` holds the locations on the map.  An
    export without stats/ and battles/ (the drawer's own) offers none.
    With `rng`, what the game rolls for each new entry, in id order, goes
    into `rolled` {id: cards.roll_rewards}."""
    if not all(os.path.exists(world.at(*p)) for p in SHEETS):
        return list(listed)
    missions, entries = table(world)
    out = list(listed)
    have = {i for i, _ in out}
    for ident in sorted(missions):
        m = missions[ident]
        bits = int(m['flags'])
        if not 0 < ident < 512 or not int(m['rank']) or ident in have:
            continue
        if DONE_FLAG + ident in flags and not bits & REPEATS:
            continue
        if int(m['month']) not in (0, month):
            continue
        entry = int(m['encounter_entry'])
        if entry and entries[entry] not in places:
            continue
        if not all(met(int(m['cond%d_flag' % k]), int(m['cond%d_value' % k]),
                       flags, variables) for k in (1, 2, 3)):
            continue
        if ident == 0x17F and any(f in flags for f in SKIPPED):
            continue
        if rng is not None and all(os.path.exists(world.at(*p))
                                   for p in ROLLS):
            rolled[ident] = cards.roll_rewards(world, ident, flags, rng)
        item = ident, 0 if int(m['type']) in STORY_TYPES else 2
        if bits & FIRST_IN_LIST:
            out.insert(0, item)
        else:
            out.append(item)
    return out


def expire(world, listed, days):
    """One day off every entry with a limit (080CF51C).  At none left a
    waiting one is dropped; any other waits `wait_after_loss` days to be
    offered again, or is dropped.  `days` is {id: days left}, NO_LIMIT or
    missing: none.  Returns (listed, days).  What a lost mission takes back
    is not ported."""
    if not all(os.path.exists(world.at(*p)) for p in SHEETS):
        return list(listed), dict(days)
    missions, _ = table(world)
    out, left = [], dict(days)
    for ident, status in listed:
        n = left.get(ident, NO_LIMIT)
        if n not in (NO_LIMIT, 0):
            n -= 1
            left[ident] = n
        if n == 0:
            wait = int(missions[ident]['wait_after_loss'])
            if status == WAITING or not wait:
                del left[ident]
                continue
            status, left[ident] = WAITING, wait
        out.append((ident, status))
    return out, left


def days_of(world, ident):
    """The days a mission is listed for, when it is new in the list."""
    missions, _ = table(world)
    return int(missions[ident]['days_listed']) or NO_LIMIT


def dispatches(world, listed, countdown, flags):
    """One count off the dispatched missions that are running (080D1C94):
    done_mode 1 counts days walked, 2 and 3 count while the battle flag is
    set.  `countdown` {id: left} is changed; returns the ids that came back.
    Mode 3 takes the battle's own number off, here 1."""
    if not countdown:
        return []
    missions, _ = table(world)
    back = []
    for ident, status in listed:
        m = missions[ident]
        mode = int(m['done_mode'])
        if (status != 0 or ident in DUMMIES or int(m['type']) != 0
                or not countdown.get(ident)
                or not (mode == 1 or mode in (2, 3) and BATTLE_FLAG in flags)):
            continue
        countdown[ident] -= 1
        if not countdown[ident]:
            back.append(ident)
    return back


def pub_board(world, listed, location, places, records=0, limit=16):
    """What the pub at `location` lists (080D0590), in order: (ids, listed
    with the statuses after it: shown entries SEEN; unless the list is full,
    those no longer shown OFFERED).  `places` holds the locations on the map, `records` the clan
    markers out (a type 1 mission needs a free one).

    Running entries take room.  Then: the story line's battles; if nothing
    running has icon PRIORITY, the first that does; then icons 1 and 0 in
    turn."""
    missions, entries = table(world)
    shown, spare = [], [5 - records]

    def offered(ident, status):
        m = missions[ident]
        return (status in (SEEN, OFFERED) and int(m['pub']) in (0, location))

    def reachable(ident):
        entry = int(missions[ident]['encounter_entry'])
        return not entry or entries[entry] in places

    def take(ident):
        if int(missions[ident]['type']) == 1:
            if not spare[0]:
                return False
            spare[0] -= 1
        shown.append(ident)
        return True

    room = limit
    priority = False
    for ident, status in listed:
        if status == 0 and ident not in DUMMIES:
            priority = priority or int(missions[ident]['icon']) == PRIORITY
            room -= 1
            if not room:
                return [], list(listed)
    for ident, status in listed:
        m = missions[ident]
        if (len(shown) < room and offered(ident, status) and reachable(ident)
                and (int(m['type']) in (3, 5) or ident == 0xF)
                and not int(m['flags']) & HIDDEN):
            take(ident)
    if not priority:
        for ident, status in listed:
            if (len(shown) < room and ident not in DUMMIES
                    and ident not in shown and offered(ident, status)
                    and reachable(ident)
                    and int(missions[ident]['icon']) == PRIORITY
                    and take(ident)):
                break
    wanted, dry = 1, False
    while len(shown) < room:
        for ident, status in listed:
            if (ident not in DUMMIES and ident not in shown
                    and offered(ident, status) and reachable(ident)
                    and int(missions[ident]['icon']) == wanted
                    and take(ident)):
                wanted, dry = 1 - wanted, False
                break
        else:
            if dry:
                break
            wanted, dry = 1 - wanted, True
    full = len(shown) == room       # the game returns before unmarking
    return shown, [(i, SEEN if i in shown else
                    OFFERED if s == SEEN and not full else s)
                   for i, s in listed]


def at_place(world, held, location):
    """What a place's Info window and town menu list (080D1218): of `held`,
    [(mission id, status, days left)] in the game's order, the running
    missions of `location` as [(row of missions.tsv, days)].  The turf
    battle of an attacked area is not ported."""
    if not held:
        return []
    missions, entries = table(world)
    out = []
    for types in AT_PLACE:
        for ident, status, days in held:
            m = missions[ident]
            entry = int(m['encounter_entry'])
            if (status == 0 and ident not in DUMMIES
                    and not int(m['flags']) & HIDDEN
                    and int(m['type']) in types
                    and entry and entries[entry] == location):
                out.append((m, days))
    return out


def start(world, listed, location):
    """The running story or place mission that starts when the party is at
    `location`: (mission id, entry), or None."""
    missions, entries = table(world)
    for ident, status in listed:
        m = missions[ident]
        entry = int(m['encounter_entry'])
        if (status == 0 and entry and entries[entry] == location
                and int(m['type']) in STORY_TYPES and ident != 0x1A):
            return ident, entry
    return None
