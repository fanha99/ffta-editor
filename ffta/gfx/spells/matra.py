"""Matra Magic (animation 283; routine 0x0810AC28): a tiled background on BG3
seen only through two particle objects, which are masks of the object window,
while a palette script colours it.

The target's reaction is not drawn.
"""
from ffta.gfx.spell import Frame, Spell, _at, boxed

ANIMATION = 283
SEQUENCE = 0x083A1CCC               # tiles of both and the map
ENTRIES = 3
MAP = 0x5000                        # BG3's screen block
ANCHOR = 0x088F66A8                 # u8 wide, high, anchor x, anchor y
PARTICLES = 0x083A1CF0              # two window objects
SCRIPT = 0x0894CBA8                 # the map's colours, row 6
BLEND = 0x0894DDF0
SOUND = 0x083A1D34


class Matra(Spell):
    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, ANIMATION):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, ENTRIES)

    def _particles(self):
        return [self.object_entry(PARTICLES + 24 * i) for i in range(2)]

    def sounds(self):
        return [(1 + t, song) for t, song in self.song_events(SOUND)]

    def frames(self):
        scripts = self.scripts([(SCRIPT, None)])
        control, alpha = self.blend_values(BLEND)
        sounds, frost = self.sounds(), self.screen_map(MAP)
        _, _, ax, ay = _at(self.rom, '<4B', ANCHOR)
        end = max(len(alpha), max(scripts))     # then BG3 goes off
        loops = self._particles()
        for e in loops:         # they start again until taken down (flag 8
            e['steps'] = e['steps'] * (1 + end // sum(     # of their task,
                n for _, n in e['steps']))                  # 0x080D61E4)
        particles = self.objects(loops)
        bg, out = list(self.bg_base), []
        for t in range(end + 2):
            f = Frame()
            for first, colours, _ in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            if 1 <= t <= end:
                f.frost = frost
                f.scroll = ax, ay       # the picture's anchor at (0, 0)
            f.objects = particles.get(t, []) if t <= end else []
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return [('picture', boxed([self.map_dots((self.screen_map(MAP), 0,
                                                  0))]))] + [
            ('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k)
                 for k in dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(self._particles())]
