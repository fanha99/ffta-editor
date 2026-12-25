#!/usr/bin/env python3
"""What mGBA shows while an effect is cast, one record a frame: the ground
truth for the Python player of spell animations.

    python research/fire_capture.py [--attacker SET ITEM] [ANIMATION [FIRST LAST]]

--attacker casts with sprite set SET in place of the battle's and with the pose,
weapon sprite and type of ITEM in place of its bow's, into build/fire/<id>-SET-ITEM.

The battle is tests/spells_test.py's (the Potion given the animation, 24 Fire
unless named).  Writes build/fire/<id>/trace.pkl.gz: {'image': ROM bytes, 'frames': {frame:
{rgb, io, pram, oam, vram, players}}}, and a contact sheet
build/fire/<id>/sheet.png of every 8th frame.  `players` is the song header each of
the three sound players holds with its clock.
"""
import ctypes as C
import gzip
import os
import pickle
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import testlib as t
import newbattle_test as nb
import spells_test
import worldmap_data_boot as wm
from ffta.battle import newbattle, poses
from ffta.gfx import spell, sprites
from ffta.core import mgba
from ffta.core.build import B
from ffta.core.png import write_png

OUT = os.path.join(ROOT, 'build', 'fire')
PLAYERS = (0x0200F2A0, 0x0200F2E0, 0x0200F320)
IO, PRAM, OAM, VRAM, WRAM = 0x400, 0x800, 0xC00, 0x1000, 0x21000


PATCHES = {181: {0x080F47DE: 0x46C0}, 280: {0x0810A5F0: 0x2434},
           **{a: {0x081087C4: 0x2634} for a in (124, 125, 126)},
           **{a: {0x081055D6: 0x46C0} for a in range(234, 239)},
           106: {0x080F7C34: 0x2434}, 327: {0x080F7C34: 0x2434},
           **{a: {0x080F8F22: 0x2234} for a in (113, 114, 115)},
           117: {0x080F9228: 0x2234},
           128: {0x080FAE7A: 0x2234}, 329: {0x080F6FE4: 0x2434},
           220: {0x08103F22: 0x2090, 0x08103F24: 0x0040},
           221: {0x08103F22: 0x2001, 0x08103F24: 0x46C0},
           61: {0x080DD670: 0x2001, 0x080DD672: 0x4770},
           279: {0x080DD670: 0x2001, 0x080DD672: 0x4770},
           300: {0x080DD5EC: 0x2000, 0x080DD5EE: 0x4770,
                 0x080DC4E0: 0x2001, 0x080DC4E2: 0x4770},
           266: {0x080F65B6: 0x46C0, 0x080F6622: 0x2134},
           284: {0x0810AEEE: 0x2234, 0x0810AF90: 0x46C0,
                 0x0810AED4: 0x2001, 0x0810AED6: 0x46C0}}


def image(animation):
    spec = {'battles': nb.SPEC['battles'][:1]}
    out = bytearray(newbattle.build(t.rom(), spec)[0].result())
    struct.pack_into('<H', out, 0x0855187C - B + 0x1C
                     * spells_test.POTION_ABILITY + 0x14, animation)
    for address, value in PATCHES.get(animation, {}).items():
        struct.pack_into('<H', out, address - B, value)
    return bytes(out)


SAMPLE_SET, SAMPLE_ITEM = 31, 162


def dressed(rom, number, item):
    """(the image with sprite set `number` and item `item`'s type and sprite in
    the places of the battle's attacker's, the player's numbers for it)."""
    out = bytearray(rom)
    index = struct.unpack_from('<I', rom, sprites.SPRITE_INDEX_PTR - B)[0] - B
    out[index + 4 * SAMPLE_SET:index + 4 * SAMPLE_SET + 4] = \
        rom[index + 4 * number:index + 4 * number + 4]
    at, mine = (sprites.ITEMS - B + i * sprites.ITEM_REC
                for i in (item, SAMPLE_ITEM))
    for off, size in ((poses.ITEM_TYPE, 1), (poses.ITEM_SPRITE, 2)):
        out[mine + off:mine + off + size] = rom[at + off:at + off + size]
    kind = rom[at + poses.ITEM_TYPE]
    return bytes(out), {
        'attacker.pose': poses.ATTACK_POSE.get(kind, poses.UNARMED)
        + (spell.ATTACKER[1]() & 3),
        'attacker.swing': spell.swing_song(kind)}


def main(argv):
    attacker = None
    if argv[:1] == ['--attacker']:
        attacker, argv = (int(argv[1]), int(argv[2])), argv[3:]
    animation = int(argv[0]) if argv else spells_test.FIRE
    first, last = map(int, argv[1:3]) if len(argv) > 2 else (19880, 20700)
    out = os.path.join(OUT, '-'.join(map(str, (animation,) + (attacker or ()))))
    os.makedirs(out, exist_ok=True)
    rom, mine = image(animation), {}
    if attacker:
        rom, mine = dressed(rom, *attacker)
    path = os.path.join(out, 'cast.gba')
    with open(path, 'wb') as f:
        f.write(rom)
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())

    script = {}
    for at, key in spells_test.keys():
        script[at] = 0x3FF & ~key
        script[at + 6] = 0x3FF
    core = mgba.Core(mgba.CORE, path)
    address, size = core.save_memory()
    C.memmove(address, sav, min(size, len(sav)))

    frames, held = {}, 0x3FF
    for frame in range(1, last + 1):
        held = script.get(frame, held)
        core.keys = held
        core.want = frame >= first
        core.lib.retro_run()
        if not core.want:
            continue
        state = core.state()
        frames[frame] = {
            'rgb': core.rgb()[2],
            'io': state[IO:IO + 0x60], 'pram': state[PRAM:PRAM + 0x400],
            'oam': state[OAM:OAM + 0x400],
            'vram': state[VRAM:VRAM + 0x18000],
            'players': [state[WRAM + p - 0x02000000:][:0x40]
                        for p in PLAYERS]}

    with gzip.open(os.path.join(out, 'trace.pkl.gz'), 'wb', 3) as f:
        pickle.dump({'image': rom, 'frames': frames, 'mine': mine}, f)

    picked = sorted(frames)[::8]
    across = 6
    wide, high = 240 * across, 160 * ((len(picked) + across - 1) // across)
    sheet = bytearray(wide * high * 3)
    for n, frame in enumerate(picked):
        x, y = n % across * 240, n // across * 160
        for row in range(160):
            at = ((y + row) * wide + x) * 3
            sheet[at:at + 720] = frames[frame]['rgb'][row * 720:row * 720
                                                      + 720]
    write_png(os.path.join(out, 'sheet.png'), wide, high,
              [sheet[y * wide * 3:(y + 1) * wide * 3] for y in range(high)])
    print('%d frames -> %s' % (len(frames), out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
