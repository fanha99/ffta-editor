"""The missions the game has on offer, from exported files only: the daily
step's list (080CFCD0) and what a place starts on arrival (080D17C4).

    listed = board(world, flags, variables, month, places, listed)
    start(world, listed, location)      # the mission that place starts, or None

`world` is a worldview.World on a workspace: stats/missions.tsv and
battles/entries.tsv.  `listed` is [(mission id, status)] in the game's order;
status 0 is running (a story or place mission, types 4 and 5), 2 offered in a
pub.  Not ported: days running out, the 64-entry limit's evictions, and what
a finished or taken mission does.  docs/formats/game-data.md ("World map").
"""
import os

STORY_TYPES = (4, 5)
DONE_FLAG = 0x2FF               # this + id: the mission is done
REPEATS = 8                     # flags bit: offered again when done
HIDDEN = 0x400                  # flags bit: not listed at its place
# 080D1218: ids it leaves out (080D2FB8), the types it lists, in this order
DUMMIES = range(0x150, 0x167)
AT_PLACE = ((4, 5), (2, 3))
FIRST_IN_LIST = 1               # flags bit
VARIABLE = 0x600                # condition targets from here are variables
SKIPPED = range(0x258, 0x25D)   # mission 0x17F waits while one is set


SHEETS = (('stats', 'missions.tsv'), ('battles', 'entries.tsv'))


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


def board(world, flags, variables, month, places, listed=()):
    """The list after one daily step: `listed` with the missions that now
    meet their conditions.  `places` holds the locations on the map.  An
    export without stats/ and battles/ (the drawer's own) offers none."""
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
        item = ident, 0 if int(m['type']) in STORY_TYPES else 2
        if bits & FIRST_IN_LIST:
            out.insert(0, item)
        else:
            out.append(item)
    return out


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
