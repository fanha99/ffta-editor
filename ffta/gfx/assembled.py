#!/usr/bin/env python3
"""Pictures as the screen shows them, of what is exported as loose tiles.

    python -m ffta.gfx.assembled OUTDIR [--rom ROM]     (OUTDIR: assets)

OUTDIR/spells/assembled/<animation>_<ability>/  the burst maps and object cells
    of the spell animations the Python player has (ffta/gfx/spells), with their
    colours, and cells.json.
OUTDIR/screens/assembled/  arrangements of the screen sheets, from
    assembled_layouts.json (research/screen_layouts.py), and layouts.json.

Every PNG is indexed; index = 16 * palette bank + colour, colour 0 of each
bank is clear.  The JSON names, for each 8x8 piece of a picture, the tile it
is (of spells/tiles/<block>.png, or of a sheet PNG under screens/), where it
sits and how it is flipped.  For a spell piece the value in the tile PNG is
colour - add + 1.  Read only: nothing here writes a ROM.
"""
import json
import os
import re
import sys

from ffta.core.build import B
from ffta.core.rompath import take_rom
from ffta.gfx import screens_assets as A
from ffta.gfx import screens_export as X
from ffta.gfx.screens_gba import SIZES, flip, palette, rgb, tile, write_indexed
from ffta.gfx.spell import BLANK, Spell, _at
from ffta.gfx.spells import PLAYABLE, effect
from ffta.gfx.spells import assets

LAYOUTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       'assembled_layouts.json')
_CACHE = {}

# captured moments that show nothing one can read, or what a piece bank
# (banks.py) or a named picture shows whole
SKIP = re.compile(r'title/obj_text/|opening/(obj_words|obj_sprites|book_obj)/'
                  r'|menu/panel_b/01$|worldmap/frame_tiles/0[023]$'
                  r'|worldmap/(location_icons|obj_cursor|obj_parts|obj_small)/')


def draw(pieces):
    """(rows, (left, top)) of [(tile rows, x, y, palette bank), ...], the
    first piece on top."""
    left = min(x for _, x, _, _ in pieces)
    top = min(y for _, _, y, _ in pieces)
    width = max(x for _, x, _, _ in pieces) + 8 - left
    height = max(y for _, _, y, _ in pieces) + 8 - top
    img = [bytearray(width) for _ in range(height)]
    for rows, x, y, bank in reversed(pieces):
        for j, row in enumerate(rows):
            for i, v in enumerate(row):
                if v:
                    img[y - top + j][x - left + i] = v + 16 * bank
    return img, (left, top)


def _sheet(name):
    return next(s for s in A.SHEETS if s.name == name)


def sheet_tiles(rom, name):
    key = 'tiles', id(rom), name
    if key not in _CACHE:
        r, a, b = X.Store(rom).tiles(_sheet(name).tiles)
        _CACHE[key] = bytes(r.data[a:b])
    return _CACHE[key]


def sheet_colours(rom, name, rows):
    """The sheet's palette, with the 16-colour rows of `rows` put over it."""
    key = 'colours', id(rom), name
    if key not in _CACHE:
        pal = X.colours(rom, _sheet(name).pal)
        for bank, at in rows.get(name, {}).items():
            pal[16 * int(bank):16 * int(bank) + 16] = palette(
                rom[at - B:at - B + 32])
        _CACHE[key] = pal
    return _CACHE[key]


def sheet_places(rom, name):
    """(x, y) of each tile in the sheet's PNG, in pixels."""
    sheet = _sheet(name)
    n = len(sheet_tiles(rom, name)) // (8 * sheet.bpp)
    return [(x * 8, y * 8) for x, y, _ in X.sheet_layout(sheet, n)[0]]


def export_screens(rom, out):
    """Returns the number of pictures."""
    with open(LAYOUTS) as f:
        data = json.load(f)
    described = {}
    for name, layout in data['layouts'].items():
        if SKIP.search(name):
            continue
        pieces, told, pal = [], [], [(255, 0, 255)] * 256
        for sheet, n, x, y, hf, vf, bank in layout['pieces']:
            bpp = _sheet(sheet).bpp
            colours = sheet_colours(rom, sheet, data['palettes'])
            if bpp == 8:
                pal = colours
            else:
                pal[16 * bank:16 * bank + 16] = colours[16 * bank:
                                                        16 * bank + 16]
            pieces.append((flip(tile(sheet_tiles(rom, sheet), n, bpp), hf, vf),
                           x, y, bank))
            px, py = sheet_places(rom, sheet)[n]
            told.append({'sheet': sheet + '.png', 'tile': n,
                         'sheet_x': px, 'sheet_y': py, 'x': x, 'y': y,
                         'hflip': hf, 'vflip': vf, 'bank': bank})
        img, (left, top) = draw(pieces)
        for piece in told:
            piece['x'] -= left
            piece['y'] -= top
        write_indexed(os.path.join(out, name + '.png'), img, pal,
                      transparent=list(range(0, 256, 16)))
        described[name + '.png'] = {'from': layout['from'],
                                    'size': [len(img[0]), len(img)],
                                    'pieces': told}
    with open(os.path.join(out, 'layouts.json'), 'w', newline='\n') as f:
        json.dump({'tiles_covered_of': data['coverage'],
                   'pictures': described}, f, indent=1)
    return len(described)


# ---------------------------------------------------------------- spells

class _Watch:
    """Records, while a spell loads and runs, which block tile each VRAM tile
    came from and which particle objects it places."""

    def __enter__(self):
        watch = self
        self.origin, self.entries = {}, []
        self.saved = Spell.load_sequence, Spell.objects
        load, objects = self.saved

        def load_sequence(spell, entry, count):
            load(spell, entry, count)
            for i in range(count):
                kind, _, size, source, dest = _at(spell.rom, '<BBHII',
                                                  entry + 12 * i)
                if kind != 3:
                    continue
                block, value = _at(spell.rom, '<II', source)
                if 'blocks' not in _CACHE:
                    _CACHE['blocks'] = assets.read_tiles(spell.rom)
                bits = _CACHE['blocks'][block]['bits']
                add = value & 0xFF if value & 0xFF and bits < 4 else 1
                for k in range(size // 32):
                    watch.origin[dest - 0x06000000 + 32 * k] = block, k, add

        def placed(spell, entries, *args, **kwargs):
            watch.entries += entries
            return objects(spell, entries, *args, **kwargs)

        Spell.load_sequence, Spell.objects = load_sequence, placed
        return self

    def __exit__(self, *exc):
        Spell.load_sequence, Spell.objects = self.saved


def _spell_piece(spell, origin, at, x, y, hf, vf, bank):
    """(drawable, description) of the VRAM tile at offset `at`, or None where
    it shows nothing."""
    rows = tile(spell.vram[at:at + 32], 0, 4)
    if not any(map(any, rows)):
        return None
    told = {'x': x, 'y': y, 'hflip': hf, 'vflip': vf, 'bank': bank}
    if at in origin:
        block, k, add = origin[at]
        told.update(tiles='tiles/%08X.png' % block, tile=k, add=add)
    return (flip(rows, hf, vf), x, y, bank), told


def _burst_pieces(spell, origin, entries):
    out = []
    for i, e in enumerate(entries):
        if e & 0x3FF == BLANK:
            continue
        piece = _spell_piece(spell, origin, 0x8000 + 32 * (e & 0x3FF),
                             i % 32 * 8, i // 32 * 8, e >> 10 & 1,
                             e >> 11 & 1, e >> 12)
        if piece:
            out.append(piece)
    return out


def _cell_pieces(spell, origin, entry, k):
    out = []
    for a0, a1, n, px, py in spell.object_cell(entry['resource'], k):
        w, h = SIZES[a0 >> 14, a1 >> 14]
        affine = a0 & 0x100
        hf = 0 if affine else a1 >> 12 & 1
        vf = 0 if affine else a1 >> 13 & 1
        for t in range(w * h // 64):
            c, r = t % (w // 8), t // (w // 8)
            number = (entry['base'] + n + t) & 0x3FF
            piece = _spell_piece(
                spell, origin, 0x10000 + 32 * number,
                px + 8 * (w // 8 - 1 - c if hf else c),
                py + 8 * (h // 8 - 1 - r if vf else r), hf, vf,
                entry['palette'])
            if piece:
                out.append(piece)
    return out


def _light(entries, pal):
    return sum(sum(pal[(e >> 12) * 16 + 1:(e >> 12) * 16 + 16])
               for e in set(entries) if e & 0x3FF != BLANK)


def spell_cells(rom, animation):
    """[(kind, pieces, palette of 256 BGR555)] of an animation."""
    with _Watch() as watch:
        spell = effect(rom, animation)
        frames = spell.frames()
    maps = {}                       # entries: (light, palette)
    for f in frames:
        for entries in (f.bg_map, f.frost):
            if entries:
                key = tuple(entries)
                light = _light(key, [bin(c).count('1')
                                     for c in f.bg_palette])
                if key not in maps or light > maps[key][0]:
                    maps[key] = light, f.bg_palette
    out = [('burst', _burst_pieces(spell, watch.origin, entries), pal)
           for entries, (_, pal) in maps.items()]
    objects = list(watch.entries)
    if type(spell).__name__ == 'Holy':      # its orbs are placed by code
        from ffta.gfx.spells.holy import ORB
        objects.append(dict(resource=ORB[0], base=ORB[1], palette=ORB[2],
                            steps=[(0, 1)]))
    for e in objects:
        for k in dict.fromkeys(c & 0x3F for c, _ in e['steps']):
            out.append(('object', _cell_pieces(spell, watch.origin, e, k),
                        spell.obj_base))
    return out


def export_spells(rom, out):
    """Returns (animations, pictures, tile blocks shown)."""
    names = assets.abilities_by_animation(rom)
    total, blocks = 0, set()
    for animation in PLAYABLE:
        ability = names.get(animation, [''])[0]
        folder = os.path.join(out, '%03d_%s' % (
            animation, re.sub(r'[^A-Za-z0-9-]+', '_', ability).strip('_')))
        os.makedirs(folder, exist_ok=True)
        seen, described, count = set(), {}, {}
        for kind, pieces, pal in spell_cells(rom, animation):
            if not pieces:
                continue
            img, (left, top) = draw([p for p, _ in pieces])
            colours = [rgb(c) for c in pal]
            key = tuple(map(bytes, img)), tuple(colours)
            if key in seen:
                continue
            seen.add(key)
            name = '%s_%02d.png' % (kind, count.get(kind, 0))
            count[kind] = count.get(kind, 0) + 1
            write_indexed(os.path.join(folder, name), img, colours,
                          transparent=list(range(0, 256, 16)))
            told = [dict(d, x=d['x'] - left, y=d['y'] - top)
                    for _, d in pieces]
            blocks.update(d['tiles'] for d in told if 'tiles' in d)
            described[name] = {'origin': [left, top],
                               'size': [len(img[0]), len(img)],
                               'pieces': told}
            total += 1
        with open(os.path.join(folder, 'cells.json'), 'w',
                  newline='\n') as f:
            json.dump(described, f, separators=(',', ':'))
    return len(PLAYABLE), total, blocks


def main(argv):
    path, argv = take_rom(argv)
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(path, 'rb') as f:
        rom = f.read()
    screens = export_screens(rom, os.path.join(argv[0], 'screens',
                                               'assembled'))
    animations, cells, blocks = export_spells(
        rom, os.path.join(argv[0], 'spells', 'assembled'))
    print('%d screen pictures; %d spell pictures of %d animations, from %d of '
          '%d tile blocks -> %s' % (screens, cells, animations, len(blocks),
                                    len(assets.read_tiles(rom)), argv[0]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
