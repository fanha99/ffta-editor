"""Dispel and Holy Sign (animations 11, 104): routine 0x080E4CF4 and its
per-target child 0x080E4B40.

A picture on BG2 at the target with two palette scripts and a song; then one
window object, inside which BG3 shows, and a script over the map's colours.
The target's reaction is not drawn.
"""
from ffta.gfx.spell import (Frame, Spell, _at, _channels, _colour, _ramp,
                            boxed)
from ffta.gfx.spells.numbers import Own

LOADER, LOADED = 0x08396D34, 5
PICTURE, BACK = 0x088F548C, 0x088F46CC      # u8 wide, high, x, y
MAP, BACK_MAP = 0x5800, 0x5000
COLOURS = 0x088EA2D4            # object row 6 of Holy Sign
SCRIPTS = 0x089494E0, 0x0894A410        # u32 each variant, of the picture
ENDING = 0x08949528             # BG2 goes off when this one ends
AFTER = 0x0894AC90              # over the map's colours
OBJECT = 0x08396D70
SOUND = 0x08396D9C
BLEND = 0x0894D69C


class Dispel(Spell):
    IDS = (11, 104)
    CHILD = Own('child.dispel', 1, '11, 104: frame the child sets itself up on')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = 11 if animation is None else animation
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = int(animation == 104)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(LOADER, LOADED)
        if self.v:
            line = self.colour_rows(COLOURS)[1]
            self.obj_base[6 * 16 + 1:6 * 16 + 1 + len(line)] = line

    def _turning(self):
        """{frame: colours} of the picture's two scripts: the first ramps the
        row while the second turns it, so a ramp goes round with its colour.
        Frames count from the child's."""
        first, count, _, commands = self._commands(SCRIPTS[self.v])
        ramps, t = {}, 1            # {frame it starts: (frames, colours)}
        for op, timed, length, offset in commands:
            if timed and op == 0:       # each colour to its own
                ramps[t + 1] = length, _at(
                    self.rom, '<%dH' % count, SCRIPTS[self.v] + offset)
            elif timed and op == 4:     # all to one
                ramps[t + 1] = length, _at(
                    self.rom, '<H', SCRIPTS[self.v] + offset) * count
            elif timed or op != 13:
                raise NotImplementedError('palette operation %d' % op)
            t += length
        _, _, _, commands = self._commands(ENDING)
        (_, _, every, offset), = commands
        turns = _at(self.rom, '<B', ENDING + offset)[0]
        turned = {1 + every * (i + 1) for i in range(turns)}
        buffer = [_channels(c) for c in self.bg_base[first:first + count]]
        steps, k, out = None, 0, {}
        self._turned = max(turned)      # the ramps go on after it
        for t in range(1, max(self._turned, t) + 1):
            if t in ramps:
                length, ends = ramps[t]
                steps = [[[a] + _ramp(a, b, length)
                          for a, b in zip(c, _channels(d))]
                         for c, d in zip(buffer, ends)]
                k = 0
            if steps and k + 1 < len(steps[0][0]):
                for now, three in zip(buffer, steps):
                    for n, r in enumerate(three):
                        now[n] += r[k + 1] - r[k]
                k += 1
            if t in turned:             # upwards
                buffer = buffer[-1:] + buffer[:-1]
                if steps:
                    steps = steps[-1:] + steps[:-1]
            out[t] = [(first, [_colour(c) for c in buffer], None)]
        return out

    def _last_turn(self):
        """The frame of the last turn: what follows is made on it."""
        self._turning()
        return self.CHILD + self._turned

    def sounds(self):
        return [(self.CHILD + t, s) for t, s in self.song_events(SOUND)]

    def frames(self):
        made = self._last_turn()
        off = made + 1
        scripts = {self.CHILD + t: list(v) for t, v in self._turning().items()}
        for t, v in self.scripts([(AFTER, None)]).items():
            scripts.setdefault(made + t, []).extend(v)
        objects = self.objects([self.object_entry(OBJECT)], begin=off)
        control, alpha = self.blend_values(BLEND)
        control = control & ~0x3F | 12      # the routine's first targets
        sounds = self.sounds()
        back = self.screen_map(BACK_MAP)
        _, _, ax, ay = _at(self.rom, '<4B', PICTURE)
        picture = self.screen_map(MAP)
        last = max(max(scripts), max(objects))
        bg, flash, out = list(self.bg_base), (0, 0, 0), []
        for t in range(last + 2):
            f = Frame()
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            for first, colours, add in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
                flash = add or flash
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            if t <= self.CHILD:      # not loaded yet
                f.obj_palette[97:112] = [0] * 15
            f.flash = flash
            if self.CHILD < t < off:
                f.bg_map = picture
                f.scroll = (ax - self.x) & 511, (ay - self.y) & 511
            f.objects = objects.get(t, [])
            if f.objects:
                f.frost = back          # BG3, inside the window object
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return [('picture', boxed(
            [self.map_dots((self.screen_map(MAP),) + _at(
                self.rom, '<2x2B', PICTURE))]))]
