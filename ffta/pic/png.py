"""Indexed PNGs, read and written with the standard library alone: rows of
colour numbers and a palette of RGB triples."""
import os
import struct
import zlib
from itertools import chain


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
        out.append(_chunk(b'tRNS', bytes(0 if i in t else 255
                                        for i in range(len(pal)))))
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
            w, h, depth, ctype, _, _, interlace = struct.unpack(
                '>IIBBBBB', data)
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
