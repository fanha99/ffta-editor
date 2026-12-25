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
from ffta.gamedata import missionflow, worldcards, worldview
from ffta.scene import built, clan
from ffta.ui import worldpub as room_ui
from worldmap_data_boot import A, DOWN, LOAD, world_save
from worldmap_pub_compare import B, compare, game

UP = 0x40
LEFT, RIGHT = 0x20, 0x10
EWRAM = 0x21000
TOWN, SLOT = 5, 1
STOCK = bytes((1, 90, 3, 171, 12, 100, 5, 6, 7, 8, 9, 10, 14, 15))


HAND = (2, 4, 11, 13, 16, 91)
SIGN_PERIOD, SIGN_STEP = 32, 4


def step(key, ours, wait, times=1):
    return [(key, ours, wait)] * times


OPEN = (step(DOWN, None, 30, 2) + step(A, 'open', 400))
TO_LIST = OPEN + step(A, 'a', 200) + step(A, 'a', 150)
TO_TRADE = TO_LIST + step(A, 'a', 200)
MARK = step(A, 'a', 120)
NEXT = step(DOWN, 'down', 60)
OFFERED = TO_TRADE + MARK + 3 * (NEXT + MARK)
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
    ('trade', STOCK, True, (
        ('open', TO_TRADE),
        ('one', MARK),
        ('two', NEXT + MARK),
        ('unmark', MARK),
        ('fourth', NEXT + MARK + NEXT + NEXT + MARK),
        ('last', NEXT + NEXT),
        ('top', step(UP, 'up', 60, 7)),
        ('back', step(B, 'b', 500)),
        ('again', step(A, 'a', 200)),
    ), HAND),
    ('yes', STOCK, True, (
        ('ask', OFFERED),
        ('choice', step(A, 'a', 150)),
        ('done', step(A, 'a', 250)),
        ('after', step(A, 'a', 300)),
        ('menu', step(B, 'b', 200)),
        ('list', step(A, 'a', 200) + step(A, 'a', 150)),
    ), HAND),
    ('no', STOCK, True, (
        ('ask', OFFERED + step(A, 'a', 150)),
        ('on_no', step(RIGHT, 'right', 60)),
        ('again', step(RIGHT, 'right', 60)),
        ('left', step(LEFT, 'left', 60)),
        ('left_again', step(LEFT, 'left', 60)),
        ('down', step(DOWN, 'down', 60)),
        ('back_on_no', step(RIGHT, 'right', 60)),
        ('refused', step(A, 'a', 250)),
        ('after', step(A, 'a', 300) + step(A, 'a', 300)),
    ), HAND),
    ('b', STOCK, True, (
        ('ask', OFFERED + step(A, 'a', 150)),
        ('backed', step(B, 'b', 300)),
    ), HAND),
    ('first', STOCK, False, (
        ('intro', OPEN),
    )),
)


def differing(core, image):
    width, _, rgb = core.rgb()
    count = 0
    for y in range(160):
        for x in range(240):
            q = image.pixel(x, y)
            p = rgb[3 * (y * width + x):][:3]
            count += [v >> 3 for v in p] != [
                (q >> shift & 255) >> 3 for shift in (16, 8, 0)]
    return count


def drawn(core, room, state, members):
    """Our picture; the sign of the trade is taken at the game's frame of it,
    the one of the fewest differing pixels."""
    if state['menu']['screen'] != 'trade':
        return room.draw(state, members)
    best = None
    for tick in range(0, SIGN_PERIOD, SIGN_STEP):
        state['menu']['tick'] = tick
        image = room.draw(state, members)
        count = differing(core, image)
        if best is None or count < best[0]:
            best = count, image
    return best[1]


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

    for case, stock, met, steps, *owned in CASES:
        owned = owned[0] if owned else ()
        story = os.path.join(out, 'story.sav')
        walked = os.path.join(out, 'walked.sav')
        here = os.path.join(out, 'here.sav')
        savefile_set(newgame, story, '--story', '20', '--flag', '0x303=1',
                     '--flag', '%d=1' % flag, '--flag',
                     '%d=%d' % (worldcards.MET, met), '--place',
                     '%d=%d' % (TOWN, SLOT),
                     *[o for i, card in enumerate(owned)
                       for o in ('--card', '%d=%d' % (i, card))])
        with open(walked, 'wb') as f:
            f.write(world_save(open(story, 'rb').read()))
        savefile_set(walked, here, '--here', str(SLOT), '--poke',
                     '0x%X=%s' % (savefile.CARD_STOCK, stock.ljust(
                         savefile.STOCK_COUNT, b'\0').hex()))
        core, run, keys = game(default_rom(), open(here, 'rb').read())
        run(keys(LOAD), 6900)
        run(keys([(1, A)]), 300)
        state = worldview.new_state()
        for card in owned:
            savefile.add_card(missionflow.holdings(state), card)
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
            compare(core, drawn(core, room, state, members), case + ':' + name,
                    state['menu']['screen'], lines)
    write_png(os.path.join(out, 'cards.png'), 724, len(lines), lines)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
