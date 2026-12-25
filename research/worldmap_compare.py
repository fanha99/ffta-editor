#!/usr/bin/env python3
"""The Python world map screen against mGBA's, pixel by pixel.

    python research/worldmap_compare.py <rom> <newgame.sav> <workspace> <outdir>
        [--rom2 IMAGE] [case ...]

The drawer reads world/ and screens/ of <workspace>, else the ROM's.  For
each case the emulator is run to one frame, the screen's state is read from its
RAM, the drawer draws that state from <workspace> and the share of equal pixels
(5 bits a channel) is printed; OUTDIR gets emulator, drawing and difference
side by side.  The drawer's animation phases are not in RAM in a usable form,
so the phase of each sprite is the one that matches best.

The `journey` cases walk the party with ffta/gamedata/worldwalk.py from the
state the emulator has when the walk begins, and compare every frame: cursor,
scroll, date, each figure's place and facing, and the drawn screen.  The frames
the game spends computing a day (no count of the pause yet) are left out.
"""
import ctypes as C
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tests')]

from ffta.core import mgba
from ffta.core.png import write_png
from ffta.gamedata import worldview, worldwalk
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


# name: (key presses, first and last frame kept, goal slot)
JOURNEYS = {
    # to slot 20: three paths, two days passed on the way
    'journey': (LOAD + [(6900 + 6 * k, DOWN) for k in range(7)]
                + [(7100 + 6 * k, LEFT) for k in range(3)] + [(7400, A)],
                7390, 7700, 20),
    # a fourth walk on an image where a clan has come (clan_chance 100,
    # spawn_after_story_step 0; give it as --rom2): the clan chases
    'chase': (CASES['days'][0] + presses(2, 16100, 4, 150)
              + [(17000 + 6 * k, UP) for k in range(7)] + [(17300, A)]
              + [(f, A) for f in range(18500, 18800, 120)],
              17300, 17450, 18),
}


def emulate_span(rom_path, sav, keys, first, last):
    """[(picture, state)] of every frame from `first` to `last`."""
    core = mgba.Core(mgba.CORE, rom_path)
    address, size = core.save_memory()
    C.memmove(address, sav, min(size, len(sav)))
    script, held, out = {}, 0x3FF, []
    for at, key in keys:
        script[at] = 0x3FF & ~key
        script[at + 6] = 0x3FF
    for n in range(1, last + 1):
        held = script.get(n, held)
        core.keys = held
        core.want = n >= first
        core.lib.retro_run()
        if n >= first:
            out.append((core.rgb()[2], core.state()))
    return out


def journey(world, rom_path, sav, name, out):
    keys, first, last, goal = JOURNEYS[name]
    frames = emulate_span(rom_path, sav, keys, first, last)
    rows = []
    for shot, s in frames:
        state = read_state(s)
        heap = struct.unpack_from('<I', s, IWRAM + 0x2810)[0] - 0x02000000
        party = s[EWRAM + heap + 0x7B8:][:0x34]
        rows.append((shot, state, party[8], s[EWRAM + 0x1F4E8]))
    start = next(i for i, row in enumerate(rows) if row[2] == 1)
    before = rows[start - 1][1]
    markers = [dict(f, looks=f['kind'] - 1, home=f['slot'])
               for f in before['figures'][1:]]
    walk = worldwalk.Walk(world, dict(before, party=before['slot'],
                                      markers=markers))
    play, busy = [start], False                 # the rows that are game time
    for i in range(start + 1, len(rows)):
        if rows[i][1]['day'] != rows[play[-1]][1]['day']:
            busy = True                         # the arrival itself
        elif busy and rows[i][3] != 1:
            continue
        else:
            busy = False
        play.append(i)
    wrong, pixels, drawn, last_frame = [], 0, 0, None
    for k, frame in enumerate(walk.journey(goal)):
        if k >= len(play):
            break
        state = rows[play[k]][1]
        ours = (frame['cursor'], frame['scroll'], [
            (f['x'], f['y'], f['facing']) for f in frame['figures']])
        game = (state['cursor'], state['scroll'], [
            (f['x'], f['y'], f['now']) for f in state['figures']])
        if ours != game:
            wrong.append((first + play[k], ours, game))
        # a picture shows the figures of the frame before its scroll
        if last_frame and play[k] + 1 < len(rows):
            shown = dict(frame, figures=last_frame['figures'])
            got = match(world.draw(shown), rows[play[k] + 1][0])
            pixels += got
            drawn += 1
            if got != 38400:
                print('  picture %d: %d pixels differ' % (first + play[k] + 1,
                                                       38400 - got))
                picture(os.path.join(out, '%s_%d.png' % (name, k)),
                        world.draw(shown), rows[play[k] + 1][0])
        last_frame = dict(frame, figures=[dict(f) for f in frame['figures']])
    print('%-8s %d frames walked, %d differ in state; %d drawn, %.3f%% of '
          'pixels' % (name, drawn + 1, len(wrong), drawn, pixels / drawn / 384))
    for w in wrong[:5]:
        print('  frame %d: drawer %s game %s' % w)


# icon effects, started by writing what 0803701C reads into the screen's work
# block: (kind it holds, location, frames compared)
EFFECTS = {'fx_drop': (1, 'drop', 2, 60), 'fx_shake': (2, 'pick', 3, 20),
           'fx_cycle': (3, 'cycle', 8, 40), 'fx_blink': (5, 'blink', 2, 60)}


def effect(world, rom_path, sav, name, out):
    number, kind, location, count = EFFECTS[name]
    core = mgba.Core(mgba.CORE, rom_path)
    address, size = core.save_memory()
    C.memmove(address, sav, min(size, len(sav)))
    script, held = {}, 0x3FF
    for at, key in LOAD:
        script[at] = 0x3FF & ~key
        script[at + 6] = 0x3FF
    for n in range(1, 6801):
        core.keys = held = script.get(n, held)
        core.lib.retro_run()
    s = bytearray(core.state())
    heap = struct.unpack_from('<I', s, IWRAM + 0x2810)[0] - 0x02000000
    work = EWRAM + heap + 0x685     # kind, location - 1, frames, tick
    s[work:work + 4] = bytes((number, location - 1, 120, 0))
    core.load_state(bytes(s))
    exact, ticks, phase = 0, [], None
    for n in range(count):
        core.want = True
        core.lib.retro_run()
        shot, state = core.rgb()[2], read_state(core.state())
        if phase is None:       # the cursor's and party's animation phases
            best_phases(world, state, shot)
            phase = dict(state['ticks'])
        state['ticks'] = {k: v + n for k, v in phase.items()}
        # the next tick of the effect, else any; a shake also any offset
        jitters = ([(x, y) for x in range(-3, 3) for y in range(-3, 3)]
                   if kind == 'pick' else [None])
        near = [ticks[-1] + 1, ticks[-1]] if ticks else []
        found = None
        # a shake's picture does not tell its frame
        for tick in [n] if kind == 'pick' else near + list(range(64)):
            for jitter in jitters:
                state['effect'] = (kind, location, tick) + (
                    (jitter,) if jitter else ())
                rows = world.draw(state)
                got = match(rows, shot)
                if found is None or got > found[0]:
                    found = got, tick, rows, jitter
                if got == 38400:
                    break
            if found[0] == 38400 or found[0] > 38390 and tick in near:
                break
        if found[0] != 38400:       # a step of the cursor or the party ends
            state['effect'] = (kind, location, found[1]) + (
                (found[3],) if found[3] else ())
            got = best_phases(world, state, shot)
            if got > found[0]:
                phase = {k: v - n for k, v in state['ticks'].items()}
                found = got, found[1], world.draw(state), found[3]
        ticks.append(found[1])
        exact += found[0] == 38400
        if found[0] != 38400:
            print('  frame %d: %d pixels differ' % (n, 38400 - found[0]),
                  flush=True)
            picture(os.path.join(out, '%s_%d.png' % (name, n)), found[2], shot)
    print('%-8s %d of %d frames equal; effect ticks %s' % (
        name, exact, count, ticks), flush=True)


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
             'slot': (ew(0x2E54)[0] & 31),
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
            'now': e[0x31] & 15,
            # what a walk needs of a clan
            'slot': e[3] + 1, 'behaviour': bits >> 6 & 15, 'goal': e[5] + 1,
            'days': ew(0x2E34 + 6 * (i - 1) + 5)[0] >> 1 if i else 0,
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
    rom, sav_path, folder, out = argv[:4]
    os.makedirs(out, exist_ok=True)
    with open(sav_path, 'rb') as f:
        sav = world_save(f.read())
    world = worldview.World(folder)
    for name in argv[4:] or list(CASES) + ['journey'] + list(EFFECTS):
        if name in EFFECTS:
            effect(world, other or rom, sav, name, out)
            continue
        if name in JOURNEYS:
            journey(world, other or rom, sav, name, out)
            continue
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
