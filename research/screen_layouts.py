#!/usr/bin/env python3
"""Where the game puts the tiles of the screen sheets, read from mGBA.

    python research/screen_layouts.py            (some minutes)

The sheets of ffta/gfx/screens_assets.py have no stored tilemap.  This runs the
ROM (the opening and title left alone, the title menu, then the world map,
party screen and a pub from a made save), finds the sheets' tiles in OAM and in
the tilemaps, and keeps the arrangements that show the most tiles and whose
colours match the screenshot.  Writes ffta/gfx/assembled_layouts.json, which
ffta/gfx/assembled.py draws from the ROM.
"""
import collections
import ctypes as C
import json
import os
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import worldmap_data_boot as wm
from ffta.core import mgba, rompath
from ffta.gfx import assembled
from ffta.gfx import screens_assets as A
from ffta.gfx import screens_export as X
from ffta.gfx.screens_gba import flip, objects, palette, tile

WORK = os.path.join(ROOT, 'build', 'screen_layouts')
START, A_KEY, B_KEY, R_KEY, DOWN = 0x008, 0x001, 0x002, 0x100, 0x080
IO, PRAM, OAM, VRAM = 0x400, 0x800, 0xC00, 0x1000
# name: (needs the world map save, key presses, first frame, last, every)
RUNS = {
    'attract': (False, [], 20, 9600, 20),
    'menu': (False, [(3600, START)], 3600, 4000, 10),
    'logo': (False, [], 8900, 10400, 6),
    'world': (True, wm.LOAD + [
        (6900, B_KEY), (7000, START), (7100, A_KEY), (7400, R_KEY),
        (7500, B_KEY), (7600, DOWN), (7650, A_KEY), (7900, A_KEY),
        (8100, R_KEY), (8300, B_KEY), (8500, B_KEY), (8600, DOWN),
        (8650, A_KEY), (8900, A_KEY)], 6600, 9200, 40),
}
# Palette rows the opening loads that the sheet's own palette does not hold
# (found by searching the ROM for what palette RAM held).
PALETTES = {'opening/obj_words': {15: 0x089987A0},
            'opening/obj_sprites': {b: 0x08998240 + 32 * (b - 9)
                                    for b in range(9, 13)}}
# Whole screens kept besides the covering set: (name, run, frame, sheets)
SCREENS = [
    ('title/logo', 'logo', 9516,
     ('title/obj_logo_letters', 'title/obj_text')),
    ('title/push_start', 'attract', 4020, ('title/obj_text',)),
    ('title/menu', 'menu', 3900, ('title/obj_text',)),
    ('opening/caption_day', 'attract', 520, ('opening/obj_words',)),
    ('opening/caption_presents', 'attract', 860, ('opening/obj_words',)),
]
PER_SHEET = 40          # pictures at most
MATCH = 0.9             # of a picture's pixels, against the screenshot
SPARKLES = range(224, 238)      # title/obj_text tiles left out of its screens


def world_save():
    path = os.path.join(WORK, 'new.sav')
    subprocess.run([sys.executable, '-m', 'ffta.savefile', 'newgame',
                    rompath.default_rom(), path, '--recomp', mgba.RUNNER],
                   check=True, cwd=ROOT, capture_output=True)
    with open(path, 'rb') as f:
        return wm.world_save(f.read())


def capture(name):
    """{frame: state} of one run.  The core holds one game a process, so each
    run is a process of its own (see main)."""
    needs, presses, first, last, every = RUNS[name]
    core = mgba.Core(mgba.CORE, rompath.default_rom())
    if needs:
        sav = world_save()
        address, size = core.save_memory()
        C.memmove(address, sav, min(size, len(sav)))
    keys = {f + i: 0x3FF & ~k for f, k in presses for i in range(6)}
    out = {}
    for f in range(1, last + 1):
        core.keys = keys.get(f, 0x3FF)
        core.want = f >= first and f % every == 0
        core.lib.retro_run()
        if core.want:
            state = core.state()
            out[f] = {'rgb': core.rgb()[2], 'io': state[IO:IO + 0x60],
                      'pram': state[PRAM:PRAM + 0x400],
                      'oam': state[OAM:OAM + 0x400],
                      'vram': state[VRAM:VRAM + 0x18000]}
    return out


class Sheets:
    def __init__(self, rom):
        store = X.Store(rom)
        self.sheets, self.index = {}, collections.defaultdict(list)
        for s in A.SHEETS:
            r, a, b = store.tiles(s.tiles)
            data, size = bytes(r.data[a:b]), 8 * s.bpp
            tiles = [data[i:i + size]
                     for i in range(0, len(data) - size + 1, size)]
            self.sheets[s.name] = s, tiles
            for i, t in enumerate(tiles):
                if len(set(t)) > 1:
                    self.index[t].append((s.name, i))

    def run_of(self, tiles, bpp):
        """(sheet, first tile) whose tiles in a row are these."""
        shown = [(k, t) for k, t in enumerate(tiles) if len(set(t)) > 1]
        if not shown:
            return None
        k0, t0 = shown[0]
        for name, i in self.index.get(t0, ()):
            sheet, have = self.sheets[name]
            first = i - k0
            if sheet.bpp == bpp and first >= 0 and all(
                    first + k < len(have) and have[first + k] == t
                    for k, t in shown):
                return name, first
        return None

    # a piece is (sheet, tile, x, y, hflip, vflip, bank)

    def objects(self, st):
        """[(box, pieces)] of the sheets' objects of a frame."""
        control = struct.unpack_from('<H', st['io'])[0]
        if not control & 0x1000:
            return []
        out = []
        for o in objects(st['oam']):
            bpp, step = o['bpp'], o['bpp'] // 4
            w, h = o['w'] // 8, o['h'] // 8
            tiles = []
            for ty in range(h):
                for tx in range(w):
                    n = o['tile'] + ty * (w * step if control & 0x40
                                          else 32) + tx * step
                    at = 0x10000 + (n & 0x3FF) * 32
                    tiles.append(st['vram'][at:at + 8 * bpp])
            found = self.run_of(tiles, bpp)
            if not found:
                continue
            pieces = [(found[0], found[1] + k,
                       o['x'] + 8 * (w - 1 - k % w if o['hf'] else k % w),
                       o['y'] + 8 * (h - 1 - k // w if o['vf'] else k // w),
                       int(o['hf']), int(o['vf']),
                       o['bank'] if bpp == 4 else 0)
                      for k in range(w * h) if any(tiles[k])]
            out.append(((o['x'], o['y'], o['w'], o['h']), pieces))
        return out

    def background(self, st, n):
        """[(box, pieces)] of the sheets' cells of text background n."""
        control = struct.unpack_from('<H', st['io'])[0]
        mode = control & 7
        if not control & 0x100 << n or mode > 1 or (mode == 1 and n > 1):
            return []
        cnt = struct.unpack_from('<H', st['io'], 8 + 2 * n)[0]
        bpp = 8 if cnt & 0x80 else 4
        chars, screen = (cnt >> 2 & 3) * 0x4000, (cnt >> 8 & 31) * 0x800
        wide, high = (64 if cnt & 0x4000 else 32), (64 if cnt & 0x8000 else 32)
        hofs, vofs = (v & 511 for v in
                      struct.unpack_from('<2H', st['io'], 0x10 + 4 * n))
        cells = {}
        for sy in range(21):
            for sx in range(31):
                cx, cy = (hofs // 8 + sx) % wide, (vofs // 8 + sy) % high
                block = cy // 32 * (wide // 32) + cx // 32
                e = struct.unpack_from('<H', st['vram'], screen + block * 0x800
                                       + (cy % 32 * 32 + cx % 32) * 2)[0]
                at = chars + (e & 0x3FF) * 8 * bpp
                if at >= 0x10000:
                    continue
                found = [c for c in
                         self.index.get(st['vram'][at:at + 8 * bpp], ())
                         if self.sheets[c[0]][0].bpp == bpp]
                if found:
                    cells[sx, sy] = found, e
        out = []
        for (sx, sy), (found, e) in cells.items():
            # of equal tiles, the one that goes on from a neighbour
            name, i = max(found, key=lambda c: sum(
                (c[0], c[1] + d) in cells.get((sx + d, sy), ((), 0))[0]
                for d in (-1, 1)))
            x, y = sx * 8 - hofs % 8, sy * 8 - vofs % 8
            out.append(((x, y, 8, 8), [(name, i, x, y, e >> 10 & 1,
                                        e >> 11 & 1,
                                        e >> 12 if bpp == 4 else 0)]))
        return out


def groups(items, gap):
    """The pieces of boxes within `gap` of each other, together."""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (a, _) in enumerate(items):
        for j, (b, _) in enumerate(items[:i]):
            if (a[0] <= b[0] + b[2] + gap and b[0] <= a[0] + a[2] + gap
                    and a[1] <= b[1] + b[3] + gap
                    and b[1] <= a[1] + a[3] + gap):
                parent[find(i)] = find(j)
    out = collections.defaultdict(list)
    for i, (_, pieces) in enumerate(items):
        out[find(i)] += pieces
    return list(out.values())


def moved_to_origin(pieces):
    left, top = min(p[2] for p in pieces), min(p[3] for p in pieces)
    return [(p[0], p[1], p[2] - left, p[3] - top) + tuple(p[4:])
            for p in pieces]


def matches(rom, st, pieces):
    """The share of the opaque pixels on screen that have their colour."""
    good = total = 0
    seen = set()
    for name, n, x, y, hf, vf, bank in pieces:      # first is on top
        pal = assembled.sheet_colours(rom, name, PALETTES)
        sheet = next(s for s in A.SHEETS if s.name == name)
        rows = flip(tile(assembled.sheet_tiles(rom, name), n, sheet.bpp),
                    hf, vf)
        for j in range(8):
            for i in range(8):
                at = x + i, y + j
                if rows[j][i] and at not in seen and 0 <= at[0] < 240 \
                        and 0 <= at[1] < 160:
                    seen.add(at)
                    o = (at[1] * 240 + at[0]) * 3
                    want = pal[rows[j][i] + 16 * bank]
                    total += 1
                    good += all(abs(a - b) <= 16 for a, b in
                                zip(st['rgb'][o:o + 3], want))
    return good / total if total >= 16 else 0


def cover(found, sheet):
    """The arrangements of `sheet`, most new tiles first."""
    pool = [f for f in found if f['pieces'][0][0] == sheet]
    seen, out = set(), []
    while pool and len(out) < PER_SHEET:
        best = max(pool, key=lambda f: (
            len({p[1] for p in f['pieces']} - seen), f['match'],
            len(f['pieces'])))
        new = {p[1] for p in best['pieces']} - seen
        if len(new) < 2:
            break
        seen |= new
        out.append(best)
        pool.remove(best)
    return out, seen


def piece_lists(rom):
    """menu/obj_b's own lists at 0x08393E9E..0x08393EFE: u16 count, then
    count OAM attribute triples.  Their tile 0x1B0 is the sheet's tile 0."""
    out, at = [], 0x08393E9E
    while at < 0x08393EFE:
        o = at - 0x08000000
        count = struct.unpack_from('<H', rom, o)[0]
        if not 1 <= count <= 16:
            break
        pieces = []
        for k in range(count):
            a0, a1, a2 = struct.unpack_from('<3H', rom, o + 2 + 6 * k)
            w, h = assembled.SIZES[a0 >> 14, a1 >> 14]
            x, y = a1 & 0x1FF, a0 & 0xFF
            x, y = x - 512 * (x >= 256), y - 256 * (y >= 128)
            hf, vf = a1 >> 12 & 1, a1 >> 13 & 1
            for t in range(w * h // 64):
                c, r = t % (w // 8), t // (w // 8)
                pieces.append(('menu/obj_b', (a2 & 0x3FF) - 0x1B0 + t,
                               x + 8 * (w // 8 - 1 - c if hf else c),
                               y + 8 * (h // 8 - 1 - r if vf else r),
                               hf, vf, 0))
        if all(p[1] >= 0 for p in pieces):
            out.append((at, moved_to_origin(pieces)))
        at += 2 + 6 * count
    return out


def main(argv):
    os.makedirs(WORK, exist_ok=True)
    if argv:                            # one run, in its own process
        import pickle
        with open(os.path.join(WORK, argv[0] + '.pkl'), 'wb') as f:
            pickle.dump(capture(argv[0]), f)
        return 0
    import pickle
    with open(rompath.default_rom(), 'rb') as f:
        rom = f.read()
    sheets = Sheets(rom)
    found, screens = {}, {}
    for run in RUNS:
        subprocess.run([sys.executable, os.path.abspath(__file__), run],
                       check=True)
        with open(os.path.join(WORK, run + '.pkl'), 'rb') as f:
            frames = pickle.load(f)
        for frame, st in sorted(frames.items()):
            layers = [('obj', sheets.objects(st), 6)] + [
                ('bg%d' % n, sheets.background(st, n), 0) for n in range(4)]
            for name, r, at, wanted in SCREENS:
                if (r, at) == (run, frame):
                    pieces = [p for _, ps in layers[0][1] for p in ps
                              if p[0] in wanted and not (
                                  p[0] == 'title/obj_text'
                                  and p[1] in SPARKLES)]
                    if pieces:
                        screens[name] = {
                            'from': 'mGBA %s frame %d, objects' % (run, frame),
                            'pieces': moved_to_origin(pieces)}
            for layer, items, gap in layers:
                for group in groups(items, gap):
                    for sheet in {p[0] for p in group}:
                        part = [p for p in group if p[0] == sheet]
                        if len(part) < 2:
                            continue
                        key = frozenset(moved_to_origin(part))
                        if key in found and found[key]['match'] >= 0.999:
                            continue
                        match = matches(rom, st, part)
                        if match >= MATCH and match > found.get(
                                key, {'match': 0})['match']:
                            found[key] = {
                                'from': 'mGBA %s frame %d, %s'
                                        % (run, frame, layer),
                                'match': round(match, 3),
                                'pieces': moved_to_origin(part)}
        os.remove(os.path.join(WORK, run + '.pkl'))

    layouts, coverage = dict(screens), {}
    for sheet, (_, tiles) in sheets.sheets.items():
        picked, _ = cover(list(found.values()), sheet)
        for i, f in enumerate(picked):
            layouts['%s/%02d' % (sheet, i)] = {
                'from': f['from'], 'pieces': f['pieces']}
        coverage[sheet] = [0, sum(len(set(t)) > 1 for t in tiles)]
    for i, (at, pieces) in enumerate(piece_lists(rom)):
        layouts['menu/obj_b/list_%02d' % i] = {
            'from': 'piece list at 0x%08X' % at, 'pieces': pieces}
    for sheet, count in coverage.items():
        count[0] = len({p[1] for v in layouts.values() for p in v['pieces']
                        if p[0] == sheet
                        and len(set(sheets.sheets[sheet][1][p[1]])) > 1})
    data = {'palettes': {k: {str(b): a for b, a in v.items()}
                         for k, v in PALETTES.items()},
            'coverage': coverage, 'layouts': layouts}
    with open(assembled.LAYOUTS, 'w', newline='\n') as f:
        f.write('{"palettes": %s,\n "coverage": %s,\n "layouts": {\n%s\n}}\n'
                % (json.dumps(data['palettes']), json.dumps(coverage),
                   ',\n'.join('%s: %s' % (json.dumps(k), json.dumps(v))
                              for k, v in sorted(layouts.items()))))
    print('%d layouts -> %s' % (len(layouts), assembled.LAYOUTS))
    for sheet, (got, of) in coverage.items():
        print('%-28s %4d of %4d tiles' % (sheet, got, of))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
