#!/usr/bin/env python3
"""The files the spell and scene effect players read (ffta/gfx/spells/
playfiles.py): the image made of them, a build of them unedited and edited,
and what a build refuses.

    python tests/playdata_test.py
"""
import os
import random
import shutil

import testlib as t

from ffta import campaign, playdata
from ffta.core import files
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.gfx.spells import assets, playfiles

B = 0x08000000


def lines_of(path):
    with open(path, encoding='utf-8') as f:
        return f.read().split('\n')


def edit(path, column, value, row=0, address=None):
    """Set a cell of the `row`th record (or that at `address`); returns the
    record's address."""
    lines = lines_of(path)
    header = next(i for i, s in enumerate(lines) if not s.startswith('#'))
    names = lines[header].split('\t')
    at = header + 1 + row
    if address is not None:
        at = next(i for i, s in enumerate(lines)
                  if s.split('\t')[0] == address)
    cells = lines[at].split('\t')
    cells[names.index(column)] = str(value)
    lines[at] = '\t'.join(cells)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines))
    return int(cells[0], 0)


def build(rom, root):
    b, _ = campaign.build(rom, {'spells': os.path.join(root, 'spells'),
                                'scene': os.path.join(root, 'scene')})
    return b.result()


def unedited(rom, root):
    engine = os.path.join(root, 'engine')
    records = playdata.export(rom, engine)
    reference = playdata._Recorder(rom)
    with playdata._recording():
        playdata._spells(reference)
        playdata._scenes(reference)
    image = playdata.image(engine)
    wrong = [i for i in range(len(rom))
             if reference.used[i] and image[i] != rom[i]]
    t.check('the image has the ROM\'s byte at all %d the effects read, from %d '
            'records and the tiles' % (reference.used.count(1), records),
            not wrong, ['%08X' % (B + i) for i in wrong[:5]])
    blobs = [n for _, _, names in os.walk(root) for n in names
             if n.endswith('.bin')]
    t.check('the export holds no blob', not blobs, blobs)
    tiles = assets.read_tiles(rom)
    stored = [block for block, tile in tiles.items() if tile['compressed']
              and playfiles.pack(assets._stored(rom, block, tile)[0])
              != rom[block - B + 4:block - B + 4
                     + assets._stored(rom, block, tile)[1]]]
    t.check('the packer gives every packed tile block back', not stored,
            ['%08X' % s for s in stored[:5]])
    t.check('the image\'s loader records are the ROM\'s',
            assets.read_sequences(image) == assets.read_sequences(rom)
            and assets.read_tiles(image) == tiles)
    t.check('unedited files build the ROM', build(rom, root) == rom)


def copy(root, name):
    d = os.path.join(root, name)
    shutil.rmtree(d, ignore_errors=True)
    for part in ('engine', 'spells', 'scene'):
        shutil.copytree(os.path.join(root, part), os.path.join(d, part),
                        dirs_exist_ok=True)
    return d


def edited(rom, root):
    d = copy(root, 'edit')
    data = os.path.join(d, 'spells', 'data')
    steps = edit(os.path.join(data, 'steps.tsv'), 'frames', 99)
    obj = edit(os.path.join(data, 'objects.tsv'), 'x', -7, row=1)
    scene = edit(os.path.join(d, 'scene', 'data', 'blend_steps.tsv'),
                 'frames', 5)
    out = build(rom, d)
    t.check('edited rows are written, and nothing else',
            (out[steps - B + 1], out[obj - B + 8:obj - B + 10],
             out[scene - B]) == (99, b'\xf9\xff', 5)
            and len(t.diff_offsets(rom, out)) <= 4, len(t.diff_offsets(rom, out)))
    image = playdata.image(os.path.join(d, 'engine'))
    t.check('an exported folder\'s image has them',
            (image[steps - B + 1], image[scene - B]) == (99, 5))

    # a tile block that packs longer than it was
    block, tile = next((k, v) for k, v in sorted(assets.read_tiles(rom).items())
                       if v['compressed'])
    path = os.path.join(d, 'spells', 'tiles', '%08X.png' % block)
    rows, palette = read_indexed(path)[:2]
    noise = random.Random(1)
    for row in rows:                    # nothing to pack
        row[:] = [noise.randrange(1 << tile['bits']) for _ in row]
    write_indexed(path, rows, palette, transparent=[0])
    for name, source in (('image', playdata.image(os.path.join(d, 'engine'))),
                         ('build', build(rom, d))):
        got = assets.read_tiles(source)
        found = [v for k, v in got.items() if v['holders'] == tile['holders']]
        moved = next(k for k, v in got.items() if v is found[0])
        t.check('a tile block that packs longer is moved in the %s' % name,
                moved != block and assets.read_picture(
                    source, moved, found[0])[:8] == rows[:8], hex(moved))

    # a workspace: the image is as extracted, the build writes the edits on it
    ws = copy(root, 'ws')
    for part in ('spells', 'scene'):
        shutil.copytree(os.path.join(root, part),
                        os.path.join(ws, *files.ORIGINAL, part))
    at = edit(os.path.join(ws, 'spells', 'data', 'steps.tsv'), 'frames', 99)
    image = playdata.image(os.path.join(ws, 'engine'))
    t.check('a workspace\'s image is of the extracted files',
            image[at - B + 1] == rom[at - B + 1])


def refusals(rom, root):
    def refused(label, name, words, column, value, folder='spells', row=0):
        d = copy(root, 'bad')
        edit(os.path.join(d, folder, 'data', name), column, value, row=row)
        try:
            build(rom, d)
        except SystemExit as e:
            t.check(label, words in str(e), e)
        else:
            t.check(label, False, 'built')

    refused('a fixed field', 'loader.tsv', 'not to be changed', 'size', 1)
    refused('a value out of range', 'steps.tsv', 'frames is 0..255',
            'frames', 256)
    refused('a row at another address', 'steps.tsv', 'no row starts there',
            'address', '0x08390001')
    refused('a list with another value', 'colours.tsv', 'bytes,',
            'colours', 'FF0000 ' * 40)
    def counted(label, column_text, value, words):
        d = copy(root, 'bad')
        path = os.path.join(d, 'spells', 'data', 'tables.tsv')
        address = next(s.split('\t')[0] for s in lines_of(path)
                       if column_text in s)
        edit(path, 'values', value, address=address)
        try:
            build(rom, d)
        except SystemExit as e:
            t.check(label, words is not None and words in str(e), e)
        else:
            t.check(label, words is None, 'built')

    counted('a count past its table', 'cure.CAST_COUNTS+', 200,
            'counts a table')
    counted('a smaller count', 'cure.CAST_COUNTS+', 1, None)
    counted('a changed offset', 'where a model', 2, 'not to be changed')
    refused('a pointer to nothing', 'objects.tsv', 'no record of the data',
            'resource', '0x08000000')


def main():
    rom = t.rom()
    root = os.path.dirname(t.work('playdata', 'x'))
    shutil.rmtree(root, ignore_errors=True)
    unedited(rom, root)
    edited(rom, root)
    refusals(rom, root)
    t.finish()


if __name__ == '__main__':
    main()
