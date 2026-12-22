#!/usr/bin/env python3
"""The Python world map screen against mGBA's, pixel by pixel.

    python research/worldmap_compare.py <rom> <newgame.sav> <assets> <outdir>
        [--rom2 IMAGE] [case ...]

<assets> holds world/ and screens/ (an extracted folder or a workspace).  For
each case the emulator is run to one frame, the screen's state is read from its
RAM, the drawer draws that state from <assets> and the share of equal pixels
(5 bits a channel) is printed; OUTDIR gets emulator, drawing and difference
side by side.  The drawer's animation phases are not in RAM in a usable form,
so the phase of each sprite is the one that matches best.
"""
import ctypes as C
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tests')]

from ffta.core import mgba
from ffta.core.png import write_png
from ffta.gamedata import worldview
from worldmap_data_boot import A, DOWN, LEFT, LOAD, TRAVEL_KEYS, UP, world_save

IWRAM, EWRAM = 0x19000, 0x21000


def presses(keys, start, count, step=20):
    return [(start + step * k, keys) for k in range(count)]


# name: (key presses, frame)
CASES = {
    'start': (LOAD, 6800),
    'cursor': (LOAD + presses(DOWN, 6900, 8), 7200),
    'north': (LOAD + presses(UP | LEFT, 6900, 40, 8), 7400),
    # 48 frames after the confirming A: the party between two places
    'walking': (TRAVEL_KEYS, 7340),
    # B leaves the town the party walked into
    'walked': (TRAVEL_KEYS + presses(2, 9500, 6, 150), 10700),
}
THIRD = []
for start, way in ((9500, UP), (13100, DOWN), (16700, UP)):
    THIRD += ([(f, 2) for f in range(start, start + 900, 150)]
              + [(f, way) for f in range(start + 1300, start + 1560, 20)]
              + [(start + 1700, A)]
              + [(f, A) for f in range(start + 2900, start + 3200, 120)])
# two more walks, then B out of the town
CASES['days'] = (TRAVEL_KEYS + [(f, k) for f, k in THIRD if f < 16700]
                 + presses(2, 16100, 4, 150), 17000)


def emulate(rom_path, sav, keys, frame):
    core = mgba.Core(mgba.CORE, rom_path)
    address, size = core.save_memory()
    C.memmove(address, sav, min(size, len(sav)))
    script = {}
    for at, key in keys:
        script[at] = 0x3FF & ~key
        script[at + 6] = 0x3FF
    held, before = 0x3FF, []
    for n in range(1, frame + 1):
        held = script.get(n, held)
        core.keys = held
        core.want = n == frame
        if n >= frame - 1:
            # what frame n shows was set up by the end of frame n - 1,
            # where the figures stand by the end of frame n - 2
            before.append(core.state())
        core.lib.retro_run()
    return core.rgb()[2], before


def read_state(s):
    def ew(a, n=1):
        return s[EWRAM + a:EWRAM + a + n]

    window = ew(0x2C10, 0x24C)
    cursor = struct.unpack_from('<HH', window, 6)
    state = {'cursor': cursor,
             'scroll': struct.unpack_from('<H', window, 12)[0],
             'month': ew(0x2FBA)[0], 'day': ew(0x2FBB)[0],
             'funds': struct.unpack('<I', ew(0x1F64, 4))[0],
             'open': window[0x248] & 3, 'places': {}, 'figures': [],
             'cursor_shown': bool(window[0] & 1),
             'buttons': (window[0x19], window[0x18])}
    for i in range(30):
        record = window[0xB0 + 12 * i:0xB0 + 12 * i + 12]
        if record[1] & 1:
            state['places'][i + 1] = (record[3], record[1])
    heap = struct.unpack_from('<I', s, IWRAM + 0x2810)[0] - 0x02000000
    for i in range(6):
        e = ew(heap + 0x7B8 + 0x34 * i, 0x34)
        bits = struct.unpack_from('<H', e)[0]
        if not bits & 1:
            continue
        moved = bits >> 2 & 1
        mode = bits >> 11 & 3
        available = bits >> 10 & 1
        state['figures'].append({
            'x': e[0x2A], 'y': struct.unpack_from('<H', e, 0x2C)[0],
            'kind': bits >> 3 & 7 if moved else 0,
            'hidden': bits >> 13 & 1 or moved and mode == 1 and available,
            'facing': e[0x31] >> 4,     # the one the sprite entry holds
            'priority': (0 if not moved else 1) if available else 2})
    return state


def match(rows, shot):
    return sum(tuple(c >> s & 31 for s in (0, 5, 10))
               == tuple(v >> 3 for v in shot[3 * (240 * y + x):][:3])
               for y, row in enumerate(rows) for x, c in enumerate(row))


def best_phases(world, state, shot):
    ticks = {}
    state['ticks'] = ticks
    names = ['cursor'] + sorted({('walker_party', 'walker_red', 'walker_blue',
                                  'walker_red')[f['kind'] if 'kind' in f else 0]
                                 for f in state['figures']})
    best = match(world.draw(state), shot)
    for _ in range(2):
        for name in names:
            sprite = 'feathers' if name == 'cursor' else name
            animation = 0 if name == 'cursor' else next(
                (f.get('facing', 0) for f in state['figures']), 0)
            start = 0
            for picture, frames in world.anims.get((sprite, animation), []):
                kept = ticks.get(name, 0)
                ticks[name] = start
                got = match(world.draw(state), shot)
                if got > best:
                    best = got
                else:
                    ticks[name] = kept
                start += frames
    return best


def picture(path, rows, shot):
    out = []
    for y, row in enumerate(rows):
        real = list(shot[3 * 240 * y:3 * 240 * (y + 1)])
        ours, diff = [], []
        for x, c in enumerate(row):
            v = [(c >> s & 31) * 8 for s in (0, 5, 10)]
            ours += v
            same = [a >> 3 for a in v] == [a >> 3 for a in real[3 * x:3 * x + 3]]
            diff += [a // 4 for a in real[3 * x:3 * x + 3]] if same else [255, 0, 255]
        out.append(real + ours + diff)
    write_png(path, 720, 160, out)


def main(argv):
    other = None
    if '--rom2' in argv:
        i = argv.index('--rom2')
        other = argv[i + 1]
        del argv[i:i + 2]
    rom, sav_path, assets, out = argv[:4]
    os.makedirs(out, exist_ok=True)
    with open(sav_path, 'rb') as f:
        sav = world_save(f.read())
    world = worldview.World(assets)
    for name in argv[4:] or CASES:
        keys, frame = CASES[name]
        shot, raw = emulate(other or rom, sav, keys, frame)
        state = read_state(raw[1])
        for now, was in zip(state['figures'], read_state(raw[0])['figures']):
            now['x'], now['y'] = was['x'], was['y']
        got = best_phases(world, state, shot)
        picture(os.path.join(out, name + '.png'), world.draw(state), shot)
        print('%-8s frame %5d: %5d of 38400 pixels, %.2f%%  cursor %s scroll %d'
              ' day %d, %d places, %d figures' % (
                  name, frame, got, got / 384, state['cursor'],
                  state['scroll'], state['day'], len(state['places']),
                  len(state['figures'])))


if __name__ == '__main__':
    main(sys.argv[1:])
