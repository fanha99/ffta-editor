"""Tile sheets: one block laid out as the export lays it out."""
from ffta.gfx import screens_assets as A
from ffta.gfx import screens_export as X
from ffta.pic import gba
from ffta.pic.model import Piece
from ffta.view.kinds import Block, Loaded, Palette, Shot


def _sheet(reader, name):
    s = next(s for s in A.SHEETS if s.name == name)
    return s._replace(
        tiles=s.tiles._replace(addr=reader.follow(s.tiles.addr)),
        pal=[(reader.follow(a), first, n) for a, first, n in s.pal])


def listed(reader):
    return [(s.name, '%s 0x%08X' % (s.name, reader.follow(s.tiles.addr)))
            for s in A.SHEETS]


def load(reader, name):
    sheet = _sheet(reader, name)
    r, a, b = reader.store.tiles(sheet.tiles)
    size, bpp = 8 * sheet.bpp, sheet.bpp
    count = (b - a) // size
    pixels = gba.tiles(r.data[a:b], bpp)
    places, _, _ = X.sheet_layout(sheet, count)
    pieces, n = [], 0
    for w, h, bank in X.sheet_cells(sheet, count):
        if n >= len(places):
            break
        x, y, _ = places[n]
        have = min(w * h, len(places) - n)
        if have == w * h:
            pieces.append(Piece(x * 8, y * 8, w * 8, h * 8, n * (bpp // 4),
                                0 if bpp == 8 else bank, bpp=bpp))
        else:                   # a sprite the block ends in
            pieces += [Piece(places[k][0] * 8, places[k][1] * 8, 8, 8,
                             k * (bpp // 4), 0 if bpp == 8 else bank,
                             bpp=bpp) for k in range(n, n + have)]
        n += w * h
    block = Block(r.addr, r.codec, bpp, 0, a, b - a)
    palette = Palette(', '.join('0x%08X' % p[0] for p in sheet.pal),
                      X.colours(reader.rom, sheet.pal), sheet.note)
    return Loaded('tilesheets', name, name,
                  [Shot(pieces, pixels, bpp, [block], name=name)], [palette])
