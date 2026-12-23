"""Greased Bolt and Faster (animations 83, 175): routine 0x080F3CCC.

The attacker takes its pose; at its second event two particle objects show on
the target, the second 18 frames late, with a song.  The attacker and the
target's colour script are not drawn.
"""
from ffta.gfx.spell import SWING, Frame, Spell, _at, boxed
from ffta.gfx.spells.numbers import Num, Own

LOADERS, LOADED = 0x0839AE74, 3         # one a variant
OBJECTS = 0x0839AE7C
POSE = 0x0839AED4
SOUND = 0x0839AEDC


class Greased(Spell):
    IDS = (83, 175)
    SETUP = Own('setup.greased', 1, '83, 175: frame the pose starts on')
    COUNT = Num(0x080F3DE8, what='particles count')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.variant = int(animation == 175)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(_at(self.rom, '<I', LOADERS + 4 * self.variant)[0],
                           LOADED)

    def _particles(self):
        return [self.object_entry(OBJECTS + 24 * i) for i in range(self.COUNT)]

    def _attack(self):
        """(the frame the pose shows its second event, the one it stops on)."""
        events, _ = self.pose(self.holds(POSE))
        return self.SETUP + events[2], self.SETUP + events[3]

    def sounds(self):
        ready = self._attack()[0] + 1
        return [(ready, SWING())] + [(ready + t, s)
                                   for t, s in self.song_events(SOUND)]

    def frames(self):
        ready, over = self._attack()
        objects = self.objects(self._particles(), begin=ready + 1)
        sounds, out = self.sounds(), []
        for t in range(max(max(objects) + 2, over + 1)):
            f = Frame()
            f.bg_palette = list(self.bg_base)
            f.obj_palette = list(self.obj_base)
            f.objects = objects.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return [('particles %d' % (i + 1), boxed(
            [self.object_dots(e, k)
             for k in dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(self._particles())]
