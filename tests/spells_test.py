#!/usr/bin/env python3
"""Spell animations: read, round trip, recolour, refuse, and see it in battle.

    python tests/spells_test.py [--boot]

--boot plays newbattle_test's battle up to the first item, with the Potion
given Fire's animation, once as shipped and once with Fire's colours turned.
"""
import csv
import functools
import os
import shutil
import struct
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import testlib as t

from ffta.battle import newbattle
import newbattle_test as nb
from ffta import playdata
from ffta.gfx import spell
from ffta.gfx import spells as players
from ffta.gfx.spells import assets as spells
from ffta.gfx.spells import casting, numbers, scene, units
import worldmap_data_boot as wm
from ffta.core.build import ARENA, ARENA_END, B, RomBuilder
from ffta.core.memo import of_rom

FIRE, POTION_ABILITY = 24, 251
FIRE_PALETTES = [0x088E9C0C, 0x088E9C14]
WORKERS = min(4, os.cpu_count() or 1)      # processes that draw


_dumped = []


def copied(rom, name):
    """A dump of `rom` in spells/<name>: dumped once in a run, then copied."""
    d = os.path.dirname(t.work('spells', name, 'x'))
    if not _dumped:
        source = os.path.dirname(t.work('spells', 'dumped', 'x'))
        shutil.rmtree(source)
        spells.dump(rom, source)
        _dumped.append(source)
    shutil.rmtree(d)
    shutil.copytree(_dumped[0], d)
    return d


def folder(rom, name, edit):
    """A dump of `rom` with edit(rows) applied to palettes.tsv."""
    d = copied(rom, name)
    path = os.path.join(d, 'palettes.tsv')
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    edit(rows)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[-1]), delimiter='\t')
        w.writeheader()
        w.writerows(rows)
    return d


def turn_fire(rows):
    for row in rows:
        row['hue'] = '180' if str(FIRE) in row['animations'].split() else ''


GROUND = [[(32, 40, 56)] * 240] * 160
_sources = []       # in a drawing process: the ROM, the image of the files


def _open(d):
    _sources[:] = t.rom(), playdata.image(d)


def _compare(job):
    """(whether the ROM and the files give the same, whether the editor's
    drawing is compose's or None with no numpy) of one casting effect,
    animation or effect of a scene."""
    kind, key = job
    rom, image = _sources

    def play(source):
        if kind == 'casting':
            return casting.Casting(source, key)
        if kind == 'scene':
            return scene.effect(source, key)
        return players.effect(source, key)

    def drawn(played):
        frames = units.add(played, played.frames())
        return (played.sounds(),
                [played.compose(f, GROUND) for f in frames])

    def cast(source):
        played = players.before(source, key)
        return played and drawn(played)

    def of_scene(played):
        return (played.sounds(),
                [played.compose(f, GROUND) for f in played.frames()])

    mine = play(rom)
    if kind == 'casting':
        return drawn(mine) == drawn(play(image)), None
    if kind == 'scene':
        return of_scene(mine) == of_scene(play(image)), None
    of_rom = drawn(mine)
    same = of_rom == drawn(play(image)) and cast(rom) == cast(image)
    try:
        from ffta.gfx.spellfast import Painter
    except ImportError:
        return same, None
    painter = Painter(mine)
    return same, all(painter.draw(f) == picture
                     for f, picture in zip(units.add(mine, mine.frames()),
                                           of_rom[1]))


def exported(rom):
    """Every animation from the exported files is the one from the ROM."""
    d = os.path.dirname(t.work('spells', 'play', 'x'))
    shutil.rmtree(d)        # export keeps a spells/ that is already there
    playdata.export(rom, d)
    playdata.image(d)       # made once, the drawing processes read it
    with ProcessPoolExecutor(WORKERS, initializer=_open,
                             initargs=(d,)) as pool:
        casts = pool.map(_compare, [('casting', k) for k in casting.KINDS])
        plays = pool.map(_compare,
                         [('animation', a) for a in players.PLAYABLE])
        scenes = pool.map(_compare, [('scene', c) for c in scene.CLIPS])
        casts, plays, scenes = list(casts), list(plays), list(scenes)
    t.check('the casting effects play the same from the exported files',
            all(same for same, _ in casts))
    wrong = [a for a, (same, _) in zip(players.PLAYABLE, plays) if not same]
    t.check('all %d animations play the same from the exported files'
            % len(players.PLAYABLE), not wrong, wrong)
    t.check('the effects of scenes play the same from the exported files',
            all(same for same, _ in scenes))
    if any(painted is None for _, painted in plays):
        print('(no numpy: the fast drawing is not compared)')
        return
    wrong = [a for a, (_, painted) in zip(players.PLAYABLE, plays)
             if not painted]
    t.check('the editor draws every frame as compose does', not wrong, wrong)


def standing(rom):
    """The units of a spell, drawn from the frame records of their sets."""
    def cast(image, animation=231):
        played = players.effect(image, animation)
        return units.add(played, played.frames())

    def pictures(frames):
        return [f.units for f in frames]

    def effects(frames):
        return [(f.objects, f.bg_map, f.bg_palette) for f in frames]

    mine = cast(rom)
    alone = players.effect(rom, 231).frames()
    t.check('without the units a spell is its effect alone',
            not any(f.units for f in alone)
            and effects(alone) == effects(mine[:len(alone)]))
    played = players.effect(rom, 231)
    record = played.anim_steps(31, 0x6D)[0][3] - B
    moved = bytearray(rom)
    moved[record + 0x0C] ^= 4           # the first pose record's x offset
    other = cast(bytes(moved))
    changed = [n for n, (a, b) in enumerate(zip(pictures(mine),
                                                pictures(other))) if a != b]
    # 8 frames long, from frame 1
    t.check('a changed pose record moves the frames that show it, and only '
            'them', changed == list(range(1, 9))
            and effects(mine) == effects(other), changed)
    flashed = bytearray(rom)
    flashed[0x08397CE4 - B + 2] = 3     # the script's flash: another effect
    other = cast(bytes(flashed))
    changed = [n for n, (a, b) in enumerate(zip(pictures(mine),
                                                pictures(other))) if a != b]
    t.check('the reaction flashes in the colour its script names',
            changed and changed[-1] - changed[0] == 14
            and effects(mine) == effects(other), changed)


def static(rom):
    first = of_rom(lambda image: image[0])
    other = bytearray(b'c')
    seen = [first(b'a'), first(b'b'), first(other)]
    other[0] = ord('d')
    t.check('what is kept of a ROM is read anew for another image',
            seen + [first(other)] == list(b'abcd'))
    sequences = spells.read_sequences(rom)
    blocks = {p for ps in sequences.values() for p in ps}
    t.check('294 palette loads of 205 colour blocks',
            (len(sequences), len(blocks))
            == (spells.SEQUENCES, spells.PALETTES))
    animations = spells.read_animations(rom)
    palettes = spells.routine_palettes(rom)
    t.check('Fire, Fira and Firaga share a routine and its two blocks',
            len({animations[i - 1]['code'] for i in (24, 25, 26)}) == 1
            and palettes[animations[FIRE - 1]['code']] == FIRE_PALETTES)
    t.check('colours survive RRGGBB',
            all(spells.parse_colour(spells.colour(v)) == v
                for v in range(0x8000)))

    b = RomBuilder(rom)
    t.check('an unedited dump changes nothing',
            spells.apply(b, folder(rom, 'same', lambda rows: None)) == 0
            and b.result()[:len(rom)] == rom)

    b = RomBuilder(rom)
    n = spells.apply(b, folder(rom, 'turned', turn_fire))
    changed = t.diff_offsets(rom, b.result()[:len(rom)])
    inside = set()
    for p in FIRE_PALETTES:
        rows, cols = rom[p - B], rom[p - B + 1]
        inside |= set(range(p - B + 2, p - B + 2 + 2 * rows * cols))
    t.check('turning Fire changes its colours and nothing else',
            n > 0 and changed and set(changed) <= inside)

    def refused(label, edit):
        d = folder(rom, 'bad', edit)
        try:
            spells.apply(RomBuilder(rom), d)
        except SystemExit:
            return t.check('refused: ' + label, True)
        return t.check('refused: ' + label, False)

    def numbered(value, address=None):
        d = folder(rom, 'numbers', lambda rows: None)
        path = os.path.join(d, 'numbers.tsv')
        with open(path, encoding='utf-8') as f:
            lines = f.read().split('\n')
        cells = lines[line].split('\t')
        cells[0], cells[1] = address or cells[0], value or cells[1]
        lines[line] = '\t'.join(cells)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines))
        b = RomBuilder(rom)
        return spells.apply(b, d), t.diff_offsets(rom, b.result()[:len(rom)])

    with open(os.path.join(folder(rom, 'numbers', lambda rows: None),
                           'numbers.tsv'), encoding='utf-8') as f:
        table = f.read().split('\n')
    # a row that may grow: a count may not
    line = next(i for i, row in enumerate(table[1:], 1)
                if not row.endswith('count'))
    first = table[line].split('\t')
    count = next(row.split('\t') for row in table if row.endswith('count'))
    held = next(n for n, _, _ in numbers.declared()
                if n.address == int(first[0], 16))
    other = str(int(first[1]) + 1 if int(first[1]) > 0 else -1 + int(first[1]))
    n, changed = numbered(other)
    t.check('an edited number changes its instructions and nothing else',
            n == 1 and changed == [a - B for a in held.addresses])
    for label, value, address in (('a number that does not fit', '300', None),
                                  ('an address that is no number', None,
                                   '0x08000000')):
        try:
            numbered(value, address)
            t.check('refused: ' + label, False)
        except SystemExit:
            t.check('refused: ' + label, True)

    d = folder(rom, 'numbers', lambda rows: None)
    path = os.path.join(d, 'numbers.tsv')
    with open(path, encoding='utf-8') as f:
        text = f.read()
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text.replace('%s\t%s\t' % tuple(count[:2]),
                             '%s\t%d\t' % (count[0], int(count[1]) + 1)))
    try:
        spells.apply(RomBuilder(rom), d)
        t.check('refused: a count past the shipped one', False)
    except SystemExit:
        t.check('refused: a count past the shipped one', True)

    refused('a colour that is not RRGGBB',
            lambda rows: rows[0].update(c0='red'))
    refused('an address that is no palette',
            lambda rows: rows[0].update(palette='0x08000000'))
    refused('a row the block does not have',
            lambda rows: rows[0].update(row='99'))
    refused('a colour past the end of the row',
            lambda rows: rows[0].update(c15='FFFFFF'))


def tiles(rom):
    found = spells.read_tiles(rom)
    t.check('373 tile blocks, each unpacking to the size its entries load',
            len(found) == spells.TILE_BLOCKS
            and all(len(spells._stored(rom, b, x)[0])
                    == x['pixels'] * x['bits'] // 8 for b, x in found.items()))
    t.check('pixels pack back to the same bytes',
            all(spells.pack_pixels(spells.unpack_pixels(
                spells._stored(rom, b, x)[0], x['bits'], x['pixels']),
                x['bits']) == bytes(spells._stored(rom, b, x)[0])
                for b, x in found.items()))

    def edit(block, change):
        b = RomBuilder(rom)
        rows = spells.read_picture(rom, block, found[block])
        spells.write_picture(b, block, found[block], change(rows))
        return b.result()

    def one(rows):
        rows[0][0] ^= 1
        return rows

    def noise(rows):
        top = 1 << bits
        return [[(x * 7 + y * 13 + x * y) % top for x in range(len(r))]
                for y, r in enumerate(rows)]

    kinds = {}
    for block, x in sorted(found.items()):
        kinds.setdefault((x['bits'], x['eight'], x['compressed']), block)
    good = True
    for (bits, _, _), block in kinds.items():
        want = noise(spells.read_picture(rom, block, found[block]))
        pixels = spells._unstrip(want, found[block]['pixels'])
        out = edit(block, lambda rows: spells._strip(pixels))
        again = spells.read_tiles(out)
        moved = [x for x in again.values()
                 if x['entries'] == found[block]['entries']]
        address = [a for a, x in again.items()
                   if x['entries'] == found[block]['entries']]
        good = good and len(moved) == 1 and spells.read_picture(
            out, address[0], moved[0]) == spells._strip(pixels)
    t.check('every one of the %d formats takes a new picture and reads it back'
            % len(kinds), good)

    d = copied(rom, 'tiles')
    b = RomBuilder(rom)
    t.check('an unedited tile dump changes nothing',
            spells.apply(b, d) == 0 and b.result()[:len(rom)] == rom)
    block = next(a for a, x in sorted(found.items()) if x['compressed'])
    out = edit(block, one)
    end = block + 4 + spells._stored(rom, block, found[block])[1]
    t.check('one pixel changes that block, its pointers or free space only',
            all(block <= B + o < end or ARENA <= B + o < ARENA_END
                or B + o - o % 4 in found[block]['holders']
                for o in t.diff_offsets(rom, out[:len(rom)])))


def playing(rom):
    """The values research/fire_compare.py found equal to the game's."""
    fire = players.effect(rom, FIRE)
    frames = fire.frames()
    burst = [i for i, f in enumerate(frames) if f.bg_map]
    t.check('Fire plays 46 frames, the burst on 1..41, song 222 at once',
            (len(frames), burst, fire.sounds())
            == (46, list(range(1, 42)), [(0, 222)]))
    t.check('both particle objects show, then nothing',
            any(f.objects for f in frames) and not frames[-1].objects
            and frames[-1].flash == (0, 0, 0))
    pcm = spell.song_pcm(rom, 222)
    t.check('its song mixes to sound', len(pcm) and max(map(abs, pcm)) > 0)
    lengths = {20: 198, 22: 96, 5: 90, 9: 63, 10: 63, 36: 131, 8: 110, 96: 110, 38: 197,
               313: 197, 41: 65, 63: 127, 2: 97, 3: 119, 4: 153, 6: 169, 7: 181, 102: 169, 12: 235, 13: 170, 16: 64, 17: 65, 19: 53, 33: 103, 59: 63, 64: 65,
               303: 53, 24: 46, 25: 58, 26: 90, 27: 49,
               28: 55, 29: 69, 30: 75, 31: 80, 32: 81}
    lengths.update(dict.fromkeys(range(186, 199), 34))      # Beastmaster
    lengths.update({a: 30 if a < 165 else 87 for a in range(160, 168)})   # Steal
    lengths.update(dict.fromkeys((75, 76, 77, 78, 120, 138, 142, 289), 27))  # breaks
    lengths.update({247: 66, 248: 88, 249: 122})            # potions
    lengths.update({146: 93, 147: 38, 148: 77, 149: 67, 150: 38})  # veils
    lengths.update(dict.fromkeys(range(199, 208), 123))     # morphs
    lengths.update(dict.fromkeys(range(239, 247), 437))     # Gadgeteer
    lengths.update({87: 37, 92: 37, 181: 63})               # Subdue's
    lengths.update(dict.fromkeys(range(234, 239), 94))      # status shots
    lengths.update({130: 138, 133: 138})                    # Mog Guard, Shield
    lengths.update({11: 86, 104: 86})                       # Dispel, Holy Sign
    lengths.update({81: 114, 134: 114, 112: 176, 174: 176})  # Sensor's
    lengths.update({83: 115, 175: 115})                     # Greased, Faster
    lengths.update({151: 110, 180: 138, 225: 83, 226: 103, 230: 120,
                    253: 91, 257: 96})                      # plain
    lengths.update({79: 148, 82: 80, 109: 104, 172: 154, 176: 147, 261: 124,
                    280: 154, 285: 89})                     # plain
    lengths.update(dict.fromkeys((23, 116, 136, 159, 183, 315), 272))  # Ultima
    lengths.update({152: 77, 182: 77})
    lengths.update(dict.fromkeys((124, 125, 126), 56))
    lengths.update({90: 77, 135: 126, 216: 97, 224: 145, 250: 74, 258: 102, 259: 86, 270: 54, 286: 112, 293: 111, 298: 89, 302: 59, 336: 62})
    lengths.update({74: 106, 111: 124, 132: 172, 254: 104, 255: 90, 256: 110, 304: 99})
    lengths.update({86: 63, 118: 24, 140: 85, 169: 45, 177: 64, 215: 53, 217: 75, 228: 61, 252: 172, 271: 49, 274: 38, 288: 41})
    lengths.update({108: 49, 178: 49, 282: 49})
    lengths.update({231: 89, 232: 92, 233: 118})            # the elemental shots
    lengths[62] = 290                                       # Meteor
    lengths.update({21: 294, 312: 294})                     # Giga Flare
    lengths[297] = 73                                       # Devil Gaze
    lengths.update({251: 82})                  # Elixir
    lengths.update({260: 90})                  # Cureall
    lengths.update({65: 75})                  # Toad
    lengths.update({35: 82, 42: 82, 283: 83})               # Slow, Haste, Matra
    lengths.update({273: 119, 278: 139})                    # Twister, Sandstorm
    lengths.update(dict.fromkeys((14, 334, 338), 159))      # Judge, Judge Sword
    lengths[15] = 145                                       # Break
    lengths.update({37: 29, 97: 29})                        # Expert Guard
    lengths.update({85: 153, 95: 153, 99: 82, 100: 87, 329: 89, 106: 124,
                    327: 124, 107: 125, 110: 104, 117: 125, 128: 110,
                    141: 122, 143: 139})                    # one pose, a child
    played = {a: players.effect(rom, a) for a in players.PLAYABLE}
    mix = functools.cache(      # many animations share a song: mixed once
        lambda song: len(spell.song_pcm(rom, song)))
    t.check('every written animation plays, each as many frames as the game shows',
            {a: len(s.frames()) for a, s in played.items()} == lengths)
    late = bytearray(rom)       # Nurse's last flower falls 10 frames later
    late[0x08149D12 - B] += 10
    t.check('the child after Nurse\'s flowers waits for the last of them',
            [when for when, _ in players.effect(bytes(late), 85).sounds()]
            == [when + 10 * (when > 40) for when, _ in played[85].sounds()])
    t.check('each has a song that mixes',
            all(mix(song) for s in played.values() for _, song in s.sounds()))
    ice = played[32].frames()
    t.check('Blizzaga shows its frost only inside its window objects',
            any(f.frost for f in ice) and all(
                bool(f.frost) == any(o[0] & 0xC00 == 0x800 for o in f.objects)
                for f in ice))


def keys():
    """newbattle_test's buttons to the first turn, then Action, Item, Potion
    on the actor."""
    a, down = wm.A, wm.DOWN
    out = [k for k in nb.keys() if k[0] < 18600]
    out += [(18700, down), (18800, a), (18950, down), (19000, down)]
    out += [(f, a) for f in (19080, 19300, 19550, 19800, 19880)]
    return out


def boot(rom):
    spec = {'battles': nb.SPEC['battles'][:1]}
    base = bytearray(newbattle.build(rom, spec)[0].result())
    struct.pack_into('<H', base,
                     0x0855187C - B + 0x1C * POTION_ABILITY + 0x14, FIRE)
    b = RomBuilder(rom)
    spells.apply(b, folder(rom, 'boot', turn_fire))
    turned = bytearray(base)
    colours = b.result()
    for o in t.diff_offsets(rom, colours[:len(rom)]):
        turned[o] = colours[o]

    # one builder for battle and tiles: both may take free space
    b = newbattle.build(rom, spec)[0]
    struct.pack_into('<H', b.buf,
                     0x0855187C - B + 0x1C * POTION_ABILITY + 0x14, FIRE)
    entries = spells.routine_entries(rom)
    code = spells.read_animations(rom)[FIRE - 1]['code']
    for block, x in spells.read_tiles(rom).items():
        if x['entries'] & entries[code]:
            rows = spells.read_picture(rom, block, x)
            top = (1 << x['bits']) - 1
            spells.write_picture(b, block, x, [[top - v if v else 0
                                                for v in r] for r in rows])
    drawn = b.result()

    game = wm.Game(t.RECOMP, os.path.dirname(t.work('spells', 'run', 'x')))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    before, during = 19940, 20200

    def play(item):
        name, image = item
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        return name, game.frames(name, path, sav, keys(), [before, during])

    with ThreadPoolExecutor(3) as pool:
        shot = dict(pool.map(play, (('fire', bytes(base)),
                                    ('turned', bytes(turned)),
                                    ('drawn', bytes(drawn)))))
    t.check('both runs are the same before the spell',
            shot['fire'][before] == shot['turned'][before])
    t.check('the burst is drawn in the new colours',
            shot['fire'][during] != shot['turned'][during])
    t.check('and with other tiles the burst has another shape',
            shot['fire'][before] == shot['drawn'][before]
            and shot['fire'][during] != shot['drawn'][during])


if __name__ == '__main__':
    rom = t.rom()
    static(rom)
    standing(rom)
    exported(rom)
    tiles(rom)
    playing(rom)
    if '--boot' in sys.argv:
        boot(rom)
    t.finish()
