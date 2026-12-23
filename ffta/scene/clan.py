"""The player's clan, for a preview that has no save: the clan New Game
starts with, or the one of a battery save, and the pick of `select_unit`.

    python -m ffta.scene.clan ASSETS [--sav SAV [--slot N]]

`data` is an assetdata.AssetData (or wsdata.WsData, with its edits): the ROM
is not read.  A romdata.RomData also works.

The starting clan is encounter 28's unit list (units.tsv; the game's New Game,
0x0800977C).  Facts: docs/formats/save.md, "The clan".
"""
import csv
import os
import sys

from ffta import savefile

NEW_GAME = 28                       # the encounter New Game makes the clan of
GENERIC = 1                         # unit +4: no special record
MARCHE = 2
# unit +0x28.  ON_MAP: has a map object (func_0809716C); GUEST: fights beside
# the clan, not of it (`place` side 2, the story characters of some encounters)
ON_MAP, SELECTED, JUDGE, GUEST, ENEMY = 0x1, 0x400, 0x1000, 0x2000, 0x8000
UNFIT = ENEMY | GUEST | JUDGE       # `select_unit` 254, 255 pass these over
FIRST_FIT, FIRST_FIT_GENERIC = 255, 254
STORY = (4, 9, 10, 12, 94)          # special units 254 passes over as well
UNITS = 24                          # records of the clan
# story flag set while the special unit is in the clan (0x08080824 sets it on
# joining, 0x08086EFC clears it on dismissal); scripts test it after `recruit`
IN_CLAN_FLAG = {10: 0x258, 9: 0x259, 4: 0x25A, 12: 0x25B, 94: 0x25C}
ENGINE_EDITOR = ('engine', 'editor')
NAME_DRAWS = 4                      # tries for a name no unit has


def name_pool(race):
    """The ids of names/people.tsv a generic unit of `race` (unit +6, job
    +4) is named from (func_080C9E00)."""
    if race > 5:
        return range(500, 725)
    return range(310, 500) if race == 4 else range(310)


def draw_name(race, rand, taken=()):
    """The name id the game gives a joiner: `rand()` is 0..0x7FFF, `taken`
    the ids the clan and the battle's units have.  The fourth try stands."""
    pool = name_pool(race)
    for _ in range(NAME_DRAWS):
        found = pool[rand() % len(pool)]
        if found not in taken:
            break
    return found


class Member:
    """One unit of the clan.  `slot` is its place in the save's 24 records.
    `record` is the rest of the unit's record (RECORD's names, `items` and
    `abilities`); from New Game a random number is (low, high)."""

    def __init__(self, slot, special, job, job2=0, flags=0, name='',
                 record=None):
        self.slot, self.special = slot, special
        self.job, self.job2 = job, job2
        self.flags, self.name = flags, name
        self.record = record or {}

    @property
    def actor(self):
        """The id a script names this unit by, None for a generic one."""
        return self.special if self.special > GENERIC else None

    def __repr__(self):
        return 'Member(%d, %d, job %d, flags 0x%04X, %r)' % (
            self.slot, self.special, self.job, self.flags, self.name)


# ---------------------------------------------------------------- the record
# docs/formats/save.md, "The clan".  FFTA has no job levels: what a job asks
# for is a count of mastered action abilities (func_080C8A24).

RECORD = {                          # name: (offset, size) in the 0x108 bytes
    'own_job': (0x05, 1), 'race': (0x06, 1), 'level': (0x09, 1),
    'exp': (0x0A, 1), 'hp': (0x18, 2), 'hp_max': (0x1A, 2), 'mp': (0x1C, 2),
    'mp_max': (0x1E, 2), 'attack': (0x20, 2), 'defence': (0x22, 2),
    'power': (0x24, 2), 'resistance': (0x26, 2), 'speed': (0xD2, 2),
    'command': (0x35, 1), 'command2': (0x36, 1), 'reaction': (0x3A, 1),
    'support': (0x3B, 1), 'combo': (0x3C, 1), 'movement_change': (0x3D, 1),
    'jp': (0xD6, 2),
}
ITEMS_AT, ITEM_SLOTS = 0x2A, 5
ABILITIES_AT = 0x40                 # one byte per entry of the race's list
TAUGHT, AP = 0x80, 0x7F             # of that byte: usable now; AP / 10
GIVEN = 100                         # AP of an ability a unit starts with
# the learn-list entries 080C9ED8 gives each race's units
ENTRIES = (0, 142, 77, 95, 85, 88)
SELECTED_SLOTS = {'reaction': 2, 'support': 3, 'combo': 5}   # entry type
ACTION = 1
TWINS = {0x1A: 0x21, 0x21: 0x1A}    # race 4: one ability in two jobs
BOOTS = 0x1B                        # item type
ANY_JOB = 0xFF                      # grant: not an ability, +0x3D
STATS = ('hp', 'mp', 'speed', 'attack', 'defence', 'power', 'resistance')


class Tables:
    """What the record's rules read: jobs, items and grants.tsv, learn.tsv."""

    def __init__(self, jobs, items, grants, learn):
        self.jobs, self.items = jobs, items
        self.grants, self._learn = grants, learn

    def entry(self, race, entry):
        """(type, AP needed / 10) of an entry of a race's learn list."""
        found = self._learn.get((race, entry))
        if found is None:
            raise ValueError('race %d has no ability %d' % (race, entry))
        return found

    def teaches(self, item, job):
        """[entry] `item` teaches a unit of `job`, and the +0x3D it sets or
        None."""
        row = self.items.get(item)
        if not row:
            return [], None
        grant = self.grants.get(row['grant'], {})
        pairs = [(grant['job%d' % i], grant['entry%d' % i])
                 for i in range(grant.get('count', 0))]
        change = [e for j, e in pairs if j == ANY_JOB]
        return ([e for j, e in pairs if j == job],
                change[-1] if change else None)


def _numbers(rows):
    return {int(r['id']): {k: int(v) for k, v in r.items()
                           if k != 'name' and str(v).lstrip('-').isdigit()}
            for r in rows if str(r['id']).isdigit()}


def tables(data):
    """Tables of an AssetData, WsData or RomData."""
    if hasattr(data, 'rom'):
        from ffta.gamedata import learn, stats
        jobs, items, grants = (_numbers(stats.rows(data.rom, t))
                               for t in ('jobs', 'items', 'grants'))
        lists = {}
        for race, (address, count) in enumerate(learn._lists(data.rom)):
            for i in range(count):
                row = learn._row(data.rom, address, i)
                lists[race, i] = (row['type'], row['ap'] // 10)
    else:
        jobs, items, grants = (
            _numbers(_sheet(data, 'stats', t + '.tsv'))
            for t in ('jobs', 'items', 'grants'))
        lists = {(int(r['race']), int(r['entry'])):
                 (int(r['type']), int(r['ap']) // 10)
                 for r in _sheet(data, 'learn.tsv')}
    return Tables(jobs, items, grants, lists)


def mastered(record, tables_, entry):
    need = tables_.entry(record['race'], entry)[1]
    return record['abilities'].get(entry, 0) & AP >= need


def usable(record, tables_, entry):
    """Mastered, or taught by what the unit carries."""
    return bool(record['abilities'].get(entry, 0) & TAUGHT
                or mastered(record, tables_, entry))


def mastered_by_job(record, tables_):
    """{job: (action abilities mastered, how many)} for the race's jobs."""
    out = {}
    for job, row in sorted(tables_.jobs.items()):
        first, last = row.get('first_ability', 0), row.get('last_ability', 0)
        if (row.get('race') != record['race'] or not first
                or job > 43):               # the jobs 080C8A24 walks
            continue
        actions = [i for i in range(first, last + 1)
                   if tables_.entry(record['race'], i)[0] == ACTION]
        out[job] = (sum(mastered(record, tables_, i) for i in actions),
                    len(actions))
    return out


def _twin(record, entry):
    if record['race'] == 4 and entry in TWINS:
        record['abilities'][TWINS[entry]] = record['abilities'].get(entry, 0)


def _teach(record, tables_, item, job):
    """func_080CCF44: what carrying `item` sets."""
    entries, change = tables_.teaches(item, job)
    for entry in entries:
        record['abilities'][entry] = record['abilities'].get(entry, 0) | TAUGHT
        _twin(record, entry)
    if change is not None:
        record['movement_change'] = change


def _taught(record, tables_, entry, job):
    """func_080CD1FC: does anything carried teach `entry`."""
    wanted = {entry}
    if record['race'] == 4 and entry in TWINS:
        wanted.add(TWINS[entry])
    return any(wanted & set(tables_.teaches(item, job)[0])
               for item in record['items'] if item)


def forget(record, tables_, entry, job):
    """What an ability that is neither mastered nor taught any more loses."""
    if mastered(record, tables_, entry) or _taught(record, tables_, entry, job):
        return
    for name in ('combo', 'support', 'reaction'):
        if record[name] == entry:
            record[name] = 0
            break
    record['abilities'][entry] = record['abilities'].get(entry, 0) & AP
    _twin(record, entry)


def equip(record, tables_, job, place, item):
    """func_080CAF78: `item` (0 for none) into place 0..4 of a unit's items.
    The bag's counts are the caller's."""
    old = record['items'][place]
    if old == item:
        return
    if old:
        entries, change = tables_.teaches(old, job)
        record['items'][place] = 0
        for entry in entries:
            forget(record, tables_, entry, job)
        if change is not None and tables_.items[old].get('type') == BOOTS:
            record['movement_change'] = 0
    record['items'][place] = item
    _teach(record, tables_, item, job)


def read_record(unit):
    """`record` of a Member from the 0x108 bytes of a unit."""
    out = {name: savefile.get(unit, off, size)
           for name, (off, size) in RECORD.items()}
    out['items'] = [savefile.get(unit, ITEMS_AT + 2 * i, 2)
                    for i in range(ITEM_SLOTS)]
    race = out['race']
    out['abilities'] = {
        i: unit[ABILITIES_AT + i]
        for i in range(ENTRIES[race] if race < len(ENTRIES) else 0)
        if unit[ABILITIES_AT + i]}
    return out


def write_record(unit, record):
    """Put `record` back into the 0x108 bytes of a unit."""
    for name, (off, size) in RECORD.items():
        savefile.put(unit, off, size, record[name])
    for i, item in enumerate(record['items']):
        savefile.put(unit, ITEMS_AT + 2 * i, 2, item)
    for entry, value in record['abilities'].items():
        unit[ABILITIES_AT + entry] = value


class Clan:
    def __init__(self, members, name=''):
        self.members = sorted(members, key=lambda m: m.slot)
        self.name = name

    def by_special(self, ident):
        return next((m for m in self.members
                     if ident > GENERIC and m.special == ident), None)

    def flagged(self):
        """The unit actor id 255 names (func_081255C8)."""
        return next((m for m in self.members if m.flags & SELECTED), None)

    def join(self, special, job, name=''):
        """An accepted `recruit`: the unit in the first empty record, or None
        when the 24 are taken (func_080802E4).  Set the story flag
        IN_CLAN_FLAG[special] with it."""
        taken = {m.slot for m in self.members}
        slot = next((i for i in range(UNITS) if i not in taken), None)
        if slot is None:
            return None
        member = Member(slot, special, job, name=name)
        self.members.append(member)
        self.members.sort(key=lambda m: m.slot)
        return member

    def dismiss(self, member):
        """The clan menu's dismissal: the record is emptied.  Returns the
        story flag to clear, or None (func_080868D4)."""
        self.members.remove(member)
        return IN_CLAN_FLAG.get(member.special)

    def unselect(self):
        """`maptype 1` forgets who `select_unit` flagged (0x08123F60)."""
        for member in self.members:
            member.flags &= ~SELECTED

    def select(self, ident, on_map):
        """`select_unit 254 n`, `255 n` (0x0812260C): flag a member and
        return it, or None.  `on_map` is the units on the map, in the order
        their map objects were made, each a Member or a (actor id, unit flags).

        With Marche on the map the clan's first record is flagged, whatever
        the rest; else the first fit unit on the map, if it is a member."""
        found = [(u, u.special, u.flags) if isinstance(u, Member)
                 else (self.by_special(u[0]), u[0], u[1]) for u in on_map]
        if any(special == MARCHE for _, special, _ in found):
            chosen = next((m for m in self.members if m.slot == 0), None)
        else:
            chosen = next(
                (member for member, special, flags in found
                 if not flags & UNFIT
                 and not (ident == FIRST_FIT_GENERIC and special in STORY)),
                None)
        if chosen:
            chosen.flags |= SELECTED
        return chosen


# ---------------------------------------------------------------- the files

def _sheet(data, *parts):
    """[{column: text}] of a spreadsheet of the export, a workspace's own file
    first; [] when there is none."""
    ws = getattr(data, '_ws', None)
    path = ws.at('/'.join(parts)) if ws else None
    if not (path and os.path.isfile(path)):
        path = data._at(*parts)
    if not os.path.isfile(path):
        return []
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(
            (x for x in f if not x.startswith('#')), delimiter='\t',
            quoting=csv.QUOTE_NONE))


def _name(data, table, index):
    """Name `index` of names/`table`.tsv."""
    if hasattr(data, 'rom'):
        from ffta.gamedata import names
        found = names.read(data.rom, table)
        return found[index] if index < len(found) else ''
    return next((r.get('text') or '' for r in _sheet(
        data, 'names', table + '.tsv') if int(r['id']) == index), '')


def _record(data, ident):
    """(name id, start job) of a special unit."""
    if hasattr(data, 'rom'):
        from ffta.gamedata import specials
        row = specials.read_specials(data.rom).get(ident)
    else:
        row = data._special(ident)
    if not row:
        return 0, 0
    return int(row['name_id']), int(row['start_job'])


def _second_job(data, ident):
    if hasattr(data, 'rom'):
        from ffta.gamedata import specials
        row = specials.read_specials(data.rom).get(ident)
    else:
        row = data._special(ident)
    return int(row['second_job']) if row else 0


def player_bank(data, job):
    """The palette bank a job is drawn in on the player's side: the low half
    of job +0x0B (`RomData.job` gives the enemy's, the high half)."""
    if hasattr(data, 'rom'):
        from ffta.gfx import portraits
        return portraits.job_records(data.rom)[job]['sprite_palette'] & 15
    job = getattr(data, '_jobs', {}).get(job, job)      # an added job's copy
    for row in _sheet(data, *ENGINE_EDITOR, 'job_looks.tsv'):
        if int(row['id']) == job:
            return int(row['sprite_palette']) & 15
    return 0


def sprite(data, member):
    """(sprite set, palette bank, own palette) of a member, or None."""
    if member.special > GENERIC:
        number, bank, own = data.special(member.special)
    else:
        job = data.job(member.job)
        if job is None:
            return None
        number, bank, own = job['sprite'], player_bank(data, member.job), 0
    return None if number == 0xFFFF else (number, bank, own)


SKILL_TOP = 99                       # clan level and clan skill levels
CLAN_EXP_FLAG = 0x203                # set by event 18, tested at 0x08049436


def reward(clan_levels, gains, level_rows):
    """What a won mission does to the clan's level and eight skills.
    `clan_levels` is nine [level, points], the clan's first (save 0x21B4);
    `gains` the mission's nine exp_* (+0x2A..0x32); `level_rows(level)` the
    eight skill levels that reaching a clan level gives (clan_levels.tsv).
    Returns the new nine (0x08049500, 0x08046854).  The game does it only
    while story flag CLAN_EXP_FLAG is set."""
    out = [list(pair) for pair in clan_levels]
    bonus = [0] * 8

    def trained(pair, gain):
        level, points = pair[0], (pair[1] + gain) & 0xFF
        if points > 99:
            level, points = level + 1, points % 100
        return [level, points]

    if out[0][0] < SKILL_TOP:
        after = trained(out[0], gains[0])
        if after[0] > out[0][0]:
            bonus = level_rows(after[0])
        out[0] = after
    else:
        out[0] = [out[0][0], 0]
    for i in range(8):
        level, points = out[i + 1]
        if level >= SKILL_TOP:
            out[i + 1] = [level, 0]
            continue
        level, points = trained(out[i + 1], gains[i + 1])
        level = (level + bonus[i]) & 0xFF
        out[i + 1] = [SKILL_TOP, 0] if level >= SKILL_TOP else [level, points]
    return out


def _units(data, encounter):
    """[{column: text}] of the units of an encounter, units.tsv's columns."""
    if hasattr(data, 'rom'):
        from ffta.battle import unitsheet
        from ffta.core.build import RomBuilder
        return [{k: str(v) for k, v in unitsheet.fields(u).items()}
                for u in RomBuilder(data.rom).get_units(encounter)]
    return [r for r in _sheet(data, 'units', 'units.tsv')
            if int(r['encounter']) == encounter and r['kind'] != '-']


def _stat(row, name, levels):
    """(low, high) of a stat of a new unit (func_080C9644, func_080C9B8C):
    the job's base, plus a twentieth, less up to two either way, then a
    growth per level with a tenth's chance of one more."""
    base = row[name]
    low, high = base - base // 20, base + 3 * (base // 20)
    if name in ('hp', 'mp') and not high:
        low = high = 10
    if low:
        grow = row['grow_' + name]
        low = min(999, low + levels[0] * (grow // 10))
        high = min(999, high + levels[1] * (grow // 10 + (grow % 10 > 0)))
    return low, high


def new_record(data, tables_, row, special, job, job2, average=1):
    """The record New Game gives a unit of units.tsv row `row`.  Levels and
    stats are (low, high); `average` is the clan's level before it."""
    own = job
    if special != GENERIC:
        found = data.rom if hasattr(data, 'rom') else None
        if found is not None:
            from ffta.gamedata import specials
            own = int(specials.read_specials(found)[special]['job'])
        else:
            own = int(data._special(special)['job'])
    redirect = tables_.jobs[own].get('redirect', 0)
    stats_job = job if redirect == 0xFF else redirect or own
    base = tables_.jobs[stats_job]
    record = {name: 0 for name in RECORD}
    record.update(own_job=own, race=base['race'], items=[0] * ITEM_SLOTS,
                  abilities={})
    level = int(row['level'])
    low, high = (level, level) if level else (max(1, average - 1),
                                              average + 1)
    spread = int(row['level_random'])
    low, high = min(50, low), min(50, high + spread)
    record['level'] = low if low == high else (low, high)
    for name in STATS:
        value = _stat(base, name, (low - 1, high - 1))
        value = value[0] if value[0] == value[1] else value
        record[name] = value
    for name in ('hp', 'mp'):
        record[name + '_max'] = record[name]
    record['command'] = base.get('command_set', 0)
    if job2:
        record['command2'] = tables_.jobs[job2].get('command_set', 0)
    record['items'] = [int(row['equip%d' % i]) for i in range(ITEM_SLOTS)]
    for item in record['items']:
        if item:
            _teach(record, tables_, item, job)
    entries = ENTRIES[record['race']] if record['race'] < len(ENTRIES) else 0
    mask = bytes.fromhex(row['abilities'])
    for i in range(1, entries):
        if mask[(i - 1) // 8] >> (i - 1) % 8 & 1:
            record['abilities'][i] = TAUGHT | GIVEN
            _twin(record, i)
    record['reaction'] = int(row['reaction'])
    record['support'] = int(row['support'])
    if special == MARCHE:
        record['combo'] = 11
    innate = base.get('innate_ability', 0)
    if innate:
        record['abilities'][innate] = TAUGHT | GIVEN
    return record


def new_game(data):
    """The clan New Game starts with.  A generic member's name is drawn at
    random by the game (func_080C9E00): here it has none.  Stats are random
    too: `record` holds their (low, high)."""
    members, rules = [], tables(data)
    for slot, row in enumerate(_units(data, NEW_GAME)):
        kind, job = int(row['kind']), int(row['job'])
        flags, job2 = int(row['flags']), int(row['job2'])
        name = ''
        if kind != GENERIC:
            name_id, start_job = _record(data, kind)
            if not job:
                job, job2 = start_job, _second_job(data, kind)
            if name_id:
                name = _name(data, 'characters', name_id)
        if kind >= 0x14 and kind <= 0x17:       # as func_080C9644 does
            flags |= JUDGE
        record = new_record(data, rules, row, kind, job, job2)
        members.append(Member(slot, kind, job, job2, flags, name, record))
    return Clan(members)


def from_save(data, sav, slot=None):
    """The clan of a battery save (bytes of the .sav).  `slot` 0, 1 or 2 (the
    battle save); by default the newer of 0 and 1."""
    found = savefile.newest(sav)
    if slot is None:
        usable = [c for n, c in found.items() if n < 2 and c.data is not None]
        if not usable:
            raise ValueError('the save holds no game')
        copy = max(usable, key=lambda c: c.counter)
    else:
        copy = found.get(slot)
        if copy is None or copy.data is None:
            raise ValueError('save slot %d: %s' % (
                slot, copy.error if copy else 'empty'))
    return from_ram(data, copy.data)


def from_ram(data, ram):
    """The clan of the game's memory from 0x02000000, which a save copies."""
    members = []
    for i in range(savefile.UNIT_COUNT):
        at = savefile.UNIT + i * savefile.UNIT_STRIDE
        unit = ram[at:at + savefile.UNIT_STRIDE]
        if not unit[4]:
            continue
        index = savefile.get(unit, 0, 4)
        kind = unit[0x106]
        if index >= 0x02000000:         # in memory: a pointer, not an index
            name = ''
        elif kind == 0:
            name = _name(data, 'people', index)
        elif kind == 1:
            name = _name(data, 'characters', index)
        else:
            name = savefile.read_name(ram, savefile.MARCHE_NAME)
        members.append(Member(i, unit[4], unit[7], unit[8],
                              savefile.get(unit, 0x28, 2), name,
                              read_record(unit)))
    return Clan(members, savefile.read_name(ram, savefile.CLAN_NAME))


def main(argv):
    from ffta.scene import assetdata
    argv = list(argv)
    slot = sav = None
    if '--slot' in argv:
        at = argv.index('--slot')
        slot = int(argv[at + 1])
        del argv[at:at + 2]
    if '--sav' in argv:
        at = argv.index('--sav')
        sav = argv[at + 1]
        del argv[at:at + 2]
    if len(argv) != 1:
        print(__doc__)
        return 2
    data = assetdata.AssetData(argv[0])
    if sav:
        with open(sav, 'rb') as f:
            clan = from_save(data, f.read(), slot)
    else:
        clan = new_game(data)
    print('clan %r' % clan.name)
    for m in clan.members:
        print('%2d  unit %3d  job %3d  %3d  flags 0x%04X  sprite %s  %s' % (
            m.slot, m.special, m.job, m.job2, m.flags, sprite(data, m),
            m.name))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
