"""What the spell animation routines share: loading their graphics, drawing
their frames and playing their songs.  Each routine is a file of ffta/gfx/spells.

    python -m ffta.gfx.spells play <rom> <outdir> [--animation 24]
                                   [--background shot.png] [--at 120,96] [--play]

Writes <outdir>/sheet.png (every third frame) and <outdir>/sound.wav;
--play shows it in a window with sound (Windows).  The frames are what the
animation routine draws: BG2 burst, particle objects, palette changes and its
sound.  The casting, darkening, hit reaction and damage number belong to the
battle and are not drawn.  Format: docs/formats/battle-engine.md.
"""
import array
import math
import os
import struct
import sys
import wave

from ffta.core.build import B
from ffta.core.png import write_png
from ffta.field.picmap import read_png
from ffta.gfx.screens_gba import SIZES, flip, obj_image, rgb, tile
from ffta.gfx.sprites import SPRITE_INDEX_PTR
from ffta.gfx.spells import effect, numbers
from ffta.gfx.spells.assets import _stored, read_tiles, unpack_pixels
from ffta.sound import audio, tracks

BLANK = 0x3FF
FPS = 59.7275
_RGB = []           # 15-bit colour -> three bytes, filled when first drawn


# the unit whose pose a routine waits on: sprite set 31 (a Viera archer),
# action 7 with a bow (animation 0x6C), facing 1 (0x0809836C)
# the captured caster: its sprite set and pose
ATTACKER = (numbers.Own('attacker.set', 31, 'sprite set of the caster drawn'),
            numbers.Own('attacker.pose', 0x6C + 1, 'the pose it strikes'))
SWING = numbers.Own('attacker.swing', 127, 'song of that pose (0x080DDE1C)',
                    most=999)


def _at(rom, fmt, address):
    return struct.unpack_from(fmt, rom, address - B)


def _ramp(start, target, duration):
    """The game's integer ramp: the value after each of `duration` frames."""
    error, value, out = duration >> 1, start, []
    step = 1 if target > start else -1
    for _ in range(duration):
        error -= abs(target - start)
        while error < 0:
            value += step
            error += duration
        out.append(value)
    return out


def _f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def bg_affine(texture, screen, scale, angle):
    """(pa, pb, pc, pd, x, y) of BgAffineSet: the point `texture` of the
    picture shown at `screen`, `scale` 256 for once, `angle` 65536 a turn.
    As mGBA computes it, in single precision; the GBA's own BIOS takes a
    table and may differ by one in the last place."""
    theta = _f32((angle >> 8 & 255) / 128.0 * math.pi)
    cos, sin = _f32(math.cos(theta)), _f32(math.sin(theta))
    sx, sy = scale[0] / 256.0, scale[1] / 256.0
    a, b = _f32(cos * sx), _f32(sin * -sx)
    c, d = _f32(sin * sy), _f32(cos * sy)
    x = _f32(texture[0] - _f32(_f32(a * screen[0]) + _f32(b * screen[1])))
    y = _f32(texture[1] - _f32(_f32(c * screen[0]) + _f32(d * screen[1])))
    return tuple(int(v * 256) for v in (a, b, c, d, x, y))


def _channels(colour):
    return [colour & 31, colour >> 5 & 31, colour >> 10 & 31]


def _grey(colour):
    """A colour as the game greys it."""
    r, g, b = _channels(colour)
    return _colour([(30 * r + 59 * g + 11 * b) // 100] * 3)


def _colour(channels):
    r, g, b = (min(31, max(0, c)) for c in channels)
    return r | g << 5 | b << 10


class Frame:
    """One frame of what the routine shows."""

    def __init__(self):
        self.bg_map = None          # 32x32 map of the burst, None when off
        self.layer = 2              # the background that shows it
        self.scroll = (0, 0)        # its hofs, vofs
        self.blend = (0, 0)         # BLDCNT, BLDALPHA
        self.objects = []           # (attr0, attr1, attr2) in OAM order
        self.matrix = (256, 0, 0, 256)  # pa, pb, pc, pd of the scaled ones
        self.stretch = 1            # screen lines of each line of the burst
        self.bg_palette = []        # 256 colours
        self.obj_palette = []
        self.flash = (0, 0, 0)      # offset the background palette has
        self.sounds = []            # song ids started on this frame
        self.frost = None           # 32x32 map of BG3, shown where a window
                                    # object is (attr0 mode 2)
        self.windows = []           # (32x32 map, {screen pixel}) of a
                                    # background cut out by a window's lines,
                                    # its (hofs, vofs) third if it scrolls
        self.bright = 0             # BLDY: sixteenths towards white, all
        self.wave = None            # 160 pixels added to bg_map's hofs, a line
        self.affine = None          # (32x32 map of 256-colour tiles, (pa, pb,
                                    # pc, pd, x, y)) of a rotated or scaled BG2
        self.units = []             # pictures {(x, y): colour} of the units,
                                    # back to front (spells/units.py)
        self.tint = (0, 0, 0)       # offset a script gives the units' colours
        self.bg3 = None             # (32x32 map, scroll, {screen pixel} or
                                    # None for all, solid) of a BG3 under
                                    # bg_map's BG2; solid: not blended itself
        self.clip = None            # {screen pixel} a window leaves bg_map


class Spell:
    """An animation at target position (x, y) of the screen.

    A routine gives `load()` (graphics into vram and palettes), `frames()`,
    `sounds()`."""

    def __init__(self, rom, x=120, y=96, palette=None):
        for name in dir(type(self)):            # the routine's numbers
            value = getattr(type(self), name)
            if numbers.has(value):
                setattr(self, name, numbers.read(rom, value))
        self.rom, self.x, self.y = rom, x, y
        self.vram = bytearray(0x18000)
        self.loaded = []            # (VRAM offset, bytes) of the tiles
        self.screens = {}           # VRAM offset: source of a kind 4 map
        self.bg_base = list(palette or [0] * 256)
        self.obj_base = [0] * 256
        self._under = (None, None)      # the background last drawn on
        self._pixels = (None, {})       # tiles: {map: its pixels}
        self.acts = {}              # frame from which: the attacker's pose
        self.hits = {}              # a child's frame: its target's reaction
        self.flashes = {}           # frame: effect id of the attacker's flash
        self.load()

    def colour_rows(self, block):
        rows, cols = _at(self.rom, '<2B', block)
        return [_at(self.rom, '<%dH' % cols, block + 2 + 2 * cols * r)
                for r in range(rows)]

    def load_palette(self, block, palette, at):
        line = self.colour_rows(block)[0]
        palette[at:at + len(line)] = line

    def load_sequence(self, entry, count):
        """The first `count` entries of a loader sequence: palettes, tiles."""
        tiles = read_tiles(self.rom)
        for i in range(count):
            kind, _, size, source, dest = _at(self.rom, '<BBHII',
                                              entry + 12 * i)
            if kind == 2:
                n, records = _at(self.rom, '<B3xI', source)
                for k in range(n):
                    block, row, bank, first, rows = _at(self.rom, '<I4B',
                                                        records + 8 * k)
                    pal = self.obj_base if bank else self.bg_base
                    for j, line in enumerate(self.colour_rows(block)
                                             [first:first + rows]):
                        at = (row + j) * 16 + 1
                        pal[at:at + len(line)] = line
            elif kind == 3:
                block, value = _at(self.rom, '<II', source)
                t = tiles[block]
                pixels = unpack_pixels(_stored(self.rom, block, t)[0],
                                       t['bits'], t['pixels'])
                add = value & 0xFF  # 1-bit blocks name the colour they draw;
                if t['bits'] == 1:      # deeper ones are copied as are;
                    pixels = [p and add and p + add - 1     # colour 0: none
                              for p in pixels]
                if t['eight']:  # a byte each, in a row of the palette
                    row = value >> 4 & 0xF0
                    data = bytes(p and p | row for p in pixels)
                else:
                    data = bytes(a | b << 4 for a, b in
                                 zip(pixels[::2], pixels[1::2]))
                self.vram[dest - 0x06000000:dest - 0x06000000 + size] = data
                self.loaded.append((dest - 0x06000000, size))
            elif kind in (4, 5):    # a map, made when it is asked for
                                    # (5: of a rotated background)
                self.screens[dest - 0x06000000] = source

    # ------------------------------------------------------------ the parts

    def anim_steps(self, number, animation, layer=0):
        """[(frames, command, value, record)] of an animation of a sprite set,
        or of a layer over it; [] for a layer it has not."""
        index = _at(self.rom, '<I', SPRITE_INDEX_PTR)[0]
        actions = _at(self.rom, '<I', index + 4 * number)[0]
        # two records a set of four facings: the front's and the back's
        # (0x08021004)
        record = (animation >> 2) * 2 + (animation & 3 in (1, 2))
        anim = _at(self.rom, '<I', actions + 12 * record + 4 * layer)[0]
        if layer and not B <= anim < B + len(self.rom):
            return []
        out = []
        for i in range(_at(self.rom, '<H', anim)[0]):
            at = anim + 4 + 0x14 * i
            out.append(_at(self.rom, '<3B', at + 8) + (at,))
        return out

    def pose(self, holds, unit=None):
        """({event: frame}, frames) of an animation of a unit, `unit` its
        (sprite set, animation), from its first frame: where each event is
        shown and where it ends.  It stays `holds[event]` frames longer at an
        event.

        The player has no attacker: it takes the captured battle's."""
        number, animation = unit or (ATTACKER[0](), ATTACKER[1]())
        t, events = 0, {}
        for duration, command, value, _ in self.anim_steps(number, animation):
            if command == 8:        # an event frame
                events[value] = t
                t += holds.get(value, 0)
            t += duration
        self.last_step = duration       # how long its last step stays
        return events, t

    def struck(self, since, start, unit, holds, weapon=False):
        """From frame `since` the attacker shows the animation `unit`, (sprite
        set, animation), that began on frame `start`; `weapon`: it swings."""
        self.acts[since] = (start, unit[0], unit[1], dict(holds), weapon)

    def flashed(self, at, effect):
        """The routine flashes its attacker from frame `at` (0x080DBB14)."""
        self.flashes[at] = effect

    def reacted(self, at, script, delay, began=None):
        """A child, begun on frame `began`, on frame `at` starts its target's
        reaction (0x080DCFE4) with that script, `delay` frames later."""
        self.hits[at] = (script, delay, at if began is None else began)

    def holds(self, entries):
        """{event: frames} of the two {u8 type, event, repeat, delay} a
        routine gives the attacker's pose (0x080DDF68): it stays `delay` frames
        at an event of a type other than 0."""
        out = {}
        for i in range(2):
            kind, event, _, delay = _at(self.rom, '<4B', entries + 4 * i)
            if kind:
                out[event] = delay
        return out

    def map_cell(self, model, k, base, row):
        """(32x32 map entries, anchor x, anchor y) of cell k of a BG model;
        0x40 in k mirrors the cell left to right, 0x80 top to bottom."""
        hflip, vflip, k = k & 0x40, k & 0x80, k & 0x3F
        at = model + 4 + _at(self.rom, '<H', model + 4 + 2 * k)[0]
        wide, high, ax, ay = _at(self.rom, '<4B', at)
        values = self._runs(at + 4, wide * high)
        entries = [BLANK] * 1024
        for i, value in enumerate(values):
            if value != BLANK:
                r, c = i // wide, i % wide
                if hflip:
                    c = wide - 1 - c
                if vflip:
                    r = high - 1 - r
                entries[r * 32 + c] = ((value + base + (row << 12)) & 0xFFFF) ^ (
                    (0x400 if hflip else 0) | (0x800 if vflip else 0))
        ax = wide * 8 - ax if hflip else ax
        ay = high * 8 - ay if vflip else ay
        return entries, ax, ay

    def _runs(self, at, count):
        """`count` map values, run length coded."""
        values = []
        while len(values) < count:
            word = _at(self.rom, '<H', at)[0]
            n, at = word & 0x3FFF, at + 2
            if word & 0xC000:
                first = _at(self.rom, '<H', at)[0]
                at += 2
                values += [first + (i if word & 0x8000 else 0)
                           for i in range(n)]
            else:
                values += _at(self.rom, '<%dH' % n, at)
                at += 2 * n
        return values[:count]

    def screen_map(self, offset):
        """The 32x32 map a kind 4 entry makes at VRAM `offset`: a box of
        tiles, repeated across (mode 2), down (3), both (4), or mirrored to
        the right (5), below (6) or both (7)."""
        data, base, row = _at(self.rom, '<IHB', self.screens[offset])
        wide, high, _, _, mode, flags = _at(self.rom, '<6B', data)
        if not 1 <= mode <= 7 or not flags & 2:
            raise NotImplementedError('map mode %d, flags %d' % (mode, flags))
        values = self._runs(data + 6, wide * high)
        entries = [BLANK] * 1024

        def put(x, y, hflip=False, vflip=False):
            for i, value in enumerate(values):
                c, r = i % wide, i // wide
                c = x + (wide - 1 - c if hflip else c)
                r = y + (high - 1 - r if vflip else r)
                if c < 32 and r < 32:       # a blank keeps the flip bits
                    entry = BLANK if value == BLANK else \
                        (value + base + (row << 12)) & 0xFFFF
                    entries[r * 32 + c] = entry ^ (
                        (0x400 if hflip else 0) | (0x800 if vflip else 0))

        if mode >= 5:
            for vflip in (False, True) if mode != 5 else (False,):
                for hflip in (False, True) if mode != 6 else (False,):
                    put(wide * hflip, high * vflip, hflip, vflip)
        else:
            for y in range(0, 32 if mode in (3, 4) else 1, high):
                for x in range(0, 32 if mode in (2, 4) else 1, wide):
                    put(x, y)
        return entries

    def affine_screen(self, offset):
        """The 32x32 map of bytes a kind 5 entry makes at VRAM `offset` for
        a rotated background: one box of tiles, 255 blank."""
        data, base, _ = _at(self.rom, '<IHB', self.screens[offset])
        wide, high, _, _, mode, flags = _at(self.rom, '<6B', data)
        if mode != 1 or not flags & 2:
            raise NotImplementedError('map mode %d, flags %d' % (mode, flags))
        values = self._byte_runs(data + 6, wide * high)
        entries = [255] * 1024
        for i, value in enumerate(values):
            entries[i // wide * 32 + i % wide] = \
                value if value == 255 else (value + base) & 255
        return entries

    def _byte_runs(self, at, count):
        """`count` map bytes, run length coded (0x080D66F0): as _runs, each
        value a byte, padded to an even address."""
        values = []
        while len(values) < count:
            word = _at(self.rom, '<H', at)[0]
            n, at = word & 0x3FFF, at + 2
            if word & 0xC000:
                first = _at(self.rom, '<B', at)[0]
                at += 2
                values += [first + (i if word & 0x8000 else 0) & 255
                           for i in range(n)]
            else:
                values += _at(self.rom, '<%dB' % n, at)
                at += n + (n & 1)
        return values[:count]

    def model_steps(self, model):
        """[(cell, frames)] of a BG model, as a map sprite runs through."""
        return self.steps(model + _at(self.rom, '<H', model + 2)[0])

    def object_steps(self, resource, index):
        """[(cell, frames)] of sequence `index` of a sprite object."""
        flags, rel = _at(self.rom, '<HH', resource)
        return self.steps(resource + rel, index)

    def steps(self, table, index=None):
        """[(cell, frames)] at `table`, or of its sequence `index`."""
        at = table if index is None else \
            table + _at(self.rom, '<H', table + 2 * index)[0]
        count = _at(self.rom, '<H', at)[0]
        return [_at(self.rom, '<2B', at + 2 + 2 * i) for i in range(count)]

    def object_cell(self, resource, k):
        """[(attr0, attr1, tile, x, y)] of cell k, x and y from the object."""
        data = resource + 4
        at = data + _at(self.rom, '<H', data + 2 * k)[0]
        pieces = []
        for i in range(_at(self.rom, '<H', at)[0]):
            a0, a1, n = _at(self.rom, '<3H', at + 2 + 6 * i)
            pieces.append((a0, a1, n, (a1 & 0x1FF) - 512 * (a1 >> 8 & 1),
                           (a0 & 0xFF) - 256 * (a0 >> 7 & 1)))
        return pieces

    def object_entry(self, address):
        """A particle object of a routine's table, 24 bytes."""
        (resource, index, _, x, y, _, base, palette, _, mode, priority, _,
         start) = _at(self.rom, '<IHHhhHHBBHBBH', address)
        flags, rel = _at(self.rom, '<HH', resource)
        if flags != 0x000C:
            raise NotImplementedError('object resource flags %X' % flags)
        return dict(resource=resource, x=x, y=y, base=base, palette=palette,
                    priority=priority, start=start,
                    window=bool(mode & 0x8000),     # a mask, not drawn
                    mirror=bool(mode & 0x20),
                    steps=self.steps(resource + rel, index))

    def objects(self, entries, at=None, begin=1):
        """{frame: [(attr0, attr1, attr2)]} of the particle objects, `at` a
        point of the screen (the target) from frame `begin` on."""
        ox, oy = at or (self.x, self.y)
        out = {}
        for e in sorted(entries, key=lambda e: e['start']):  # OAM order
            t, steps = begin + e['start'], e['steps']
            last, n = steps[-1]             # it is taken down a frame later
            for cell, frames in steps[:-1] + [(last, n + 1)]:
                mode = 0x800 if e['window'] else 0
                cells = self.object_cell(e['resource'], cell)
                if e.get('mirror'):     # left to right, about the object
                    cells = [(a0, a1 ^ 0x1000, n,
                              -px - SIZES[a0 >> 14, a1 >> 14][0], py)
                             for a0, a1, n, px, py in cells]
                pieces = [((a0 & 0xFF00) | mode | (oy + e['y'] + py) & 0xFF,
                           (a1 & 0xFE00) | (ox + e['x'] + px) & 0x1FF,
                           # added: a cell may carry palette bits of its own
                           (e['base'] + n + (e['priority'] << 10)
                            + (e['palette'] << 12)) & 0xFFFF)
                          for a0, a1, n, px, py in cells]
                for _ in range(frames):
                    out.setdefault(t, []).extend(pieces)
                    t += 1
        return out

    def _commands(self, script):
        start, flags, count, n, delay = _at(self.rom, '<4BH', script)
        return start + (256 if flags & 2 else 0), count, delay, [
            _at(self.rom, '<BBHH', script + 6 + 6 * i) for i in range(n)]

    def script_length(self, address, delay=None):
        """Frames a palette script takes, `delay` in place of its own."""
        _, _, own, commands = self._commands(address)
        return 1 + (own if delay is None else delay) + sum(
            length * (_at(self.rom, '<B', address + offset)[0]
                      if op in (10, 11) else 1)
            for op, _, length, offset in commands)

    def scripts(self, parts, until=0):
        """{frame: [(first colour, [colours], flash or None)]} of the palette
        scripts, each (address, delay or None for its own), and a third the
        first colour in place of the script's (0x080D47C8).  Colours from 256
        on are the objects'.  A rotation of
        colours starts again until frame `until`."""
        out, pal = {}, list(self.bg_base) + list(self.obj_base)
        for script, given, *moved in parts:
            first, count, delay, commands = self._commands(script)
            if moved:
                first = moved[0]
            if given is not None:
                delay = given
            t, saved = 1 + delay, None
            colours = pal[first:first + count]     # as the script leaves them
            for op, timed, length, offset in commands:
                if timed or op not in (10, 11, 12, 13):
                    saved = None            # 0x080D4444
                if op == 13 and not timed:
                    t += length
                elif op == 12 and not timed:
                    t += length
                    saved = saved or colours    # adds do not pile up
                    add = _at(self.rom, '<3h', script + offset)
                    colours = [_colour(map(sum, zip(_channels(c), add)))
                               for c in saved]
                    out.setdefault(t, []).append((first, colours, add))
                elif op in (0, 1, 7) and timed:  # each colour to its own,
                    if op == 0:                 # to its grey, or to a mix
                        ends = _at(self.rom, '<%dH' % count, script + offset)
                    elif op == 1:
                        ends = [_grey(c) for c in colours]
                    else:                       # 0x08147830, in sixteenths
                        other, much, own = _at(self.rom, '<H2B',
                                               script + offset)
                        ends = [_colour([a * own // 16 + b * much // 16
                                         for a, b in zip(_channels(c),
                                                         _channels(other))])
                                for c in colours]
                    ramps = [[_ramp(a, b, length) for a, b in
                              zip(_channels(c), _channels(d))]
                             for c, d in zip(colours, ends)]
                    for k in range(length):
                        out.setdefault(t + 1 + k, []).append((first, [
                            _colour([r[k] for r in three])
                            for three in ramps], None))
                    colours = list(ends)
                    t += length
                elif op == 0:                   # each colour, after a wait
                    colours = list(_at(self.rom, '<%dH' % count,
                                       script + offset))
                    t += length
                    out.setdefault(t, []).append((first, colours, None))
                elif op == 4 and not timed:     # one colour, at once
                    colour = _at(self.rom, '<H', script + offset)[0]
                    colours = [colour] * len(colours)
                    out.setdefault(t, []).append((first, colours, None))
                    t += length
                elif op == 4:
                    colour = _at(self.rom, '<H', script + offset)[0]
                    target = _channels(colour)
                    ramps = [[_ramp(a, b, length) for a, b in
                              zip(_channels(c), target)] for c in colours]
                    for k in range(length):
                        out.setdefault(t + 1 + k, []).append((first, [
                            _colour([r[k] for r in three])
                            for three in ramps], None))
                    colours = [colour] * len(colours)
                    t += length     # a next ramp is set up as this ends
                elif op == 10:                  # rotate, a step each `length`
                    turns, up = _at(self.rom, '<2B', script + offset)
                    end = until or t + turns * length
                    while t + length <= end:
                        t += length
                        colours = (colours[-1:] + colours[:-1] if up
                                   else colours[1:] + colours[:1])
                        out.setdefault(t, []).append((first, colours, None))
                elif op == 11:                  # as 10, new colours coming in
                    n, up = _at(self.rom, '<2B', script + offset)
                    for new in _at(self.rom, '<%dH' % n, script + offset + 2):
                        t += length
                        colours = ([new] + colours[:-1] if up
                                   else colours[1:] + [new])
                        out.setdefault(t, []).append((first, colours, None))
                else:
                    raise NotImplementedError('palette operation %d' % op)
        return out

    def song_events(self, address):
        """[(frame, song id)] of a sound definition of one event."""
        tick, _, _, command, _ = _at(self.rom, '<H2B2H', address)
        return [(tick, command)]

    def blend_values(self, address):
        """(BLDCNT, [BLDALPHA before and after each frame]) of a sequence of
        steps, each moving the weights to new values over its frames."""
        control, eva, evb, count = _at(self.rom, '<H2BH', address)
        values = [eva | evb << 8]
        for i in range(count):
            duration, a, b = _at(self.rom, '<H2B', address + 6 + 4 * i)
            if duration == 0xFFFF:  # sets the weights at once
                eva, evb = a, b
                values[-1] = a | b << 8
                continue
            ramps = [_ramp(x, y, duration) if x != y else [x] * duration
                     for x, y in ((eva, a), (evb, b))]
            values += [x | y << 8 for x, y in zip(*ramps)]
            eva, evb = a, b
        return control, values

    # ------------------------------------------------------------ drawing

    def _background(self, background):
        if self._under[0] is not background or self._under[1] is None:
            self._under = background, [
                _colour([c >> 3 for c in
                         (background and background[y][x]) or (0, 0, 0)])
                for y in range(160) for x in range(240)]
        return self._under[1]

    def compose(self, frame, background=None):
        """The frame over a screen picture, as 240x160 RGB bytes.  Given the
        map's palette, a pixel of one of its colours takes that colour's
        change; else the flash is added to every pixel."""
        under = self._background(background)
        if any(self.bg_base[1:96]):
            table = dict(zip(self.bg_base[1:96], frame.bg_palette[1:96]))
            screen = [table.get(c, c) for c in under]
        else:
            table = {c: _colour([a + b for a, b in
                                 zip(_channels(c), frame.flash)])
                     for c in set(under)}
            screen = [table[c] for c in under]
        mask = set()
        order = list(reversed(frame.objects))
        split = 0
        if frame.units:             # their priority is 2: over those of 3
            order.sort(key=lambda o: o[2] >> 10 & 3 != 3)
            split = sum(o[2] >> 10 & 3 == 3 for o in order)
        for i, (a0, a1, a2) in enumerate(order + [(None, 0, 0)]):
            if i == split:
                for picture in frame.units:
                    for (x, y), colour in picture.items():
                        if 0 <= x < 240 and 0 <= y < 160:
                            screen[y * 240 + x] = colour
            if a0 is None:
                break
            x0, y0 = a1 & 0x1FF, a0 & 0xFF
            x0, y0 = x0 - 512 * (x0 >= 256), y0 - 256 * (y0 >= 160)
            for x, y, p in self._object_pixels(a0, a1, a2 & 0x3FF, x0, y0,
                                               frame.matrix):
                if 0 <= x < 240 and 0 <= y < 160:
                    if a0 & 0xC00 == 0x800:
                        mask.add(y * 240 + x)
                    else:
                        screen[y * 240 + x] = \
                            frame.obj_palette[(a2 >> 12) * 16 + p]
        # BG3 inside the window, then BG2.  Only the top two layers blend: a
        # BG2 pixel over BG3 takes BG3's own colour, not its blended one.
        layers, under_bg2 = [], {}
        if frame.frost and mask:
            layers.append((frame.frost, (0, 0), mask, 1))
        layers += [(w[0], w[2] if len(w) > 2 else (0, 0), w[1], 1)
                   for w in frame.windows]
        if frame.bg3:
            entries, scroll, inside, _ = frame.bg3
            layers.append((entries, scroll, inside or range(240 * 160), 1))
        if frame.bg_map:
            layers.append((frame.bg_map, frame.scroll, frame.clip,
                           frame.stretch))
        if frame.affine:
            layers.append((None, (0, 0), None, 1))
        eva, evb = frame.blend[1] & 31, frame.blend[1] >> 8 & 31
        mixed = {}
        for entries, (hofs, vofs), inside, tall in layers:
            solid = bool(frame.bg3 and frame.bg3[3]) \
                and entries is frame.bg3[0]
            wave = frame.wave if entries is frame.bg_map else None
            if entries is None:
                pixels = self._affine_pixels(*frame.affine)
            else:
                pixels = self._cached_pixels(entries)
            # plain loops: this is run for every pixel of every layer
            lines = range(tall)
            for x, y, colour in pixels:
                for line in lines:
                    row = (y - vofs) % 256 * tall + line
                    if row >= 160:
                        continue
                    column = (x - hofs - (wave[row] if wave else 0)) % 256
                    if column >= 240:
                        continue
                    at = row * 240 + column
                    if inside is not None and at not in inside:
                        continue
                    if solid:
                        screen[at] = under_bg2[at] = frame.bg_palette[colour]
                        continue
                    below = under_bg2.get(at, screen[at]) if under_bg2 \
                        else screen[at]
                    key = colour << 16 | below
                    out = mixed.get(key)
                    if out is None:
                        top = _channels(frame.bg_palette[colour])
                        out = mixed[key] = _colour(
                            [(a * eva + b * evb) >> 4 for a, b in
                             zip(top, _channels(below))])
                    screen[at] = out
                    if inside is not None and entries is not frame.bg_map:
                        under_bg2[at] = frame.bg_palette[colour]
        if frame.bright:
            white = {c: _colour([v + ((31 - v) * frame.bright >> 4)
                                 for v in _channels(c)]) for c in set(screen)}
            screen = [white[c] for c in screen]
        if not _RGB:
            _RGB.extend(bytes(rgb(c)) for c in range(0x8000))
        return b''.join(map(_RGB.__getitem__, screen))

    def _object_pixels(self, a0, a1, number, x0, y0,
                       matrix=(256, 0, 0, 256)):
        """(x, y, colour number) of the opaque pixels of one object."""
        w, h = SIZES[a0 >> 14, a1 >> 14]
        o = dict(w=w, h=h, tile=number, bpp=4,
                 hf=bool(a1 & 0x1000), vf=bool(a1 & 0x2000))
        if a0 & 0x100:              # affine: a1's flip bits pick the matrix
            o['hf'] = o['vf'] = False
        image = obj_image(self.vram[0x10000:], o, True)
        if a0 & 0x100:
            pa, pb, pc, pd = matrix
            wide, high = (2 * w, 2 * h) if a0 & 0x200 else (w, h)
            for j in range(-(high // 2), high // 2):
                for i in range(-(wide // 2), wide // 2):
                    u = (pa * i + pb * j >> 8) + w // 2
                    v = (pc * i + pd * j >> 8) + h // 2
                    if 0 <= u < w and 0 <= v < h and image[v][u]:
                        yield x0 + i + wide // 2, y0 + j + high // 2, image[v][u]
            return
        for j, row in enumerate(image):
            for i, p in enumerate(row):
                if p:
                    yield x0 + i, y0 + j, p

    def affine_map(self, entries):
        """The 256 rows of 256 colour numbers of a 32x32 map of 256-colour
        tiles (the block at VRAM 0xC000, a byte a map entry)."""
        out = [bytearray(256) for _ in range(256)]
        for i, entry in enumerate(entries):
            at = 0xC000 + 64 * (entry & 0xFF)
            for j in range(8):
                out[i // 32 * 8 + j][i % 32 * 8:i % 32 * 8 + 8] = \
                    self.vram[at + 8 * j:at + 8 * j + 8]
        return out

    def _affine_pixels(self, entries, matrix):
        """(x, y, palette index) of the screen's opaque pixels of one."""
        image = self.affine_map(entries)
        pa, pb, pc, pd, left, top = matrix
        for y in range(160):
            for x in range(240):
                u = left + pa * x + pb * y >> 8
                v = top + pc * x + pd * y >> 8
                if 0 <= u < 256 and 0 <= v < 256 and image[v][u]:
                    yield x, y, image[v][u]

    def _cached_pixels(self, entries):
        """_map_pixels, kept while the tiles are the same."""
        if self._pixels[0] != self.vram[0x8000:0x10000]:
            self._pixels = bytes(self.vram[0x8000:0x10000]), {}
        found = self._pixels[1].get(key := tuple(entries))
        if found is None:
            found = self._pixels[1][key] = list(self._map_pixels(entries))
        return found

    def _map_pixels(self, entries):
        """(x, y, palette index) of the opaque pixels of a 32x32 map."""
        for i, entry in enumerate(entries):
            if entry & 0x3FF == BLANK:
                continue
            pixels = flip(tile(self.vram[0x8000:0x10000], entry & 0x3FF, 4),
                          entry & 0x400, entry & 0x800)
            for j in range(64):
                p = pixels[j // 8][j % 8]
                if p:
                    yield (i % 32 * 8 + j % 8, i // 32 * 8 + j // 8,
                           (entry >> 12) * 16 + p)

    # ------------------------------------------------------------ the cells



class Sparks(Spell):
    """A routine that only loads tiles and colours and starts particle objects,
    palette scripts and a song: no map of its own."""

    IDS = ()                        # the animations that play it
    SEQUENCE, LOADED = 0, 2         # one loader sequence
    PARTICLES, COUNT = 0, 1
    SOUND = 0
    REACTION = None                 # (script, frames before it)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + tuple(self.IDS):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(self.SEQUENCE, self.LOADED)

    def _particles(self):
        return [self.object_entry(self.PARTICLES + 24 * i)
                for i in range(self.COUNT)]

    def sounds(self):
        return self.song_events(self.SOUND)

    def _scripts(self):
        """Palette scripts over the whole screen, as Spell.scripts gives."""
        return {}

    def frames(self):
        if self.REACTION:
            self.reacted(0, *self.REACTION)
        particles = self.objects(self._particles())
        scripts, sounds, out = self._scripts(), self.sounds(), []
        bg, flash = list(self.bg_base), (0, 0, 0)
        for t in range(max(max(particles), max(scripts, default=0)) + 2):
            f = Frame()
            for first, colours, add in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
                flash = add or flash
            f.bg_palette, f.flash = list(bg), flash
            f.obj_palette = list(self.obj_base)
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out


class Strike(Spell):
    """The black magic spells: a main task that loads an opening sequence, then
    a child per target with a BG burst, particle objects, a blend, palette
    scripts and a song.  One entry per variant (animation id - FIRST) in each table."""

    FIRST = 0
    SEQUENCES, LOADED = 0, 0        # loader sequences, entries of each
    MODELS = BASES = 0              # burst model; u16 added to its map values
    BLENDS = SOUNDS = 0
    SCRIPTS1 = 0                    # a palette script from the start, if any
    SCRIPTS2 = DELAYS2 = 0          # one after a u8 of frames
    ROW = 6                         # the BG palette row of the burst
    REACTION = None                 # (script, u8s of the frames before it)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = self.FIRST if animation is None else animation
        if not self.FIRST <= animation < self.FIRST + 3:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = animation - self.FIRST
        super().__init__(rom, x, y, palette)

    def _word(self, table):
        return _at(self.rom, '<I', table + 4 * self.v)[0]

    def load(self):
        self.load_sequence(self._word(self.SEQUENCES), self.LOADED)

    def _burst_steps(self):
        model = self._word(self.MODELS)
        return self.steps(model + _at(self.rom, '<H', model + 2)[0])

    def _cell(self, k):
        base = _at(self.rom, '<H', self.BASES + 2 * self.v)[0]
        return self.map_cell(self._word(self.MODELS), k, base, self.ROW)

    def _particles(self):
        raise NotImplementedError

    def _delay2(self):
        return _at(self.rom, '<B', self.DELAYS2 + self.v)[0]

    def _frost(self):
        """The map of BG3, for routines with window objects."""
        return None

    def _lift(self):
        """What the burst is moved down by from the target."""
        return 0

    def _blends(self, frames):
        """[(BLDCNT, BLDALPHA)] of each frame."""
        control, alpha = self.blend_values(self._word(self.BLENDS))
        return [(control, alpha[min(max(t - 1, 0), len(alpha) - 1)])
                for t in range(frames)]

    def sounds(self):
        return self.song_events(self._word(self.SOUNDS))

    def _burst_frames(self):
        """{frame: cell} of the burst."""
        cells = [c for c, n in self._burst_steps() for _ in range(n)]
        return {1 + t: c for t, c in enumerate(cells)}

    def _scripts(self):
        given = [(self._word(self.SCRIPTS2), self._delay2())]
        if self.SCRIPTS1:
            given.insert(0, (self._word(self.SCRIPTS1), None))
        return self.scripts(given)

    def frames(self):
        if self.REACTION:
            script, delays = self.REACTION
            self.reacted(0, script,
                         _at(self.rom, '<B', delays + self.v)[0])
        burst = self._burst_frames()
        particles = self.objects(self._particles())
        scripts = self._scripts()
        sounds = self.sounds()
        last = max(max(burst), max(particles, default=0), max(scripts))
        blends = self._blends(last + 2)
        frost = self._frost()
        bg, flash, out = list(self.bg_base), (0, 0, 0), []
        for t in range(last + 2):
            f = Frame()
            f.blend = blends[t]
            for first, colours, add in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
                flash = add or flash
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            f.flash = flash
            if t in burst:
                f.bg_map, ax, ay = self._cell(burst[t])
                f.scroll = ((ax - self.x) & 511,
                            (ay - self.y - self._lift()) & 511)
            f.objects = particles.get(t, [])
            if any(o[0] & 0xC00 == 0x800 for o in f.objects):
                f.frost = frost
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out


class Burst(Strike):
    """A routine whose child has one of each thing, at fixed addresses: a
    burst, a list of particle objects, palette scripts, a blend and a song.
    The burst, its blend and its scripts start START frames after the
    particles."""

    ANIMATION = 0
    SEQUENCE, LOADED = 0, 3         # one loader sequence
    BURST = BASE = 0
    COLOURS = 0                     # rows for the burst, if the child loads any
    SCRIPTS, BLEND, SOUND = (), 0, 0
    PARTICLES, COUNT = 0, 1
    START = 0
    LATE = 0                        # frames the particles start after the burst
    HOLD = False
    HOLD_TO = 0                     # or its last cell stays to this frame

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, self.ANIMATION):
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = 0
        Spell.__init__(self, rom, x, y, palette)
        self.before = list(palette or [0] * 256)

    def frames(self):
        out = super().frames()
        if self.COLOURS:            # loaded by the child as the burst starts
            row = slice(self.ROW * 16, self.ROW * 16 + 16)
            for f in out[:self.START + 1]:
                f.bg_palette[row] = self.before[row]
        return out

    def load(self):
        self.load_sequence(self.SEQUENCE, self.LOADED)
        if self.COLOURS:
            self.load_palette(self.COLOURS, self.bg_base, self.ROW * 16 + 1)

    def _burst_steps(self):
        return self.steps(self.BURST + _at(self.rom, '<H', self.BURST + 2)[0])

    def _cell(self, k):
        return self.map_cell(self.BURST, k, self.BASE, self.ROW)

    def _played(self):
        """The burst played once."""
        return {t + self.START: c
                for t, c in super()._burst_frames().items()}

    def _burst_frames(self):
        out = self._played()
        if self.HOLD:               # its last cell stays while the scripts run
            last = max(out)
            out.update({t: out[last]
                        for t in range(last + 1, max(self._scripts()) + 1)})
        if self.HOLD_TO:
            last = max(out)
            out.update({t: out[last] for t in range(last + 1, self.HOLD_TO + 1)})
        return out

    def _particles(self):
        out = [self.object_entry(self.PARTICLES + 24 * i)
               for i in range(self.COUNT)]
        for e in out:
            e['start'] += self.LATE
        return out

    def _scripts(self):
        out = self.scripts([(s, self.START) for s in self.SCRIPTS])
        if not self.HOLD:           # stopped when the burst ends
            end = max(self._played())
            out = {t: line for t, line in out.items() if t <= end + 1}
        return out

    def _blends(self, frames):
        control, alpha = self.blend_values(self.BLEND)
        return [(control, alpha[min(max(t - 1 - self.START, 0),
                                    len(alpha) - 1)]) for t in range(frames)]

    def sounds(self):
        return self.song_events(self.SOUND)


class Box(Burst):
    """A routine whose burst is the one box of tiles its loader makes a map of,
    shown from START until `_last()`."""

    MODEL = 0                       # u8 wide, high, anchor x, anchor y
    SCREEN = 0x5800                 # the VRAM offset of that map

    def _model(self):
        return self.MODEL

    def _last(self):
        """The last frame it shows: here, when blend and scripts are done."""
        return max(self.START + len(self.blend_values(self.BLEND)[1]) - 1,
                   max(self._scripts()))

    def _burst_steps(self):
        return [(0, 1)]

    def _cell(self, k):
        _, _, ax, ay = _at(self.rom, '<4B', self._model())
        return self.screen_map(self.SCREEN), ax, ay

    def _burst_frames(self):
        return {t: 0 for t in range(self.START + 1, self._last() + 1)}

    def _scripts(self):
        """SCRIPTS are (address, frames before it) here."""
        return self.scripts(self.SCRIPTS)


# ------------------------------------------------------------------ sound

def song_pcm(rom, song, rate=22050):
    """Mono samples of a song of PCM notes: a plain mixer, not the game's."""
    header = audio.song_header(rom, _at(rom, '<I', audio.SONG_TABLE
                                        + 8 * song)[0])
    group = audio.voice_group(rom, header['voicegroup'])['voices']
    notes, tempo = [], 75
    for at in header['track']:
        # a track that names no voice plays the group's first
        clock, voice, volume, shift, tune = 0, group[0], 127, 0, 64
        tied = []               # notes held until a note_off or the end
        key, velocity = 60, 127
        for _, name, args in tracks.events(rom, at):
            if name == 'wait':
                clock += args[0]
            elif name == 'tempo':
                tempo = args[0]
            elif name == 'voice':
                voice = group[args[0]]
            elif name == 'volume':
                volume = args[0]
            elif name == 'keyshift':
                shift = (args[0] + 128) % 256 - 128
            elif name == 'tune':
                tune = args[0]
            elif name == 'note_off':
                for n in tied:
                    notes[n][1] = clock - notes[n][0]
                tied = []
            elif name in ('note', 'tie'):
                if voice['type'] not in (0x00, 0x08):
                    raise NotImplementedError('a note of voice type %d'
                                              % voice['type'])
                rest = args[1:] if name == 'note' else args
                key, velocity = (rest + [key, velocity][len(rest):])[:2]
                gate = 0
                if name == 'note':
                    gate = args[0] + (args[3] if len(args) > 3 else 0)
                else:
                    tied.append(len(notes))
                notes.append([clock, gate, voice,
                              key + shift + (tune - 64) / 64,
                              volume * velocity / 127 / 127])
        for n in tied:
            notes[n][1] = clock - notes[n][0]
    # ticks of the song a video frame: tempo byte * 2 / 150
    seconds = 150 / (tempo * 2) / FPS
    out = array.array('f')
    for clock, gate, voice, key, level in notes:
        sample = audio.sample(rom, voice['a'])
        data = array.array('b', rom[sample['data']:
                                    sample['data'] + sample['length']])
        attack, decay, sustain, release = struct.pack('<I', voice['b'])
        step = sample['rate'] * 2 ** ((key - 60) / 12) / rate
        start, stop = (int(c * seconds * rate) for c in (clock, clock + gate))
        per_frame, envelope, phase = rate / FPS, min(255, attack), 'attack'
        position, i, mark = 0.0, start, per_frame
        while True:
            if position >= len(data):
                if not sample['looped']:
                    break
                position -= len(data) - sample['loop_start']
            if i - start >= mark:
                mark += per_frame
                if i >= stop:
                    envelope = envelope * release >> 8
                    if not envelope:
                        break
                elif phase == 'attack':
                    envelope = min(255, envelope + attack)
                    phase = 'decay' if envelope == 255 else phase
                else:
                    envelope = max(sustain, envelope * decay >> 8)
            if i >= len(out):
                out.extend([0.0] * (i + 1 - len(out)))
            out[i] += data[int(position)] * envelope * level
            position += step
            i += 1
    return out


def write_sound(path, rom, sounds, rate=22050):
    """One WAV of the songs, each starting on its frame."""
    mix = array.array('f')
    for frame, song in sounds:
        pcm = song_pcm(rom, song, rate)
        start = int(frame / FPS * rate)
        mix.extend([0.0] * max(0, start + len(pcm) - len(mix)))
        for i, v in enumerate(pcm):
            mix[start + i] += v
    scale = min(1.0, 32767 / max(map(abs, mix), default=1) or 1.0)
    with wave.open(path, 'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(array.array(
            'h', (int(v * scale) for v in mix)).tobytes())


# ------------------------------------------------------------------ output

def play(pictures, sound):
    import tkinter
    import winsound
    root = tkinter.Tk()
    root.title('spell (click to play again)')
    label = tkinter.Label(root)
    label.pack()
    images = [tkinter.PhotoImage(data=b'P6 240 160 255\n' + p,
                                 format='PPM').zoom(3) for p in pictures]

    def run(t=0):
        if t == 0:
            winsound.PlaySound(sound, winsound.SND_FILENAME
                               | winsound.SND_ASYNC)
        label.configure(image=images[t])
        if t + 1 < len(images):
            root.after(17, run, t + 1)

    label.bind('<Button-1>', lambda event: run())
    run()
    root.mainloop()


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog='python -m ffta.gfx.spells play')
    p.add_argument('rom')
    p.add_argument('outdir')
    p.add_argument('--animation', type=int, default=24)
    p.add_argument('--background', help='a 240x160 PNG to draw over')
    p.add_argument('--at', default='120,96', help='where the target stands')
    p.add_argument('--play', action='store_true')
    a = p.parse_args(argv)
    with open(a.rom, 'rb') as f:
        rom = f.read()
    background = read_png(a.background) if a.background else None
    x, y = map(int, a.at.split(','))
    spell = effect(rom, a.animation, x, y)
    pictures = [spell.compose(f, background) for f in spell.frames()]
    os.makedirs(a.outdir, exist_ok=True)
    shown, across = pictures[1::3], 4
    shown += [bytes(240 * 160 * 3)] * (-len(shown) % across)
    rows = [b''.join(shown[n + k][720 * y:720 * y + 720]
                     for k in range(across))
            for n in range(0, len(shown), across) for y in range(160)]
    write_png(os.path.join(a.outdir, 'sheet.png'), 240 * across, len(rows),
              rows)
    sound = os.path.join(a.outdir, 'sound.wav')
    write_sound(sound, rom, spell.sounds())
    print('%d frames, sounds %s -> %s' % (len(pictures), spell.sounds(),
                                          a.outdir))
    if a.play:
        play(pictures, sound)
    return 0


