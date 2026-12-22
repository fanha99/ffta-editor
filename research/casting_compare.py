#!/usr/bin/env python3
"""The casting effect (ffta/gfx/spells/casting.py) against the game on mGBA,
where scene event 227 plays `clip 47`.

    python research/casting_compare.py [CASTING]

CASTING (0x503, Stop's) is put in place of the constant of `clip 47`
(0x0811E9A4) to capture another effect or colour row.
Captures the scene's frames into build/casting/ and compares tiles, objects,
the glow's map, its scroll, the blend and the two palette rows from the frame
the caster's pose starts.
"""
import os
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'research'))

from ffta.core import mgba                                  # noqa: E402
from ffta.core.png import write_png                         # noqa: E402
from ffta.core.rompath import take_rom                      # noqa: E402
from ffta.gfx.spells.casting import Casting                 # noqa: E402
from ffta.scene import preview                              # noqa: E402
import fire_capture as fc                                   # noqa: E402
import fire_compare                                         # noqa: E402
import scene_trace                                          # noqa: E402

EVENT = 227
START = 431                 # the scene frame the caster's pose starts on
CASTER = 51, 0              # sprite set, facing: the ghost
AT = 137, 120               # where it stands on the screen
CONSTANT = 0x0811E9A4       # the casting word `clip 47` passes


def capture(rom, first, last, folder):
    path = os.path.join(folder, 'scene.gba')
    with open(path, 'wb') as f:
        f.write(preview.image_of(rom, EVENT))
    core = mgba.Core(mgba.CORE, path)
    ram = scene_trace.Ram(core)
    n, began, out = 0, None, {}
    while began is None or n - began < last:
        if began is None:
            core.keys = mgba.demo_keys(n)
        else:
            core.keys = 0x3FE if (n - began) % 40 < 4 \
                and n - began >= 40 else 0x3FF
        core.want = began is not None and first <= n + 1 - began <= last
        core.lib.retro_run()
        n += 1
        if began is None:
            ram.refresh()
            if ram.scripts():
                began = n
            elif n > 4000:
                raise SystemExit('the scene does not start')
        elif core.want:
            state = core.state()
            out[n - began] = dict(
                rgb=core.rgb()[2], io=state[fc.IO:fc.IO + 0x60],
                pram=state[fc.PRAM:fc.PRAM + 0x400],
                oam=state[fc.OAM:fc.OAM + 0x400],
                vram=state[fc.VRAM:fc.VRAM + 0x18000])
    return out


def main(argv):
    path, argv = take_rom(argv)
    with open(path, 'rb') as f:
        rom = bytearray(f.read())
    casting = int(argv[0], 0) if argv else 0x503
    struct.pack_into('<I', rom, CONSTANT - 0x08000000, casting)
    rom = bytes(rom)
    cast = Casting(rom, casting, *AT, caster=CASTER)
    mine = cast.frames()
    with tempfile.TemporaryDirectory() as folder:
        frames = capture(rom, START, START + len(mine) - 1, folder)
    bad, rows = {}, []
    for t, f in enumerate(mine):
        g = frames[START + t]
        io = lambda at: struct.unpack_from('<H', g['io'], at)[0]
        oam = [struct.unpack_from('<3H', g['oam'], 8 * n) for n in range(128)]
        pram = struct.unpack_from('<512H', g['pram'])
        ours = [o for o in f.objects]
        theirs = [o for o in oam if o[0] & 0x300 != 0x200 and any(
            a <= 0x10000 + (o[2] & 0x3FF) * 32 < a + size
            for a, size in cast.loaded[-1:])]
        checks = {'objects': fire_compare.seen_objects(theirs)
                  == fire_compare.seen_objects(ours)}
        if f.bg_map:
            seen = fire_compare.seen_map(f.bg_map, f.scroll)
            game = struct.unpack_from('<1024H', g['vram'], 0x5800)
            checks.update({
                'tiles': all(cast.vram[a:a + n] == g['vram'][a:a + n]
                             for a, n in cast.loaded),
                'map': fire_compare.seen_map(game, f.scroll) == seen,
                'BG2 on': bool(io(0) & 0x400),
                'scroll': (io(0x18) & 255, io(0x1A) & 255)
                == (f.scroll[0] & 255, f.scroll[1] & 255),
                'blend': (io(0x50), io(0x52)) == f.blend,
                'BG colours': list(pram[97:104]) == f.bg_palette[97:104],
                'object colours':
                    list(pram[353:356]) == f.obj_palette[97:100]})
        for name, ok in checks.items():
            if not ok:
                bad.setdefault(name, []).append(t)
        if t % 8 == 4:
            screen = fire_compare.screen(g['rgb'])
            under = fire_compare.screen(frames[START]['rgb'])
            drawn = cast.compose(f, under)
            rows += [bytes(c for p in screen[y] for c in p)
                     + drawn[720 * y:720 * y + 720] for y in range(160)]
    out = os.path.join(ROOT, 'build', 'casting')
    os.makedirs(out, exist_ok=True)
    write_png(os.path.join(out, 'compare.png'), 480, len(rows), rows)
    print('%d frames, glow from %d' % (len(mine), cast.ready + 2))
    for name, at in bad.items():
        print('%-16s differs on %d: %s' % (name, len(at), at[:12]))
    if not bad:
        print('every frame      same')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
