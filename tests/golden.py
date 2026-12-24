#!/usr/bin/env python3
"""Whether the pictures our code makes are still the same: for changes that
move or speed up picture code and must not change what it draws.

    python tests/golden.py save      # before the change
    python tests/golden.py check     # after it: names what differs

Digests go to build/golden/digests.json, the workspace they are drawn from is
build/golden/ws (made when missing or of an older export).  Covered: every PNG
of the workspace as read_indexed() reads it, PNGs of every filter and depth,
units standing, portraits, maps, and frames of the scenes in SCENES.
"""
import glob
import hashlib
import json
import os
import random
import struct
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import testlib as t

HOME = os.path.join(t.ROOT, 'build', 'golden')
WS = os.path.join(HOME, 'unedited')         # a workspace
ASSETS = os.path.join(HOME, 'assets')       # every picture of an export
SAVED = os.path.join(HOME, 'digests.json')
WORKERS = 6
SETS, FACES, MAPS = 248, 103, 162
# plain ones, those that recolour an actor (95 turns one to stone), then a
# grey unit in flight, a card, a unit seen through, a beam
SCENES = (1, 9, 28, 95, 14, 16, 49, 61, 63, 104, 131, 226, 25, 105, 124, 206)
FRAMES, EVERY = 1400, 4         # of a scene: how far, and which are drawn


def sha(*parts):
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else repr(p).encode())
    return h.hexdigest()


def of_image(image):
    from PySide6.QtGui import QImage
    if image is None:
        return 'none'
    image = image.convertToFormat(QImage.Format_ARGB32)
    return sha((image.width(), image.height()), bytes(image.constBits()))


def of_png(path):
    from ffta.gfx.screens_gba import read_indexed
    rows, colours = read_indexed(path)
    return sha([list(r) for r in rows], [tuple(c) for c in colours])


# ---- the parts: name -> digest --------------------------------------------------
def pngs(paths):
    out = {}
    for path in paths:
        rel = os.path.relpath(path, ASSETS).replace(os.sep, '/')
        try:
            out['png ' + rel] = of_png(path)
        except ValueError as e:
            out['png ' + rel] = str(e).replace(path, rel)
    return out


def _filtered(rows, kind, step):
    """Rows of bytes with PNG filter `kind` (5: a different one each row)."""
    out, above = b'', bytes(len(rows[0]))
    for y, row in enumerate(rows):
        k = y % 5 if kind == 5 else kind
        line = bytearray()
        for i, v in enumerate(row):
            a = row[i - step] if i >= step else 0
            b, c = above[i], above[i - step] if i >= step else 0
            p = a + b - c
            near = min((abs(p - a), 0, a), (abs(p - b), 1, b),
                       (abs(p - c), 2, c))[2]
            line.append(v - (0, a, b, (a + b) // 2, near)[k] & 255)
        out += bytes([k]) + line
        above = row
    return out


def filters(_):
    """PNGs as other programs save them.  Read back they must be what was
    written, whatever was saved before."""
    from ffta.gfx.screens_gba import _chunk
    dice, out = random.Random(1), {}
    path = os.path.join(HOME, 'filter-%d.png' % os.getpid())
    for depth in (1, 2, 4, 8):
        for width in (1, 7, 16, 33):
            for kind in range(6):
                want = [[dice.randrange(1 << depth) for _ in range(width)]
                        for _ in range(11)]
                packed = []
                for row in want:
                    bits = ''.join(format(v, '0%db' % depth) for v in row)
                    bits += '0' * (-len(bits) % 8)
                    packed.append(bytes(int(bits[i:i + 8], 2)
                                        for i in range(0, len(bits), 8)))
                data = zlib.compress(_filtered(packed, kind, 1))
                with open(path, 'wb') as f:
                    f.write(b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', struct.pack(
                        '>IIBBBBB', width, 11, depth, 3, 0, 0, 0))
                        + _chunk(b'PLTE', bytes(3 << depth))
                        + _chunk(b'IDAT', data[:9]) + _chunk(b'IDAT', data[9:])
                        + _chunk(b'IEND', b''))
                name = 'filter depth %d width %d kind %d' % (depth, width, kind)
                from ffta.gfx.screens_gba import read_indexed
                right = [list(r) for r in read_indexed(path)[0]] == want
                out[name] = 'right' if right else 'WRONG'
    os.remove(path)
    return out


def _workspace():
    from PySide6.QtWidgets import QApplication
    from ffta import workspace
    global _app
    _app = QApplication.instance() or QApplication([])
    return workspace.Workspace(WS)


def units(numbers):
    from ffta.ui.jobview import Looks
    looks, out = Looks(_workspace()), {}
    for n in numbers:
        for palette in range(3):
            for facing in (0, 1, 3):
                found = looks.standing(n, palette, 0, facing)
                out['unit %d palette %d facing %d' % (n, palette, facing)] = \
                    sha([(of_image(p), k) for p, k in found.frames]) \
                    if found else 'none'
    return out


def faces(numbers):
    from ffta.ui.jobview import Looks
    ws = _workspace()
    looks, out = Looks(ws), {}
    for n in numbers:
        path = ws.find('portraits/portrait%03d.png' % n)
        if os.path.isfile(path):
            for entry in (n, n + 1):
                out['portrait %d palette %d' % (n, entry)] = of_image(
                    looks.portrait(path, n, entry))
    return out


def maps(numbers):
    from ffta.ui import mapview
    ws = _workspace()
    return {'map %d' % n: of_image(mapview.map_picture(ws, n))
            for n in numbers}


def scenes(numbers):
    from ffta.scene import built, stage
    from ffta.ui import stageview
    data, out = built.of(_workspace()), {}
    for event in numbers:
        s = stage.Stage.of_event(data, event)
        view = stageview.View(s.data, s.data.sheets)
        while not s.over and s.frame < FRAMES:
            s.step()
            if any(x.state == stage.KEY for x in s.scripts):
                s.press()
            if s.frame % EVERY == 0:
                out['scene %d frame %d' % (event, s.frame)] = of_image(
                    view.draw(s))
    return out


def one(job):
    part, arguments = job
    start = time.time()
    return part, globals()[part](arguments), time.time() - start


def jobs():
    found = [p for p in sorted(glob.glob(ASSETS + '/**/*.png', recursive=True))]
    out = [('scenes', [n]) for n in SCENES]
    for part, items, size in (('units', range(SETS), 16),
                              ('pngs', found, 100), ('maps', range(1, MAPS + 1),
                                                     30),
                              ('faces', range(FACES), 40)):
        out += [(part, list(items[i:i + size]))
                for i in range(0, len(items), size)]
    return out + [('filters', None)]


def ready():
    """The workspace, and an export of the format there is now."""
    from ffta import export_assets, workspace
    os.makedirs(HOME, exist_ok=True)
    if not os.path.exists(WS):
        workspace.create(t.ROM, WS)
    done = os.path.join(HOME, 'assets.done')
    try:
        with open(done) as f:
            if f.read() == workspace.EXPORT:
                return
    except FileNotFoundError:
        pass
    if os.path.exists(ASSETS):
        sys.exit('%s is of another export: remove it, then save again'
                 % ASSETS)
    export_assets.export(t.rom(), ASSETS)
    with open(done, 'w') as f:
        f.write(workspace.EXPORT)


def main(argv):
    if argv not in (['save'], ['check']):
        print(__doc__)
        return 2
    ready()
    start, made, spent = time.time(), {}, {}
    with ProcessPoolExecutor(WORKERS) as pool:
        for part, found, seconds in pool.map(one, jobs()):
            made.update(found)
            spent[part] = spent.get(part, 0) + seconds
    print('%d pictures in %.0f s (%s)' % (
        len(made), time.time() - start,
        ', '.join('%s %.0f' % x for x in spent.items())))
    wrong = [n for n, v in made.items() if v == 'WRONG']
    if argv == ['save']:
        with open(SAVED, 'w') as f:
            json.dump(made, f, indent=0)
    else:
        with open(SAVED) as f:
            was = json.load(f)
        wrong += [n for n in sorted(was.keys() | made.keys())
                  if was.get(n) != made.get(n) and n not in wrong]
    for name in wrong[:40]:
        print('FAIL ' + name)
    print('%d differ' % len(wrong))
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
