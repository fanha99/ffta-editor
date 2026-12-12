#!/usr/bin/env python3
"""Convert a recomp `frames --out` PPM into a PNG, for eyeballing a boot.

`recomp frames` / `recomp runc` write the final frame as a binary P6 PPM at
240x160.  This turns one into a PNG so it can be viewed, and prints a few
cheap statistics that distinguish "the game drew something" from "the screen
is one flat colour" without opening it at all.

Run:  python tools/ppm2png.py frame.ppm [frame.png]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from png import write_png


def read_ppm(path):
    blob = open(path, 'rb').read()
    fields, pos = [], 0
    while len(fields) < 4:
        while pos < len(blob) and blob[pos:pos + 1].isspace():
            pos += 1
        if blob[pos:pos + 1] == b'#':
            while blob[pos:pos + 1] not in (b'\n', b''):
                pos += 1
            continue
        start = pos
        while pos < len(blob) and not blob[pos:pos + 1].isspace():
            pos += 1
        fields.append(blob[start:pos])
    magic, w, h, maxval = fields[0], int(fields[1]), int(fields[2]), int(fields[3])
    if magic != b'P6' or maxval != 255:
        raise ValueError("expected a binary P6 PPM with maxval 255, got %r/%d"
                         % (magic, maxval))
    data = blob[pos + 1:]
    if len(data) < w * h * 3:
        raise ValueError("PPM is short: %d bytes for %dx%d" % (len(data), w, h))
    return w, h, data[:w * h * 3]


def stats(w, h, data):
    colours = set()
    for i in range(0, len(data), 3):
        colours.add(data[i:i + 3])
    return {'size': '%dx%d' % (w, h), 'distinct_colours': len(colours),
            'flat': len(colours) == 1}


def convert(src, dst=None):
    w, h, data = read_ppm(src)
    dst = dst or os.path.splitext(src)[0] + '.png'
    rows = [data[y * w * 3:(y + 1) * w * 3] for y in range(h)]
    write_png(dst, w, h, rows)
    return dst, stats(w, h, data)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    out, st = convert(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print('%s  %s  %d distinct colour(s)%s'
          % (out, st['size'], st['distinct_colours'],
             '  FLAT - nothing was drawn' if st['flat'] else ''))
