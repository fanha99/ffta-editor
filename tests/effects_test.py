#!/usr/bin/env python3
"""A scene effect's files (ffta/scene/effectfiles.py): what an export holds
reads as the ROM does, an unedited export builds the ROM's bytes, an edit is
written and read back, what does not fit is refused."""
import os

from PySide6.QtGui import QGuiApplication

import testlib as t
from ffta.core import build, files
from ffta.scene import assetdata, effectfiles, romdata, stage
from ffta.ui import stageview

# one part of each kind over data no other test writes, beside the modules'
SAMPLE = {'sample': (
    effectfiles.Table('table', 0x083A6BDC, (('a', 'b'), ('_', 'B'),
                                            ('b', 'H')), 3, 'sample'),
    effectfiles.Colours('colours', 0x088EB4A6, 15, 'sample'),
    effectfiles.Tiles('tiles', 0x083A6C20, 4, 3, 'sample'),
)}


def edit(path, old, new):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    assert old in text, (path, old)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text.replace(old, new, 1))


def records(rom, base, parts):
    """The parts whose records are not one fixed row each
    (ffta/scene/effectparts.py), by those of `clip 23`."""
    folder = os.path.join(base, *effectfiles.FOLDER.split('/'))
    own = {p.name: p for p in parts}

    def file(name):
        return os.path.join(folder, 'swallow', name + '.tsv')

    def built():
        b = build.RomBuilder(rom)
        count = effectfiles.apply(b, folder, {'swallow': parts})
        return count, bytes(b.result())

    edits = {'pictures': lambda r: (*r[:2], r[2], r[3], r[4] ^ 1),
             'steps': lambda r: (*r[:3], r[3] + 1),
             'script': lambda r: (*r[:4], (r[4][0], r[4][1] ^ 1, *r[4][2:])),
             'blend': lambda r: (*r[:2], r[2] ^ 1, r[3])}
    want = {}
    for name, change in edits.items():
        rows = own[name].read(rom)
        at = 1 if name == 'script' else 0
        rows[at] = change(rows[at])
        want[name] = rows
    # every tile one on, so the map stays one run
    want['map'] = [(r, tuple(v + 1 for v in line))
                   for r, line in own['map'].read(rom)]
    for name, rows in want.items():
        own[name].save(rom, file(name))
        with open(file(name), encoding='utf-8') as f:
            head = f.read().split('\n')[:2]
        hexed = name in ('pictures', 'script')
        lines = []
        for row in rows:
            if name == 'map':
                row = row[0], ' '.join(map(str, row[1]))
            elif name == 'script':
                row = *row[:4], ' '.join('0x%04X' % w for w in row[4])
            lines.append('\t'.join(map(str, row)))
        with open(file(name), 'w', encoding='utf-8') as f:
            f.write('\n'.join(head + lines) + '\n')
    count, image = built()
    t.check('cells, steps, script, weights and map are written and read back',
            count == len(want) and all(own[n].read(image) == want[n]
                                        for n in want), count)
    own['map'].save(rom, file('map'))
    edit(file('map'), '\n0\t0 1 ', '\n0\t0 7 ')
    try:
        built()
        refused = False
    except SystemExit:
        refused = True
    t.check('a map that packs longer is refused', refused)
    for name in want:
        own[name].save(rom, file(name))
    edit(file('head'), '\n0\t16\t', '\n0\t15\t')
    try:
        built()
        refused = False
    except SystemExit:
        refused = True
    t.check('a record the loader reads is refused', refused)
    own['head'].save(rom, file('head'))


def grimoire(rom, base, found):
    """A background model, its animation and an affine map, by those of
    `clip 51`."""
    folder = os.path.join(base, *effectfiles.FOLDER.split('/'))
    wanted = {('grimoire_pages', 'sprite'): None,
              ('grimoire_pages', 'sprite_steps'): None,
              ('grimoire_shapes', 'seal'): None}
    for name, part in wanted:
        own = {p.name: p for p in found[name]}[part]
        rows = own.read(rom)
        if part == 'sprite':        # every tile of the first cell one on
            rows = [(c, r, tuple(v + (c == 0) for v in line))
                    for c, r, line in rows]
        elif part == 'seal':
            rows = [(r, tuple(v + (v != 0xFF) for v in line))
                    for r, line in rows]
        else:
            rows[0] = (*rows[0][:2], rows[0][2] + 1)
        wanted[name, part] = own, rows
        path = os.path.join(folder, name, part + '.tsv')
        with open(path, encoding='utf-8') as f:
            head = f.read().split('\n')[:2]
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(head + [
                '\t'.join(' '.join(map(str, v)) if isinstance(v, tuple)
                          else str(v) for v in row) for row in rows]) + '\n')
    b = build.RomBuilder(rom)
    count = effectfiles.apply(b, folder, {
        n: found[n] for n, _ in wanted})
    image = bytes(b.result())
    t.check('a background model, its steps and an affine map are written '
            'and read back', count == 3 and all(
                own.read(image) == rows for own, rows in wanted.values()),
            count)
    for (name, part), (own, _) in wanted.items():
        own.save(rom, os.path.join(folder, name, part + '.tsv'))


def play(rom, event, frames):
    """(stage, its drawing) `frames` frames into the scene."""
    scene = stage.Stage.of_event(rom, event, tap=40)
    while scene.frame < frames:
        scene.step()
    return scene, stageview.View(scene.data).draw(scene)


def quench(rom):
    """`clip 5` in event 192: what mGBA shows."""
    seen = []
    for frame in (233, 250, 340):
        colours = play(rom, 192, frame)[0].map_palette()
        seen.append((colours[0x51], colours[0x59]))
    t.check('clip 5 takes the colours through the game\'s',
            seen == [(0x77FF, 0x2F3B), (0x7FFF, 0x43FF), (0, 0)], seen)
    scene, screen = play(rom, 192, 345)
    dots = [screen.pixel(105, 67) & 0xFFFFFF,       # the light's hole
            screen.pixel(67, 96) & 0xFFFFFF]        # a cell it filled
    t.check('the light is out, the filled cells not yet on the screen',
            len(scene.filled) == 2 and dots[0] == 0 and dots[1] != 0, dots)


def main():
    rom = t.rom()
    found = dict(effectfiles.effects(), **SAMPLE)
    base = os.path.dirname(t.work('effects', 'assets', 'x'))
    folder = os.path.join(base, *effectfiles.FOLDER.split('/'))
    effectfiles.export(rom, folder, found)
    data = assetdata.AssetData.__new__(assetdata.AssetData)
    data.files, data._cache = files.of(base), {}
    ours = romdata.of(rom)
    t.check('the files read as the ROM does', all(
        effectfiles.load(data, n, p) == effectfiles.load(ours, n, p)
        is not None for n, p in found.items()))

    def built():
        b = build.RomBuilder(rom)
        count = effectfiles.apply(b, folder, found)
        return count, bytes(b.result())

    plain = bytes(build.RomBuilder(rom).result())
    t.check('unedited files build the ROM', built() == (0, plain))
    table = os.path.join(folder, 'sample', 'table.tsv')
    colours = os.path.join(folder, 'sample', 'colours.tsv')
    part = SAMPLE['sample'][2]
    picture = os.path.join(folder, 'sample', 'tiles.png')
    row = part.read(rom)
    a, b = SAMPLE['sample'][0].read(rom)[1]
    edit(table, '\n1\t%d\t%d\n' % (a, b), '\n1\t-5\t513\n')
    edit(colours, '\n2\t%s\n' % effectfiles.assets.colour(
        SAMPLE['sample'][1].read(rom)[2]), '\n2\tFF0000\n')
    pixels = list(row)
    pixels[70] = pixels[70] ^ 1
    greys = [(v * 17,) * 3 for v in range(16)]
    effectfiles.write_indexed(picture, effectfiles.assets._strip(pixels),
                              greys, transparent=[0])
    count, image = built()
    got = {p.name: p.read(image) for p in SAMPLE['sample']}
    t.check('an edit of each kind is written and read back',
            count == 3 and got['table'][1] == (-5, 513)
            and got['colours'][2] == 0x1F and got['tiles'] == pixels, got)
    changed = t.diff_offsets(plain, image)
    t.check('and no other byte changes', 0 < len(changed) <= 6, changed[:12])
    edit(table, '\n1\t-5\t513\n', '\n1\t200\t513\n')
    try:
        built()
        refused = False
    except SystemExit:
        refused = True
    t.check('a value that does not fit is refused', refused)
    edit(table, '\n1\t200\t513\n', '\n')
    try:
        built()
        refused = False
    except SystemExit:
        refused = True
    t.check('a missing row is refused', refused)
    os.remove(picture)
    records(rom, base, found['swallow'])
    grimoire(rom, base, found)
    app = QGuiApplication.instance() or QGuiApplication([])
    quench(rom)
    data._cache = {}
    t.check('an export without a part is not drawn',
            effectfiles.load(data, 'sample', SAMPLE['sample']) is None)
    t.finish()


if __name__ == '__main__':
    main()
