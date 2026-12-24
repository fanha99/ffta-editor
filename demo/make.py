#!/usr/bin/env python3
"""A test image where New Game goes straight to a new map and a short talk
between two new characters, after which the two stay in the garden.

    python demo/make.py <out.gba | out.bps> [art folder]

The art folder (default build/demo/art) is filled with the PNGs that are not
there yet; edit or replace them and run again:

    map.png                 512x512, the ground (ffta/field/picmap.py's grid)
    bip0..3.png, na0..3.png 16x32 sprites: front, back, front 2, back 2
    bip_face.png, na_face.png   portraits, the size the first run writes

This replaces the opening scene, two unused special units, two rarely seen
portraits and two empty sprite sets.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

import art
from ffta.core.rompath import take_rom
from ffta.strings import dialogue
from ffta.field import mapdata
from ffta.field import picmap
from ffta.gfx import portraits as P
from ffta.scene import scriptasm
from ffta.gfx import spritewrite
from ffta.gfx import sprites as sp
from ffta.strings import textcodec as tc
from ffta.core.arcfmt import OffsetArchive
from ffta.core.build import B, RomBuilder
from ffta.gfx.screens_gba import read_indexed, write_indexed

SPECIAL, SPECIAL_REC = 0x085273D8, 14
NAME_TABLE, NAMES = 0x085516D0, 107
JOB = 2                                     # an ordinary human job
DONOR = 38                                  # whose animations are copied
MAP_ID = 163

# name, special unit, sprite set, portrait, design, face
CAST = (('Bip', 86, 112, 86, art.BIP, art.bip_face),
        ('Na', 87, 117, 102, art.NA, art.na_face))

# speaker, text ("@n" breaks the line)
TALK = (
    (86, 'Na oi! Cuoi cung@nminh cung den noi.'),
    (87, 'Khu vuon nay dep qua!@nAi trong hoa vay?'),
    (86, 'Minh trong do. Con@ncai xuong kia la@nnha cua minh.'),
    (87, 'The hom nay minh@nche cai gi day?'),
    (86, 'Mot cai may dua@nchung minh sang@nIvalice!'),
    (87, 'Nhung... minh dang@no Ivalice roi ma?'),
    (86, 'A... vay thi may@nchay tot qua!'),
)
END = '@a@c@0'


def character_palette(rom, portrait_index):
    """(entry, its 47 drawn colours): the game's palette nearest the face."""
    from ffta.core.arcfmt import A7Archive
    arc = A7Archive(rom, P.PAL_ARCHIVES[0])
    best = None
    for n in range(arc.count):
        colours = arc.colors(n)
        # art.FACE was chosen against the 5 bits alone, not the shown colour
        colours = colours and [tuple(v & 0xF8 for v in c) for c in colours]
        if colours is None:
            continue
        colours = colours[1:]               # entry 0 is not drawn
        cost = sum(min(sum((a - b) ** 2 for a, b in zip(want, have))
                       for have in colours)
                   for want in art.FACE.values())
        if best is None or cost < best[0]:
            best = cost, n, colours
    return best[1], best[2]


def nearest(colours, want):
    return min(range(len(colours)), key=lambda k: sum(
        (a - b) ** 2 for a, b in zip(want, colours[k])))


def picture(folder, name, rows, palette):
    """The PNG in the art folder, written first if it is not there."""
    path = os.path.join(folder, name + '.png')
    if not os.path.exists(path):
        write_indexed(path, rows, palette, transparent=[0])
    return path


def scene(says):
    """The opening's replacement, as script source."""
    return ['set_flag 1408 1', 'set_flag 2 1', 'set_battle 1',
            'setmap %d' % MAP_ID, 'maptype 1',
            'place 86 6/9 0 0/2 0', 'place 87 10/7 2 0/2 0',
            'bgm 24', 'volume 100 1 1', 'camera 136 284 1 0',
            'brightness 19 60 100', 'wait 60',
            'walk_by 86 2 0 0 0 256', 'wait 30',
            says[0], says[1], says[2], says[3],
            'walk_by 87 0 2 1 0 256', 'wait 20',
            says[4], says[5], says[6],
            '@stay:', 'wait 60', 'goto @stay', 'end']


def build(rom, folder):
    os.makedirs(folder, exist_ok=True)
    b = RomBuilder(rom)

    # ---- the map
    path = picture(folder, 'map', art.garden(),
                   [(0, 0, 0)] + art.GARDEN[1:])
    data = picmap.map_data(picmap.read_png(path), art.AREA)
    assert mapdata.add_maps(b, [data]) == [MAP_ID]

    # ---- the characters
    unit_pal = sp.palette(rom, sp.bases(rom)['palettes'], 0)
    frames = OffsetArchive(rom, P.PORTRAITS)
    faces, speakers = {}, {}
    for n, (name, unit, sprite_set, face, design, draw) in enumerate(CAST):
        four = [read_indexed(picture(folder, '%s%d' % (name.lower(), k), rows,
                                     unit_pal))[0]
                for k, rows in enumerate(art.sprites(design))]
        spritewrite.new_set(b, sprite_set, DONOR, four)

        where, (w, h) = P.pixels(rom, face)
        palette_index, colours = character_palette(rom, face)
        rows = [[0 if v is None else 1 + nearest(colours, art.FACE[v])
                 for v in line] for line in draw(w, h)]
        shown = read_indexed(picture(folder, name.lower() + '_face', rows,
                                     [(0, 0, 0)] + colours))[0]
        if len(shown) != h or len(shown[0]) != w:
            raise ValueError('%s_face.png must be %dx%d' % (name.lower(), w, h))
        tiles = bytearray(len(P.portrait_tiles(rom, frames, face)[0]))
        for x, y, off in where:
            if shown[y][x]:
                tiles[off] = 0x60 + shown[y][x]
        faces[face] = bytes(tiles)

        # the special unit: a name pointer nobody's record uses, then fields
        rec = SPECIAL + unit * SPECIAL_REC
        taken = {rom[SPECIAL - B + i * SPECIAL_REC] for i in range(2, 0x5F)}
        spare = [i for i in range(NAMES - 1, 2, -1) if i not in taken][n]
        b.set_u32(NAME_TABLE + 4 * spare, b.alloc(tc.loads(name + '@0')))
        b.write(rec, bytes([spare, JOB, JOB, 0]))
        b.set_u16(rec + 4, sprite_set)
        b.set_u16(rec + 6, sprite_set)
        b.set_u16(rec + 8, 0)                       # unit palette 0
        b.write(rec + 10, bytes([0, face, palette_index, palette_index]))
    b.rebuild_portraits(faces)

    # ---- the talk: lines of the opening's own bank, then its script
    lengths = scriptasm.lengths(rom)
    doc = scriptasm.dump_archive(rom)
    head, rest = doc.split('[script 1:0 ', 1)
    header, rest = rest.split('\n', 1)
    body, tail = rest.split('[script 1:1 ', 1)
    bank = rom[0x08A19970 - B + 4 + 2]             # event 1's dialogue bank
    lines = [e for e in dialogue.editable(rom)
             if e['archive'] == 'story' and e['bank'] == bank
             and e['index'] < 0xF0]
    if len(lines) < len(TALK):
        raise ValueError('bank %d has too few lines' % bank)
    records, says = [], []
    for e, (speaker, text) in zip(lines, TALK):
        records.append('[story %d:%d flags=%02X comp=%d]\n%s%s\n'
                       % (bank, e['index'], e['flags'], e['compressed'],
                          text, END))
        says.append('message %d %d 0' % (e['index'], speaker))
    text_path = os.path.join(folder, 'talk.txt')
    with open(text_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(records))
    _, report = dialogue.apply(rom, text_path, builder=b)
    if report['refused']:
        raise ValueError('dialogue refused: %r' % report['refused'][:3])

    lines_ = scene(says)
    assert scriptasm.loads('\n'.join(lines_), lengths)
    new = (head + '[script 1:0 ' + header + '\n' + '\n'.join(lines_)
           + '\n\n[script 1:1 ' + tail)
    scriptasm.apply(rom, new, builder=b)
    return b


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) not in (1, 2):
        print(__doc__)
        return 2
    out = argv[0]
    folder = argv[1] if len(argv) > 1 else os.path.join('build', 'demo', 'art')
    if os.path.exists(out) and os.path.samefile(out, rom_path):
        raise SystemExit('refusing to write over the ROM')
    with open(rom_path, 'rb') as f:
        rom = f.read()
    b = build(rom, folder)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'wb') as f:
        f.write(b.patch('bps') if out.lower().endswith('.bps') else b.result())
    print('%s written; art in %s' % (out, folder))
    print(b.summary())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
