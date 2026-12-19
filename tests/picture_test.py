#!/usr/bin/env python3
"""Unit sprite writing, picture-to-map and the demo built on them.

    python tests/picture_test.py [--boot]

--boot runs the demo from the title screen into its scene, and twice more with
one piece of art changed: the screen must change with it.  Then it fights the
newbattle_test battle on a map with stairs, a wall and a hole: one run to the
victory, and a walk up the stairs with a control whose top stair is closed.
The Goblin is also put in a clone of its own set, unedited and repainted, and in
a set built from its frame sheet, as it is and taller.
"""
import os
import shutil
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

sys.path.insert(0, os.path.join(t.ROOT, 'demo'))

import art
import bootjobs
import make
from ffta.field import mapdata
from ffta.battle import newbattle
import newbattle_test as nb
from ffta.field import picmap
from ffta import savefile
from ffta.gfx import spritewrite
from ffta.gfx import sprites as sp
from ffta.gamedata import stats
import worldmap_data_boot as wm
from ffta.core.build import B, RomBuilder
from ffta.gfx.screens_gba import read_indexed, write_indexed

SET = 38                                    # a moogle
GOBLIN_JOB, GOBLIN_SET = 44, 88
ART = 'picture/art'


def refused(f, *args):
    try:
        f(*args)
    except ValueError:
        return True
    return False


def sprites(rom):
    folder = t.work('picture', 'set', 'x')[:-1]
    shutil.rmtree(folder, ignore_errors=True)
    n = spritewrite.export(rom, SET, folder)
    b = RomBuilder(rom)
    t.check('a set exported and imported unchanged',
            n > 0 and spritewrite.apply(b, SET, folder) == 0
            and b.result() == rom, '%d pictures' % n)

    name = sorted(os.listdir(folder))[0]
    path = os.path.join(folder, name)
    rows, pal = read_indexed(path)[:2]
    y, x = next((y, x) for y, r in enumerate(rows)
                for x, v in enumerate(r) if v)
    rows[y][x] = rows[y][x] % 15 + 1
    write_indexed(path, rows, pal, transparent=[0])
    b = RomBuilder(rom)
    changed = spritewrite.apply(b, SET, folder)
    out = b.result()
    again = t.work('picture', 'again', 'x')[:-1]
    spritewrite.export(out, SET, again)
    t.check('one pixel edited is one byte and reads back',
            changed >= 1 and len(t.diff_offsets(rom, out)) == 1
            and read_indexed(os.path.join(again, name))[0] == rows)

    four = art.sprites(art.BIP)
    b = RomBuilder(rom)
    t.check('a set in use is refused',
            refused(spritewrite.new_set, b, SET, SET, four))
    t.check('a picture of the wrong size is refused',
            refused(spritewrite.tiles_of, [[0] * 8] * 8))
    spritewrite.new_set(b, 112, SET, four)
    out = b.result()
    base = sp.bases(out)
    new = sp.sprite_sets(out, base)[112]
    seen = set()
    for anim in new['actions']:
        if anim is not None:
            for tiles, oam in sp.frames_of(out, base, anim):
                seen.add(out[tiles - B:tiles - B + 256])
    donor = sp.sprite_sets(rom, sp.bases(rom))[SET]
    t.check('a new set has the donor\'s actions and our four pictures',
            [a is None for a in new['actions']]
            == [a is None for a in donor['actions']]
            and {spritewrite.tiles_of(r) for r in four} <= seen,
            '%d actions' % len(new['actions']))


def clones(rom):
    folder = t.work('picture', 'donor', 'x')[:-1]
    shutil.rmtree(folder, ignore_errors=True)
    n = spritewrite.export(rom, SET, folder)
    b = RomBuilder(rom)
    same = spritewrite.clone(b, 117, SET, folder)
    out = b.result()

    def shown(image, number):
        folder_ = t.work('picture', 'clone%d' % number, 'x')[:-1]
        shutil.rmtree(folder_, ignore_errors=True)
        spritewrite.export(image, number, folder_)
        return sorted(repr(read_indexed(os.path.join(folder_, f))[0])
                      for f in os.listdir(folder_) if f.endswith('.png'))

    original = shown(rom, SET)
    t.check('a clone shows the donor\'s %d pictures and leaves it alone' % n,
            same == 0 and shown(out, 117) == original
            and shown(out, SET) == original)

    name = sorted(os.listdir(folder))[0]
    path = os.path.join(folder, name)
    rows, pal = read_indexed(path)[:2]
    y, x = next((y, x) for y, r in enumerate(rows)
                for x, v in enumerate(r) if v)
    rows[y][x] = rows[y][x] % 15 + 1
    write_indexed(path, rows, pal, transparent=[0])
    b = RomBuilder(rom)
    changed = spritewrite.clone(b, 117, SET, folder)
    out = b.result()
    t.check('an edited clone differs, its donor does not',
            changed == 1 and shown(out, 117) != original
            and shown(out, SET) == original)
    t.check('a clone into a set in use is refused',
            refused(spritewrite.clone, RomBuilder(rom), SET, SET))

    b = RomBuilder(rom)
    spritewrite.clone(b, 248, SET)
    spritewrite.clone(b, 249, SET)
    out = b.result()
    size = struct.unpack_from('<I', out, spritewrite.SIZE_PTRS[0] - B)[0]
    tiles = [struct.unpack_from('<H', out, size - B + 2 * s)[0]
             for s in (SET, 247, 248, 249)]
    t.check('two new sets follow the shipped 248, with their VRAM size',
            len(sp.sprite_sets(out, sp.bases(out))) == 250
            and shown(out, 249) == shown(rom, SET)
            and tiles[2] == tiles[3] == tiles[0]
            and out[size - B:size - B + 496]
            == rom[spritewrite.SIZE_TABLE - B:][:496])
    t.check('a new set that would leave a gap is refused',
            refused(spritewrite.clone, RomBuilder(rom), 250, SET))
    b = RomBuilder(rom)
    t.check('stats refuses a job drawn by a set nobody made',
            refused(lambda: stats.edit(b, 'jobs', 2, sprite=248)))
    spritewrite.clone(b, 248, SET)
    t.check('and takes one that was made',
            stats.edit(b, 'jobs', 2, sprite=248) == 1)


def composed(rom, number):
    """Every frame of a set as ({(dx, dy): colour}, command, duration), as the
    hardware draws it: the first object on top."""
    b = sp.bases(rom)
    out = []
    for anim in sp.sprite_sets(rom, b)[number]['actions']:
        if anim is None:
            out.append(None)
            continue
        for f, (tiles, oam) in enumerate(sp.frames_of(rom, b, anim)):
            rec = anim - B + 4 + 0x14 * f
            pixels = {}
            if rom[rec + 9] == spritewrite.SHOW:
                for x, y, w, h, tile in sp.frame_sprites(rom, oam):
                    y -= 256 * (y >= 128)
                    for py in range(h):
                        for px in range(w):
                            at = (tiles - B + 32 * (tile + py // 8 * w // 8
                                                    + px // 8)
                                  + py % 8 * 4 + px % 8 // 2)
                            v = rom[at] >> 4 * (px & 1) & 15
                            if v:
                                pixels.setdefault((x + px, y + py), v)
            out.append((pixels, rom[rec + 8:rec + 20]))
    return out


def raise_head(folder, copy, extra):
    """A copy of an export with `extra` rows added above every picture."""
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(folder, copy)
    for name in os.listdir(copy):
        if name.endswith('.png'):
            path = os.path.join(copy, name)
            rows, pal = read_indexed(path)[:2]
            width = len(rows[0])
            head = [[1 if abs(2 * x - width) < 8 else 0 for x in range(width)]
                    for _ in range(extra)]
            write_indexed(path, head + [list(r) for r in rows], pal,
                          transparent=[0])
    path = os.path.join(copy, spritewrite.SHEET)
    with open(path) as f:
        lines = [line.rstrip('\n').split('\t') for line in f]
    y = spritewrite.COLUMNS.index('y')
    for line in lines[1:]:
        if line[y - 2] != '-':
            line[y] = str(int(line[y]) - extra)
    with open(path, 'w', newline='\n') as f:
        f.write(''.join('\t'.join(line) + '\n' for line in lines))
    return copy


def builds(rom):
    for number, label in ((SET, 'a moogle'), (GOBLIN_SET, 'the Goblin')):
        folder = t.work('picture', 'build%d' % number, 'x')[:-1]
        shutil.rmtree(folder, ignore_errors=True)
        spritewrite.export(rom, number, folder)
        b = RomBuilder(rom)
        frames, most = spritewrite.build(b, 117, number, folder)
        t.check('%s built again from its %d frames draws the same'
                % (label, frames),
                composed(b.result(), 117) == composed(rom, number),
                'most tiles %d' % most)

    tall = raise_head(folder, folder + '_tall', 8)
    b = RomBuilder(rom)
    frames, most = spritewrite.build(b, 248, GOBLIN_SET, tall)
    out = b.result()
    size = struct.unpack_from('<I', out, spritewrite.SIZE_PTRS[0] - B)[0]
    high = min(y for f in composed(out, 248) if f for _, y in f[0])
    # the added rows sit above the old picture's top, transparent rows and all
    with open(os.path.join(folder, spritewrite.SHEET)) as f:
        was = min(int(l.split('\t')[-1]) for l in f.read().splitlines()[1:]
                  if l.split('\t')[-3] != '-')
    t.check('taller pictures make a taller set with room for them',
            high == was - 8 and struct.unpack_from(
                '<H', out, size - B + 2 * 248)[0] == (24 if most > 16 else 16),
            'most tiles %d' % most)

    sheet = os.path.join(folder, spritewrite.SHEET)
    with open(sheet) as f:
        lines = f.read().splitlines()
    first = lines[1].split('\t')[0]
    group = [n for n, l in enumerate(lines[1:], 1) if l.split('\t')[0] == first]
    extra = lines[group[-1]].split('\t')
    extra[1] = str(len(group))
    lines.insert(group[-1] + 1, '\t'.join(extra))
    with open(sheet, 'w', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    b = RomBuilder(rom)
    t.check('a frame can be added to an action',
            spritewrite.build(b, 117, GOBLIN_SET, folder)[0] == frames + 1)
    with open(sheet, 'w', newline='\n') as f:
        f.write('\n'.join(l for l in lines if l.split('\t')[0] != first) + '\n')
    t.check('a sheet that leaves out an action is refused',
            refused(spritewrite.build, RomBuilder(rom), 117, GOBLIN_SET,
                    folder))
    t.check('a picture of more than 24 tiles is refused',
            refused(spritewrite.split, [[1] * 48 for _ in range(40)]))


def rebuild(tiles, palette, words):
    """The 512x512 picture of a ground layer, as BGR555 or None."""
    colours = struct.unpack('<%dH' % (len(palette) // 2), palette)
    rows = [[None] * 512 for _ in range(512)]
    for n, word in enumerate(words):
        if not word:
            continue
        tile = tiles[32 * (word & 0x3FF):32 * (word & 0x3FF) + 32]
        for y in range(8):
            for x in range(8):
                px, py = 7 - x if word & 0x400 else x, \
                    7 - y if word & 0x800 else y
                v = tile[py * 4 + px // 2] >> 4 * (px & 1) & 15
                if v:
                    rows[n // 64 * 8 + y][n % 64 * 8 + x] = \
                        colours[16 * (word >> 12) + v]
    return rows


def pictures():
    path = t.work('picture', 'garden.png')
    write_indexed(path, art.garden(), [(0, 0, 0)] + art.GARDEN[1:],
                  transparent=[0])
    rows = picmap.read_png(path)
    tiles, palette, words = picmap.convert(rows)
    want = [[None if p is None else
             p[0] >> 3 | p[1] >> 3 << 5 | p[2] >> 3 << 10 for p in r]
            for r in rows]
    t.check('the map tiles draw the picture exactly',
            rebuild(tiles, palette, words) == want,
            '%d tiles' % (len(tiles) // 32))
    noise = [[((x * 7 + y * y) % 251, (x * y + 3 * x) % 241, (y * 13) % 239)
              for x in range(512)] for y in range(512)]
    t.check('a picture needing too many tiles is refused',
            refused(picmap.convert, noise))
    t.check('a picture of the wrong size is refused',
            refused(picmap.convert, [r[:256] for r in rows[:256]]))


def demo(rom):
    folder = t.work(ART, 'x')[:-1]
    shutil.rmtree(folder, ignore_errors=True)
    b = make.build(rom, folder)
    t.check('the demo builds', b.result() != rom, b.summary())
    t.check('the demo leaves the given art alone',
            make.build(rom, folder).result() == b.result())
    return folder, b.result()


def repaint(folder, copy, names, change):
    """A copy of the art folder with some PNGs' colour numbers changed."""
    out = t.work('picture', copy, 'x')[:-1]
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(folder, out)
    for name in names:
        path = os.path.join(out, name)
        rows, pal = read_indexed(path)[:2]
        write_indexed(path, [[change(v) for v in r] for r in rows], pal,
                      transparent=[0])
    return out


def relief(rom, folder, keys, sav):
    """Heights and props on screen, around Bip on tile (6, 9)."""
    plain, scene = picmap.map_data, make.scene
    block = [[(200, 40, 200) if 196 <= x < 220 and 344 <= y < 368 else None
              for x in range(512)] for y in range(512)]

    def image(**kw):
        picmap.map_data = lambda rows, area: plain(rows, area, **kw)
        try:
            return make.build(rom, folder).result()
        finally:
            picmap.map_data = plain

    # no talk: its window would cover the raised unit
    make.scene = lambda says: [x for x in scene(says)
                               if not x.startswith(('message', 'walk_by'))]
    high = picmap.flat(art.AREA)
    high[9][6] = 6
    images = {'flat': image(), 'high': image(heights=high),
              'short': image(props=[(block, 7, 10, 0)]),
              'front': image(props=[(block, 7, 10, 4)]),
              'behind': image(props=[(block, 5, 8, 4)])}
    make.scene = scene
    seen = bootjobs.run('picture', images,
                        {n: (n, keys, 3000, sav) for n in images})

    def pixels(name):
        with open(t.work('picture', name + '.ppm'), 'rb') as f:
            return f.read()[-240 * 160 * 3:]

    a, b = pixels('flat'), pixels('high')
    rows = [i // 720 for i in range(0, len(a), 3)
            if i % 720 < 360 and a[i:i + 3] != b[i:i + 3]]
    t.check('four height units lift the unit 32 pixels',
            rows and 48 <= max(rows) - min(rows) <= 56,
            '%d..%d' % (min(rows, default=0), max(rows, default=0)))
    t.check('a tall thing in front hides the unit',
            seen['front'] != seen['short'])
    t.check('but not one behind, nor one no taller than the ground',
            seen['behind'] == seen['short'])


def boot(rom, folder, image):
    images = {'demo': image}
    for copy, name, change in (
            ('nobip', ['bip%d.png' % k for k in range(4)], lambda v: 0),
            ('path', ['map.png'], lambda v: 1 if v in (2, 3) else v)):
        images[copy] = make.build(rom,
                                  repaint(folder, copy, name, change)).result()
    keys = t.work('picture', 'keys')
    with open(keys, 'w', newline='\n') as f:
        f.write('gba-input v1\n')
        for at, mask in ((1500, t.KEY_START), (1900, t.KEY_START),
                         (2200, t.KEY_A)):
            f.write('%d %03x\n%d 3ff\n' % (at, mask, at + 6))
    sav = bootjobs.erased_save('picture')
    seen = bootjobs.run('picture', images,
                        {n: (n, keys, 3300, sav) for n in images})
    t.check('the sprite on screen is the one in the art folder',
            seen['nobip'] != seen['demo'], 'build/test/picture/demo.png')
    t.check('the ground on screen is the picture', seen['path'] != seen['demo'])
    relief(rom, folder, keys, sav)


def blocks(heights):
    """A ground picture of one block for each tile, drawn back to front."""
    rows = [[None] * 512 for _ in range(512)]
    for ty, tx in sorted(((y, x) for y in range(16) for x in range(16)),
                         key=sum):
        z = heights[ty][tx]
        if not z:
            continue
        cx, cy = 256 + 16 * (tx - ty), 244 + 8 * (tx + ty) - 8 * (z - 2)
        top = (88, 160, 72) if z == 2 else (200, 176, 104) if z < 6 \
            else (150, 150, 160)
        for dx in range(-16, 16):
            half = 8 - abs(2 * dx + 1) // 4
            side = (120, 80, 48) if dx < 0 else (88, 56, 32)
            for y in range(cy - half, cy + half + 8 * z):
                if 0 <= y < 512:
                    rows[y][cx + dx] = side if y >= cy + half else \
                        (48, 96, 40) if y in (cy - half, cy + half - 1) \
                        else top
    return rows


def battle(rom):
    heights = picmap.flat((3, 3, 12, 12))
    heights[5][11], heights[4][11] = 3, 4       # stairs beside the deploy tile
    heights[6][12] = 8                          # a wall
    heights[8][10] = heights[8][11] = 0         # a hole
    data = picmap.map_data(blocks(heights), None, heights=heights)
    closed = bytearray(data['terrain'])
    closed[2 * (4 * 16 + 11) + 1] = 1           # no standing on the top stair

    def image(map_data, art_=None, number=112, make_=spritewrite.clone):
        b = RomBuilder(rom)
        if art_:                                # the Goblin in set `number`
            make_(b, number, GOBLIN_SET, art_)
            for off in (7, 9):
                a = sp.JOBS + GOBLIN_JOB * sp.JOB_REC + off
                if sp.u16(rom, a) == GOBLIN_SET:
                    b.set_u16(a, number)
        mapdata.add_maps(b, [map_data])
        spec = dict(nb.SPEC['battles'][0])
        spec['encounter'] = dict(spec['encounter'], map=163)
        newbattle.add(b, {'battles': [spec]})
        return b.result()

    donor = t.work('picture', 'goblin', 'x')[:-1]
    shutil.rmtree(donor, ignore_errors=True)
    spritewrite.export(rom, GOBLIN_SET, donor)
    painted = repaint(donor, 'painted',
                      [n for n in os.listdir(donor) if n.endswith('.png')],
                      lambda v: 16 - v if v else 0)

    game = wm.Game(t.RECOMP, os.path.dirname(t.work('picture', 'battle', 'x')))
    images = {'stairs': image(data),
              'closed': image(dict(data, terrain=bytes(closed))),
              'cloned': image(data, donor),
              'painted': image(data, painted),
              'past': image(data, donor, 248),
              'built': image(data, donor, 112, spritewrite.build),
              'tall': image(data, raise_head(donor, donor + '_tall', 8), 112,
                            spritewrite.build)}
    for name, rom_ in images.items():
        with open(game.path(name + '.gba'), 'wb') as f:
            f.write(rom_)
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    for i in range(6):
        sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + 0x20,
                      nb.ATTACK.to_bytes(2, 'little'))
    # at the first turn's menu: Move, two tiles up the stairs, confirm
    walk = [k for k in nb.keys() if k[0] < 18700] + [
        (18800, wm.A), (19200, wm.UP), (19300, wm.UP), (19800, wm.A)]

    with ThreadPoolExecutor(8) as pool:
        end = pool.submit(game.peek, 'won', game.path('stairs.gba'), sav,
                          nb.keys(), 24000)
        seen = dict(pool.map(lambda n: (n, game.frame(
            n, game.path(n + '.gba'), sav, walk, 20600)), images))
        ram = end.result()
    t.check('the unit walks up the stairs, and not onto a closed tile',
            seen['stairs'] != seen['closed'], 'build/test/picture/battle/')
    t.check('a cloned set looks in battle as its donor does',
            seen['cloned'] == seen['stairs'])
    t.check('and a repainted clone does not', seen['painted'] != seen['stairs'])
    t.check('set 248, past the shipped table, is drawn the same',
            seen['past'] == seen['stairs'])
    t.check('a set built from the frame sheet looks as its donor does',
            seen['built'] == seen['stairs'])
    t.check('and one built taller does not', seen['tall'] != seen['stairs'])
    flag = savefile.MISSION_DONE_FLAG + nb.FIRST
    t.check('the battle on the picture map is won',
            ram is not None
            and ram[savefile.FLAGS + flag // 8] >> (flag % 8) & 1)


def main():
    rom = t.rom()
    sprites(rom)
    clones(rom)
    builds(rom)
    pictures()
    folder, image = demo(rom)
    if '--boot' in sys.argv:
        boot(rom, folder, image)
        battle(rom)
    t.finish()


if __name__ == '__main__':
    main()
