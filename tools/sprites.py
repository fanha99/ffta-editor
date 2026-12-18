#!/usr/bin/env python3
"""Unit battle sprites: the 248 sprite sets, rendered to contact sheets.

Where the addresses came from
-----------------------------
Not from the ROM this time. `other/FFTA_AIO_2020` is a community editor that
ships its C# source, and its sprite loader names the four pointers this needs.
Those are facts about the cartridge, not code, and nothing here is ported from
it - the chain below was re-derived against the ROM and every figure in
extract_all is measured here. Two of the four were already in hand from the
blind search recorded in docs/formats/graphics.md ("Looking for the unit sprites"); the
tile base, which was the one thing that search could not pin down, was not.

The chain
---------
Four pointers live in the code and are read from it rather than hard-coded, so
a ROM whose tables have been relocated still works:

    0x0802102C -> 0x08390E44   248 pointers, one a sprite set
    0x08021048 -> 0x0869B89C   4bpp tile data
    0x08021050 -> 0x08852E7C   OAM frame lists
    0x080CBA80 -> 0x08419D60   unit palettes, 16 colours each

Then, for sprite set `s`, action `a`, frame `f`:

    actions = u32[0x08390E44 + 4*s]          a table of 12-byte records
    anim    = u32[actions + 12*a]            0 where the action is unused
    count   = u16[anim]                      frames
    rec     = anim + 4 + 0x14*f              20 bytes a frame

    tiles = 0x0869B89C + u32[rec + 0]        always a multiple of 32
    oam   = 0x08852E7C + u32[rec + 4]

`oam` is the same frame format the portraits use (tools/portraits.py): a count,
then six bytes of object attributes a sprite. The difference is depth - unit
sprites are 4bpp out of a 16-colour bank, portraits are 8bpp - so attr2's tile
number, which counts 32-byte units, is one tile here and half a tile there.

The remaining three words of a frame record are not read. The third is small
(0x0101..0x0110) and the fourth reads as two signed 16-bit numbers in -4..10,
so they are probably a duration and a per-frame nudge; the picture does not
need them.

Who uses which set
------------------
    jobs           0x08521A14, 116 records of 0x34: u16 sprite at +0x07,
                   palette at +0x0B (low nibble player, high nibble enemy)
    special units  0x085273D8, 93 records of 0x0E: u16 sprite at +0x04,
                   palette at +0x08

A palette nibble of 0..2 indexes the table above. Higher values mean the unit
carries its own palette from a second table (0x080CBBC0 -> 0x0841A560), chosen
at run time, so those are drawn here with palette 0 and marked in index.json.

Output
------
    spriteNNN.png   every action of one set, first frame of each, in a grid
    index.json      every set, action and frame, with its two offsets, so any
                    frame can be rendered without walking the chain again
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arcfmt import BASE
from png import write_png

SPRITE_INDEX_PTR = 0x0802102C
TILE_BASE_PTR = 0x08021048
OAM_BASE_PTR = 0x08021050
PALETTE_PTR = 0x080CBA80
SPECIAL_PALETTE_PTR = 0x080CBBC0
JOBS = 0x08521A14
JOB_REC = 0x34
JOB_COUNT = 0x74
UNITS = 0x085273D8
UNIT_REC = 0x0E
UNIT_FIRST = 2            # 0 is no unit, 1 a generic one: not records
UNIT_LAST = 0x5E          # Cid as Judgemaster
FRAME_REC = 0x14
ACTION_REC = 0x0C
OUT = 'assets/sprites'

# GBA object dimensions, [shape][size], in pixels.
OBJ_SIZE = {
    0: [(8, 8), (16, 16), (32, 32), (64, 64)],
    1: [(16, 8), (32, 8), (32, 16), (64, 32)],
    2: [(8, 16), (8, 32), (16, 32), (32, 64)],
}


def u16(rom, a):
    return rom[a - BASE] | rom[a - BASE + 1] << 8


def u32(rom, a):
    return int.from_bytes(rom[a - BASE:a - BASE + 4], 'little')


def bases(rom):
    """The four pointers, read out of the code."""
    return {'index': u32(rom, SPRITE_INDEX_PTR),
            'tiles': u32(rom, TILE_BASE_PTR),
            'oam': u32(rom, OAM_BASE_PTR),
            'palettes': u32(rom, PALETTE_PTR),
            'special_palettes': u32(rom, SPECIAL_PALETTE_PTR)}


def palette(rom, base, i):
    """16 BGR555 colours as RGB triples. Entry 0 is the transparent one."""
    o = base - BASE + 32 * i
    out = []
    for k in range(16):
        v = rom[o + k * 2] | rom[o + k * 2 + 1] << 8
        out.append((((v & 31) * 255) // 31, (((v >> 5) & 31) * 255) // 31,
                    (((v >> 10) & 31) * 255) // 31))
    return out


def frame_sprites(rom, addr):
    """The OAM list at `addr`: [(x, y, w, h, tile), ...]."""
    if not (BASE <= addr < BASE + len(rom) - 2):
        raise ValueError('frame address 0x%08X is outside the ROM' % addr)
    n = rom[addr - BASE]
    if n < 1 or n > 64 or addr - BASE + 2 + n * 6 > len(rom):
        raise ValueError('frame at 0x%08X claims %d sprites' % (addr, n))
    out = []
    for k in range(n):
        p = addr - BASE + 2 + k * 6
        a0 = rom[p] | rom[p + 1] << 8
        a1 = rom[p + 2] | rom[p + 3] << 8
        a2 = rom[p + 4] | rom[p + 5] << 8
        shape, size = a0 >> 14, a1 >> 14
        if shape == 3:
            raise ValueError('sprite %d at 0x%08X has shape 3' % (k, addr))
        w, h = OBJ_SIZE[shape][size]
        x = a1 & 0x1FF
        if x >= 256:                      # X is 9 bits and wraps
            x -= 512
        out.append((x, a0 & 0xFF, w, h, a2 & 0x3FF))
    return out


def sprite_sets(rom, b):
    """[{actions: [frame-address or None]}] for all 248 sets.

    A set's action table runs to where the next set's begins, which is how
    many actions it has - the ROM states the count nowhere else.
    """
    idx = b['index']
    tbl = []
    i = 0
    while True:
        v = u32(rom, idx + 4 * i)
        if not (0x0836D000 <= v < 0x08392000):
            break
        tbl.append(v)
        i += 1
    sets = []
    for i, start in enumerate(tbl):
        end = tbl[i + 1] if i + 1 < len(tbl) else start
        acts = []
        for a in range((end - start) // ACTION_REC):
            p = u32(rom, start + ACTION_REC * a)
            acts.append(p if 0x08000000 <= p < 0x09000000 else None)
        sets.append({'addr': start, 'actions': acts})
    return sets


def frames_of(rom, b, anim):
    """[(tile address, oam address)] for one action."""
    out = []
    for f in range(u16(rom, anim)):
        rec = anim + 4 + FRAME_REC * f
        out.append((b['tiles'] + u32(rom, rec), b['oam'] + u32(rom, rec + 4)))
    return out


def render(rom, tiles, sprites, pal, bg=(248, 248, 248)):
    """(w, h, rows). 4bpp, low nibble first, colour 0 transparent."""
    x0 = min(s[0] for s in sprites)
    y0 = min(s[1] for s in sprites)
    w = max(s[0] + s[2] for s in sprites) - x0
    h = max(s[1] + s[3] for s in sprites) - y0
    canvas = [[0] * (w * 3) for _ in range(h)]
    for row in canvas:
        for x in range(w):
            row[x * 3:x * 3 + 3] = bg
    for sx, sy, sw, sh, tile in sprites:
        tw = sw // 8
        for k in range(tw * (sh // 8)):
            base = tiles - BASE + tile * 32 + k * 32
            tx, ty = sx - x0 + (k % tw) * 8, sy - y0 + (k // tw) * 8
            for py in range(8):
                row = canvas[ty + py]
                for px in range(8):
                    byte = rom[base + py * 4 + px // 2]
                    v = byte & 15 if px % 2 == 0 else byte >> 4
                    if v:
                        row[(tx + px) * 3:(tx + px) * 3 + 3] = pal[v]
    return w, h, canvas


def users(rom):
    """{sprite set: {'jobs': [...], 'units': [...], 'palette': n}}."""
    out = {}
    for i in range(JOB_COUNT):
        o = JOBS + i * JOB_REC
        s, p = u16(rom, o + 7), rom[(o + 0x0B) - BASE]
        e = out.setdefault(s, {'jobs': [], 'units': [], 'palette': p & 0xF})
        e['jobs'].append(i)
    for i in range(UNIT_FIRST, UNIT_LAST + 1):
        o = UNITS + i * UNIT_REC
        s, p = u16(rom, o + 4), rom[(o + 8) - BASE]
        e = out.setdefault(s, {'jobs': [], 'units': [], 'palette': p & 0xF})
        e['units'].append(i)
    return out


def main():
    rom = open(sys.argv[1], 'rb').read()
    out_dir = sys.argv[2] if len(sys.argv) > 2 else OUT
    os.makedirs(out_dir, exist_ok=True)

    b = bases(rom)
    for k in ('index', 'tiles', 'oam', 'palettes'):
        print('%-9s 0x%08X' % (k, b[k]))
    sets = sprite_sets(rom, b)
    who = users(rom)
    print('%d sprite sets, %d of them used by a job or a special unit'
          % (len(sets), sum(1 for s in who if s < len(sets))))

    index = []
    nact = nframe = drawn = 0
    failed = []
    for i, s in enumerate(sets):
        use = who.get(i, {'jobs': [], 'units': [], 'palette': 0})
        pi = use['palette']
        own = pi > 2                  # its palette is picked at run time
        pal = palette(rom, b['palettes'], 0 if own else pi)
        cells = []
        actions = []
        for a, anim in enumerate(s['actions']):
            if anim is None:
                actions.append(None)
                continue
            nact += 1
            fr = frames_of(rom, b, anim)
            nframe += len(fr)
            recs = []
            for tiles, oam in fr:
                try:
                    sp = frame_sprites(rom, oam)
                except (ValueError, IndexError):
                    failed.append((i, a))
                    recs.append(None)
                    continue
                recs.append({'tiles': '0x%08X' % tiles, 'oam': '0x%08X' % oam,
                             'sprites': len(sp)})
            actions.append({'addr': '0x%08X' % anim, 'frames': recs})
            if fr:
                try:
                    sp = frame_sprites(rom, fr[0][1])
                    cells.append(render(rom, fr[0][0], sp, pal))
                except (ValueError, IndexError):
                    pass
        name = None
        if cells:
            name = 'sprite%03d.png' % i
            write_png(os.path.join(out_dir, name), *sheet(cells))
            drawn += 1
        index.append({'set': i, 'addr': '0x%08X' % s['addr'], 'file': name,
                      'jobs': use['jobs'], 'units': use['units'],
                      'palette': pi, 'own_palette': own,
                      'actions': actions})

    json.dump(index, open(os.path.join(out_dir, 'index.json'), 'w'))
    print('  actions with an animation: %d' % nact)
    print('  frames in total: %d' % nframe)
    print('  contact sheets written: %d' % drawn)
    if failed:
        print('  frames whose OAM list was rejected: %d' % len(failed))
    return 0


def sheet(cells, across=12, pad=2, bg=(248, 248, 248)):
    cw = max(c[0] for c in cells) + pad
    ch = max(c[1] for c in cells) + pad
    rows = (len(cells) + across - 1) // across
    w, h = across * cw, rows * ch
    canvas = [[0] * (w * 3) for _ in range(h)]
    for row in canvas:
        for x in range(w):
            row[x * 3:x * 3 + 3] = (150, 150, 150)
    for k, (cwid, chei, pix) in enumerate(cells):
        ox, oy = (k % across) * cw, (k // across) * ch
        for y in range(chei):
            dst = canvas[oy + y]
            src = pix[y]
            dst[ox * 3:(ox + cwid) * 3] = src[:cwid * 3]
    return w, h, canvas


if __name__ == '__main__':
    sys.exit(main())
