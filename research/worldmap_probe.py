#!/usr/bin/env python3
"""Walk one path on the world map in mGBA and print the screen's state.

    python research/worldmap_probe.py <rom> <newgame.sav> <outdir>

<rom> may be an edited image (for example one with `clan_chance` at 100%).
Prints a line whenever the day, the current slot or a figure record changes,
compares the name banner in VRAM with the A7 block, and writes PPM shots.
"""
import ctypes as C
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tests')]

from ffta.core import mgba
from ffta.core.arcfmt import A7Archive
from worldmap_data_boot import A, DOWN, TRAVEL_KEYS, world_save

# offsets in mGBA's GBASerializedState
VRAM, IWRAM, EWRAM = 0x1000, 0x19000, 0x21000
BANNERS = 0x083AB42C


def main(rom_path, sav_path, out):
    os.makedirs(out, exist_ok=True)
    with open(rom_path, 'rb') as f:
        rom = f.read()
    with open(sav_path, 'rb') as f:
        sav = world_save(f.read())
    core = mgba.Core(mgba.CORE, rom_path)
    address, size = core.save_memory()
    C.memmove(address, sav, min(size, len(sav)))
    keys = {}
    # three more walks: leave the town (B), cursor up or down, go there
    second = []
    for start, way in ((9500, 0x40), (13100, 0x80), (16700, 0x40)):
        second += ([(f, 2) for f in range(start, start + 900, 150)]
                   + [(f, way) for f in range(start + 1300, start + 1560, 20)]
                   + [(start + 1700, A)]
                   + [(f, A) for f in range(start + 2900, start + 3200, 120)])
    for frame, key in TRAVEL_KEYS + second:
        keys[frame] = 0x3FF & ~key
        keys[frame + 6] = 0x3FF
    held, last = 0x3FF, {}
    shots = {6800, 7340, 11400, 16000, 19600}
    for frame in range(1, 20101):
        held = keys.get(frame, held)
        core.keys = held
        core.want = frame in shots
        core.lib.retro_run()
        if frame in shots:
            w, h, rgb = core.rgb()
            with open(os.path.join(out, 'f%d.ppm' % frame), 'wb') as f:
                f.write(b'P6\n%d %d\n255\n' % (w, h) + rgb)
        if frame < 6600:
            continue
        s = core.state()

        def ew(a, n):
            return s[EWRAM + a - 0x02000000:EWRAM + a - 0x02000000 + n]

        ptr = struct.unpack_from('<I', s, IWRAM + 0x2810)[0]
        if not 0x02000000 <= ptr < 0x02040000:
            continue
        now = {'day': ew(0x02002FBA, 2).hex(),
               'slot': ew(0x02002E54, 1)[0] & 31,
               'records': ew(0x02002E34, 30).hex()}
        figures = []
        for i in range(6):
            e = ew(ptr + 0x7B8 + 0x34 * i, 0x34)
            if e[0] & 1:
                figures.append((i, e[3] + 1, struct.unpack_from('<HxxH', e, 0x2A)[0],
                                struct.unpack_from('<H', e, 0x2C)[0], e[0x31] & 15))
        now['figures'] = figures
        window = ew(0x02002C10, 16)
        now['cursor'] = struct.unpack_from('<HH', window, 6)
        now['scroll'] = struct.unpack_from('<H', window, 12)[0]
        # report a line when the day, a record or a figure's slot changes
        now['at'] = [f[:2] for f in figures]
        changed = [k for k in now if now[k] != last.get(k)]
        if {'day', 'slot', 'records', 'at'} & set(changed):
            print(frame, ' '.join('%s=%s' % (k, now[k]) for k in changed))
        last = now
        if frame in shots:
            compare_banner(rom, s)


def compare_banner(rom, state):
    arc = A7Archive(rom, BANNERS)
    loaded = state[VRAM + 0x10980:VRAM + 0x10980 + 64 * 14]
    found = []
    offsets = struct.unpack_from('<30H', rom, 0x391E02)
    for loc in range(30):
        first, count = offsets[loc] // 2, rom[0x391DE4 + loc] + 5
        data = b''.join(arc.decode(first + k) for k in range(count))
        if loaded.startswith(data):
            found.append(loc + 1)
    print('  name banner tiles at 0x06010980 = location', found)


if __name__ == '__main__':
    main(*sys.argv[1:4])
