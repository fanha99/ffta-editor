"""Cureall (animation 260): routine 0x08106F38.  Particle objects and three
songs; then two sprite objects circle the target.  The target's reaction is
not drawn.
"""
from ffta.gfx.spell import Sparks, _at, boxed
from ffta.gfx.spells.numbers import Num

OBJECTS = 0x084F6130, 0x36E, 6      # resource, tile, palette of the circling


class Cureall(Sparks):
    IDS = (260,)
    SEQUENCE, LOADED = 0x083A098C, 4
    PARTICLES, SOUND = 0x083A09BC, 0x083A0A00
    COUNT = Num(0x08106FE6, what='particles count')
    WAIT = Num(0x08107028, what='frames from the objects to the circling')

    def _circling(self):
        resource, base, palette = OBJECTS
        rel = _at(self.rom, '<H', resource + 2)[0]
        return [dict(resource=resource, x=0, y=0, base=base, palette=palette,
                     priority=2, start=self.WAIT, window=False,
                     steps=self.steps(resource + rel, k)) for k in (0, 1)]

    def frames(self):
        out = super().frames()
        # sprite objects: in OAM after every particle
        for t, pieces in self.objects(self._circling()).items():
            out[t].objects = out[t].objects + pieces
        return out

    def parts(self):
        return super().parts() + [('circling', boxed(
            [self.object_dots(e, k) for k in dict.fromkeys(
                c & 0x3F for c, _ in e['steps'])]))
            for e in self._circling()]

    def sounds(self):
        return [e for i in range(3)
                for e in self.song_events(self.SOUND + 8 * i)]
