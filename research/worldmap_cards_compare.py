#!/usr/bin/env python3
"""The Python card keeper against mGBA, pixel by pixel (BGR555).

    python research/worldmap_cards_compare.py NEWGAME.sav WORKSPACE OUT_DIR

Puts the clan of story mission 20 on Cadoan, opens the card keeper and, at
each state, draws the same with ffta.gamedata.worldcards.  Writes cards.png
(game | ours | differing pixels, a state a line) and prints the differing
pixels of each state.  The stock and the market are read from the game's RAM
(its dice are not ours).  Needs FFTA_ROM and FFTA_MGBA_CORE.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tests')]

from PySide6.QtGui import QGuiApplication

from ffta import savefile, workspace
from ffta.core.png import write_png
from ffta.core.rompath import default_rom
from ffta.gamedata import worldcards, worldview
from ffta.scene import built, clan
from ffta.ui import worldpub as room_ui
from worldmap_data_boot import A, DOWN, LOAD, world_save
from worldmap_pub_compare import B, compare, game

UP = 0x40
EWRAM = 0x21000                 # of 0x02000000 in mGBA's state
TOWN, SLOT = 5, 1               # Cadoan, the one town with a card keeper
STOCK = bytes((1, 90, 3, 171, 12, 100, 5, 6, 7, 8, 9, 10, 14, 15))


def step(key, ours, wait, times=1):
    return [(key, ours, wait)] * times


# case: (stock, the keeper met, [(name, [(key, our key, frames)])])
OPEN = (step(DOWN, None, 30, 2) + step(A, 'open', 400))
CASES = (
    ('stock', STOCK, True, (
        ('menu', OPEN),
        ('menu_down', step(DOWN, 'down', 60)),
        ('menu_up', step(UP, 'up', 60)),
        ('menu_round', step(UP, 'up', 60)),
        ('menu_top', step(DOWN, 'down', 60)),
        ('trade', step(A, 'a', 200)),
        ('list', step(A, 'a', 150)),
        ('list_down', step(DOWN, 'down', 60)),
        ('list_7', step(DOWN, 'down', 60, 6)),
        ('list_end', step(DOWN, 'down', 60, 6)),
        ('list_wrap', step(DOWN, 'down', 60)),
        ('list_up', step(UP, 'up', 60)),
        ('list_top', step(UP, 'up', 60, 16)),
        ('back', step(B, 'b', 250)),
        ('bye', step(B, 'b', 200)),
    )),
    ('empty', bytes(), True, (
        ('menu', OPEN),
        ('none', step(A, 'a', 200)),
        ('after', step(A, 'a', 250)),
    )),
    ('short', STOCK[:3], True, (
        ('list', OPEN + step(A, 'a', 200) + step(A, 'a', 150)),
        ('up_round', step(UP, 'up', 60)),
        ('down_round', step(DOWN, 'down', 60)),
    )),
    ('first', STOCK, False, (
        ('intro', OPEN),
    )),
)


def main(argv):
    newgame, folder, out = argv
    os.makedirs(out, exist_ok=True)
    app = QGuiApplication.instance() or QGuiApplication([])
    ws = workspace.Workspace(folder)
    world = worldview.World(ws.files)
    room = room_ui.Room(world, built.of(ws), worldcards)
    members = clan.new_game(room.data).members
    flag = world.rules['card_keeper_flag']
    lines = []

    def savefile_set(source, target, *options):
        subprocess.run([sys.executable, '-m', 'ffta.savefile', 'set', source,
                        target, '--data', folder] + list(options), check=True,
                       cwd=ROOT, stdout=subprocess.DEVNULL)

    for case, stock, met, steps in CASES:
        story = os.path.join(out, 'story.sav')
        walked = os.path.join(out, 'walked.sav')
        here = os.path.join(out, 'here.sav')
        savefile_set(newgame, story, '--story', '20', '--flag', '0x303=1',
                     '--flag', '%d=1' % flag, '--flag',
                     '%d=%d' % (worldcards.MET, met), '--place',
                     '%d=%d' % (TOWN, SLOT))
        with open(walked, 'wb') as f:
            f.write(world_save(open(story, 'rb').read()))
        savefile_set(walked, here, '--here', str(SLOT), '--poke',
                     '0x%X=%s' % (savefile.CARD_STOCK, stock.ljust(
                         savefile.STOCK_COUNT, b'\0').hex()))
        core, run, keys = game(default_rom(), open(here, 'rb').read())
        run(keys(LOAD), 6900)
        run(keys([(1, A)]), 300)
        state = worldview.new_state()
        state['flags'] = {flag} | ({worldcards.MET} if met else set())
        for name, presses in steps:
            for theirs, ours, wait in presses:
                run(keys([(1, theirs)]), wait)
                if ours == 'open':
                    ram = core.state()[EWRAM:]
                    state['stock'] = list(ram[savefile.CARD_STOCK:][
                        :savefile.STOCK_COUNT])
                    state['market'] = tuple(ram[savefile.MARKET:][:2])
                    worldcards.open(world, state, TOWN)
                elif ours:
                    worldcards.press(world, state, ours, members)
            compare(core, room.draw(state, members), case[0] + ':' + name,
                    state['menu']['screen'], lines)
    write_png(os.path.join(out, 'cards.png'), 724, len(lines), lines)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
