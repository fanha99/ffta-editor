#!/usr/bin/env python3
"""Find battles whose script names an actor their encounter no longer has.

    python -m ffta.battle.actors <original rom> <built rom>

A scene script addresses the units of its encounter by byte +0x00 of the unit
record.  A script that names a unit which is not there can hang the game
(docs/formats/battles.md), and nothing in the game reports it.

A battle entry is reported when its script names an actor that

- the encounters shipped with that event had, and this one does not; or
- an edit to the script added, and the encounter does not have.

Not reported: ids of 128 and up, which are no unit (the generic battles' own
scripts use 128), a clan unit the script itself puts on the map and keeps
there (`endings.py` does that), and in a new event (no shipped battle has it)
whoever the script creates with `place` (a scene's cast).

So the original ROM reports nothing.  It is a comparison, not a proof: an actor
a script creates for itself can be reported after such an edit.

Also reported, for a unit the shipped encounter does not have with that id and
facing: a judge's id when the encounter has no other enemy (no side counts a
judge, so the battle is won at once) and an id whose sprite set has no standing
picture for that facing (it is invisible).  See docs/formats/battles.md, "Unit ids".
"""
import struct
import sys

from ffta.scene import cutscenes as cs
from ffta.core.build import B, DEF_REC, DEFS, ENC_REC, UNIT
from ffta.battle.encounters import table_base
from ffta.gamedata import specials
from ffta.gfx import sprites

ENTRIES = 256
GENERIC = (0, 1)        # unit byte +0x00: no unit, or one with no actor id
SELECTORS = 128         # actor operands from here up name no unit
JUDGES = range(0x14, 0x18)      # func_080C9644 flags them 0x1000
FRONT_ONLY = 0x52               # battle setup turns this unit to facing 0
BACK = (1, 2)                   # facings drawn with a set's second action
ENEMY, JUDGE = 0x8000, 0x1000   # unit flags, from record +0x2A
PLACE, SET_UNIT_BIT, KEPT = 0x1F, 0x2D, 47
SETMAP = 0x0C
PUTS = (0x1F, 0x20, 0x21, 0x2F)     # place, place5, actor_to_spot, teleport
# opcode -> operands holding an actor id.  0x0F (message) is left out: a
# speaker with no live actor falls back to a default.
ACTOR_OPERANDS = {op: (0,) for op in (
    0x0A, 0x1F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x27, 0x28, 0x29, 0x2A,
    0x2B, 0x2C, 0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x32, 0x38, 0x39, 0x3A, 0x3D,
    0x3E, 0x40, 0x41, 0x42, 0x44, 0x46, 0x59, 0x5F)}
ACTOR_OPERANDS[0x26] = (0, 1)           # lookat
ACTOR_OPERANDS[0x33] = (1,)             # spawn_actor: type, unit


def script_actors(rom, what='named'):
    """A function: event id -> the actor ids its script names ('named'),
    creates itself ('placed'), creates and keeps there ('kept'), puts on a
    tile of its choosing ('moved'), or the map it ends on if that is not the
    encounter's own ('map')."""
    lengths = cs.opcode_lengths(rom)
    base = cs.archive_base(rom)
    ends = cs.extent_ends(rom, base)
    slots = {(g, k): a for g, k, a in cs.slots(rom, base)}
    events = cs.events_base(rom) - B
    cache = {}

    def of(event):
        if event not in cache:
            group, script = rom[events + 4 * event: events + 4 * event + 2]
            found, put, kept = set(), set(), set()
            moved, last_map = set(), 0
            addr = slots.get((group, script))
            if event and addr:
                for ins in cs.disassemble(rom, addr, lengths, ends[addr])[0]:
                    operands = bytes.fromhex(ins['operands'])
                    found.update(operands[k] for k in
                                 ACTOR_OPERANDS.get(ins['op'], ()))
                    if ins['op'] in PUTS:
                        moved.add(operands[0])
                    if ins['op'] == SETMAP:
                        last_map = operands[0]
                    if ins['op'] == PLACE:
                        put.add(operands[0])
                    elif ins['op'] == SET_UNIT_BIT and operands[1] == KEPT:
                        kept.add(operands[0])
            cache[event] = {'named': found, 'placed': put,
                            'kept': put & kept, 'moved': moved,
                            'map': {last_map} - {0}}[what]
        return cache[event]
    return of


def battle_entries(rom):
    """(entry, event, encounter whose units are loaded) for every battle."""
    for i in range(1, ENTRIES):
        o = DEFS - B + i * DEF_REC
        event = rom[o + 1]
        encounter, roster = struct.unpack_from('<HH', rom, o + 2)
        if event and encounter:
            yield i, event, roster or encounter


def unit_records(rom, encounter):
    """An encounter's unit records."""
    o = table_base(rom) - B + encounter * ENC_REC
    count = struct.unpack_from('<H', rom, o)[0]
    units = struct.unpack_from('<I', rom, o + 4)[0] - B
    if not 0 <= units <= len(rom) - count * UNIT:
        return []
    return [rom[units + k * UNIT:units + (k + 1) * UNIT] for k in range(count)]


def unit_places(rom, encounter):
    """{(unit byte +0x00, facing)} of an encounter's units."""
    return {(r[0], r[7] & 3) for r in unit_records(rom, encounter)}


def unit_actors(rom, encounter):
    return {u for u, _ in unit_places(rom, encounter)} - set(GENERIC)


def drawn(rom, unit, facing):
    """Whether special unit `unit` has a standing picture when it faces
    `facing`.  False for an id with no record."""
    base = specials.table_base(rom)
    if unit >= specials.END and (base == specials.TABLE
                                 or unit > specials.MAX_INDEX):
        return False
    at = base - B + unit * specials.REC
    number = specials.unpack(rom[at:at + specials.REC])['sprite']
    sets = sprites.sprite_sets(rom, sprites.bases(rom))
    action = int(unit != FRONT_ONLY and facing in BACK)
    if number >= len(sets):
        return False
    actions = sets[number]['actions']
    return action < len(actions) and actions[action] is not None


def unit_problems(original, built):
    """[(entry, event, encounter, [unit id], 'judge' or 'unseen')]."""
    out = []
    count = (len(original) - (table_base(original) - B)) // ENC_REC
    for entry, event, encounter in battle_entries(built):
        new = unit_places(built, encounter)
        if encounter < count:
            new -= unit_places(original, encounter)
        foes = any(struct.unpack_from('<H', r, 0x2A)[0] & (ENEMY | JUDGE)
                   == ENEMY and r[0] not in JUDGES
                   for r in unit_records(built, encounter))
        for unit, facing in sorted(new):
            if unit in GENERIC:
                continue
            if unit in JUDGES and not foes:
                out.append((entry, event, encounter, [unit], 'judge'))
            if not drawn(built, unit, facing):
                out.append((entry, event, encounter, [unit], 'unseen'))
    return out


def scene_overrides(rom):
    """{encounter: (actor ids, maps)} that the battle's scene decides: where
    those units stand, and which map it is fought on, whatever the encounter
    record says."""
    moved, maps = script_actors(rom, 'moved'), script_actors(rom, 'map')
    out = {}
    for _, event, encounter in battle_entries(rom):
        ids = moved(event) & unit_actors(rom, encounter)
        fixed = maps(event)
        if ids or fixed:
            old = out.get(encounter, (set(), set()))
            out[encounter] = (old[0] | ids, old[1] | fixed)
    return out


def check(original, built):
    """[(entry, event, encounter, sorted missing actor ids)], then
    unit_problems()."""
    shipped = {}                        # event -> actors its encounters had
    for _, event, encounter in battle_entries(original):
        shipped.setdefault(event, set()).update(
            unit_actors(original, encounter))
    before, after = script_actors(original), script_actors(built)
    placed = script_actors(built, 'placed')
    kept = script_actors(built, 'kept')
    out = []
    for entry, event, encounter in battle_entries(built):
        here = unit_actors(built, encounter)
        named = after(event)
        missing = (named & shipped.get(event, set())) - here
        missing |= named - before(event) - here - set(GENERIC)
        missing -= kept(event) if event in shipped else placed(event)
        missing = {u for u in missing if u < SELECTORS}
        if missing:
            out.append((entry, event, encounter, sorted(missing)))
    return out + unit_problems(original, built)


def describe(problem):
    entry, event, encounter, missing, *kind = problem
    if kind == ['judge']:
        return ('battle entry %d: unit %d of encounter %d is a judge, on '
                'neither side, and there is no other enemy: the battle is won '
                'at once' % (entry, missing[0], encounter))
    if kind == ['unseen']:
        return ('battle entry %d: unit %d of encounter %d has no picture for '
                'the way it faces and is invisible'
                % (entry, missing[0], encounter))
    return ('battle entry %d: the script of event %d names actor(s) %s, which '
            'encounter %d does not have; the game can hang there'
            % (entry, event, ', '.join(map(str, missing)), encounter))


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        original = f.read()
    with open(argv[1], 'rb') as f:
        built = f.read()
    problems = check(original, built)
    for p in problems:
        print(describe(p))
    print('%d problem%s' % (len(problems), '' if len(problems) == 1 else 's'))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
