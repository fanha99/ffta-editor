"""Item icons and the second icon set: 16x16, 4 tiles, three palette rows."""
from ffta.gfx import icons as I
from ffta.pic import gba
from ffta.pic.model import Piece
from ffta.view.kinds import B, Block, Loaded, Palette, Shot

# set -> (archive, palette row table, BG palette its bank 0 is, word)
SETS = {'items': (I.ICONS, I.NIBBLES, 0, 'item'),
        'set2': (I.SET2, I.SET2_NIBBLES, 13, 'icon')}


def _entries(reader, which):
    """(address, [entry]) of a set's archive, decoded once."""
    r = reader.store.get(reader.follow(SETS[which][0]), 'a7')
    return r.addr, r.entries


def listed(reader):
    names, out = reader.names(), []
    for which, (_, _, _, word) in SETS.items():
        address, entries = _entries(reader, which)
        for i in range(len(entries)):
            n = i + I.NAME_OFFSET
            label = names[n] if which == 'items' and 0 < i <= 501 \
                and n < len(names) else ''
            out.append(('%s/%d' % (which, i), '%s %03d %s 0x%08X'
                        % (word, i, label, address)))
    return out


def load(reader, key):
    which, number = key.split('/')
    i = int(number)
    _, nibbles, first, word = SETS[which]
    address, entries = _entries(reader, which)
    data = entries[i]
    offset = sum(len(e) for e in entries[:i])
    bank = I.nibble(reader.rom, reader.follow(nibbles), i)
    bank -= first if bank >= first else 0
    colours = I.palette(reader.rom[I.PALETTES - B:][:32 * I.BANKS])
    piece = Piece(0, 0, 16, 16, 0, bank)
    block = Block(address, 'a7', 4, 0, offset, len(data))
    return Loaded('icons', key, '%s %03d' % (word, i),
                  [Shot([piece], gba.tiles(data, 4), 4, [block])],
                  [Palette('0x%08X, row %d' % (I.PALETTES, bank), colours,
                           'row %d by the table 0x%08X' % (bank, nibbles))])
