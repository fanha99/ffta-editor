#!/usr/bin/env python3
"""The test quest (quest.py) as a .fftamod, made by editing a workspace.

    python demo/quest_mod.py [out.fftamod [workspace]]

The defaults are build/quest/quest.fftamod and build/quest/workspace, which
must not exist yet.  The ROM is the one in rom/; `--rom PATH`
names another.  Every change below is to a file of the workspace, the way
a modder would make it; quest.py only supplies the pictures and the text.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))

import quest
from ffta import workspace
from ffta.core.rompath import take_rom
from ffta.field import mapdata
from ffta.field import picmap
from ffta.gamedata import names
from ffta.gfx import portraits
from ffta.gfx.screens_gba import write_indexed

NAME_IDS = 106, 105     # character names no record of the game uses
SPELL_NAME = 'Sao Bang BN'


def path_in(folder, *parts):
    """The path of a workspace's file to edit; a sheet or a text of the game is
    put there first."""
    path = os.path.join(folder, *parts)
    if path.endswith(('.tsv', '.txt')) and not os.path.exists(path):
        workspace.Workspace(folder).export('/'.join(parts))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def rows(path):
    with open(path, encoding='utf-8') as f:
        return [line.split('\t') for line in f.read().splitlines()]


def put(path, table):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.writelines('\t'.join(line) + '\n' for line in table)


def set_cells(path, where, **values):
    """Set cells of the one row whose leading cells are `where`; new columns
    are added."""
    table = rows(path)
    header = table[0]
    header += [c for c in values if c not in header]
    row, = [r for r in table[1:] if r[:len(where)] == [str(w) for w in where]]
    for column, value in values.items():
        at = header.index(column)
        row += [''] * (at + 1 - len(row))
        row[at] = str(value)
    put(path, table)


def set_nth(path, n, **values):
    """set_cells() on the data row `n`, from 0."""
    set_cells(path, [rows(path)[1 + n][0]], **values)


def add_row(path, **values):
    table = rows(path)
    assert set(values) <= set(table[0]), path
    table.append([str(values.get(c, '')) for c in table[0]])
    put(path, table)


def edit(rom, ws):
    def at(*parts):
        return path_in(ws, *parts)

    # quest.py draws its pictures in the game's own colours while it builds
    work = os.path.dirname(at('build', 'art-source', 'x'))
    quest.build(rom, work)
    art = os.path.join(work, 'art')

    # the map and the title picture
    garden = picmap.read_png(os.path.join(art, 'map.png'))
    mapdata.write_dir(picmap.map_data(garden, quest.art.AREA),
                      os.path.dirname(at('maps', 'new1', 'x')))
    shutil.copyfile(os.path.join(work, 'screens', 'title', 'picture.png'),
                    at('screens', 'title', 'picture.png'))

    # the two characters: sprites, portraits, names, unit records
    for n, (who, sprite_set, face, _, draw) in enumerate(quest.CAST):
        for k in range(4):
            shutil.copyfile(
                os.path.join(art, '%s%d.png' % (who.lower(), k)),
                at('sprites', who.lower(), '%d.png' % k))
        # the picture keeps the shipped palette: only its pixels are stored.
        # The unit is shown with `palette`, one of the game's others.
        palette, pixels = quest.face_picture(rom, art, who, face, draw)
        _, colours = portraits.picture(rom, face)
        # only what the portrait's own sprites cover can be written
        inside = [[0] * len(line) for line in pixels]
        for x, y, _ in portraits.pixels(rom, face)[0]:
            inside[y][x] = pixels[y][x]
        write_indexed(at('portraits', 'portrait%03d.png' % face), inside,
                      colours, transparent=[0])
        set_cells(at('names', 'characters.tsv'), [NAME_IDS[n]], text=who)
        add_row(at('stats', 'specials.tsv'),
                id=(quest.BIP, quest.NA)[n], name=who, name_id=NAME_IDS[n],
                job=quest.JOB, start_job=quest.JOB, second_job=0,
                sprite=sprite_set, water_sprite=sprite_set, palette_bank=0,
                custom_palette=0, enemy_palette_bank=0,
                enemy_custom_palette=0, portrait=face,
                portrait_palette=palette, portrait_palette_enemy=palette)

    # the spell, the knife that teaches it, the item handed in
    spell_name = len(names.read(rom, 'ui'))
    add_row(at('names', 'ui.tsv'), id=spell_name, text=SPELL_NAME)
    set_cells(at('stats', 'abilities.tsv'), [quest.ABILITY], copy=quest.FIRE,
              name_id=spell_name, power=55, mp=8, range=4, area=5,
              area_vertical=3, animation=quest.SPELL_ANIMATION)
    firaga, = [r for r in rows(at('learn.tsv'))
               if r[:2] == ['1', str(quest.FIRAGA_ENTRY)]]
    set_cells(at('learn.tsv'), [quest.MOOGLE, quest.ENTRY],
              name_id=spell_name, text_id=firaga[4], ref=quest.ABILITY,
              type=1, ap=100)
    set_cells(at('stats', 'grants.tsv'), [quest.GRANT], count=1,
              job0=quest.JUGGLER, entry0=quest.ENTRY)
    set_cells(at('stats', 'items.tsv'), [quest.KNIFE], grant=quest.GRANT,
              attack=45, magic=12, element=1)
    set_cells(at('names', 'units.tsv'), [quest.KNIFE + 123], text='Dao BipNa')
    set_cells(at('names', 'units.tsv'), [0x1F2 + quest.MISSION_ITEM],
              text='Kep Toc Na')
    set_cells(at('stats', 'jobs.tsv'), [quest.JUGGLER], requirement=0)

    # one edit through each remaining kind of file
    set_nth(at('stats', 'recruits.tsv'), 1, weight=55)
    set_nth(at('stats', 'clan_levels.tsv'), 1, discount=5)
    set_nth(at('stats', 'clan_gifts.tsv'), 0, count=2)
    set_nth(at('laws', 'law_sets.tsv'), 1, day1=20)
    set_nth(at('world', 'facilities.tsv'), 1, **{'card keeper': 1})
    set_nth(at('ai', 'ai_gates.tsv'), 0, chance=12)
    set_cells(at('spells', 'palettes.tsv'), [quest.SPELL_PALETTE], hue=200)

    with open(at('dialogue.txt'), encoding='utf-8') as f:
        text = f.read()
    head = '[story 1:14 flags=30 comp=0]\n'
    start = text.index(head) + len(head)
    text = (text[:start] + 'Nem tuyet thoi nao!@nDa san sang chua?@a@c@0'
            + text[text.index('\n', start):])
    with open(at('dialogue.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)

    # the tune, the scene and the two missions
    quest.tune(at('music', '%02d.mid' % quest.SONG))
    says = ['message {%d} %d 0' % (n, who)
            for n, (who, _) in enumerate(quest.TALK)]
    script = []
    # the scene file says "battle": true instead of the battle's instructions
    for line in quest.SCENE[:quest.SCENE.index(quest.newscene.BATTLE[0])]:
        script += says if line == '{TALK}' else [
            line.replace('{MAP}', '163').replace('{BGM}', str(quest.SONG))]
    with open(at('scenes', 'bipna.json'), 'w', encoding='utf-8') as f:
        json.dump({'name': 'bipna', 'battle': True, 'script': script,
                   'text': [t for _, t in quest.TALK]}, f, indent=1)
    with open(at('new_battles.json'), 'w', encoding='utf-8') as f:
        json.dump(quest.battles(163, 'bipna'), f, indent=1)

    with open(at('mod.json'), encoding='utf-8') as f:
        mod = json.load(f)
    mod.update(name='Bip va Na', campaign={
        'sprites': [{'set': c[1], 'donor': quest.make.DONOR, 'four': True,
                     'dir': 'sprites/' + c[0].lower()} for c in quest.CAST],
        'music_voices': {str(quest.SONG): quest.SONG_VOICES}})
    with open(at('mod.json'), 'w', encoding='utf-8') as f:
        json.dump(mod, f, indent=2)


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) > 2:
        print(__doc__)
        return 2
    folder = os.path.join('build', 'quest')
    out = argv[0] if argv else os.path.join(folder, 'quest.fftamod')
    ws = argv[1] if len(argv) > 1 else os.path.join(folder, 'workspace')
    workspace.create(rom_path, ws)
    with open(rom_path, 'rb') as f:
        edit(f.read(), ws)
    workspace.save(workspace.Workspace(ws, rom_path), out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
