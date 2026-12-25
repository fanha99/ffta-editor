"""Units that can use an ability whose attack pose their sprite lacks: the
battle then waits forever (docs/formats/battle-engine.md, "Attacker's pose").

    check(original, built) -> [problem]
    describe(problem, tr=None) -> str

The poses each ability animation asks for are in ffta/gfx/spells/poses.json,
written by research/pose_check.py.
"""
import functools
import json
import os
import struct
from types import SimpleNamespace

from ffta.gamedata import abilities, index, jobs, specials
from ffta.gfx import sprites
from ffta.gfx.spell import Spell

B = 0x08000000
TABLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))), 'gfx', 'spells', 'poses.json')
ATTACK_POSE = {t: a for a, types in (
    (0x54, (1, 2, 3, 4, 5, 6, 7, 9)), (0x60, (8, 15)), (0x6C, (13, 14)),
    (0x70, (19,)), (0x78, (10, 11, 12, 16))) for t in types}
UNARMED = 0x34
WEAPON_TYPES = 20
ITEM_REC, ITEM_TYPE, ITEM_SPRITE = 0x20, 0x08, 0x0E
ABILITY_REC, ABILITY_ANIMATION = 0x1C, 0x14
ACTION_TYPES = (1, 4)
SHOWN = 3


@functools.lru_cache(maxsize=1)
def table():
    """{animation: ((pose command, ((type, event), ...)), ...)}"""
    with open(TABLE, encoding='utf-8') as f:
        data = json.load(f)
    return {int(k): tuple((c, tuple(map(tuple, e))) for c, e in v)
            for k, v in data['animations'].items()}


def events(spell, number, animation, layer):
    """The events of one sprite of a unit, None where it has no record."""
    pointer = struct.unpack_from('<I', spell.rom,
                                 sprites.SPRITE_INDEX_PTR - B)[0]
    actions = struct.unpack_from('<I', spell.rom, pointer - B + 4 * number)[0]
    record = (animation >> 2) * 2 + (animation & 3 in (1, 2))
    a = struct.unpack_from('<I', spell.rom,
                           actions - B + 12 * record + 4 * layer)[0]
    if not B <= a < B + len(spell.rom):
        return None
    return {v for _, c, v, _ in Spell.anim_steps(spell, number, animation, layer)
            if c == sprites.EVENT}


def held(found, kind, event):
    """Whether the sprites [body, layers] a wait reads can reach the event."""
    body, layers = found[0], [e for e in found[1:] if e is not None]

    def has(e):
        return bool(e) and (event == 0xFF or event in e)
    if kind == 0 or event == 0xFF:
        return has(layers[0] if layers else body)
    return all(has(e) for e in [body] + layers)


class Check:
    def __init__(self, rom):
        self.rom, self.spell = rom, SimpleNamespace(rom=rom)
        self.sets = sprites.sprite_sets(rom, sprites.bases(rom))
        self.weapons = {}
        base = index.address(rom, 'items') - B
        for i in list(range(1, sprites.ITEM_COUNT)) + index.new_items(rom):
            at = base + i * ITEM_REC
            number = struct.unpack_from('<H', rom, at + ITEM_SPRITE)[0]
            kind = rom[at + ITEM_TYPE]
            if number and kind < WEAPON_TYPES:
                self.weapons.setdefault(kind, set()).add(number)
        self._faults, self._events, self._contents = {}, {}, {}

    def events(self, number, animation, layer):
        key = number, animation, layer
        if key not in self._events:
            self._events[key] = events(self.spell, number, animation, layer)
        return self._events[key]

    def lacks(self, number, animation):
        return len(self.sets[number]['actions']) <= (animation >> 2) * 2 + 1

    def fault(self, number, command, entries, kinds):
        """'null' (no body record), 'event' (a wait that never ends) or
        None, over the four facings and the weapon types of `kinds`."""
        key = number, command, entries, kinds
        if key in self._faults:
            return self._faults[key]
        out = None
        for kind in (kinds or (0,)) if command & 0x8000 else (None,):
            anim = command if kind is None else ATTACK_POSE.get(kind, UNARMED)
            for facing in range(4):
                n = anim + facing
                if self.lacks(number, n) or self.events(number, n, 0) is None:
                    out = 'null'
                    break
                found = [self.events(number, n, k) for k in (0, 1, 2)]
                for w in sorted(self.weapons.get(kind, ())) if kind else (None,):
                    seen = found
                    if w is not None:
                        seen = [found[0], self.events(w, 4 + facing, 0)]
                    if not all(held(seen, t, e) for t, e in entries):
                        out = out or 'event'
        self._faults[key] = out
        return out

    def level(self, number, animation, kinds):
        """(level, weapon types): 'all' when every pose the animation may ask
        hangs with every weapon of `kinds`, 'weapon' when every pose does with
        the types given, 'some' when only some poses do, or for the weapon's
        pose of a unit without weapons (Fire skips it); None for no hang."""
        poses = table()[animation]
        by = {k: [bool(self.fault(number, c, e, (k,) if k else ()))
                  for c, e in poses] for k in kinds or (0,)}
        if all(map(all, by.values())):
            skips = not kinds and any(c & 0x8000 for c, _ in poses)
            return 'some' if skips else 'all', ()
        worst = tuple(k for k, bad in by.items() if all(bad))
        if worst:
            return 'weapon', worst
        return ('some', ()) if any(map(any, by.values())) else None

    def contents(self, number):
        """What a wait can read of a sprite set, to know it in another image."""
        if number not in self._contents:
            self._contents[number] = tuple(
                tuple(None if found is None else frozenset(found)
                      for found in (self.events(number, 4 * (r // 2) + (r & 1),
                                                k) for k in (0, 1, 2)))
                for r in range(len(self.sets[number]['actions'])))
        return self._contents[number]


def units(rom):
    """(kind, id, name id, sprite set, job record) of every job and of every
    special unit with a sprite set other than its job's."""
    counts = index.counts(rom)[0]
    base = index.address(rom, 'jobs') - B
    found = []
    for i in range(counts['jobs']):
        r = rom[base + i * jobs.STRIDE:base + (i + 1) * jobs.STRIDE]
        found.append(r)
        yield 'job', i, struct.unpack_from('<H', r)[0], \
            struct.unpack_from('<H', r, 7)[0], r
    base = index.address(rom, 'specials') - B
    for i in range(specials.FIRST, counts['specials']):
        unit = specials.unpack(rom[base + i * specials.REC:
                                   base + (i + 1) * specials.REC])
        if unit['job'] < len(found):
            r = found[unit['job']]
            if unit['sprite'] and \
                    unit['sprite'] != struct.unpack_from('<H', r, 7)[0]:
                yield 'special', i, unit['name_id'], unit['sprite'], r


def users(rom):
    """(kind, id, name id, set, record, weapon types, lists' entry, animation)
    of every ability each job and special unit can use in battle."""
    ui = [jobs.decode(rom, p) for p in jobs.pointer_table(rom, jobs.UI_NAMES)]
    lists = abilities.read_race_lists(rom, ui)
    base = index.address(rom, 'abilities') - B
    count = index.counts(rom)[0]['abilities']
    for kind, ident, name, number, r in units(rom):
        race, first, last = r[4], r[0x2E], r[0x2F]
        if not 0 < race < len(lists) or not first:
            continue
        mask = struct.unpack_from('<I', rom,
                                  jobs.EQUIP_MASK - B + 4 * r[0x2D])[0]
        kinds = tuple(t for t in range(1, WEAPON_TYPES) if mask >> (t - 1) & 1)
        for entry in lists[race]['entries'][first:last + 1]:
            ref = entry['ref']
            if 0 < ref < count and entry['type'] in ACTION_TYPES:
                yield kind, ident, name, number, r, kinds, entry, \
                    struct.unpack_from('<H', rom, base + ref * ABILITY_REC
                                       + ABILITY_ANIMATION)[0]


def faults(rom):
    """(check, [(kind, id, name id, set, ability, ability name, animation,
    (level, weapon types))]) of an image."""
    check, out = Check(rom), []
    for kind, ident, name, number, _, kinds, entry, anim in users(rom):
        if not 0 < number < len(check.sets) or anim not in table():
            continue
        level = check.level(number, anim, tuple(t for t in kinds
                                                if t in check.weapons))
        if level and kind == 'special' and level[0] == 'all':
            level = 'some', ()
        if level:
            out.append((kind, ident, name, number, entry['ref'],
                        entry['name'], anim, level))
    return check, out


@functools.lru_cache(maxsize=2)
def shipped(original):
    """{(sprite set contents, animation, level)} the original ROM has."""
    check, found = faults(original)
    return frozenset((check.contents(f[3]), f[6], f[7]) for f in found)


def check(original, built):
    """[('pose', level, 'job' or 'special', ability, ability name, weapon
    types, ((id, unit name, set), ...))] the original ROM does not already have."""
    original, built = bytes(original), bytes(built)
    if built == original:
        return []
    known = shipped(original)
    state, found = faults(built)
    new = [f for f in found
           if (state.contents(f[3]), f[6], f[7]) not in known]
    if not new:
        return []
    names = jobs.pointer_table(built, jobs.UNIT_NAMES)
    rows = {}
    for kind, ident, name, number, ref, ability, _, (level, types) in new:
        unit = jobs.decode(built, names[name]) if name < len(names) else '?'
        units_of = rows.setdefault(
            (level, kind, ref, ability.strip(),
             ', '.join(jobs.ITEM_TYPES[k] for k in types)), [])
        if (ident, unit, number) not in units_of:
            units_of.append((ident, unit, number))
    return [('pose', *key, tuple(found)) for key, found in rows.items()]


def describe(problem, tr=None):
    _, level, kind, ref, ability, weapons, found = problem
    who = ', '.join('%d %s (sprite %d)' % u for u in found[:SHOWN])
    if len(found) > SHOWN:
        who += ', +%d' % (len(found) - SHOWN)
    if tr:
        return tr('pose_' + level, tr('pose_' + kind), who, ref, ability,
                  *([weapons] if weapons else []))
    return ('%s %s using ability #%d %s %s: the sprite lacks an attack pose the '
            'animation needs' % (
                kind, who, ref, ability,
                'will hang the battle' if level == 'all' else
                'hangs the battle with a weapon of type ' + weapons
                if level == 'weapon' else
                'may hang the battle (depends on ability and unit)'))
