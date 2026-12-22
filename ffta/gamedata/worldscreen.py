"""The data of the world map screen that is neither a tile nor a game rule:
where each sprite's pieces sit, the screen's palettes and the day's digits.

A piece list is a u16 count and that many OAM attribute triples.  In a text
cell a piece is `x,y,WxH,tile` with `,pN` (palette row), `,h`, `,v` (flips)
and `,priN` where they are not 0; WxH is in pixels and x, y are from where the
code puts the sprite.

Used by ffta/gamedata/worldmap.py.  docs/formats/graphics.md ("World map
screen").
"""
import struct

B = 0x08000000

PALETTES = 0x08391960           # {BG, OBJ} pointers per COLOR MODE
MODES = 3                       # mode 3 points at mode 0's
# the piece lists that no sprite bank holds
BANNER_LISTS = 0x08391A48       # u32 per width 5..9 tiles
MONTH_LITERAL = 0x0804C348      # holds the month picture's list
DAY_LITERAL = 0x0804C354        # holds the day picture's list
DIGIT_GLYPH = 0x118             # font glyph of the day's "0" (08035CAC)
GLYPHS, WIDTHS = 0x08433330, 0x084966B0
GLYPH = 128                     # bytes of a 16x16 glyph

# (width, height) in pixels by OAM shape and size
SIZES = (((8, 8), (16, 16), (32, 32), (64, 64)),
         ((16, 8), (32, 8), (32, 16), (64, 32)),
         ((8, 16), (8, 32), (16, 32), (32, 64)))


def _u32(buf, a):
    return struct.unpack_from('<I', buf, a - B)[0]


def lists(rom, banks):
    """[(list name, picture, (slot address, base))] of every piece list.
    `banks` is [(name, bank address)]; the list is at base + u32[slot]."""
    out = []
    for name, bank in banks:
        out += [(name, i, (bank + 4 * i, bank))
                for i in range(_u32(rom, bank) // 4)]
    out += [('name_w%d' % (5 + k), 0, (BANNER_LISTS + 4 * k, 0))
            for k in range(5)]
    out += [('month', 0, (MONTH_LITERAL, 0)), ('day', 0, (DAY_LITERAL, 0))]
    return out


def address(buf, slot):
    at, base = slot
    return base + _u32(buf, at)


def decode(a0, a1, a2):
    w, h = SIZES[a0 >> 14][a1 >> 14]
    x, y = a1 & 511, a0 & 255
    return (x - (x >> 8 << 9), y - (y >> 7 << 8), w, h, a2 & 1023, a2 >> 12,
            a1 >> 12 & 1, a1 >> 13 & 1, a2 >> 10 & 3)


def encode(piece):
    x, y, w, h, tile, pal, hf, vf, pri = piece
    for shape, sizes in enumerate(SIZES):
        if (w, h) in sizes:
            size = sizes.index((w, h))
            return (y & 255 | shape << 14,
                    x & 511 | hf << 12 | vf << 13 | size << 14,
                    tile | pri << 10 | pal << 12)
    raise ValueError('no sprite is %dx%d' % (w, h))


def read_list(buf, addr):
    """[(x, y, w, h, tile, palette row, hflip, vflip, priority)]"""
    o = addr - B
    return [decode(*struct.unpack_from('<3H', buf, o + 2 + 6 * k))
            for k in range(struct.unpack_from('<H', buf, o)[0])]


def show(pieces):
    out = []
    for x, y, w, h, tile, pal, hf, vf, pri in pieces:
        t = '%d,%d,%dx%d,%d' % (x, y, w, h, tile)
        t += ',p%d' % pal if pal else ''
        t += ',h' if hf else ''
        t += ',v' if vf else ''
        t += ',pri%d' % pri if pri else ''
        out.append(t)
    return ' '.join(out)


def parse(text):
    out = []
    for token in text.split():
        part = token.split(',')
        if len(part) < 4:
            raise ValueError('piece %r is not x,y,WxH,tile' % token)
        x, y, tile = int(part[0]), int(part[1]), int(part[3])
        w, h = (int(v) for v in part[2].split('x'))
        pal = hf = vf = pri = 0
        for flag in part[4:]:
            if flag == 'h':
                hf = 1
            elif flag == 'v':
                vf = 1
            elif flag.startswith('pri'):
                pri = int(flag[3:])
            elif flag.startswith('p'):
                pal = int(flag[1:])
            else:
                raise ValueError('piece %r: %r is not known' % (token, flag))
        if not (-256 <= x <= 255 and -128 <= y <= 127 and 0 <= tile <= 1023
                and 0 <= pal <= 15 and 0 <= pri <= 3):
            raise ValueError('piece %r is out of range' % token)
        out.append((x, y, w, h, tile, pal, hf, vf, pri))
        encode(out[-1])
    return out


def write_list(builder, slot, others, pieces):
    """In place if the list is no longer and only `slot` names it, else at a
    new place that `slot` is pointed to."""
    addr = address(builder.buf, slot)
    data = struct.pack('<H', len(pieces)) + b''.join(
        struct.pack('<3H', *encode(p)) for p in pieces)
    shared = any(s != slot and address(builder.buf, s) == addr
                 for s in others)
    if len(pieces) <= len(read_list(builder.buf, addr)) and not shared:
        builder.write(addr, data)
        return
    at, base = slot
    if at == base:
        # the first offset is also how many pictures the bank holds
        raise ValueError('picture 0 of a bank cannot grow')
    builder.set_u32(at, builder.alloc(data) - base)


def palette_address(rom, mode, layer, row):
    return _u32(rom, PALETTES + 8 * mode + 4 * layer) + 32 * row
