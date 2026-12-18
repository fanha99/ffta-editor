#!/usr/bin/env python3
"""FFTA font: the glyph bitmaps behind every text index.

    python -I tools/font.py <rom> [first] [count]   writes a labelled sheet

Format: docs/formats/text.md ("The font").
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from png import write_png

B = 0x08000000
GLYPHS = 0x08433330
WIDTHS = 0x084966B0
SIZE = 128                      # bytes per glyph
W = H = 16                      # pixels
COUNT = (WIDTHS - GLYPHS) // SIZE


def glyph(rom, index):
    """Glyph `index` as 16 rows of 16 palette indices (0 = transparent)."""
    if not 0 <= index < COUNT:
        raise IndexError('glyph 0x%X outside 0..0x%X' % (index, COUNT - 1))
    o = GLYPHS - B + index * SIZE
    rows = []
    for y in range(H):
        row = []
        for half in (0, 64):                # left eight columns, then right
            for x in range(0, 8, 2):
                byte = rom[o + half + y * 4 + x // 2]
                row.append(byte & 0xF)      # low nibble is the left pixel
                row.append(byte >> 4)
        rows.append(row)
    return rows


def width(rom, index):
    return rom[WIDTHS - B + index]


def sheet(rom, path, first=0x000, count=0x100, scale=2, per_row=16, gap=0,
          grid=(64, 64, 96), ink=(0, 0, 0), bg=(255, 255, 255),
          rule=(200, 60, 60)):
    """A grid of glyphs, `per_row` across, in index order.

    No labels are drawn - there is no font to draw them with, which is the
    whole point. Position gives the index instead: row r, column c holds
    first + r * per_row + c, and a red rule marks every 8th row and column so
    counting does not drift. The width byte is shown as a darker column, so a
    proportional glyph's real advance is visible too.
    """
    rows_n = (count + per_row - 1) // per_row
    cw, ch = W * scale + gap, H * scale + gap
    img_w, img_h = per_row * cw, rows_n * ch
    px = [[bg] * img_w for _ in range(img_h)]
    for k in range(count):
        idx = first + k
        if idx >= COUNT:
            break
        g = glyph(rom, idx)
        adv = width(rom, idx)
        gx, gy = (k % per_row) * cw, (k // per_row) * ch
        for y in range(H):
            for x in range(W):
                v = g[y][x]
                if v:
                    col = ink
                elif x == adv and y % 2 == 0:
                    col = grid            # where this glyph's advance ends
                else:
                    continue
                for sy in range(scale):
                    for sx in range(scale):
                        px[gy + y * scale + sy][gx + x * scale + sx] = col
    for r in range(0, rows_n, 8):
        for x in range(img_w):
            px[r * ch][x] = rule
    for c in range(0, per_row, 8):
        for y in range(img_h):
            px[y][c * cw] = rule
    write_png(path, img_w, img_h,
              [[v for p in row for v in p] for row in px])
    return img_w, img_h, rows_n


#: the font uses only four of the sixteen 4bpp levels. Drawing every non-zero
#: level as solid ink turns a kana into a blob; these shades keep the strokes.
SHADE = {0: (255, 255, 255), 1: (0, 0, 0), 2: (110, 110, 110),
         3: (190, 190, 190)}


def sheet_of(rom, path, indices, scale=4, per_row=8, gap=10):
    """Render an explicit list of glyph indices, in the order given.

    Position is the only label - row r, column c is indices[r * per_row + c].
    Print the same list beside the image and the two line up.
    """
    cw, ch = W * scale + gap, H * scale + gap
    rows_n = (len(indices) + per_row - 1) // per_row
    img_w, img_h = per_row * cw, rows_n * ch
    px = [[(255, 255, 255)] * img_w for _ in range(img_h)]
    for k, idx in enumerate(indices):
        g = glyph(rom, idx)
        adv = width(rom, idx)
        gx, gy = (k % per_row) * cw, (k // per_row) * ch
        for y in range(H):
            for x in range(W):
                v = g[y][x]
                if v:
                    col = SHADE.get(v, (0, 0, 0))
                elif x == adv and y % 2 == 0:
                    col = (210, 210, 230)
                else:
                    continue
                for sy in range(scale):
                    for sx in range(scale):
                        px[gy + y * scale + sy][gx + x * scale + sx] = col
    write_png(path, img_w, img_h,
              [[v for p in row for v in p] for row in px])
    return img_w, img_h, rows_n


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    first = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x000
    count = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x100
    os.makedirs('assets/font', exist_ok=True)
    out = 'assets/font/glyphs_%03X_%03X.png' % (first, first + count - 1)
    w, h, r = sheet(rom, out, first, count)
    print('%d glyphs total in the ROM' % COUNT)
    print('%s  %dx%d, %d rows of 16, starting at 0x%03X'
          % (out, w, h, r, first))
