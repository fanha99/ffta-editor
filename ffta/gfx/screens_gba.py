#!/usr/bin/env python3
"""GBA picture helpers for ffta/gfx/screens_*.py: indexed PNG read/write, BGR555,
tiles, tilemaps, and a text-mode/OBJ renderer for screens_probe dumps.

  python -m ffta.gfx.screens_gba DUMPDIR FRAME OUTDIR    # one PNG per BG + OBJ
"""
import os, struct, sys, zlib
from itertools import chain

SIZES = {(0, 0): (8, 8), (0, 1): (16, 16), (0, 2): (32, 32), (0, 3): (64, 64),
         (1, 0): (16, 8), (1, 1): (32, 8), (1, 2): (32, 16), (1, 3): (64, 32),
         (2, 0): (8, 16), (2, 1): (8, 32), (2, 2): (16, 32), (2, 3): (32, 64)}


def rgb(v):
    return tuple((c << 3 | c >> 2) for c in (v & 31, (v >> 5) & 31, (v >> 10) & 31))


def to_bgr(c):
    return (c[0] >> 3) | (c[1] >> 3) << 5 | (c[2] >> 3) << 10


def palette(data):
    return [rgb(v) for v, in struct.iter_unpack('<H', data[:len(data) & ~1])]


# ------------------------------------------------------------------- PNG

def _chunk(tag, data):
    return (struct.pack('>I', len(data)) + tag + data
            + struct.pack('>I', zlib.crc32(tag + data)))


def write_indexed(path, rows, pal, transparent=None):
    """8-bit indexed PNG; rows are sequences of palette indices."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    h, w = len(rows), len(rows[0])
    pal = list(pal[:256])
    out = [b'\x89PNG\r\n\x1a\n',
           _chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 3, 0, 0, 0)),
           _chunk(b'PLTE', b''.join(bytes(c) for c in pal))]
    if transparent:
        t = set(transparent)
        out.append(_chunk(b'tRNS', bytes(0 if i in t else 255 for i in range(len(pal)))))
    out.append(_chunk(b'IDAT', zlib.compress(
        b''.join(b'\0' + bytes(r) for r in rows), 9)))
    out.append(_chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(b''.join(out))


def _unfilter(f, line, prev, stride):
    """Undo PNG filter f (1..4) of `line` in place, a byte a pixel step;
    any other value leaves it as it is."""
    if f == 1:
        for i in range(1, stride):
            line[i] = (line[i] + line[i - 1]) & 255
    elif f == 2:
        for i in range(stride):
            line[i] = (line[i] + prev[i]) & 255
    elif f == 3:
        a = 0
        for i in range(stride):
            a = line[i] = (line[i] + (a + prev[i]) // 2) & 255
    elif f == 4:
        a = c = 0
        for i in range(stride):
            b = prev[i]
            pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
            a = line[i] = (line[i] + (a if pa <= pb and pa <= pc
                                      else b if pb <= pc else c)) & 255
            c = b


def read_indexed(path):
    """(rows, palette) of an 8-bit (or 1/2/4-bit) non-interlaced indexed PNG."""
    blob = open(path, 'rb').read()
    if blob[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('%s: not a PNG' % path)
    p, idat, pal = 8, b'', []
    while p < len(blob):
        n = struct.unpack_from('>I', blob, p)[0]
        tag, data = blob[p + 4:p + 8], blob[p + 8:p + 8 + n]
        p += 12 + n
        if tag == b'IHDR':
            w, h, depth, ctype, _, _, interlace = struct.unpack('>IIBBBBB', data)
            if ctype != 3 or interlace:
                raise ValueError('%s: save it as an indexed (palette) PNG, '
                                 'not interlaced' % path)
        elif tag == b'PLTE':
            pal = [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]
        elif tag == b'IDAT':
            idat += data
    raw = zlib.decompress(idat)
    stride = (w * depth + 7) // 8
    prev = bytearray(stride)
    if depth < 8:           # byte -> its pixels, left one in the high bits
        unpacked = [[v >> s & (1 << depth) - 1
                     for s in range(8 - depth, -1, -depth)]
                    for v in range(256)]
    rows, q = [], 0
    for _ in range(h):
        f, line = raw[q], bytearray(raw[q + 1:q + 1 + stride])
        q += 1 + stride
        if f:
            _unfilter(f, line, prev, stride)
        prev = line
        if depth == 8:
            rows.append(list(line))
        else:
            rows.append(list(chain.from_iterable(
                map(unpacked.__getitem__, line)))[:w])
    return rows, pal


# ------------------------------------------------------------------ tiles

def tile(data, n, bpp):
    """Tile n as 8 rows of 8 indices; blank if it lies outside data."""
    size = 8 * bpp
    t = data[n * size:(n + 1) * size]
    if len(t) < size or n < 0:
        return [[0] * 8 for _ in range(8)]
    if bpp == 8:
        return [list(t[y * 8:y * 8 + 8]) for y in range(8)]
    return [[(t[y * 4 + x // 2] >> (4 * (x & 1))) & 15 for x in range(8)] for y in range(8)]


def put_tile(data, n, bpp, rows):
    """Inverse of tile(); data is a bytearray."""
    size = 8 * bpp
    for y in range(8):
        for x in range(8):
            if bpp == 8:
                data[n * size + y * 8 + x] = rows[y][x]
            else:
                o = n * size + y * 4 + x // 2
                data[o] = (data[o] & (0xF0 >> (4 * (x & 1)))) | (rows[y][x] & 15) << (4 * (x & 1))


def flip(rows, h, v):
    if h:
        rows = [r[::-1] for r in rows]
    if v:
        rows = rows[::-1]
    return rows


def render_map(entries, width, tiles, bpp):
    """width in tiles.  Pixels are full palette indices (bank*16+i for 4bpp);
    0 means transparent."""
    h = len(entries) // width
    img = [bytearray(width * 8) for _ in range(h * 8)]
    for i, e in enumerate(entries[:width * h]):
        rows = flip(tile(tiles, e & 0x3FF, bpp), e & 0x400, e & 0x800)
        base = (e >> 12) * 16 if bpp == 4 else 0
        x, y = (i % width) * 8, (i // width) * 8
        for j in range(8):
            img[y + j][x:x + 8] = bytes(base + p if p else 0 for p in rows[j])
    return img


def sheet(tiles, bpp, cols, bank=0, order=None):
    """A plain tile sheet; index 0 of each tile stays index bank*16."""
    n = len(tiles) // (8 * bpp)
    rows_t = (n + cols - 1) // cols
    img = [bytearray(cols * 8) for _ in range(rows_t * 8)]
    for i in range(n):
        t = tile(tiles, i, bpp)
        for j in range(8):
            img[(i // cols) * 8 + j][(i % cols) * 8:(i % cols) * 8 + 8] = bytes(
                p + bank * 16 for p in t[j])
    return img


def unsheet(img, data, bpp, cols):
    """Write a sheet back over the tiles in data (bytearray)."""
    n = len(data) // (8 * bpp)
    mask = 15 if bpp == 4 else 255
    for i in range(n):
        put_tile(data, i, bpp, [[img[(i // cols) * 8 + y][(i % cols) * 8 + x] & mask
                                 for x in range(8)] for y in range(8)])


# ------------------------------------------------------------- dump views

def bg_layer(vram, io, n):
    """The whole tilemap of text BG n as palette indices."""
    cnt = struct.unpack_from('<H', io, 8 + 2 * n)[0]
    bpp = 8 if cnt & 0x80 else 4
    char = ((cnt >> 2) & 3) * 0x4000
    scr = ((cnt >> 8) & 31) * 0x800
    size = cnt >> 14
    w, h = (64 if size & 1 else 32), (64 if size & 2 else 32)
    entries = [0] * (w * h)
    for sy in range(h // 32):
        for sx in range(w // 32):
            block = struct.unpack_from('<1024H', vram, scr + (sy * (w // 32) + sx) * 0x800)
            for y in range(32):
                entries[(sy * 32 + y) * w + sx * 32:(sy * 32 + y) * w + sx * 32 + 32] = block[y * 32:y * 32 + 32]
    return render_map(entries, w, vram[char:0x10000], bpp)


def objects(oam):
    for i in range(128):
        a0, a1, a2 = struct.unpack_from('<3H', oam, i * 8)
        if (a0 >> 8) & 3 == 2:
            continue
        w, h = SIZES.get((a0 >> 14, a1 >> 14), (8, 8))
        x, y = a1 & 0x1FF, a0 & 0xFF
        x -= 512 if x >= 256 else 0
        y -= 256 if y >= 160 else 0
        yield dict(n=i, x=x, y=y, w=w, h=h, tile=a2 & 0x3FF, bank=a2 >> 12,
                   prio=(a2 >> 10) & 3, bpp=8 if a0 & 0x2000 else 4,
                   hf=bool(a1 & 0x1000) and not a0 & 0x100,
                   vf=bool(a1 & 0x2000) and not a0 & 0x100)


def obj_image(obj_tiles, o, one_d):
    """One OBJ's pixels as 4/8bpp indices (no bank added)."""
    bpp = o['bpp']
    step = 1 if bpp == 4 else 2
    img = [[0] * o['w'] for _ in range(o['h'])]
    for ty in range(o['h'] // 8):
        for tx in range(o['w'] // 8):
            stride = (o['w'] // 8) * step if one_d else 32
            n = o['tile'] + ty * stride + tx * step
            t = tile(obj_tiles, (n & 0x3FF) // step, bpp)
            for j in range(8):
                img[ty * 8 + j][tx * 8:tx * 8 + 8] = t[j]
    return flip(img, o['hf'], o['vf'])


def obj_screen(vram, oam, io):
    one_d = bool(struct.unpack_from('<H', io, 0)[0] & 0x40)
    img = [bytearray(240) for _ in range(160)]
    for o in reversed(list(objects(oam))):
        px = obj_image(vram[0x10000:0x18000], o, one_d)
        for j in range(o['h']):
            for i in range(o['w']):
                x, y = o['x'] + i, o['y'] + j
                if px[j][i] and 0 <= x < 240 and 0 <= y < 160:
                    img[y][x] = px[j][i] + (o['bank'] * 16 if o['bpp'] == 4 else 0)
    return img


def main(dump, frame, out):
    get = lambda n: open(os.path.join(dump, '%s_%s.bin' % (frame, n)), 'rb').read()
    vram, pal, io, oam = get('vram'), palette(get('pal')), get('io'), get('oam')
    dispcnt = struct.unpack_from('<H', io, 0)[0]
    back = pal[0]
    for n in range(4):
        if dispcnt & (0x100 << n):
            write_indexed('%s/%s_bg%d.png' % (out, frame, n), bg_layer(vram, io, n),
                          [(255, 0, 255)] + pal[1:256])
    if dispcnt & 0x1000:
        write_indexed('%s/%s_obj.png' % (out, frame), obj_screen(vram, oam, io),
                      [(255, 0, 255)] + pal[257:512])
    for o in objects(oam):
        print(o)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
