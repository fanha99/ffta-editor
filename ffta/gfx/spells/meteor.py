"""Meteor (animation 62): routine 0x080EFD50.

A sprite object (the rock) and a picture on BG3 (its trail) fly to the target,
BG2 (one tile of one colour) opens over them in a circle window, then the rock breaks as a map sprite on BG3 among particle objects
while the map's colours go to white and back.  A child a target (0x080EFCC0)
starts its reaction.  The camera's move to the target is not drawn.
"""
from ffta.gfx.spell import Frame, Spell, _at, _ramp
from ffta.gfx.spells.numbers import Num
from ffta.gfx.spells.ultima import _circle, _pixels

SEQUENCE, LOADED = 0x08399BA4, 8    # colours, tiles, the two maps
ROCK = 0x084FA398                   # a sprite object's data, sequence 0
ROCK_TILE = 6 << 12 | 1 << 10 | 0x3BF
PARTICLES = 0x08399C04              # one particle object
SHATTER = 0x088ED5D0                # the map sprite
SHATTER_TILE, SHATTER_ROW = 0x288, 8
TRAIL = 0x088F5404                  # u8 wide, high, anchor x, anchor y
TRAIL_MAP, LIGHT_MAP = 0x5000, 0x5800
FADE = 0x0894B128                   # a script over the map's palette
ROCK_DARK, LIGHT = 0x08949464, 0x08949438   # the rock's and BG2's
BLEND = 0x0894D784
SOUNDS = 0x08399C30                 # two: as it starts, as it lands
REACTION = 0x08399C1C, 0          # its frames before: none
ALL = frozenset(range(240 * 160))


class Meteor(Spell):
    FROM = Num(0x080EFE28, 0x080EFE62, 0x080EFE76, what='x it comes from')
    TOP = Num(0x080EFE12, what='the rock starts this far above the screen')
    DROP = Num(0x080EFE58, taken=True, what='1 minus the y it falls from')
    FLIGHT = Num(0x080EFE90, 0x080EFE7A, 0x080EFE8A, what='frames it flies')
    RADIUS = Num(0x080EFF9A, what='radius of the light, pixels')
    GROW = Num(0x080EFF9C, what='frames the light grows')
    HIDDEN = Num(0x080EFED2, what='first screen line without the trail')
    HIDDEN_TO = Num(0x080EFEDA, what='line past the last without it')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, 62):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, LOADED)

    def sounds(self):
        return [(0, self.song_events(SOUNDS)[0][1]),
                (self.FLIGHT, self.song_events(SOUNDS + 8)[0][1])]

    def _rock(self):
        """[objects of each frame it lasts]."""
        steps = self.object_steps(ROCK, 0)
        cells = [c for c, n in steps for _ in range(n)]
        cells.append(cells[-1])         # it is taken down a frame later
        flight = self.FLIGHT
        xs = [self.FROM] + _ramp(self.FROM, 120, flight)
        ys = [-self.TOP] + _ramp(1 - self.DROP, 96, flight)
        out = []
        for t, cell in enumerate(cells):
            x = xs[min(t, flight)] + self.x - 120
            y = ys[min(t, flight)] + self.y - 96
            out.append([((a0 & 0xFF00) | (y + py) & 0xFF,
                         (a1 & 0xFE00) | (x + px) & 0x1FF,
                         (ROCK_TILE + n) & 0xFFFF)
                        for a0, a1, n, px, py in self.object_cell(ROCK, cell)])
        return out

    def frames(self):
        flight = self.FLIGHT
        rock = self._rock()
        lands = len(rock)               # the map sprite takes over
        particles = self.objects([self.object_entry(PARTICLES)], begin=0)
        shatter = [c for c, n in self.model_steps(SHATTER) for _ in range(n)]
        _, _, ax, ay = _at(self.rom, '<4B', TRAIL)
        trail = self.screen_map(TRAIL_MAP)
        light = self.screen_map(LIGHT_MAP)
        xs = [self.FROM] + _ramp(self.FROM, 120, flight)
        ys = [1 - self.DROP] + _ramp(1 - self.DROP, 96, flight)
        radii = _ramp(0, self.RADIUS, self.GROW)
        full = flight + self.GROW       # the trail is turned off
        control, alpha = self.blend_values(BLEND)
        scripts = {}
        for start, script in ((-1, FADE), (flight - 1, ROCK_DARK),
                              (flight - 1, LIGHT)):
            for t, lines in self.scripts([(script, None)]).items():
                scripts.setdefault(start + t, []).extend(lines)
        off = flight + max(self.scripts([(LIGHT, None)]))  # BG2 goes
        sounds = self.sounds()
        low = frozenset(range(240 * self.HIDDEN,   # WIN0 while it flies
                              240 * min(self.HIDDEN_TO, 160)))
        self.reacted(off + 2, *REACTION)
        colours = list(self.bg_base) + list(self.obj_base)
        flash, out = (0, 0, 0), []
        for t in range(off + 4):
            f = Frame()
            for first, line, change in scripts.get(t, ()):
                colours[first:first + len(line)] = line
                if first < 96:
                    flash = change or flash
            f.bg_palette, f.obj_palette = colours[:256], colours[256:]
            f.flash = flash
            f.objects = particles.get(t, []) + (rock[t] if t < lands else [])
            f.sounds = [s for when, s in sounds if when == t]
            f.blend = control, alpha[min(t, len(alpha) - 1)]
            disc = frozenset()
            if flight <= t < off:
                if t < lands and t > flight:
                    r = radii[min(t - flight - 1, len(radii) - 1)]
                    disc = frozenset(_pixels(_circle(self.x, self.y, r)))
                f.bg_map = light
                f.clip = disc if t < lands else None
            if t < full:
                scroll = ((ax - xs[min(t, flight)] - self.x + 120) & 511,
                          (ay - ys[min(t, flight)] - self.y + 96) & 511)
                hidden = disc if t >= flight else low
                f.bg3 = trail, scroll, ALL - hidden if hidden else None, False
            elif t >= lands:        # BG3 leaves the blend's first targets
                f.blend = control & ~8 | 0x800, f.blend[1]
                k = t - lands
                if k < len(shatter):
                    entries, sx, sy = self.map_cell(
                        SHATTER, shatter[k], SHATTER_TILE, SHATTER_ROW)
                    scroll = (sx - self.x) & 511, (sy - self.y) & 511
                    f.bg3 = entries, scroll, None, True
            out.append(f)
        return out
