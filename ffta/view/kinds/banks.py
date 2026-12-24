"""The screens' piece banks: several blocks in one VRAM."""
import struct

from ffta.gfx import banks
from ffta.gfx import screens_export as X
from ffta.pic import gba
from ffta.pic.model import Piece
from ffta.view.kinds import B, Block, Loaded, Palette, Shot


def _entries(reader):
    """{name: entry} with every address where the image has the block."""
    if 'banks' not in reader.cache:
        def moved(text):
            return '0x%08X' % reader.follow(int(text, 16))

        out = {}
        for e in banks.known():
            e = dict(e, tiles=[dict(t, source=moved(t['source']))
                               for t in e['tiles']],
                     palette=[dict(p, source=moved(p['source']))
                              for p in e['palette']])
            if 'bank' in e:
                e['bank'] = moved(e['bank'])
            if 'lists' in e:
                e['lists'] = [moved(a) for a in e['lists']]
            if 'maps' in e:
                e['maps'] = [dict(m, source=moved(m['source']))
                             for m in e['maps']]
            out[e['name']] = e
        reader.cache['banks'] = out
    return reader.cache['banks']


def listed(reader):
    out = []
    for name, e in _entries(reader).items():
        found = [e['bank']] if 'bank' in e else []
        found += [t['source'] for t in e['tiles']]
        out.append((name, '%s %s' % (name, ' '.join(dict.fromkeys(found)))))
    return out


def _pieces(rom, entry):
    """[[Piece]] of every picture, empty ones too."""
    add = entry.get('tile_add', 0)
    if 'maps' in entry:
        found = []
        for m in entry['maps']:
            words = struct.unpack_from(
                '<%dH' % (m['width'] * m['height']), rom,
                int(m['source'], 16) - B)
            found.append(gba.map_pieces(words, m['width'], m.get('add', 0)))
    elif 'rects' in entry:
        found = [[Piece(x, y, 8 * w, 8 * h, tile, bank, bool(hf), bool(vf), bpp)
                  for tile, x, y, w, h, hf, vf, bank, bpp
                  in banks.rect_cells(rects)] for rects in entry['rects']]
    else:
        found = [gba.piece_list(rom, at) for at in banks.lists(rom, entry)]
    return [[p._replace(tile=p.tile + add) for p in pieces]
            for pieces in found]


def load(reader, name):
    rom, entry = reader.rom, _entries(reader)[name]
    data = banks.vram(reader.store, entry)
    spans = []                      # (first unit, codec, address, length)
    for t in entry['tiles']:
        length = t['length']
        r = reader.store.get(int(t['source'], 16), t['codec'],
                             length if t['codec'] == 'raw' else None)
        at = int(t['vram'], 16) - banks.vram_base(entry)
        spans.append((at, t['codec'], r.addr,
                      min(length, len(r.data), len(data) - at)))
    pixels, shots = {}, []
    for n, pieces in enumerate(_pieces(rom, entry)):
        bpp = pieces[0].bpp if pieces else 4
        if bpp not in pixels:
            pixels[bpp] = gba.tiles(data, bpp)
        blocks = [Block(address, codec, bpp, at // 32, 0, length)
                  for at, codec, address, length in spans]
        shots.append(Shot(pieces, pixels[bpp], bpp, blocks,
                          name='picture %d' % n))
    colours = X.colours(rom, [(int(p['source'], 16), p['first'], p['count'])
                              for p in entry['palette']])
    palette = Palette(', '.join(p['source'] for p in entry['palette']),
                      colours, ', '.join(entry.get('readers', ())))
    return Loaded('banks', name, name, shots, [palette],
                  {'all pictures': list(range(len(shots)))})
