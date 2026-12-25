"""Matra Magic (animation 283; routine 0x0810AC28): a tiled background on BG3
seen only through two particle objects, which are masks of the object window,
while a palette script colours it.

The target's reaction is not drawn.
"""
from ffta.gfx.spell import Frame, Spell, _at

ANIMATION = 283
SEQUENCE = 0x083A1CCC
ENTRIES = 3
MAP = 0x5000
ANCHOR = 0x088F66A8
PARTICLES = 0x083A1CF0
SCRIPT = 0x0894CBA8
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
        end = max(len(alpha), max(scripts))
        loops = self._particles()
        for e in loops:
            e['steps'] = e['steps'] * (1 + end // sum(
                n for _, n in e['steps']))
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
                f.scroll = ax, ay
            f.objects = particles.get(t, []) if t <= end else []
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out
