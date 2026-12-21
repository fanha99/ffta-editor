#!/usr/bin/env python3
"""The test scene (make.py) as a .fftamod, made by editing a workspace.

    python demo/make_mod.py [out.fftamod [workspace]]

The defaults are build/demo/demo.fftamod and build/demo/workspace, which must
not exist yet.  The ROM is the one in rom/; `--rom PATH` names another.  The
pictures are those of build/demo/art, written first if missing: edit them there
before running, or in the workspace afterwards.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))

import make
from quest_mod import NAME_IDS, set_cells
from ffta import workspace
from ffta.core.rompath import take_rom
from ffta.field import mapdata
from ffta.field import picmap
from ffta.gfx import portraits
from ffta.gfx.screens_gba import read_indexed, write_indexed

BANK = 1                                    # the opening's dialogue bank


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def edit(rom, ws, art):
    def at(*parts):
        path = os.path.join(ws, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    make.build(rom, art)                    # writes the pictures not there yet

    garden = picmap.read_png(os.path.join(art, 'map.png'))
    mapdata.write_dir(picmap.map_data(garden, make.art.AREA),
                      os.path.dirname(at('maps', 'new1', 'x')))

    # the two characters: sprites, portraits, names, unit records
    for n, (who, unit, sprite_set, face, _, _) in enumerate(make.CAST):
        for k in range(4):
            shutil.copyfile(os.path.join(art, '%s%d.png' % (who.lower(), k)),
                            at('sprites', who.lower(), '%d.png' % k))
        # only what the portrait's own sprites cover can be written
        # in the picture's own colours: the build makes a palette of them
        shown, colours = read_indexed(
            os.path.join(art, who.lower() + '_face.png'))[:2]
        inside = [[0] * len(line) for line in shown]
        for x, y, _ in portraits.pixels(rom, face)[0]:
            inside[y][x] = shown[y][x]
        write_indexed(at('portraits', 'portrait%03d.png' % face), inside,
                      colours, transparent=[0])
        set_cells(at('names', 'characters.tsv'), [NAME_IDS[n]], text=who)
        set_cells(at('stats', 'specials.tsv'), [unit], name=who,
                  name_id=NAME_IDS[n], job=make.JOB, start_job=make.JOB,
                  second_job=0, sprite=sprite_set, water_sprite=sprite_set,
                  palette_bank=0, custom_palette=0, enemy_palette_bank=0,
                  enemy_custom_palette=0, portrait=face)

    # the talk replaces the first lines of the opening's bank
    text = read(at('dialogue.txt'))
    says = []
    for i, (speaker, line) in enumerate(make.TALK):
        start = text.index('[story %d:%d ' % (BANK, i))
        start = text.index('\n', start) + 1
        end = text.index('\n', start)
        text = text[:start] + line + make.END + text[end:]
        says.append('message %d %d 0' % (i, speaker))
    write(at('dialogue.txt'), text)

    # and the scene replaces the opening's script
    text = read(at('scripts.txt'))
    start = text.index('[script 1:0 ')
    start = text.index('\n', start) + 1
    end = text.index('[script 1:1 ')
    write(at('scripts.txt'), text[:start] + '\n'.join(make.scene(says))
          + '\n\n' + text[end:])

    mod = json.loads(read(at('mod.json')))
    mod.update(name='Demo Bip Na', campaign={
        'sprites': [{'set': c[2], 'donor': make.DONOR, 'four': True,
                     'dir': 'sprites/' + c[0].lower()} for c in make.CAST]})
    write(at('mod.json'), json.dumps(mod, indent=2))


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) > 2:
        print(__doc__)
        return 2
    folder = os.path.join('build', 'demo')
    out = argv[0] if argv else os.path.join(folder, 'demo.fftamod')
    ws = argv[1] if len(argv) > 1 else os.path.join(folder, 'workspace')
    workspace.create(rom_path, ws)
    with open(rom_path, 'rb') as f:
        edit(f.read(), ws, os.path.join(folder, 'art'))
    workspace.save(workspace.Workspace(ws, rom_path), out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
