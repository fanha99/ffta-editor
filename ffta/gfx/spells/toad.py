"""Toad (animation 65): routine 0x080F06A4.  Particle objects and three songs;
later the map's colours flash as the target changes.  The change of the
target's sprite (0x080DF860) is not drawn.
"""
from ffta.gfx.spell import Sparks
from ffta.gfx.spells.numbers import Num

SCRIPT = 0x08949DD8                 # the map's colours


class Toad(Sparks):
    IDS = (65,)
    SEQUENCE, LOADED = 0x08399DD8, 3
    PARTICLES, SOUND = 0x08399DFC, 0x08399E5C
    COUNT = Num(0x080F0750, what='particles count')
    CHANGE = Num(0x080F0794, what='frames before the flash')

    def _scripts(self):
        return self.scripts([(SCRIPT, self.CHANGE)])

    def sounds(self):
        return [e for i in range(3)
                for e in self.song_events(self.SOUND + 8 * i)]
