#!/usr/bin/env python3
"""Build every edit of a campaign into one image.

    python -m ffta.campaign <campaign.json> <out.gba | out.bps | out.ips>

The ROM is the one in rom/; `--rom PATH` names another.

campaign.json names the edited files each tool reads; paths are relative to it
and every key is optional:

    {"sprites": [{"set": 248,      a new sprite set (spritewrite.py clone):
                  "donor": 0,      a copy of this one,
                  "dir": "hero"}], redrawn from its edited export (with
                                   "build": true, from its frames.tsv)
                                   with "four": true, from 0.png..3.png:
                                   front, back, front 2, back 2)
     "sprite_edits": {"0": "s0"},  spritewrite.py import of an existing set
     "units": "units.tsv",         units of shipped encounters (unitsheet.py)
     "edited_maps": {"5": "m5"},   a mapdata.py directory over shipped map 5
     "audio": "audio",             sound/playfiles.py apply
     "music": {"3": "title.mid"},  midisong.py import into slot 3
     "music_voices": {"3": 24},    the voice group of another song, for a slot
                                   that is empty
     "names": "names",             names.py apply (ui, units, characters)
     "learn": "learn.tsv",         learn.py apply
     "scenes": ["a.json"],         new scenes: {"name", "script", "text",
                                   "battle"}; new_battles may then say
                                   "event": "<name>".  With "battle", actors
                                   left on the map are removed first
     "stats": "stats",             directory for stats.py apply
     "laws": "laws",               laws.py apply
     "worldmap": "world",          worldmap.py apply
     "ai": "ai",                   ai.py apply
     "spells": "spells",           spells.py apply
     "battles": "battles",         battles.py apply
     "dialogue": "dialogue.txt",   dialogue.py apply
     "scripts": "cutscenes.txt",   scriptasm.py apply
     "portraits": "portraits",     portraits.py import
     "screens": "screens",         screens_import.py
     "redrawn_screens": "title",   screens_import.py --remap
     "maps": ["map_a", "map_b"],   mapdata.py directories, ids 163, 164...
     "encounter_maps": {"30": 163},
     "new_battles": "battles.json"}    a newbattle.py spec, or the object itself

The build is refused if two steps change the same byte.  Battles whose script
names a unit their encounter lacks are listed (ffta/battle/actors.py).
"""
import json
import os
import sys

from ffta.battle import actors
from ffta.battle import ai
from ffta.battle import battles
from ffta.strings import dialogue
from ffta.strings import textbanks
from ffta.battle import laws
from ffta.field import mapdata
from ffta.battle import newbattle
from ffta.battle import unitsheet
from ffta.gamedata import battlenumbers
from ffta.gamedata import clanrules
from ffta.gamedata import learn
from ffta.gamedata import names
from ffta.gfx import ownpal
from ffta.gfx import portraits
from ffta.gfx import sheetimport
from ffta.scene import newscene
from ffta.scene import effectfiles
from ffta.gfx import screens_import
from ffta.scene import scriptasm
from ffta.sound import midisong
from ffta.sound import playfiles
from ffta.gfx.spells import assets as spells
from ffta.gfx import spritewrite
from ffta.gamedata import newitems, stats
from ffta.gamedata import worldmap
from ffta.core.rompath import take_rom
from ffta.core.build import B, RELOCATABLE, RomBuilder


def _read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def _dialogue(b, path):
    if not b.has_scenes:
        _, rep = dialogue.apply(b.src, path, builder=b)
    else:
        # new scenes move the story archive, so its edits travel with them
        rep = dialogue.plan(b.src, path)
        b.story_edits = dialogue.plan(b.src, path, 'always')['arc']
        for e, payload in rep['inplace']:
            if e['archive'] not in ('story', 'battle'):
                b.write(e['addr'] + 2, payload)
        for (archive, number), edits in sorted(rep['banks'].items()):
            textbanks.relocate(b, archive, number, edits)
    if rep['refused']:
        raise ValueError('dialogue: %d edit(s) refused, first %r'
                         % (len(rep['refused']), rep['refused'][0]))


def _scripts(b, path):
    scriptasm.apply(b.src, _read(path), builder=b)


def _screens(b, path):
    screens_import.apply(b.src, path, builder=b)


def _redrawn_screens(b, path):
    screens_import.apply(b.src, path, builder=b, redraw=True)


def _maps(b, paths):
    mapdata.add_maps(b, [mapdata.read_dir(p) for p in paths])


def _encounter_maps(b, table):
    for encounter, map_id in table.items():
        b.set_map(int(encounter), map_id)


def _new_battles(b, spec):
    if 'battles' in spec:
        rows = []
        for row in spec['battles']:
            if isinstance(row.get('event'), str):
                if row['event'] not in b.scenes:
                    raise ValueError('new_battles: there is no scene %r'
                                     % row['event'])
                row = dict(row, event=b.scenes[row['event']])
            rows.append(row)
        spec = dict(spec, battles=rows)
    newbattle.add(b, spec)


def _leave(lines):
    """`remove_actor` for whoever the lines leave on the map: an actor still
    there when the battle starts counts as a unit sent in."""
    there = []
    for line in lines:
        words = scriptasm.OFFSET.sub('', line).split()
        if len(words) < 2 or not words[1].isdigit():
            continue
        who = int(words[1])
        if words[0] in ('place', 'place5') and who not in there:
            there.append(who)
        elif words[0] == 'remove_actor':
            there = [a for a in there if who and a != who]
    return ['remove_actor %d' % a for a in there]


def scene_specs(paths):
    """([name], [(script lines, texts)]) of the new scenes' files."""
    scenes, called = [], []
    for p in paths:
        spec = json.loads(_read(p))
        if set(spec) - {'name', 'script', 'text', 'battle'} \
                or 'script' not in spec or 'name' not in spec:
            raise ValueError('%s: a scene has "name", "script", "text" and '
                             '"battle"' % p)
        if spec['name'] in called:
            raise ValueError('two scenes are called %r' % spec['name'])
        called.append(spec['name'])
        lines = list(spec['script'])
        if spec.get('battle'):
            lines += _leave(lines) + newscene.BATTLE + ['end']
        scenes.append((lines, spec.get('text', [])))
    return called, scenes


def _scenes(b, paths):
    called, scenes = scene_specs(paths)
    b.scenes = dict(zip(called, newscene.add_all(b, scenes, b.story_edits)))


def _sprites(b, table, root):
    for row in table:
        folder = os.path.join(root, row['dir'])
        if not os.path.isdir(folder):
            raise ValueError('%s does not exist' % folder)
        if row.get('four'):
            spritewrite.four_folder(b, int(row['set']), int(row['donor']),
                                    folder)
        else:
            make = spritewrite.build if row.get('build') else spritewrite.clone
            make(b, int(row['set']), int(row['donor']), folder)


def _sprite_edits(b, table):
    for number, folder in table.items():
        spritewrite.apply(b, int(number), folder)


def _edited_maps(b, table):
    for map_id, folder in table.items():
        mapdata.replace_map(b, int(map_id), mapdata.read_dir(folder))


def _music(b, table):
    for slot, path in table.items():
        if int(slot) in b.sound_edits:
            raise ValueError('music: slot %s is edited in audio/ too: keep one'
                             % slot)
        midisong.add_song(b, path, int(slot),
                          voices=b.music_voices.get(str(int(slot))))


def _stats(b, folder):
    stats.apply(b, folder)
    battlenumbers.apply(b, folder)


# In build order: edits in place first, then what moves a table, so that a
# moved table carries the earlier edits with it.  (key, step, kind of value)
STEPS = (
    ('sprites', _sprites, 'rooted'),      # first: stats may name a new set
    ('sprite_edits', _sprite_edits, 'files'),
    ('sheets', sheetimport.apply, 'paths'),
    # before music, which may read a voice group
    ('audio', playfiles.apply, 'path'),
    ('music', _music, 'files'),
    ('learn', learn.apply, 'path'),
    ('stats', _stats, 'path'),
    ('laws', laws.apply, 'path'),
    ('worldmap', worldmap.apply_tables, 'path'),
    ('ai', ai.apply, 'path'),
    ('scene', effectfiles.apply_scene, 'path'),
    ('clan_rules', clanrules.apply, 'path'),
    ('spells', spells.apply, 'path'),
    ('battles', lambda b, p: battles.apply(b.src, p, builder=b), 'path'),
    ('units', unitsheet.apply, 'path'),
    ('dialogue', _dialogue, 'path'),
    ('scripts', _scripts, 'path'),
    ('scenes', _scenes, 'paths'),
    ('portraits', lambda b, p: portraits.apply(b.src, p, builder=b), 'path'),
    ('screens', _screens, 'path'),
    ('redrawn_screens', _redrawn_screens, 'path'),
    ('edited_maps', _edited_maps, 'files'),
    ('maps', _maps, 'paths'),
    ('encounter_maps', _encounter_maps, 'value'),
    ('new_battles', _new_battles, 'spec'),
    # after stats and every step that hands over a picture
    ('own_colours', ownpal.write, 'always'),
    # after every step that writes a reward or a unit's equipment
    ('item_ids', lambda b, _: newitems.finish(b), 'always'),
    # last: a changed name leaves its table out of address order, which the
    # steps that read tables from the image would take for its end
    ('names', names.apply, 'path'),
)


def _changed(a, b, free):
    """Offsets below the free space at which two images differ."""
    end, out = free - B, []
    for base in range(0, end, 0x1000):
        x = a[base:min(base + 0x1000, end)]
        y = b[base:min(base + 0x1000, end)]
        if x != y:
            out += [base + i for i in range(len(x)) if x[i] != y[i]]
    return out


# pointers that newscene.py and endings.py move again after reading what they point at
_SHARED = {RELOCATABLE[k][1] - B + i
           for k in ('cutscenes', 'events') for i in range(4)}


def build(rom, project, root='.'):
    """(RomBuilder, [(step, bytes changed)]) for a campaign description."""
    keys = [k for k, _, kind in STEPS if kind != 'always'] + ['music_voices']
    unknown = sorted(set(project) - set(keys))
    if unknown:
        raise ValueError('unknown keys: %s (known: %s)'
                         % (', '.join(unknown), ', '.join(keys)))

    def path(p):
        p = os.path.join(root, p)
        if not os.path.exists(p):
            raise ValueError('%s does not exist' % p)
        return p

    b = RomBuilder(rom)
    b.music_voices = project.get('music_voices', {})
    b.has_scenes = 'scenes' in project
    b.story_edits, b.scenes = None, {}
    b.sound_edits = set()
    owner, done = {}, []
    for key, step, kind in STEPS:
        if key not in project and kind != 'always':
            continue
        value = project.get(key)
        if kind == 'path':
            value = path(value)
        elif kind == 'files':
            value = {k: path(p) for k, p in value.items()}
        elif kind == 'paths':
            value = [path(p) for p in value]
        elif kind == 'spec' and isinstance(value, str):
            value = json.loads(_read(path(value)))
        before = bytes(b.buf)
        if kind == 'rooted':
            step(b, value, root)
        else:
            step(b, value)
        changed = _changed(before, b.buf, b.start)
        for o in changed:
            if o in owner and not (key in ('scenes', 'new_battles')
                                   and o in _SHARED) and key != 'item_ids':
                raise ValueError('%s and %s both change 0x%08X'
                                 % (owner[o], key, B + o))
        owner.update(dict.fromkeys(changed, key))
        if key in project or changed:
            done.append((key, len(changed)))
    return b, done


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) != 2:
        print(__doc__)
        return 2
    project_path, out = argv
    ext = out.lower().rsplit('.', 1)[-1]
    if ext not in ('gba', 'bps', 'ips'):
        raise SystemExit('the output must be .gba, .bps or .ips')
    if os.path.exists(out) and os.path.samefile(out, rom_path):
        raise SystemExit('refusing to write over the ROM')
    with open(rom_path, 'rb') as f:
        rom = f.read()
    try:
        b, done = build(rom, json.loads(_read(project_path)),
                        os.path.dirname(os.path.abspath(project_path)))
    except ValueError as e:
        raise SystemExit(str(e))
    data = b.result() if ext == 'gba' else b.patch(ext)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'wb') as f:
        f.write(data)
    for key, n in done:
        print('%-14s %6d byte(s) changed in place or repointed' % (key, n))
    for problem in actors.check(rom, b.result()):
        print('warning: ' + actors.describe(problem))
    print(b.summary())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
