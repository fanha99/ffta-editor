#!/usr/bin/env python3
"""ffta/scene/clan.py: the clan of a new game and of a save, the pick of
`select_unit`, and the starting clan edited in units.tsv.  With --boot both
are set against the game's memory in the mGBA core.

    python tests/roster_test.py [--boot]
"""
import csv
import os
import struct
import subprocess
import sys
import tempfile

import testlib as t
from ffta import export_assets, savefile, workspace
from ffta.core import files as datafiles
from ffta.battle import unitsheet
from ffta.core import mgba
from ffta.core.build import B, RomBuilder, allow_base
from ffta.gamedata import clanrules, names, stats
from ffta.scene import built, clan, preview, romdata, scriptasm

STEPS = ('data tables', 'names', 'learn lists', 'battle tables', 'units',
         'engine data',
         'editor data', 'clan rules')
# New Game's literal: the address of the record of encounter 28 - 27 records
NEW_GAME_LITERAL, RECORD_1 = 0x08009858, 0x0854CD7C
EWRAM = 0x21000                 # in an mGBA state
FRAMES = 1600
# actors placed in this order, `select_unit` argument -> the clan slot flagged.
# Each was seen in the game (--boot)
PICKS = (((8,), 255, 1), ((8, 2), 255, 0), ((8,), 254, 1), ((9,), 255, None),
         ((9, 8), 255, None), ((8, 9), 255, 1), ((9, 8), 254, 1),
         ((2,), 254, 0))


def export(rom, folder):
    for step in STEPS:
        export_assets.export(rom, folder, only=step)


def of_workspace(folder, sheets=()):
    """(what the player reads of a new workspace holding `sheets`, {path in
    it: text})."""
    workspace.create(t.ROM, folder)
    for rel, text in dict(sheets).items():
        path = os.path.join(folder, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
    return built.of(workspace.Workspace(folder))


def text(path):
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def told(found):
    return [(m.slot, m.special, m.job, m.flags) for m in found.members]


def pick(data, units, ident):
    found = clan.new_game(data)
    chosen = found.select(ident, [(u, 0) for u in units])
    assert chosen is found.flagged()
    return None if chosen is None else chosen.slot


def edit_sheet(path, out):
    """The third member made an archer, and a seventh, a copy of the sixth."""
    with open(path, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t')
        columns, rows = reader.fieldnames, list(reader)
    mine = [r for r in rows if r['encounter'] == str(clan.NEW_GAME)]
    mine[2]['job'] = '33'
    rows.insert(rows.index(mine[-1]) + 1, dict(mine[-1], unit=str(len(mine))))
    with open(out, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, columns, delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def started(image):
    """[(kind, job)] of the units New Game reads in `image`."""
    record = struct.unpack_from('<I', image, NEW_GAME_LITERAL - B)[0]
    record += (clan.NEW_GAME - 1) * 0x28 - B
    count, _, units = struct.unpack_from('<HHI', image, record)
    return [(image[units - B + 0x30 * i], image[units - B + 0x30 * i + 1])
            for i in range(count)]


def run(path):
    """The game's memory from 0x02000000, `FRAMES` into a new game."""
    out = path + '.ram'
    subprocess.run([sys.executable, __file__, '--ram', path, out],
                   check=True, cwd=t.ROOT)
    with open(out, 'rb') as f:
        return f.read()


def dump_ram(path, out):
    core = mgba.Core(mgba.CORE, path)
    for frame in range(1, FRAMES + 1):
        core.keys = mgba.demo_keys(frame) if frame < 780 else 0x3FF
        core.want = frame == FRAMES
        core.lib.retro_run()
    with open(out, 'wb') as f:
        f.write(core.state()[EWRAM:EWRAM + 0x8000])


def scene(rom, data, units, ident, then=()):
    """An image whose New Game places `units` and runs `select_unit`."""
    lines = ['set_flag 1408 1', 'set_flag 2 1',
             'set_battle %d' % preview.battle_for(data, 1), 'setmap scene',
             'maptype 1']
    lines += ['place %d %d/5 0 0/2 0' % (u, 4 + 2 * k)
              for k, u in enumerate(units)]
    lines += ['brightness 19 60 100', 'wait 60', 'select_unit %d 3' % ident]
    lines += ['wait 250'] * 2 + list(then) + ['wait 250'] * 6
    body = scriptasm.loads('\n'.join(lines), data.lens)
    old = preview.setup, preview.script_bytes
    preview.setup = lambda *a: []
    preview.script_bytes = lambda *a: body
    try:
        return preview.image_of(rom, 1)
    finally:
        preview.setup, preview.script_bytes = old


def image_file(name, image):
    path = t.work('roster', name + '.gba')
    with open(path, 'wb') as f:
        f.write(image)
    return path


def partial(folder):
    """A workspace with a few rows and cells of two sheets."""
    return of_workspace(folder, {
        rel: '\n'.join(rows) + '\n' for rel, rows in (
            ('units/units.tsv', ['encounter\tunit\tjob\tlevel',
                                 '28\t5\t0x21\t', '28\t6\t20\t']),
            ('stats/items.tsv', ['id\tattack', '162\t40']))})


# clan/rules.tsv edits: every kind of instruction is written
EDITS = {'new_game_seed': 7, 'rand_increment': 12347, 'name_tries': 6,
         'human_name_first': 5, 'human_name_count': 304,
         'viera_name_first': 312, 'marche_combo': 12, 'twin_entry_a': 27,
         'select_skips_1': 93, 'flag_in_clan_10': 608,
         'flag_in_clan_9': 0x260, 'flag_no_bag': 63}


def edit_rules(path, out, edits):
    with open(path, encoding='utf-8', newline='') as f:
        lines = f.read().split('\n')
    for i, line in enumerate(lines):
        cells = line.split('\t')
        if cells[0] in edits:
            cells[1] = str(edits[cells[0]])
            lines[i] = '\t'.join(cells)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(lines))


def rules_checks(rom, data, temp, run_game):
    """clan/rules.tsv: read, written back, and what the clan makes of it."""
    sheet = os.path.join(temp, 'assets', 'clan', 'rules.tsv')
    b = RomBuilder(rom)
    t.check('an unedited clan/rules.tsv changes nothing',
            clanrules.apply(b, sheet) == 0 and b.result() == rom)
    edited = os.path.join(temp, 'edited_rules', 'rules.tsv')
    edit_rules(sheet, edited, EDITS)
    b = RomBuilder(rom)
    clanrules.apply(b, edited)
    image = b.result()
    found = clanrules.read(image)
    t.check('the edited rules read back from the image',
            found == dict(clanrules.read(rom), **EDITS),
            {k: v for k, v in found.items() if EDITS.get(k, v) != v})
    ws = of_workspace(os.path.join(temp, 'rules_ws'),
                      {'clan/rules.tsv': text(edited)})
    mine, built = clan.new_game(ws), clan.new_game(romdata.RomData(image))

    def whole(c):
        return [(m.name, m.record) for m in c.members]

    t.check('a workspace\'s rules give the clan the built image gives',
            whole(mine) == whole(built)
            and whole(mine) != whole(clan.new_game(data))
            and mine.members[0].record['combo'] == 12
            and mine.flag_of(10) == 608, whole(mine))
    for name, value, why in (('flag_in_clan_10', 601, 'can make'),
                             ('new_game_seed', 256, '0..255'),
                             ('other_name_count', 255, 'names end past')):
        bad = os.path.join(temp, 'bad', 'rules.tsv')
        edit_rules(sheet, bad, {name: value})
        try:
            clanrules.apply(RomBuilder(rom), bad)
            told_ = ''
        except ValueError as e:
            told_ = str(e)
        t.check('refused: %s = %d' % (name, value), why in told_, told_)
    if run_game:
        ram = run_game(image_file('rules', image))
        seen = clan.from_ram(data, ram)
        t.check('game: New Game with edited rules gives the records the files '
                'say', [m.record for m in seen.members]
                == [m.record for m in mine.members], whole(seen))
        # in memory a name is a pointer to its text
        at = dict(zip(names._pointers(image, 'people'),
                      names.read(image, 'people')))
        drawn = [(m.name, at.get(savefile.get(ram, savefile.UNIT + m.slot
                  * savefile.UNIT_STRIDE, 4))) for m in mine.members
                 if m.special == clan.GENERIC]
        t.check('game: and the generic names', drawn
                and all(a == b for a, b in drawn), drawn)


def main():
    rom = t.rom()
    boot = '--boot' in sys.argv
    with tempfile.TemporaryDirectory() as temp:
        folder = os.path.join(temp, 'assets')
        export(rom, folder)         # the sheets the build's steps read here
        data = of_workspace(os.path.join(temp, 'plain'))
        new = clan.new_game(data)
        t.check('the starting clan: Marche, Montblanc and four others',
                told(new) == [(0, 2, 2, 0), (1, 8, 42, 0), (2, 1, 2, 0),
                              (3, 1, 17, 0), (4, 1, 20, 0), (5, 1, 33, 0)]
                and [m.name for m in new.members[:2]]
                == ['Marche', 'Montblanc'], told(new))
        looks = [clan.sprite(data, m) for m in new.members]
        t.check('a workspace and the ROM give the same clan and sprites',
                told(clan.new_game(romdata.RomData(rom))) == told(new)
                and [clan.sprite(romdata.RomData(rom), m)
                     for m in new.members] == looks)
        rules = clan.tables(data)
        from_rom = clan.new_game(romdata.RomData(rom))
        t.check('a workspace and the ROM give the same record of each unit',
                [m.record for m in from_rom.members]
                == [m.record for m in new.members])
        marche = new.members[0].record
        t.check('New Game: the numbers the seed rolls, what the equipment '
                'teaches and the mask',
                marche['level'] == 3 and marche['items'][:3] == [1, 288, 253]
                and marche['abilities'] == {1: 0x80, 10: 0x80, 11: 0xE4}
                and marche['combo'] == 11 and marche['hp'] == 59
                and [m.name for m in new.members[2:]]
                == ['Emet', 'Monid', 'Mackenroe', 'Caroline'],
                marche)
        archer = new.members[5]
        t.check('the Party menu\'s numbers: the job and what is carried',
                clan.panel(archer.record, rules, archer.job)
                == {'move': 4, 'jump': 2, 'evade': 50, 'attack': 115,
                    'defence': 96, 'power': 83, 'resistance': 88,
                    'speed': 116},
                clan.panel(archer.record, rules, archer.job))
        t.check('a job is mastered ability by ability, not levelled',
                clan.mastered_by_job(marche, rules)[2] == (0, 8))
        few = partial(os.path.join(temp, 'ws'))
        found = clan.new_game(few)
        t.check('a workspace\'s few rows and cells go over the ROM\'s',
                [m.job for m in found.members] == [2, 42, 2, 17, 20, 33, 20]
                and clan.panel(found.members[5].record, clan.tables(few),
                               33)['attack']
                == found.members[5].record['attack'] + 40, told(found))
        for units, ident, slot in PICKS:
            t.check('select_unit %d with %s on the map: slot %s'
                    % (ident, units, slot), pick(data, units, ident) == slot)
        other = clan.new_game(data)
        other.select(255, [(8, 0)])
        other.unselect()
        t.check('unselect forgets the pick', other.flagged() is None)
        t.check('an enemy is passed over',
                other.select(255, [(9, clan.ENEMY), (8, 0)]).special == 8)

        joined = other.join(4, 28)
        t.check('a recruit takes the first empty record',
                joined.slot == 6 and other.by_special(4) is joined)
        t.check('dismissing empties it and names the flag',
                other.dismiss(joined) == 602
                and other.by_special(4) is None)

        rolls = iter([7, 7, 8])
        n = clan.numbers(data)
        t.check('a name is drawn from the race\'s pool, taken ones again',
                clan.draw_name(n, 4, lambda: next(rolls), {317}) == 318
                and clan.draw_name(n, 1, lambda: 317) == 7
                and clan.draw_name(n, 6, lambda: 230) == 505)

        start = [[1, 90], [1, 0], [99, 40]] + [[1, 0]] * 6
        rows = {2: [3, 0, 0, 0, 0, 0, 0, 0]}
        after = clan.reward(start, [20, 100, 50] + [5] * 6, rows.get)
        t.check('clan experience: 100 points a level, a new clan level adds '
                'its row, 99 is the top',
                after[:4] == [[2, 10], [5, 0], [99, 0], [1, 5]], after)
        t.check('a clan at level 99 keeps no points',
                clan.reward([[99, 37]] * 9, [5] * 9, rows.get)[0] == [99, 0])

        # ---- write back
        sheet = os.path.join(folder, 'units', 'units.tsv')
        b = RomBuilder(rom)
        unitsheet.apply(b, sheet)
        t.check('an unedited units.tsv changes nothing', b.result() == rom)
        edited = os.path.join(temp, 'units.tsv')
        edit_sheet(sheet, edited)
        images = {}
        for name in ('in place', 'table moved'):
            b = RomBuilder(rom)
            if name == 'table moved':       # as a new battle does
                b.relocate_table('encounters', wipe=True)
            unitsheet.apply(b, edited)
            images[name] = b.result()
            found = started(images[name])
            t.check('%s: New Game reads the edited list' % name,
                    len(found) == 7 and found[2] == (1, 33)
                    and found[6] == found[5], found)
        allow_base(images['in place'])
        again = os.path.join(temp, 'again')
        export(images['in place'], again)
        changed = clan.new_game(of_workspace(
            os.path.join(temp, 'edited_ws'),
            {'units/units.tsv': text(edited)}))
        for name, image in images.items():       # as the ROM preview reads it
            found = clan.new_game(romdata.RomData(image))
            t.check('%s: the built image gives the same clan' % name,
                    [(m.job, m.record) for m in found.members]
                    == [(m.job, m.record) for m in changed.members])
        read = [int(r['job'], 0) for r in datafiles.Files(again).rows(
            'units/units.tsv', ('encounter', 'unit'))
            if int(r['encounter']) == clan.NEW_GAME]
        t.check('the edit reads back from the files and a workspace',
                read == [m.job for m in changed.members]
                == [2, 42, 33, 17, 20, 33, 33], read)

        rules_checks(rom, data, temp, run if boot else None)

        if boot:
            save = savefile.newgame(rom, mgba.RUNNER, 3000)
            saved = clan.from_save(data, save)
            t.check('a save of a new game holds that clan',
                    told(saved) == told(new) and saved.name == 'Nutsy'
                    and all(m.name for m in saved.members), told(saved))
            t.check('game: each record and name is what New Game says',
                    [(m.name, m.record) for m in saved.members]
                    == [(m.name, m.record) for m in new.members],
                    [(m.name, m.record) for m in saved.members])
            races = {r['id']: r['race'] for r in stats.rows(rom, 'jobs')}
            people = names.read(rom, 'people')
            drawn = [(m.name, m.job) for m in saved.members
                     if m.special == clan.GENERIC]
            t.check('game: each generic name is of its race\'s pool',
                    drawn and all(n in [people[i] for i in
                                        clan.name_pool(clan.numbers(data),
                                                       races[j])]
                                  for n, j in drawn), drawn)
            ram = run(image_file('edited', images['table moved']))
            seen = clan.from_ram(data, ram).members
            t.check('the game starts with the edited clan',
                    [(m.special, m.job, m.record) for m in seen]
                    == [(m.special, m.job, m.record) for m in changed.members],
                    [(m.special, m.job, m.record) for m in seen])
            base = romdata.RomData(rom)
            for n, (units, ident, slot) in enumerate(PICKS):
                ram = run(image_file('pick%d' % n,
                                     scene(rom, base, units, ident)))
                flagged = [m.slot for m in clan.from_ram(data, ram).members
                           if m.flags & clan.SELECTED]
                t.check('game: select_unit %d with %s' % (ident, units),
                        flagged == ([] if slot is None else [slot]), flagged)
            ram = run(image_file('forget', scene(rom, base, (8,), 255,
                                                 ['maptype 1'])))
            flagged = [m.slot for m in clan.from_ram(data, ram).members
                       if m.flags & clan.SELECTED]
            t.check('game: maptype 1 forgets the pick', not flagged, flagged)
    t.finish()


if __name__ == '__main__':
    if sys.argv[1:2] == ['--ram']:
        dump_ram(sys.argv[2], sys.argv[3])
    else:
        main()
