"""Bio (animation 22): routine 0x080E7C04 and its per-target child
0x080E7B04.  Six groups of particle objects and a song, nothing else.
"""
from ffta.gfx.spell import Frame, Spell, boxed
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x08397A50
PARTICLES = 0x08397A68
SOUND = 0x08397B0C


class Bio(Spell):
    """Silence is the same with other tables."""

    ANIMATION = 22
    SEQUENCE, PARTICLES = SEQUENCE, PARTICLES
    COUNT = Num(0x080E7B4C, what='particles count')
    SOUND = SOUND

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, self.ANIMATION):
            raise ValueError('animation %d is not of this routine' % animation)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(self.SEQUENCE, 2)

    def _particles(self):
        return [self.object_entry(self.PARTICLES + 24 * i)
                for i in range(self.COUNT)]

    def sounds(self):
        return self.song_events(self.SOUND)

    def frames(self):
        particles, sounds, out = self.objects(self._particles()), self.sounds(), []
        for t in range(max(particles) + 2):
            f = Frame()
            f.bg_palette = list(self.bg_base)
            f.obj_palette = list(self.obj_base)
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return [('particles %d' % (i + 1), boxed(
            [self.object_dots(e, k) for k in
             dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(self._particles())]
