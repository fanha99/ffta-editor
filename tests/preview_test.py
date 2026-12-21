#!/usr/bin/env python3
"""ffta/scene/preview.py: the image in which New Game plays one scene.  With
--boot, scenes of three kinds are looked at in the mGBA core.

    python tests/preview_test.py [--boot]
"""
import struct
import subprocess
import sys

import testlib as t
from ffta.core import mgba
from ffta.core.build import B
from ffta.scene import cutscenes as cs
from ffta.scene import preview

# the opening (loads its map), a scene that is given one, one mid-battle
EVENTS = (1, 4, 10)
FRAMES = 780 + 600


def placed(image, event):
    """The script the image's event 1 runs."""
    group, script, _ = preview.entry_of(image, event)
    base = cs.archive_base(image)
    table = cs.groups(image, base)[group - 1]
    return table + struct.unpack_from('<I', image, table - B + script * 4)[0]


def look(path):
    """Colours in the frame 600 after New Game (a process of its own)."""
    core = mgba.Core(mgba.CORE, path)
    for frame in range(1, FRAMES + 1):
        core.keys = mgba.demo_keys(frame) if frame < 780 else 0x3FF
        core.want = frame == FRAMES
        core.lib.retro_run()
    _, _, rgb = core.rgb()
    print(len({rgb[i:i + 3] for i in range(0, len(rgb), 3)}))


def main():
    rom = t.rom()
    for event in EVENTS:
        image = preview.image_of(rom, event)
        address = placed(image, 1)
        code = preview.script_bytes(rom, placed(rom, event))
        t.check('event %d: event 1 runs it' % event,
                preview.entry_of(image, 1) == preview.entry_of(rom, event)
                and code in image[address - B:address - B + len(code) + 200])
        if '--boot' in sys.argv:
            path = t.work('preview', 'event%d.gba' % event)
            with open(path, 'wb') as f:
                f.write(image)
            out = subprocess.run([sys.executable, __file__, '--look', path],
                                 capture_output=True, text=True, cwd=t.ROOT)
            # an empty sky is a gradient of under 30 colours
            colours = int(out.stdout.strip() or 0)
            t.check('event %d: a map is on screen' % event, colours > 40,
                    '%d colours %s' % (colours, out.stderr[-300:]))
    try:
        preview.image_of(rom, 0)
        t.check('event 0 is refused', False)
    except ValueError:
        t.check('event 0 is refused', True)
    t.finish()


if __name__ == '__main__':
    if sys.argv[1:2] == ['--look']:
        look(sys.argv[2])
    else:
        main()
