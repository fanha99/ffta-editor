#!/usr/bin/env python3
"""Compare ffta/gfx/spells with a cast research/fire_capture.py recorded.

    python research/fire_compare.py [ANIMATION]

Writes build/fire/<id>/compare.png: the game left, ours right.  For an effect
drawn by windows the pixels inside them are compared, and the count of those
that differ is printed (a unit the effect covers may be in another pose).
"""
import gzip
import os
import pickle
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ffta.core.png import write_png                       # noqa: E402
from ffta.pic.bgr import rgb                              # noqa: E402
from ffta.gfx.screens_gba import SIZES                      # noqa: E402
from ffta.gfx.spells import effect, units                               # noqa: E402

OUT = os.path.join(ROOT, 'build', 'fire')


def seen_map(entries, scroll):
    """The map entries any pixel of which is on the screen: the game leaves
    the others blank."""
    out = list(entries)
    for i in range(1024):
        x, y = (i % 32 * 8 - scroll[0]) % 256, (i // 32 * 8 - scroll[1]) % 256
        if not ((x < 240 or x > 248) and (y < 160 or y > 248)):
            out[i] = 0x3FF
    return out


def seen_objects(objects):
    """The objects any pixel of which is on the screen: the game drops the
    others."""
    def on(o):
        w, h = SIZES[o[0] >> 14, o[1] >> 14]
        if o[0] & 0x300 == 0x300:       # a double-size box
            w, h = 2 * w, 2 * h
        x, y = o[1] & 0x1FF, o[0] & 0xFF
        return (x < 240 or x + w > 512) and (y < 160 or y + h > 256)
    return [o for o in objects if on(o)]


# where the target shows from (120, 96) in the captured battle, for routines
# that draw the caster there first: the battle's camera moves in between
TARGETS = {a: ((16, -8),) for a in range(239, 247)}


# the pose fire_capture.py patches in: (animation, its sprite set 31)
POSES = {280: 0x34}
# the same for the skills of skills.py: the caster drawn and its pose
STANCES = {a: (31, 0x34) for a in (106, 117, 128, 327, 329)}


# the unit the game casts these on stands elsewhere in the captured battle
PLACES = {100: (192, 128), 329: (192, 128)}


def cast(rom, animation, **kwargs):
    if animation in PLACES:
        kwargs['x'], kwargs['y'] = PLACES[animation]
    spell = effect(rom, animation, **kwargs)
    if animation in TARGETS:
        spell.targets = TARGETS[animation]
    if animation in STANCES:
        spell.stance = STANCES[animation]
    elif animation in POSES:
        spell.attack = (spell.attack[0], POSES[animation]) + spell.attack[2:4]
    return spell


# where the captured unit's picture and its weapon are in the object tiles
UNIT_TILES = (range(24, 40), range(296, 297), range(500, 520))


def unit_pixels(g):
    """{(x, y): colour} of the objects of the captured unit."""
    out = {}
    pal = struct.unpack_from('<512H', g['pram'])
    for n in reversed(range(128)):
        a0, a1, a2 = struct.unpack_from('<3H', g['oam'], 8 * n)
        tile = a2 & 0x3FF
        if a0 & 0x300 == 0x200 or a2 >> 10 & 3 != 2 \
                or not any(tile in r for r in UNIT_TILES):
            continue
        w, h = SIZES[a0 >> 14, a1 >> 14]
        x, y = a1 & 0x1FF, a0 & 0xFF
        x, y = x - 512 * (x >= 256), y - 256 * (y >= 192)
        for j in range(h):
            for i in range(w):
                px = w - 1 - i if a1 & 0x1000 else i
                py = h - 1 - j if a1 & 0x2000 else j
                v = g['vram'][0x10000 + 32 * (tile + py // 8 * (w // 8)
                                              + px // 8)
                              + py % 8 * 4 + px % 8 // 2] >> 4 * (px & 1) & 15
                if v and 0 <= x + i < 240 and 0 <= y + j < 160:
                    out[x + i, y + j] = pal[256 + (a2 >> 12) * 16 + v] & 0x7FFF
    return out


def units_sheet(path, pairs):
    """The units alone, the game's left and ours right: every 8th frame,
    four pairs a row, around the unit's place."""
    def crop(picture, at, y):
        left, top = at
        return b''.join(bytes(rgb(picture.get((left + x, top + y), 0x294A)))
                        for x in range(48))
    across = 4
    pairs = pairs[::8]
    blank = (bytes(3 * 48), ) * 2
    rows = []
    for n in range(0, len(pairs), across):
        for y in range(56):
            row = b''
            for k in range(across):
                if n + k < len(pairs):
                    game, ours, at = pairs[n + k]
                    row += crop(game, at, y) + crop(ours, at, y)
                else:
                    row += blank[0] + blank[1]
                row += b'\xff' * 6
            rows.append(row)
        rows.append(b'\xff' * len(rows[-1]))
    write_png(path, len(rows[0]) // 3, len(rows), rows)


def compare_units(spell, mine, frames, start, repeats=(), sheet=None):
    """Our units against the captured one's, pixel by pixel.  Before the
    pose its idle animation is at a phase of its own: any of it will do."""
    units.add(spell, mine)
    drawn = units.Units(spell)
    number = units.ATTACKER[0]()
    idle = [drawn.picture(drawn.records(number, units.STAND + drawn.facing,
                                        {}, k, True),
                          drawn.body_palette(number), spell.x, spell.y)
            for k in range(0, 48, 8)]
    wrong, seen, pairs = [], 0, []
    last = len(mine) - 1
    for t in range(len(mine) + len(repeats)):
        i = min(t - sum(at <= t for at in repeats), last)
        game = unit_pixels(frames[start + t])
        ours = {}
        for picture in mine[i].units:
            ours.update((p, c & 0x7FFF) for p, c in picture.items()
                        if 0 <= p[0] < 240 and 0 <= p[1] < 160)
        seen += 1
        pairs.append((game, ours, (spell.x - 24, spell.y - 36)))
        early = not spell.acts or i < min(spell.acts)
        if game != ours and not (early and game in idle):
            wrong.append((t, sum(game.get(p) != ours.get(p)
                                 for p in set(game) | set(ours))))
    print('units            %s' % (
        'same pixels on all %d frames' % seen if not wrong else
        'differ on %d of %d: %s' % (len(wrong), seen,
                                    ' '.join('%d:%d' % w
                                             for w in wrong[:40]))))
    if sheet:
        units_sheet(sheet, pairs)
    return wrong


def screen(data):
    return [[tuple(data[(y * 240 + x) * 3:][:3]) for x in range(240)]
            for y in range(160)]


def screen_pixels(spell, mine, frames, start, before):
    """Every pixel of every frame, ours drawn over the screen before the
    cast.  The units move, and the game darkens them on its own."""
    counts = []
    for t, f in enumerate(mine):
        game = frames[start + t]['rgb']
        ours = spell.compose(f, before)
        counts.append(sum(any(game[p + k] >> 3 != ours[p + k] >> 3
                              for k in range(3))
                          for p in range(0, len(game), 3)))
    worst = sorted(range(len(counts)), key=counts.__getitem__)[-8:]
    print('screen pixels    %d of %d differ; %d frames under 1000; worst %s'
          % (sum(counts), 38400 * len(counts),
             sum(c < 1000 for c in counts),
             ['%d:%d' % (t, counts[t]) for t in sorted(worst)]))
    return counts


def windows(animation, rom, frames, out):
    """An effect drawn by windows has no map of its own to find it by: it
    starts as the windows come on.  Their lines are not in the trace, so the
    pixels inside them are compared."""
    def io(n, at):
        return struct.unpack_from('<H', frames[n]['io'], at)[0]

    on_at = next(n for n in sorted(frames) if io(n, 0) & 0x6C00 == 0x6C00)
    # ours may have frames before the windows come on
    lead = next(t for t, f in enumerate(effect(rom, animation).frames())
                if f.windows)
    start = on_at - (lead or 1)
    palette = struct.unpack_from('<512H', frames[start - 1]['pram'])
    spell = effect(rom, animation, palette=list(palette[:256]))
    mine = spell.frames()
    bad = {}
    tiles = all(spell.vram[at:at + size]
                == frames[start + 1]['vram'][at:at + size]
                for at, size in spell.loaded)
    # the units beside the target keep moving: a pixel may be over any pose
    # seen before the cast or after it
    poses = [n for n in sorted(frames) if n in (start - 1, on_at - 1)
             or start + len(mine) + 8 <= n < start + len(mine) + 80]
    under = list({frames[n]['rgb']: screen(frames[n]['rgb'])
                  for n in poses}.values())
    step = 1
    if len(mine) > 120:             # pixels of a long one are sampled
        step, under = 5, under[:4]
    wrong, total, rows = [], 0, []
    for t, f in enumerate(mine):
        g = frames[start + t]
        oam = [struct.unpack_from('<3H', g['oam'], 8 * n) for n in range(128)]
        pal = struct.unpack_from('<256H', g['pram'])
        on = [bool(io(start + t, 0) & bit) for bit in (0x800, 0x400)]
        checks = {
            'objects': seen_objects([o for o in oam if o[0] & 0x300 != 0x200
                                     and any(a <= 0x10000 + (o[2] & 0x3FF) * 32
                                             < a + size
                                             for a, size in spell.loaded)])
            == seen_objects(f.objects),
            'palette': not t or list(pal[97:128]) == f.bg_palette[97:128],
            'BG3, BG2 on': not f.windows or on[0] and on[1] >= (len(f.windows) > 1),
            'scroll': all(len(w) < 3 or (io(start + t, 0x18),
                                        io(start + t, 0x1A)) == w[2]
                          for w in f.windows),
            'blend': not f.windows or (io(start + t, 0x50),
                                       io(start + t, 0x52)) == f.blend}
        for name, ok in checks.items():
            if not ok:
                bad.setdefault(name, []).append(t)
        inside = set().union(*(w[1] for w in f.windows))
        if t % step and t % 8 != 2:
            continue
        drawn = [spell.compose(f, b) for b in under]
        game = screen(g['rgb'])
        count = sum(all(any(game[p // 240][p % 240][k] >> 3 != d[3 * p + k] >> 3
                            for k in range(3)) for d in drawn) for p in inside)
        total += len(inside)
        if count:
            wrong.append((t, count))
        if t % 8 == 2:
            rows += [bytes(c for p in game[y] for c in p)
                     + drawn[0][720 * y:720 * y + 720] for y in range(160)]
    write_png(os.path.join(out, 'compare.png'), 480, len(rows), rows)
    print('animation %d: first frame %d, %d frames' % (animation, start,
                                                       len(mine)))
    print('tiles            %s' % ('same' if tiles else 'differ'))
    for name, at in bad.items():
        print('%-16s differs on %d: %s' % (name, len(at), at[:12]))
    if not bad:
        print('objects, palette, layers, blend   same on every frame')
    print('window pixels    %d of %d differ, on frames %s'
          % (sum(n for _, n in wrong), total, ['%d:%d' % w for w in wrong]))
    return 0 if tiles and not bad else 1


def main(argv):
    animation = int(argv[0]) if argv else 24
    out = os.path.join(OUT, str(animation))
    with gzip.open(os.path.join(out, 'trace.pkl.gz')) as f:
        trace = pickle.load(f)
    rom, frames = trace['image'], trace['frames']

    def registers(n):
        return struct.unpack_from('<H', frames[n]['io'], 0)[0]

    def bg_map(n, layer=2):
        control = struct.unpack_from('<H', frames[n]['io'], 8 + 2 * layer)[0]
        return list(struct.unpack_from('<1024H', frames[n]['vram'],
                                       (control >> 8 & 31) * 0x800))

    # frame 0 of the player is the one before the first cell of the burst
    player = cast(rom, animation)
    probe = player.frames()
    if any(f.windows for f in probe):
        return windows(animation, rom, frames, out)
    def particles_of(n):
        out = [struct.unpack_from('<3H', frames[n]['oam'], 8 * k)
               for k in range(128)]
        return seen_objects([o for o in out if o[0] & 0x300 != 0x200 and any(
            a <= 0x10000 + (o[2] & 0x3FF) * 32 < a + size
            for a, size in player.loaded)])

    # the first cell that shows something, or with no burst the first object
    burst = any(f.bg_map and f.layer == 2 for f in probe)
    player_affine = any(f.affine for f in probe)
    backed = any(f.bg3 for f in probe)
    first = next(t for t, f in enumerate(probe)
                 if (f.bg_map and set(f.bg_map) != {0x3FF} if burst
                     else seen_objects(f.objects)))
    # the map alone can be there before its tiles or its place are
    start = next(n for n in sorted(frames)
                 if not burst and particles_of(n)
                 == seen_objects(probe[first].objects)
                 and all(player.vram[at:at + size]
                         == frames[n]['vram'][at:at + size]
                         for at, size in player.loaded)
                 or burst and registers(n) & 0x400
                 and struct.unpack_from('<HH', frames[n]['io'], 0x18)
                 == probe[first].scroll
                 and all(player.vram[at:at + size]
                         == frames[n]['vram'][at:at + size]
                         for at, size in player.loaded)
                 and seen_map(bg_map(n), probe[first].scroll)
                 == seen_map(probe[first].bg_map, probe[first].scroll)) - first
    palette = struct.unpack_from('<512H', frames[start - 1]['pram'])
    spell = cast(rom, animation, palette=list(palette[:256]))
    mine = spell.frames()
    bad = {}

    def check(name, t, ok):
        bad.setdefault(name, [])
        if not ok:
            bad[name].append(t)

    def ours(o):
        """Whether an OAM entry draws with tiles the effect loaded."""
        at = 0x10000 + (o[2] & 0x3FF) * 32
        return any(a <= at < a + size for a, size in spell.loaded)

    rows_used = {o[2] >> 12 for f in mine for o in f.objects}

    def differs(t, i):
        """What the game's frame t does not share with our frame i."""
        f, g, cnt = mine[i], frames[start + t], registers(start + t)
        out = []
        if f.bg_map:                # in the burst's screen block, BG2 or BG3
            if not cnt & 0x100 << f.layer:
                out.append('BG%d on' % f.layer)
            if seen_map(bg_map(start + t, f.layer), f.scroll) != seen_map(f.bg_map,
                                                                 f.scroll):
                out.append('BG2 map')
            # swayed lines: the register is left with the first line's
            sway = f.wave[0] if f.wave else 0
            if struct.unpack_from('<HH', g['io'], 0x10 + 4 * f.layer) != (
                    f.scroll[0] + sway & 511, f.scroll[1]):
                out.append('BG2 scroll')
            if struct.unpack_from('<HH', g['io'], 0x50) != f.blend:
                out.append('blend')
        elif (burst and i and cnt & 0x400
                and set(bg_map(start + t)) != {0x3FF}
                # in colours that are all black it adds nothing
                and any(struct.unpack_from('<15H', g['pram'], 2 * 97))):
            out.append('BG2 off')
        if f.affine:                # a rotated BG2: mode 1, its registers
            control = struct.unpack_from('<H', g['io'], 0x0C)[0]
            at = (control >> 8 & 31) * 0x800
            if cnt & 0x407 != 0x401:
                out.append('BG2 on')
            elif list(g['vram'][at:at + 1024]) != [e & 0xFF
                                                   for e in f.affine[0]]:
                out.append('BG2 map')
            if struct.unpack_from('<4h2i', g['io'], 0x20) != f.affine[1]:
                out.append('BG2 affine')
            if struct.unpack_from('<HH', g['io'], 0x50) != f.blend:
                out.append('blend')
            if any(g['vram'][0xC000 + 64 * n:0xC040 + 64 * n]
                   != spell.vram[0xC000 + 64 * n:0xC040 + 64 * n]
                   for n in {e & 0xFF for e in f.affine[0]}):
                out.append('BG2 tiles')
        elif player_affine and i and cnt & 0x407 == 0x401:
            out.append('BG2 off')
        if f.frost and (cnt & 0x8800 != 0x8800 or list(struct.unpack_from(
                '<1024H', g['vram'], 0x5000)) != f.frost):
            out.append('BG3 window')
        if f.frost and not f.bg_map:
            if struct.unpack_from('<HH', g['io'], 0x1C) != f.scroll:
                out.append('BG3 scroll')
            if struct.unpack_from('<HH', g['io'], 0x50) != f.blend:
                out.append('blend')
        pal = struct.unpack_from('<512H', g['pram'])
        if f.bg3:                   # a BG3 under the BG2
            entries, scroll = f.bg3[:2]
            if not cnt & 0x800:
                out.append('BG3 on')
            elif seen_map(bg_map(start + t, 3), scroll) \
                    != seen_map(entries, scroll):
                out.append('BG3 map')
            if struct.unpack_from('<HH', g['io'], 0x1C) != scroll:
                out.append('BG3 scroll')
            if struct.unpack_from('<HH', g['io'], 0x50) != f.blend:
                out.append('blend')
            if list(pal[97:128]) != f.bg_palette[97:128]:
                out.append('BG3 colours')
        elif backed and i and cnt & 0x800:
            out.append('BG3 off')
        if backed and i:
            if f.bg_map and list(struct.unpack_from(
                    '<15H', g['pram'], 2 * 113)) != f.bg_palette[113:128]:
                out.append('BG2 colours')
        oam = [struct.unpack_from('<3H', g['oam'], 8 * n) for n in range(128)]
        if seen_objects([o for o in oam if o[0] & 0x300 != 0x200
                         and ours(o)]) != seen_objects(f.objects):
            out.append('particles')
        if (any(o[0] & 0x100 for o in seen_objects(f.objects))
                and struct.unpack_from('<h6xh6xh6xh', g['oam'], 6) != f.matrix):
            out.append('matrix')
        if i:
            if list(pal[1:96]) != f.bg_palette[1:96]:
                out.append('flash colours')
            if list(pal[97:112]) != f.bg_palette[97:112]:
                out.append('burst colours')
            if any(pal[256 + r * 16 + c] != f.obj_palette[r * 16 + c]
                   for r in rows_used for c in (1, 2, 3)):
                out.append('object colours')
        return out

    # The game falls a frame behind when it has much to load.  Find which of
    # our frames each of its frames shows: the next one, or else the same one
    # again, keeping the fewest repeats.
    # A repeat before the first cell that shows moves the start back.
    found = start
    for start in (found, found - 1, found - 2):
        reach = {0: (0, [])} if not differs(0, 0) else {}
        t = 0
        while (reach and max(reach) < len(mine) - 1
               and t < len(mine) + 20):
            t += 1
            after = {}
            for i, (late, at) in reach.items():
                for j, more in ((i + 1, 0), (i, 1)):
                    if j < len(mine) and not differs(t, j):
                        new = late + more, at + [t] * more
                        if j not in after or new[0] < after[j][0]:
                            after[j] = new
            reach = after
        if reach:
            break
    else:
        start = found
    for at, size in spell.loaded:
        check('tiles', 0, spell.vram[at:at + size]
              == frames[start + 1]['vram'][at:at + size])
    print('animation %d: first frame %d, %d frames' % (animation, start,
                                                       len(mine)))
    print('tiles            %s' % ('same' if not bad['tiles'] else 'differ'))
    reach = reach if len(mine) - 1 in reach else {}
    if reach:
        late, at = reach[len(mine) - 1]
        print('every frame      same' + (
            ', the game showing %d of ours twice, at %s' % (late, at)
            if late else ''))
    else:
        # say what differs without any repeat
        for t in range(len(mine)):
            for name in differs(t, t):
                bad.setdefault(name, []).append(t)
        for name, at in bad.items():
            if name != 'tiles':
                print('%-16s differs on %d: %s' % (name, len(at), at[:12]))

    wrong = compare_units(spell, mine, frames, start,
                          reach[len(mine) - 1][1] if reach else (),
                          os.path.join(out, 'units.png'))
    # the game's screen beside ours drawn over the screen before the cast
    before = screen(frames[start - 1]['rgb'])
    rows = []
    for t in range(2, len(mine) - 4, 4 if len(mine) < 60 else 8):
        a = screen(frames[start + t]['rgb'])
        b = spell.compose(mine[t], before)
        rows += [bytes(c for p in a[y] for c in p) + b[720 * y:720 * y + 720]
                 for y in range(160)]
    write_png(os.path.join(out, 'compare.png'), 480, len(rows), rows)
    if backed:                  # windows the trace has no lines of
        screen_pixels(spell, mine, frames, start, before)
    return 0 if reach and not wrong and not any(bad.values()) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
