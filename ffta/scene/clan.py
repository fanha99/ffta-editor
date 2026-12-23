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
    """One unit of the clan.  `slot` is its place in the save's 24 records."""

    def __init__(self, slot, special, job, job2=0, flags=0, name=''):
        self.slot, self.special = slot, special
        self.job, self.job2 = job, job2
        self.flags, self.name = flags, name

    @property
    def actor(self):
        """The id a script names this unit by, None for a generic one."""
        return self.special if self.special > GENERIC else None

    def __repr__(self):
        return 'Member(%d, %d, job %d, flags 0x%04X, %r)' % (
            self.slot, self.special, self.job, self.flags, self.name)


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


def story_job(data, unit):
    """The job story recruit `unit` joins with, or None."""
    if hasattr(data, 'rom'):
        from ffta.gamedata import stats
        rows = stats.code_rows(data.rom, 'story_recruits')
    else:
        rows = _sheet(data, 'stats', 'story_recruits.tsv')
    return next((int(r['job']) for r in rows if int(r['unit']) == unit), None)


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


def new_game(data):
    """The clan New Game starts with.  A generic member's name is drawn at
    random by the game (func_080C9E00): here it has none."""
    members = []
    for slot, unit in enumerate(data.encounter(NEW_GAME)['units']):
        kind, job, flags = unit[0], unit[1], unit[5]
        name = ''
        if kind != GENERIC:
            name_id, start_job = _record(data, kind)
            job = job or start_job
            if name_id:
                name = _name(data, 'characters', name_id)
        if kind >= 0x14 and kind <= 0x17:       # as func_080C9644 does
            flags |= JUDGE
        members.append(Member(slot, kind, job, 0, flags, name))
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
                              savefile.get(unit, 0x28, 2), name))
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
