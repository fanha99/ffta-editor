#!/usr/bin/env python3
"""Unit battle sprites: the 248 sprite sets, rendered to contact sheets.

The pointer chain, frame records and palettes: docs/formats/graphics.md ("Unit
battle sprites").

Output:

    spriteNNN.png   every action of one set, first frame of each, in a grid
    index.json      every set, action and frame, with its two offsets, so any
                    frame can be rendered without walking the chain again

Sets whose palette is chosen at run time are drawn with palette 0 and marked in
index.json.
"""
import json
import os
import sys

from ffta.core.arcfmt import BASE
from ffta.core.png import write_png
from ffta.pic.bgr import rgb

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
# An action record is three pointers: the unit's picture and two layers over
# it (func_08097704; a judge's card, a weapon's second object).  Layer k of
# action a goes by the key a + LAYER * k.
LAYER = 1000
ITEMS, ITEM_REC, ITEM_COUNT = 0x0851D180, 0x20, 376
FROG_SETS = (0x2A, 0xE6)  # dry, in water: literals in func_0809801C
BLANK = 6                 # frame command that shows no picture
EVENT = 8                 # frame command that signals the caller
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

ARENA = (0x08A3991C, 0x08FDFFC0)    # build.py's free space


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
        out.append(rgb(v))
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


def _shipped(v):
    return 0x0836D000 <= v < 0x08392000


def sprite_sets(rom, b):
    """_sprite_sets(), kept for the ROM last asked about; a fresh list each
    time, so a caller may change it."""
    if type(rom) is not bytes:
        return _sprite_sets(rom, b['index'])
    if _kept[0] is not rom or _kept[1] != b['index']:
        _kept[:] = rom, b['index'], _sprite_sets(rom, b['index'])
    return [{'addr': s['addr'], 'actions': list(s['actions'])}
            for s in _kept[2]]


_kept = [None, None, None]


def _sprite_sets(rom, idx):
    """[{actions: [frame-address or None]}] for all 248 sets.

    A set's action table runs to where the next set's begins, which is how
    many actions it has - the ROM states the count nowhere else.
    """
    tbl = []
    i = 0
    while True:
        v = u32(rom, idx + 4 * i)
        if not (_shipped(v) or ARENA[0] <= v < ARENA[1]):
            break
        tbl.append(v)
        i += 1
    sets = []
    for i, start in enumerate(tbl):
        if _shipped(start):
            end = next((v for v in tbl[i + 1:] if _shipped(v)), start)
        else:           # one spritewrite.py made: a record of 0xFF ends it
            end = start
            while u32(rom, end) != 0xFFFFFFFF:
                end += ACTION_REC
        acts = []
        for a in range((end - start) // ACTION_REC):
            p = u32(rom, start + ACTION_REC * a)
            acts.append(p if 0x08000000 <= p < 0x09000000 else None)
        sets.append({'addr': start, 'actions': acts})
    return sets


def every(rom, b, number, sets=None):
    """[(key, address of its frames)] of a set: the actions, then their
    layers.  `sets` is sprite_sets(rom, b), for a caller that asks often."""
    found = (sets or sprite_sets(rom, b))[number]
    out = [(a, anim) for a, anim in enumerate(found['actions'])
           if anim is not None]
    for k in (1, 2):
        for a, _ in out[:]:
            if a >= LAYER:
                continue
            p = u32(rom, found['addr'] + ACTION_REC * a + 4 * k)
            if 0x08000000 <= p < 0x09000000:
                out.append((a + LAYER * k, p))
    return out


def empty(rom, record):
    """Whether the frame record at `record` holds no picture: a layer's way
    to show nothing."""
    return u32(rom, record + 4) == 0xFFFFFFFF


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
    """{sprite set: who uses it and the palette to draw it with}.

    'jobs' and 'units' name the dry sprite, 'water' the in-water one, 'items'
    a weapon swung in battle, 'frog' the status sprite.
    """
    out = {}

    def add(s, kind, who, palette):
        if s == 0xFFFF:
            return
        e = out.setdefault(s, {'jobs': [], 'units': [], 'water': [],
                               'items': [], 'frog': False, 'palette': palette})
        if kind == 'frog':
            e['frog'] = True
        else:
            e[kind].append(who)

    for i in range(JOB_COUNT):
        o = JOBS + i * JOB_REC
        p = rom[(o + 0x0B) - BASE] & 0xF
        add(u16(rom, o + 7), 'jobs', i, p)
        add(u16(rom, o + 9), 'water', 'job %d' % i, p)
    for i in range(UNIT_FIRST, UNIT_LAST + 1):
        o = UNITS + i * UNIT_REC
        p = rom[(o + 8) - BASE] & 0xF
        add(u16(rom, o + 4), 'units', i, p)
        add(u16(rom, o + 6), 'water', 'unit %d' % i, p)
    # Weapon palettes (item +0x0D) are not traced; palette 0 is a stand-in.
    for i in range(1, ITEM_COUNT):
        s = u16(rom, ITEMS + i * ITEM_REC + 0x0E)
        if s:
            add(s, 'items', i, 0)
    for s in FROG_SETS:
        add(s, 'frog', None, 0)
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
    print('%d sprite sets, %d of them used'
          % (len(sets), sum(1 for s in who if s < len(sets))))

    index = []
    nact = nframe = drawn = 0
    failed = []
    for i, s in enumerate(sets):
        use = who.get(i, {'jobs': [], 'units': [], 'water': [],
                          'items': [], 'frog': False, 'palette': 0})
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
            first = None
            for f, (tiles, oam) in enumerate(fr):
                command = rom[anim - BASE + 4 + FRAME_REC * f + 9]
                if command in (BLANK, EVENT):
                    recs.append({'command': command})
                    continue
                try:
                    sp = frame_sprites(rom, oam)
                except (ValueError, IndexError):
                    failed.append((i, a))
                    recs.append(None)
                    continue
                recs.append({'command': command, 'tiles': '0x%08X' % tiles,
                             'oam': '0x%08X' % oam, 'sprites': len(sp)})
                first = first or (tiles, sp)
            actions.append({'addr': '0x%08X' % anim, 'frames': recs})
            if first:
                cells.append(render(rom, first[0], first[1], pal))
        name = None
        if cells:
            name = 'sprite%03d.png' % i
            write_png(os.path.join(out_dir, name), *sheet(cells))
            drawn += 1
        index.append({'set': i, 'addr': '0x%08X' % s['addr'], 'file': name,
                      'jobs': use['jobs'], 'units': use['units'],
                      'water': use['water'], 'items': use['items'],
                      'frog': use['frog'],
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
