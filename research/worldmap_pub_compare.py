#!/usr/bin/env python3
"""The Python pub against mGBA, pixel by pixel (BGR555).

    python research/worldmap_pub_compare.py NEWGAME.sav WORKSPACE OUT_DIR

Loads story mission 20 at the gate of Sprohm, walks in, opens the pub and, at
each state, draws the same with ffta.gamedata.worldpub.  Writes pub.png (game
| ours | differing pixels, a state a line) and prints the differing pixels of
each state.  The listed missions and rewards are set from the game's screen
(its dice are not ours).  Needs FFTA_ROM and FFTA_MGBA_CORE.
"""
import ctypes
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tests')]

from PySide6.QtGui import QGuiApplication

from ffta import savefile, workspace
from ffta.core import mgba
from ffta.core.png import write_png
from ffta.core.rompath import default_rom
from ffta.gamedata import worldpub, worldview
from ffta.scene import built, clan
from ffta.ui import worldpub as room_ui
from worldmap_data_boot import A, DOWN, TRAVEL_KEYS, world_save

B, RIGHT = 2, 0x10
# (name, [(key of mGBA, key of ours, frames to wait)]), one after the other
STEPS = (
    ('menu', ()),
    ('menu_down', ((DOWN, 'down', 60),)),
    ('speech', ((A, 'a', 150),)),
    ('list', ((A, 'a', 90),)),
    ('list_down', ((DOWN, 'down', 60),)),
    ('page1', ((A, 'a', 90),)),
    ('page2', ((RIGHT, 'right', 60),)),
    ('page3', ((RIGHT, 'right', 60),)),
    # the game goes by the mission items' tutorial and the EQUIP window
    ('confirm', ((A, 'a', 200),) + ((A, None, 120),) * 4
     + ((A, None, 150), (A, None, 200))),
    ('confirm_no', ((RIGHT, 'right', 60),)),
    ('refused', ((A, 'a', 150),)),
    ('heard', ((B, 'b', 90), (B, 'b', 150), (-1, 'up', 0),
               (0x40, None, 60), (A, 'a', 40))),
    ('rumors', ((A, 'a', 90), (A, None, 90))),
    ('rumor', ((A, 'a', 90),)),
)
LISTED = ('Delia Dunes', 'White Flowers', 'Watching You', 'Fowl Thief',
          'Golden Gil', 'Snow Fairy', 'Girl In Love')


def game(rom, sav):
    """mGBA on `rom` with `sav`: (core, run(presses, frames), keys(presses))."""
    core = mgba.Core(mgba.CORE, rom)
    address, size = core.save_memory()
    ctypes.memmove(address, sav, min(size, len(sav)))

    def run(presses, frames):
        held = 0x3FF
        for n in range(1, frames + 1):
            held = presses.get(n, held)
            core.keys, core.want = held, n >= frames - 1
            core.lib.retro_run()

    def keys(presses):
        out = {}
        for at, key in presses:
            out[at], out[at + 6] = 0x3FF & ~key, 0x3FF
        return out

    return core, run, keys


def compare(core, image, name, screen, lines):
    """Prints the pixels `image` differs in from the screen of `core` and
    adds game | ours | difference to the rows of the sheet."""
    width, height, rgb = core.rgb()
    game, mine, diff, spots = [], [], [], []
    for y in range(160):
        a, b, c = [], [], []
        for x in range(240):
            p = list(rgb[3 * (y * width + x):][:3])
            q = image.pixel(x, y)
            q = [q >> 16 & 255, q >> 8 & 255, q & 255]
            same = [v >> 3 for v in p] == [v >> 3 for v in q]
            a += p
            b += q
            c += [v // 4 for v in q] if same else [255, 0, 255]
            if not same:
                spots.append((x, y))
        game.append(a)
        mine.append(b)
        diff.append(c)
    box = (min(x for x, _ in spots), min(y for _, y in spots),
           max(x for x, _ in spots), max(y for _, y in spots)) \
        if spots else ''
    print('%-10s %6d %s %s' % (name, len(spots), box, screen))
    lines += [g + [255] * 6 + m + [255] * 6 + d
              for g, m, d in zip(game, mine, diff)]
    lines += [[255] * 3 * 724] * 2


def main(argv):
    newgame, folder, out = argv
    rom = default_rom()
    os.makedirs(out, exist_ok=True)
    story = os.path.join(out, 'story.sav')
    subprocess.run([sys.executable, '-m', 'ffta.savefile', 'set', newgame,
                    story, '--data', folder, '--story', '20', '--flag',
                    '0x303=1'], check=True, cwd=ROOT,
                   stdout=subprocess.DEVNULL)
    sav = world_save(open(story, 'rb').read())
    core, run, keys = game(rom, sav)

    run(keys([k for k in TRAVEL_KEYS if k[0] < 8700]), 8600)
    for _ in range(2):
        run(keys([(1, A)]), 90)
    run({}, 60)

    app = QGuiApplication.instance() or QGuiApplication([])
    ws = workspace.Workspace(folder)
    files = ws.files
    world = worldview.World(files)
    room = room_ui.Room(world, built.of(ws))
    members = clan.new_game(room.data).members
    copies = savefile.newest(sav)
    data = copies[min(copies)].data
    state = worldview.new_state()
    state['party'] = 18
    state['flags'] = {n for n in range(0x800)
                      if data[savefile.FLAGS + n // 8] >> n % 8 & 1}
    by_name = {r['name']: int(r['id'])
               for r in files.rows('stats/missions.tsv')}
    listed = [by_name[n] for n in LISTED]
    state['missions'] = [(i, worldpub.worldmission.OFFERED) for i in listed]
    # White Flowers gives its mission item and what the game's dice drew
    drawn = {'White Flowers': (495, 63)}
    state['rolled'] = {by_name[n]: {'items': list(v), 'cards': [0, 0]}
                       for n, v in drawn.items()}
    worldpub.open(world, state, 2)
    lines, previous = [], None
    for name, presses in STEPS:
        for theirs, ours, wait in presses:
            if theirs > 0:
                run(keys([(1, theirs)]), wait)
            if ours:
                worldpub.press(world, state, ours, members)
            if state['menu']['screen'] in ('say', 'missions'):
                state['menu']['shown'] = listed
        compare(core, room.draw(state, members), name,
                state['menu']['screen'], lines)
    write_png(os.path.join(out, 'pub.png'), 724, len(lines), lines)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
