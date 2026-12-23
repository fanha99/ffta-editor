"""Twister and Sandstorm (animations 273, 278; routine 0x0810973C, a child
0x08109664 for each target): a picture on BG2 whose lines sway by a sine,
two palette scripts turning its colours, a third over the whole screen and a
blend; when that is done three particle objects on each target.

The target's reaction is not drawn.
"""
from ffta.gfx.spell import Frame, Spell, _at, boxed
from ffta.gfx.spells.numbers import Num

FIRST, SECOND = 273, 278
SEQUENCES = 0x083A17B8              # pointer of each
ENTRIES = 0x083A17C0                # u8 of each
MAP = 0x5800
ANCHOR = 0x088F63C0                 # u8 wide, high, anchor x, anchor y
BLENDS = 0x0894DCA4, 0x0894DCB8
TURNS = 0x08949554, 0x08949564      # they start again until the BG goes
FLASHES = 0x0894AC40, 0x0894ACE0
WAVE = 0x083A180C                   # u8 phase a frame, a line, amplitude, phase
SINES = 0x08149568                  # s16 per 1/256 turn
SOUND = 0x083A1838
PARTICLES = 0x083A17C4              # three


class Twister(Spell):
    FLASH = Num(0x08109878)         # frames before the screen's script

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = FIRST if animation is None else animation
        if animation not in (FIRST, SECOND):
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = int(animation == SECOND)
        super().__init__(rom, x, y, palette)

    def load(self):
        entries = _at(self.rom, '<I', SEQUENCES + 4 * self.v)[0]
        self.load_sequence(entries, _at(self.rom, '<B', ENTRIES + self.v)[0])

    def _particles(self):
        return [self.object_entry(PARTICLES + 24 * i) for i in range(3)]

    def sounds(self):
        return [(1 + t, song) for t, song in self.song_events(SOUND)]

    def _wave(self, frame):
        """What is added to each line's hofs, `frame` frames into the sway."""
        speed, step, amplitude, phase = _at(self.rom, '<4B', WAVE)
        if amplitude not in (1, 2):
            raise NotImplementedError('wave amplitude %d' % amplitude)
        sine = _at(self.rom, '<256h', SINES)
        return [sine[(phase + frame * speed + line * step) & 255]
                >> 9 - amplitude for line in range(160)]

    def frames(self):
        control, alpha = self.blend_values(BLENDS[self.v])
        end = len(alpha)            # then BG2 goes off
        scripts = {}
        for address, delay, until in ((TURNS[0], None, end),
                                      (TURNS[1], None, end),
                                      (FLASHES[self.v], self.FLASH, 0)):
            for t, lines in self.scripts([(address, delay)], until).items():
                if t <= end:
                    scripts.setdefault(t, []).extend(lines)
        particles = self.objects(self._particles(), begin=end + 4)
        sounds, picture = self.sounds(), self.screen_map(MAP)
        _, _, ax, ay = _at(self.rom, '<4B', ANCHOR)
        bg, flash, out = list(self.bg_base), (0, 0, 0), []
        for t in range(max(end, max(particles)) + 2):
            f = Frame()
            for first, colours, add in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
                flash = add or flash
            f.bg_palette, f.flash = list(bg), flash
            f.obj_palette = list(self.obj_base)
            f.blend = control, alpha[min(max(t - 1, 0), end - 1)]
            if 1 <= t <= end:
                f.bg_map = picture
                if t > 1:       # the sway's task starts a frame later
                    f.wave = self._wave(t - 2)
                f.scroll = (ax - self.x) & 511, (ay - self.y) & 511
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        _, _, ax, ay = _at(self.rom, '<4B', ANCHOR)
        return [('picture', boxed([self.map_dots(
            (self.screen_map(MAP), ax, ay))]))] + [
            ('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k)
                 for k in dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(self._particles())]
