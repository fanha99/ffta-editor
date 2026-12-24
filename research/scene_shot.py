#!/usr/bin/env python3
"""A frame of a scene from the game on mGBA beside ffta/ui/stageview.py's, and
how many of their pixels agree.

    python -m research.scene_shot EVENT FRAME[,FRAME..] [out.png]
        [--poke POS:HEX]..

The picture is the game's, then ours, then the game's with the pixels that
differ in magenta, one row for each frame.  Frames count as
research/scene_trace.py's do.  `--poke 0036:0e00` puts those bytes at that
position of the event's script, in the game and in ours, to try an instruction
on its own (the bytes must keep the length of what they replace).
"""
import os
import sys
import tempfile

from PySide6.QtGui import QImage, QPainter

from ffta.core import mgba
from ffta.core.rompath import take_rom
from ffta.scene import preview
from ffta.scene import romdata
from ffta.scene import stage as scene
from ffta.ui import stageview
from research import scene_trace

SLACK = 9               # one step of 5 bits, 8 or 9 as a byte (pic/bgr.py)


def poked(rom, event, pokes):
    """`rom` with `pokes`, [(position, bytes)], in the event's script.
    Positions are those `python -m ffta.scene.stage` prints, which count the
    set up lines before the script."""
    if not pokes:
        return rom
    data = romdata.of(rom)
    setup = len(scene.Stage.of_event(data, event).code) \
        - len(data.script(event))
    out = bytearray(rom)
    base = data.script_address(event) - 0x08000000 - setup
    for at, put in pokes:
        if at < setup:
            raise SystemExit('%04X is in the set up lines' % at)
        out[base + at:base + at + len(put)] = put
    return bytes(out)


def game_frames(rom, event, frames, work=None):
    """[QImage] the game shows that many frames into the scene."""
    want, found = set(frames), {}
    with tempfile.TemporaryDirectory(dir=work) as folder:
        path = os.path.join(folder, 'scene.gba')
        with open(path, 'wb') as f:
            f.write(preview.image_of(rom, event))
        core = mgba.Core(mgba.CORE, path)
        ram = scene_trace.Ram(core)
        n, began = 0, None
        while len(found) < len(want):
            if began is None:
                core.keys = mgba.demo_keys(n)
            else:
                core.keys = 0x3FE if (n - began) % 40 < 4 \
                    and n - began >= 40 else 0x3FF
            core.want = began is not None and n + 1 - began in want
            core.lib.retro_run()
            n += 1
            if began is None:
                ram.refresh()
                if ram.scripts():
                    began = n
                elif n > 4000:
                    raise SystemExit('the scene does not start')
            elif n - began in want:
                width, height, rgb = core.rgb()
                found[n - began] = QImage(
                    rgb, width, height, width * 3,
                    QImage.Format_RGB888).convertToFormat(QImage.Format_ARGB32)
    return [found[f] for f in frames]


def game_frame(rom, event, frame, work=None):
    """The QImage the game shows `frame` frames into the scene."""
    return game_frames(rom, event, [frame], work)[0]


def our_frames(rom, event, frames):
    """[QImage] of ours, `frames` in rising order."""
    stage = scene.Stage.of_event(rom, event, tap=40)
    view, out, at = stageview.View(stage.data), [], 0
    for frame in frames:
        for _ in range(frame - at):
            stage.step()
        at = frame
        out.append(view.draw(stage))
    return out


def our_frame(rom, event, frame):
    return our_frames(rom, event, [frame])[0]


def compare(game, ours):
    """(share of pixels that agree, the game's picture with the others
    marked)."""
    marked = game.copy()
    same = 0
    for y in range(game.height()):
        for x in range(game.width()):
            a, b = game.pixel(x, y), ours.pixel(x, y)
            if all(abs((a >> s & 255) - (b >> s & 255)) <= SLACK
                   for s in (0, 8, 16)):
                same += 1
            else:
                marked.setPixel(x, y, 0xFFFF00FF)
    return same / (game.width() * game.height()), marked


def main(argv):
    rom_path, argv = take_rom(argv)
    pokes = []
    while '--poke' in argv:
        at = argv.index('--poke')
        position, data = argv[at + 1].split(':')
        pokes.append((int(position, 16), bytes.fromhex(data)))
        del argv[at:at + 2]
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    event = int(argv[0])
    frames = sorted(int(f) for f in argv[1].split(','))
    rom = poked(rom, event, pokes)
    rows = []
    for frame, game, ours in zip(frames, game_frames(rom, event, frames),
                                 our_frames(rom, event, frames)):
        share, marked = compare(game, ours)
        print('event %d frame %d: %.1f%% of the pixels agree'
              % (event, frame, 100 * share))
        rows.append((game, ours, marked))
    if len(argv) == 3:
        width, height = rows[0][0].width(), rows[0][0].height()
        sheet = QImage(width * 3 + 8, (height + 4) * len(rows) - 4,
                       QImage.Format_ARGB32)
        sheet.fill(0xFFFFFFFF)
        painter = QPainter(sheet)
        for y, row in enumerate(rows):
            for x, image in enumerate(row):
                painter.drawImage(x * (width + 4), y * (height + 4), image)
        painter.end()
        sheet.scaled(sheet.width() * 2, sheet.height() * 2).save(argv[2])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
