#!/usr/bin/env python3
"""The Python pub against mGBA, pixel by pixel (BGR555).

    python research/worldmap_pub_compare.py NEWGAME.sav WORKSPACE OUT_DIR

Loads story mission 20 at the gate of Sprohm, walks in, opens the pub and, at
each state, draws the same with ffta.gamedata.worldpub.  Writes pub.png (game
| ours | differing pixels, a state a line) and prints the differing pixels of
each state.  A second run takes White Flowers and quits it (quit.png), and
compares the game's mission list and gil with ours.  The listed missions and rewards are set from the game's screen
(its dice are not ours).  Needs FFTA_ROM and FFTA_MGBA_CORE.
"""
import ctypes
import os
import struct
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

B, RIGHT, LEFT = 2, 0x10, 0x20
EWRAM = 0x21000
MISSION_NODES, NODE_REC = 0x25C8, 12
NODE_HEAD = MISSION_NODES + 64 * NODE_REC
THROUGH_EQUIP = (
    ('equip', ((A, 'a', 200),)),
    ('say2', ((A, 'a', 200),)),
    ('say3', ((A, 'a', 200),)),
    ('window', ((A, 'a', 300),)),
    ('sure', ((A, 'a', 200),)),
    ('page_asked', ((A, 'a', 150),)),
)
STEPS = (
    ('menu', ()),
    ('menu_down', ((DOWN, 'down', 60),)),
    ('speech', ((A, 'a', 150),)),
    ('list', ((A, 'a', 90),)),
    ('list_down', ((DOWN, 'down', 60),)),
    ('page1', ((A, 'a', 90),)),
    ('page2', ((RIGHT, 'right', 60),)),
    ('page3', ((RIGHT, 'right', 60),)),
) + THROUGH_EQUIP + (
    ('confirm', ((A, 'a', 200),)),
    ('confirm_no', ((RIGHT, 'right', 60),)),
    ('refused', ((A, 'a', 150),)),
    ('heard', ((B, 'b', 90), (B, 'b', 150), (-1, 'up', 0),
               (0x40, None, 60), (A, 'a', 40))),
    ('rumors', ((A, 'a', 90), (A, None, 90))),
    ('rumor', ((A, 'a', 90),)),
)
QUIT_STEPS = STEPS[:15] + (
    ('accept', ((A, 'a', 200),)),
    ('accepted', ((A, 'a', 200),)),
    ('back', ((B, 'b', 200),)),
    ('quit_row', ((DOWN, 'down', 60),)),
    ('quit_speech', ((A, 'a', 90),)),
    ('quit_list', ((0, 'a', 250),)),
    ('quit_view', ((A, 'a', 90),)),
    ('quit_right', ((RIGHT, 'right', 60),)),
    ('quit_left', ((LEFT, 'left', 60),)),
    ('quit_left2', ((LEFT, 'left', 60),)),
    ('ask', ((A, 'a', 150),)),
    ('ask_back', ((B, 'b', 150),)),
    ('ask_again', ((A, 'a', 150),)),
    ('ask_no', ((RIGHT, 'right', 60),)),
    ('kept', ((A, 'a', 150),)),
    ('view_back', ((A, 'a', 90), (B, 'b', 90))),
    ('ask_yes', ((A, 'a', 90), (A, 'a', 150))),
    ('quitted', ((A, 'a', 250),)),
    ('after', ((A, 'a', 250),)),
)
MEMBER_STEPS = STEPS[:4] + (
    ('page', ((A, 'a', 90),)),
    ('dispatch', ((A, 'a', 150),)),
    ('speech2', ((A, 'a', 150),)),
    ('members', ((A, 'a', 120),)),
    ('m_down', ((DOWN, 'down', 60),)),
    ('m_down2', ((DOWN, 'down', 60),)),
    ('m_down3', ((DOWN, 'down', 60),)),
    ('m_down4', ((DOWN, 'down', 60),)),
    ('m_down5', ((DOWN, 'down', 60),)),
    ('m_wrap', ((DOWN, 'down', 60),)),
    ('m_up', ((0x40, 'up', 60),)),
    ('m_back', ((B, 'b', 120),)),
)
UP, L = 0x40, 0x200
EQUIP_STEPS = STEPS[:6] + (
    ('equip', ((A, 'a', 200),)),
    ('say2', ((A, 'a', 200),)),
    ('say3', ((A, 'a', 200),)),
    ('window', ((A, 'a', 300),)),
    ('e_up', ((UP, 'up', 60),)),
    ('e_up2', ((UP, 'up', 60),)),
    ('items', ((A, 'a', 90),)),
    ('i_down', ((DOWN, 'down', 60),)),
    ('i_down2', ((DOWN, 'down', 60),)),
    ('i_end', ((DOWN, 'down', 30),) * 7),
    ('i_end_up', ((UP, 'up', 30),) * 5),
    ('chosen', ((A, 'a', 150),)),
    ('again', ((A, 'a', 150),)),
    ('again_b', ((B, 'b', 150),)),
    ('again3', ((A, 'a', 150),)),
    ('again4', ((A, 'a', 300),)),
    ('e_down', ((DOWN, 'down', 60),)),
    ('items2', ((A, 'a', 90),)),
    ('i_up', ((UP, 'up', 60),)),
    ('i_up2', ((UP, 'up', 60),)),
    ('chosen2', ((A, 'a', 150),)),
    ('again_2', ((A, 'a', 150),)),
    ('again_3', ((A, 'a', 150),)),
    ('again_4', ((A, 'a', 300),)),
    ('removed', ((L, 'l', 90),)),
    ('e_ok', ((DOWN, 'down', 60),)),
    ('sure', ((A, 'a', 200),)),
    ('page_asked', ((A, 'a', 150),)),
    ('confirm', ((A, 'a', 200),)),
    ('yes', ((A, 'a', 200),)),
    ('after', ((A, 'a', 200),)),
    ('after2', ((A, 'a', 200),)),
)
ITEM_CODES = (0x15, 1, 3, 4, 5, 6, 7, 8)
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


def missions(core):
    """[(id, status, days)] of the game's mission list, in its order."""
    ram = core.state()[EWRAM:]
    out, node = [], struct.unpack_from('<I', ram, NODE_HEAD)[0]
    while node:
        item, _, node = struct.unpack_from('<III', ram, node - 0x02000000)
        head, flags, days = struct.unpack_from('<HBB', ram, item - 0x02000000)
        out.append((head & 0x3FF, flags >> 2 & 7, days))
    return out, struct.unpack_from('<I', ram, savefile.MONEY)[0]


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
    app = QGuiApplication.instance() or QGuiApplication([])
    ws = workspace.Workspace(folder)
    files = ws.files
    world = worldview.World(files)
    room = room_ui.Room(world, built.of(ws))
    members = clan.new_game(room.data).members
    copies = savefile.newest(sav)
    data = copies[min(copies)].data
    by_name = {r['name']: int(r['id'])
               for r in files.rows('stats/missions.tsv')}
    listed = [by_name[n] for n in LISTED]
    drawn = {'White Flowers': (495, 63)}
    sheets = [(sheet, steps, sav, data) for sheet, steps in (
        ('pub', STEPS), ('quit', QUIT_STEPS), ('members', MEMBER_STEPS))]
    for sheet, count in (('equip', len(ITEM_CODES)), ('equip_few', 4)):
        held, raw = with_items(folder, out, ITEM_CODES[:count])
        sheets.append((sheet, EQUIP_STEPS, held, raw))
    for sheet, steps, sav, data in sheets:
        state = new_state(data, listed)
        state['save'] = bytearray(data)
        state['rolled'] = {by_name[n]: {'items': list(v), 'cards': [0, 0]}
                           for n, v in drawn.items()}
        play(rom, sav, world, room, members, state, listed, steps,
             os.path.join(out, sheet + '.png'))
    return 0


def with_items(folder, out, codes):
    """(sav, its slot) of the story save holding the mission items `codes`."""
    path = os.path.join(out, 'items.sav')
    records = b''.join(bytes((code, 0, 0, 0)) for code in codes)
    subprocess.run([sys.executable, '-m', 'ffta.savefile', 'set',
                    os.path.join(out, 'story.sav'), path, '--data', folder,
                    '--poke', '%#x=%s' % (savefile.MISSION_ITEMS,
                                          records.hex())],
                   check=True, stdout=subprocess.DEVNULL)
    raw = open(path, 'rb').read()
    copies = savefile.newest(raw)
    return world_save(raw), copies[min(copies)].data


def new_state(data, listed):
    state = worldview.new_state()
    state['funds'] = savefile.get(data, savefile.MONEY, 4)
    state['party'] = 18
    state['flags'] = {n for n in range(0x800)
                      if data[savefile.FLAGS + n // 8] >> n % 8 & 1}
    state['missions'] = [(i, worldpub.worldmission.OFFERED) for i in listed]
    return state


def play(rom, sav, world, room, members, state, listed, steps, path):
    core, run, keys = game(rom, sav)
    run(keys([k for k in TRAVEL_KEYS if k[0] < 8700]), 8600)
    for _ in range(2):
        run(keys([(1, A)]), 90)
    run({}, 60)
    worldpub.open(world, state, 2)
    lines = []
    for name, presses in steps:
        for theirs, ours, wait in presses:
            if theirs > 0:
                run(keys([(1, theirs)]), wait)
            else:
                run({}, wait)
            if ours:
                worldpub.press(world, state, ours, members)
            running = [i for i, status in state['missions']
                   if status == 0 and i in listed]
        if state['menu']['screen'] in ('say', 'missions') and not running:
                state['menu']['shown'] = listed
        compare(core, room.draw(state, members), name,
                state['menu']['screen'], lines)
        if name in ('accepted', 'kept', 'quitted', 'after'):
            theirs, money = missions(core)
            days = state.get('days', {})
            print('  game', [e for e in theirs if e[0] in listed], money)
            print('  ours', [(i, s, days.get(i, 0))
                             for i, s in state['missions']], state['funds'])
            if os.path.basename(path).startswith('equip'):
                core_items = core.state()[EWRAM:][
                    savefile.MISSION_ITEMS:savefile.MISSION_ITEMS + 32]
                print('  game items', core_items.hex())
                print('  our items ', bytes(state['save'][
                    savefile.MISSION_ITEMS:savefile.MISSION_ITEMS + 32]).hex())
    write_png(path, 724, len(lines), lines)

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
