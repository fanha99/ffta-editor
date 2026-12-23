"""The player's clan, for a preview that has no save: the clan New Game
starts with, or the one of a battery save, and the pick of `select_unit`.

    python -m ffta.scene.clan ASSETS [--sav SAV [--slot N]]

`data` is an assetdata.AssetData (or wsdata.WsData, with its edits): the ROM
is not read.  A romdata.RomData also works.

The starting clan is encounter 28's unit list (units.tsv; the game's New Game,
0x0800977C).  Facts: docs/formats/save.md, "The clan".
"""
import copy
import csv
import os
import sys

from ffta import savefile

# The numbers that are the game's to change (New Game's seed, the generator,
# the generic names, the story units and their flags) are clan/rules.tsv of the
# export: numbers(data).  docs/formats/save.md, "The clan's numbers".
NEW_GAME = 28                       # the encounter New Game makes the clan of
GENERIC = 1                         # unit +4: no special record
MARCHE = 2
# unit +0x28.  ON_MAP: has a map object (func_0809716C); GUEST: fights beside
# the clan, not of it (`place` side 2, the story characters of some encounters)
ON_MAP, SELECTED, JUDGE, GUEST, ENEMY = 0x1, 0x400, 0x1000, 0x2000, 0x8000
UNFIT = ENEMY | GUEST | JUDGE       # `select_unit` 254, 255 pass these over
FIRST_FIT, FIRST_FIT_GENERIC = 255, 254
UNITS = 24                          # records of the clan
ENGINE_EDITOR = ('engine', 'editor')


def name_pool(numbers_, race):
    """The ids of names/people.tsv a generic unit of `race` (unit +6, job
    +4) is named from (func_080C9E00)."""
    who = 'other' if race > 5 else 'viera' if race == 4 else 'human'
    first = numbers_[who + '_name_first']
    return range(first, first + numbers_[who + '_name_count'])


def draw_name(numbers_, race, rand, taken=()):
    """The name id the game gives a joiner: `rand()` is 0..0x7FFF, `taken`
    the ids the clan and the battle's units have.  The last try stands."""
    pool = name_pool(numbers_, race)
    for _ in range(numbers_['name_tries']):
        found = pool[rand() % len(pool)]
        if found not in taken:
            break
    return found


class Member:
    """One unit of the clan.  `slot` is its place in the save's 24 records.
    `record` is the rest of the unit's record (RECORD's names, `items` and
    `abilities`)."""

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
    'jp': (0xD6, 2), 'red_cards': (0x102, 1), 'yellow_cards': (0x103, 1),
}
ITEMS_AT, ITEM_SLOTS = 0x2A, 5
ABILITIES_AT = 0x40                 # one byte per entry of the race's list
TAUGHT, AP = 0x80, 0x7F             # of that byte: usable now; AP / 10
GIVEN = 100                         # AP of an ability a unit starts with
SELECTED_SLOTS = {'reaction': 2, 'support': 3, 'combo': 5}   # entry type
ACTION = 1
BOOTS = 0x1B                        # item type
ANY_JOB = 0xFF                      # grant: not an ability, +0x3D
STATS = ('hp', 'mp', 'speed', 'attack', 'defence', 'power', 'resistance')
ROLLED = ('hp', 'mp', 'attack', 'defence', 'power', 'resistance', 'speed')
NEW_GAME_LITERAL = 0x08009858       # encounter record 1, New Game's own pointer


class Rand:
    """The game's generator: `next` func_08002804, `spread` func_08002838.
    Seeded as New Game seeds it unless `seed` says otherwise."""

    def __init__(self, numbers_, seed=None):
        self.multiplier = numbers_['rand_multiplier']
        self.increment = numbers_['rand_increment']
        self.state = numbers_['new_game_seed'] if seed is None else seed

    def next(self):
        self.state = (self.state * self.multiplier
                      + self.increment) & 0xFFFFFFFF
        return self.state >> 16 & 0x7FFF

    def spread(self, width):
        """-width..width, the middle likeliest: four draws."""
        a, b, c, d = (self.next() % (width + 1) for _ in range(4))
        total = a + b - c - d
        return -(-total // 2) if total < 0 else total // 2


class Tables:
    """What the record's rules read: jobs, items and grants.tsv, learn.tsv."""

    def __init__(self, jobs, items, grants, learn, numbers_):
        self.jobs, self.items = jobs, items
        self.grants, self._learn = grants, learn
        self.numbers = numbers_

    def count(self, race):
        """Entries of a race's learn list, the empty first one included
        (func_080C9ED8)."""
        return sum(1 for r, _ in self._learn if r == race)

    def twin(self, race, entry):
        """The other entry that is the same ability as `entry`, or None."""
        n = self.numbers
        a, b = n['twin_entry_a'], n['twin_entry_b']
        if race != n['twin_race'] or entry not in (a, b):
            return None
        return b if entry == a else a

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


def _by_id(rows):
    return {int(r['id']): {k: int(v) for k, v in r.items()
                           if k != 'name' and str(v).lstrip('-').isdigit()}
            for r in rows if str(r['id']).isdigit()}


def _once(data, key, make):
    """`make()` once per source of data (reading the ROM's tables is slow)."""
    found = data.__dict__.get(key)
    if found is None:
        found = data.__dict__[key] = make()
    return found


def _rom_records(rom, table):
    """{id: {field: value}} of a stats.py table, without the names."""
    from ffta.gamedata import index, stats
    _, stride, count, fields, _ = stats.TABLES[table]
    base = index.address(rom, table) - 0x08000000
    count = index.counts(rom)[0].get(table, count)
    out = {}
    for i in range(count):
        rec = rom[base + i * stride:][:stride]
        out[i] = {f[0]: stats.read_field(rec, f) for f in fields}
    if table == 'items':                        # those past the shipped ones
        for i in index.new_items(rom):
            rec = rom[base + i * stride:][:stride]
            out[stats._file_item(i, [i])] = {
                f[0]: stats.read_field(rec, f) for f in fields}
    return out


def _make_tables(data):
    if hasattr(data, 'rom'):
        from ffta.gamedata import learn
        jobs, items, grants = (_rom_records(data.rom, t)
                               for t in ('jobs', 'items', 'grants'))
        lists = {}
        for race, (address, count) in enumerate(learn._lists(data.rom)):
            for i in range(count):
                row = learn._row(data.rom, address, i)
                lists[race, i] = (row['type'], row['ap'] // 10)
    else:
        jobs, items, grants = (
            _by_id(_sheet(data, 'stats', t + '.tsv'))
            for t in ('jobs', 'items', 'grants'))
        lists = {(int(r['race']), int(r['entry'])):
                 (int(r['type']), int(r['ap']) // 10)
                 for r in _sheet(data, 'learn.tsv', keys=('race', 'entry'))}
    return Tables(jobs, items, grants, lists, numbers(data))


def _make_numbers(data):
    if hasattr(data, 'rom'):
        from ffta.gamedata import clanrules
        return clanrules.read(data.rom)
    found = {r['id']: int(r['value'])
             for r in _sheet(data, 'clan', 'rules.tsv')}
    if not found:
        raise ValueError('no clan/rules.tsv: export the assets again')
    return found


def numbers(data):
    """{id: value} of clan/rules.tsv."""
    return _once(data, '_clan_numbers', lambda: _make_numbers(data))


def tables(data):
    """Tables of an AssetData, WsData or RomData."""
    return _once(data, '_clan_tables', lambda: _make_tables(data))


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


def panel(record, tables_, job):
    """The numbers the Party menu shows of a unit (0x08075620): what it stores
    is in `record`, these are reckoned from the job and what it carries."""
    base = tables_.jobs[job]
    carried = [tables_.items[i] for i in record['items'] if i]

    def total(value, name, top=None):
        value += sum(item.get(name, 0) for item in carried)
        return max(0, value if top is None else min(top, value))

    change = record['movement_change']
    return {
        'move': total(base['move'] + (change == 1), 'move'),
        'jump': total(base['jump'] + {2: 1, 3: 2}.get(change, 0), 'jump'),
        'evade': total(base['evade'], 'evade', 100),
        'attack': total(record['attack'], 'attack', 999),
        'defence': total(record['defence'], 'defence', 999),
        'power': total(record['power'], 'magic', 999),
        'resistance': total(record['resistance'], 'resistance', 999),
        'speed': total(record['speed'], 'speed'),
    }


def _twin(record, tables_, entry):
    other = tables_.twin(record['race'], entry)
    if other is not None:
        record['abilities'][other] = record['abilities'].get(entry, 0)


def _teach(record, tables_, item, job):
    """func_080CCF44: what carrying `item` sets."""
    entries, change = tables_.teaches(item, job)
    for entry in entries:
        record['abilities'][entry] = record['abilities'].get(entry, 0) | TAUGHT
        _twin(record, tables_, entry)
    if change is not None:
        record['movement_change'] = change


def _taught(record, tables_, entry, job):
    """func_080CD1FC: does anything carried teach `entry`."""
    wanted = {entry}
    other = tables_.twin(record['race'], entry)
    if other is not None:
        wanted.add(other)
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
    _twin(record, tables_, entry)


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


def read_record(unit, tables_):
    """`record` of a Member from the 0x108 bytes of a unit."""
    out = {name: savefile.get(unit, off, size)
           for name, (off, size) in RECORD.items()}
    out['items'] = [savefile.get(unit, ITEMS_AT + 2 * i, 2)
                    for i in range(ITEM_SLOTS)]
    out['abilities'] = {
        i: unit[ABILITIES_AT + i]
        for i in range(tables_.count(out['race']))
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
    def __init__(self, members, numbers_, name=''):
        self.members = sorted(members, key=lambda m: m.slot)
        self.numbers, self.name = numbers_, name

    def flag_of(self, special):
        """The story flag set while special unit `special` is in the clan
        (scripts test it after `recruit`), or None."""
        return self.numbers.get('flag_in_clan_%d' % special)

    def story(self):
        """The special units `select_unit 254` passes over."""
        return {v for k, v in self.numbers.items()
                if k.startswith('select_skips_')}

    def by_special(self, ident):
        return next((m for m in self.members
                     if ident > GENERIC and m.special == ident), None)

    def flagged(self):
        """The unit actor id 255 names (func_081255C8)."""
        return next((m for m in self.members if m.flags & SELECTED), None)

    def join(self, special, job, name=''):
        """An accepted `recruit`: the unit in the first empty record, or None
        when the 24 are taken (func_080802E4).  Set the story flag
        flag_of(special) with it."""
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
        return self.flag_of(member.special)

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
                 and not (ident == FIRST_FIT_GENERIC
                          and special in self.story())),
                None)
        if chosen:
            chosen.flags |= SELECTED
        return chosen


# ---------------------------------------------------------------- the files

def _read(path):
    """[{column: text}] of a spreadsheet, [] when there is none."""
    if not os.path.isfile(path):
        return []
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(
            (x for x in f if not x.startswith('#')), delimiter='\t',
            quoting=csv.QUOTE_NONE))


def _sheet(data, *parts, keys=('id',)):
    """The rows of a spreadsheet of the export, a workspace's edits over
    them: its rows may be only some, its cells empty; a row with a `copy`
    column starts as that one, a new last unit as the one before it."""
    out = {tuple(r.get(k) for k in keys): r for r in _read(data._at(*parts))}
    ws = getattr(data, '_ws', None)
    path = ws.at('/'.join(parts)) if ws else None
    for row in _read(path) if path else []:
        key = tuple(row.get(k) for k in keys)
        base = out.get(key)
        if base is None:
            if row.get('copy'):
                base = out.get((row['copy'],), {})
            elif len(keys) == 2 and str(row[keys[1]]).isdigit():
                base = out.get((key[0], str(int(key[1]) - 1)), {})
            else:
                base = {}
        cells = {k: v for k, v in row.items() if v not in (None, '')}
        for k, v in cells.items():
            if v.lower().startswith(('0x', '-0x')) and k != 'abilities':
                cells[k] = str(int(v, 0))
        out[key] = {**base, **cells}
    return list(out.values())


def _name(data, table, index):
    """Name `index` of names/`table`.tsv."""
    if hasattr(data, 'rom'):
        from ffta.gamedata import names
        found = names.read(data.rom, table)
        return found[index] if index < len(found) else ''
    return next((r.get('text') or '' for r in _sheet(
        data, 'names', table + '.tsv') if int(r['id']) == index), '')


def _special_row(data, ident):
    """{column: value} of a special unit's record, or None."""
    if hasattr(data, 'rom'):
        from ffta.gamedata import specials
        return _once(data, '_clan_specials',
                     lambda: specials.read_specials(data.rom)).get(ident)
    return data._special(ident)


def _record(data, ident):
    """(name id, start job) of a special unit."""
    row = _special_row(data, ident)
    if not row:
        return 0, 0
    return int(row['name_id']), int(row['start_job'])


def story_job(data, unit):
    """The job story recruit `unit` joins with, or None."""
    if hasattr(data, 'rom'):
        from ffta.gamedata import stats
        rows = stats.code_rows(data.rom, 'story_recruits')
    else:
        rows = _sheet(data, 'stats', 'story_recruits.tsv')
    return next((int(r['job']) for r in rows if int(r['unit']) == unit), None)


def _second_job(data, ident):
    row = _special_row(data, ident)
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


def reward(clan_levels, gains, level_rows):
    """What a won mission does to the clan's level and eight skills.
    `clan_levels` is nine [level, points], the clan's first (save 0x21B4);
    `gains` the mission's nine exp_* (+0x2A..0x32); `level_rows(level)` the
    eight skill levels that reaching a clan level gives (clan_levels.tsv).
    Returns the new nine (0x08049500, 0x08046854).  The game does it only
    while story flag flag_clan_experience is set."""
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
        rom = data.rom                  # as New Game reaches it, built or not
        first = savefile.get(rom, NEW_GAME_LITERAL - 0x08000000, 4)
        record = first - 0x08000000 + (encounter - 1) * 0x28
        count = savefile.get(rom, record, 2)
        at = savefile.get(rom, record + 4, 4) - 0x08000000
        return [{k: str(v) for k, v in unitsheet.fields(
            bytes(rom[at + 0x30 * i:at + 0x30 * (i + 1)])).items()}
            for i in range(count)]
    return [r for r in _sheet(data, 'units', 'units.tsv',
                              keys=('encounter', 'unit'))
            if int(r['encounter']) == encounter and r['kind'] != '-']


def new_record(data, tables_, row, special, job, job2, rand, average=1):
    """The record New Game gives a unit of units.tsv row `row`, rolled with
    `rand` in the order of func_080C9644 and func_080C9B8C.  `average` is
    what 080CA078 finds for the clan before it."""
    own = job
    if special != GENERIC:
        own = int(_special_row(data, special)['job'])
    redirect = tables_.jobs[own].get('redirect', 0)
    stats_job = job if redirect == 0xFF else redirect or own
    base = tables_.jobs[stats_job]
    record = {name: 0 for name in RECORD}
    record.update(own_job=own, race=base['race'], items=[0] * ITEM_SLOTS,
                  abilities={})
    for name in ROLLED:
        part = base[name] // 20
        value = base[name] + part - rand.spread(part * 2)
        if name in ('hp', 'mp') and not value:
            value = 10
        record[name] = value
    level = int(row['level'])
    if not level:
        level = max(1, average - 1 + rand.next() % 3)
    if int(row['level_random']):
        level = max(1, level + rand.next() % (int(row['level_random']) + 1))
    record['level'] = 1
    for _ in range(1, level):
        if record['level'] >= 50:
            break
        record['level'] += 1
        for name in STATS:
            if not record[name]:
                continue
            grow = base['grow_' + name]
            record[name] += grow // 10
            if grow % 10 and rand.next() % 10 < grow % 10:
                record[name] += 1
            record[name] = min(999, record[name])
    for name in ('hp', 'mp'):
        record[name + '_max'] = record[name]
    record['command'] = base.get('command_set', 0)
    if job2:
        record['command2'] = tables_.jobs[job2].get('command_set', 0)
    record['items'] = [int(row['equip%d' % i]) for i in range(ITEM_SLOTS)]
    for item in record['items']:
        if item:
            _teach(record, tables_, item, job)
    mask = bytes.fromhex(row['abilities'])
    for i in range(1, tables_.count(record['race'])):
        if mask[(i - 1) // 8] >> (i - 1) % 8 & 1:
            record['abilities'][i] = TAUGHT | GIVEN
            _twin(record, tables_, i)
    record['reaction'] = int(row['reaction'])
    record['support'] = int(row['support'])
    if special == MARCHE:
        record['combo'] = tables_.numbers['marche_combo']
    innate = base.get('innate_ability', 0)
    if innate:
        record['abilities'][innate] = TAUGHT | GIVEN
    return record


def new_game(data):
    """A fresh Clan: _new_game's, which is worked out once per `data`."""
    return copy.deepcopy(_once(data, '_clan_new', lambda: _new_game(data)))


def _new_game(data):
    """The clan New Game starts with, names and numbers as the game rolls
    them: it seeds its generator with 1 first, so every new game is the same."""
    members, rules = [], tables(data)
    rand = Rand(rules.numbers)
    taken = []                              # the people ids drawn so far
    for slot, row in enumerate(_units(data, NEW_GAME)):
        kind, job = int(row['kind']), int(row['job'])
        flags, job2 = int(row['flags']), int(row['job2'])
        name, name_id = '', 0
        if kind != GENERIC:
            name_id, start_job = _record(data, kind)
            if not job:
                job, job2 = start_job, _second_job(data, kind)
            if name_id:
                name = _name(data, 'characters', name_id)
        if kind >= 0x14 and kind <= 0x17:       # as func_080C9644 does
            flags |= JUDGE
        average = sum(m.record['level'] for m in members) // (len(members) + 1)
        record = new_record(data, rules, row, kind, job, job2, rand,
                            max(1, average))
        if not name_id:
            drawn = draw_name(rules.numbers, record['race'], rand.next, taken)
            taken.append(drawn)
            name = _name(data, 'people', drawn)
        if int(row['name_id']):
            name = _name(data, 'characters', int(row['name_id']))
        members.append(Member(slot, kind, job, job2, flags, name, record))
    return Clan(members, rules.numbers)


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
    members, rules = [], tables(data)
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
                              read_record(unit, rules)))
    return Clan(members, rules.numbers,
                savefile.read_name(ram, savefile.CLAN_NAME))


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
