#!/usr/bin/env python3
"""A frame of a scene from the game on mGBA beside ffta/ui/stageview.py's, and
how many of their pixels agree.

    python -m research.scene_shot EVENT FRAME [out.png]

The picture is the game's, then ours, then the game's with the pixels that
differ in magenta.  Frames count as research/scene_trace.py's do.
"""
import os
import sys
import tempfile

from PySide6.QtGui import QImage, QPainter

from ffta.core import mgba
from ffta.core.rompath import take_rom
from ffta.scene import preview
from ffta.scene import stage as scene
from ffta.ui import stageview
from research import scene_trace

SLACK = 8               # a colour channel may differ this much


def game_frame(rom, event, frame, work=None):
    """The QImage the game shows `frame` frames into the scene."""
    with tempfile.TemporaryDirectory(dir=work) as folder:
        path = os.path.join(folder, 'scene.gba')
        with open(path, 'wb') as f:
            f.write(preview.image_of(rom, event))
        core = mgba.Core(mgba.CORE, path)
        ram = scene_trace.Ram(core)
        n, began = 0, None
        while True:
            if began is None:
                core.keys = mgba.demo_keys(n)
            else:
                core.keys = 0x3FE if (n - began) % 40 < 4 \
                    and n - began >= 40 else 0x3FF
            core.want = began is not None and n + 1 - began >= frame
            core.lib.retro_run()
            n += 1
            if began is None:
                ram.refresh()
                if ram.scripts():
                    began = n
                elif n > 4000:
                    raise SystemExit('the scene does not start')
            elif n - began >= frame:
                width, height, rgb = core.rgb()
                return QImage(rgb, width, height, width * 3,
                              QImage.Format_RGB888).convertToFormat(
                                  QImage.Format_ARGB32)


def our_frame(rom, event, frame):
    stage = scene.Stage.of_event(rom, event, tap=40)
    for _ in range(frame):
        stage.step()
    return stageview.View(stage.data).draw(stage)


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
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    event, frame = int(argv[0]), int(argv[1])
    game, ours = game_frame(rom, event, frame), our_frame(rom, event, frame)
    share, marked = compare(game, ours)
    print('event %d frame %d: %.1f%% of the pixels agree'
          % (event, frame, 100 * share))
    if len(argv) == 3:
        sheet = QImage(game.width() * 3 + 8, game.height(),
                       QImage.Format_ARGB32)
        sheet.fill(0xFFFFFFFF)
        painter = QPainter(sheet)
        for k, image in enumerate((game, ours, marked)):
            painter.drawImage(k * (game.width() + 4), 0, image)
        painter.end()
        sheet.scaled(sheet.width() * 2, sheet.height() * 2).save(argv[2])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
