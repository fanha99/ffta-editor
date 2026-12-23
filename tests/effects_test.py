#!/usr/bin/env python3
"""A scene effect's files (ffta/scene/effectfiles.py): what an export holds
reads as the ROM does, an unedited export builds the ROM's bytes, an edit is
written and read back, what does not fit is refused."""
import os

import testlib as t
from ffta.core import build, files
from ffta.scene import assetdata, effectfiles, romdata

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
    data._cache = {}
    t.check('an export without a part is not drawn',
            effectfiles.load(data, 'sample', SAMPLE['sample']) is None)
    t.finish()


if __name__ == '__main__':
    main()
