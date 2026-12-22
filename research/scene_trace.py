#!/usr/bin/env python3
"""Where each script of a scene stands, frame by frame, read from the RAM of
the game on mGBA.

    python -m research.scene_trace EVENT [--frames N] [--tap N] [--compare]

Prints a line for each frame on which a script moved: frames since the scene
began, then `position` of every script, the root one first.  A is tapped every
--tap frames once the scene runs.  With --compare, set instead against
ffta/scene/stage.py: how many of the places the root script stops it passes,
and how many of its waits take the same frames, to within 2.

Layout: the script manager at *0x020159CC holds a task manager; a script is a
task whose callback is 0x08121FB8, its position the u16 at +0x18 and its kind
the u16 at +0x1A.
"""
import os
import struct
import sys
import tempfile

from ffta.core import mgba
from ffta.core.rompath import take_rom
from ffta.scene import preview
from ffta.scene import stage

STATE_WRAM = 0x21000     # EWRAM inside mGBA's GBASerializedState
EWRAM, EWRAM_SIZE = 0x02000000, 0x40000
MANAGER = 0x020159CC
CALLBACK = 0x08121FB9
STATE_END = 3


class Ram:
    def __init__(self, core):
        self.core, self.blob = core, b''

    def refresh(self):
        self.blob = self.core.state()

    def read(self, address, fmt):
        offset = address - EWRAM
        if not 0 <= offset <= EWRAM_SIZE - struct.calcsize(fmt):
            return None
        return struct.unpack_from(fmt, self.blob, STATE_WRAM + offset)

    def pointer(self, address):
        got = self.read(address, '<I')
        return got[0] if got else 0

    def scripts(self):
        """[(task address, position, kind)] in the order the game runs them."""
        state = self.pointer(MANAGER)
        manager = self.pointer(state) if state else 0
        out = []

        def walk(node):
            seen = 0
            while node and seen < 64:
                seen += 1
                head = self.read(node, '<5IH')
                if not head:
                    return
                if head[0] == CALLBACK and head[5] != STATE_END:
                    out.append((node,) + self.read(node + 0x18, '<HH'))
                walk(head[4])
                node = head[2]
        if manager:
            walk(self.pointer(manager + 4))
        return out


def trace(rom, event, frames=3000, tap=40, work=None):
    """[(frame, ((position, kind, task), ..))], one entry per change."""
    with tempfile.TemporaryDirectory(dir=work) as folder:
        path = os.path.join(folder, 'scene.gba')
        with open(path, 'wb') as f:
            f.write(preview.image_of(rom, event))
        core = mgba.Core(mgba.CORE, path)
        ram = Ram(core)
        frame, began, last, out = 0, None, None, []
        while frame < 2000 + frames:
            if began is None:
                core.keys = mgba.demo_keys(frame)
            else:
                core.keys = 0x3FE if tap and (frame - began) % tap < 4 \
                    and frame - began >= tap else 0x3FF
            core.lib.retro_run()
            frame += 1
            ram.refresh()
            now = tuple(s[1:] + s[:1] for s in ram.scripts())
            if began is None:
                if not now:
                    continue
                began = frame
            if now != last:
                out.append((frame - began, now))
                last = now
            if not now or frame - began >= frames:
                break
        return out


# waits that end when the player or another script does
NOT_TIMED = {'message', 'message_centered', 'notice', 'wait_key', 'wait_all',
             'wait_kind'}


def compare(rom, event, emulated):
    """(stops passed, stops, waits that agree, waits, the others) of a
    `trace` against the same scene on a Stage."""
    gaps, last, root, first = {}, {}, [], None
    for frame, scripts in emulated:
        now = {task: pos for pos, _, task in scripts}
        if first is None and scripts:
            first = scripts[0][2]
        if first in now and (not root or root[-1] != now[first]):
            root.append(now[first])
        for task, (since, pos) in list(last.items()):
            if now.get(task) != pos:
                gaps.setdefault(pos, frame - since)
                del last[task]
        for task, pos in now.items():
            last.setdefault(task, (frame, pos))

    ours = stage.Stage.of_event(rom, event, tap=40)
    ours.run(30000)
    stops = [pos + len(args) + 1
             for _, pos, _, args, script in ours.seen if script is ours.root]
    passed, i = 0, 0
    for pos in root[1:]:
        if pos not in stops[i:]:
            break
        i = stops.index(pos, i) + 1
        passed += 1

    runs = {}
    for frame, pos, name, args, script in ours.seen:
        runs.setdefault(script, []).append((frame, pos + len(args) + 1, name))
    agree, timed, others = 0, 0, []
    for lines in runs.values():
        for (frame, end, name), (following, _, _) in zip(lines, lines[1:]):
            took = following - frame
            if not took or end not in gaps or name in NOT_TIMED:
                continue
            timed += 1
            if abs(gaps[end] - took) <= 2:
                agree += 1
            else:
                others.append((name, took, gaps[end]))
    return passed, len(root) - 1, agree, timed, others


def main(argv):
    rom_path, argv = take_rom(argv)
    check = '--compare' in argv
    argv = [a for a in argv if a != '--compare']
    options = {'--frames': 3000, '--tap': 40}
    for name in options:
        if name in argv:
            at = argv.index(name)
            options[name] = int(argv[at + 1])
            del argv[at:at + 2]
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    emulated = trace(rom, int(argv[0]), options['--frames'], options['--tap'])
    if check:
        passed, stops, agree, timed, others = compare(rom, int(argv[0]),
                                                      emulated)
        print('stops passed %d of %d, waits agreeing %d of %d'
              % (passed, stops, agree, timed))
        for name, ours, game in others:
            print('  %-16s ours %4d, game %4d' % (name, ours, game))
        return 0
    for frame, scripts in emulated:
        print('%5d  %s' % (frame, '  '.join('%04X' % p for p, _, _ in scripts)
                           or 'over'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
