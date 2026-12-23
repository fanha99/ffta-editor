"""Oblivion (152) and Addle (182): routine 0x080FE920.  An animated picture
on BG2 (a map sprite) over the target, a particle object, three palette
scripts, a blend and two songs.  The object and the second song are for a
target that passes 0x080DD580, as the captured one does.  The attacker's pose
and the target's reaction are not drawn.
"""
from ffta.gfx.spell import Burst
from ffta.gfx.spells.numbers import Num

SEQUENCES = 0x0839DD80, 0x0839DDA4  # Oblivion's, Addle's
SPRITE = 0x088EF09C
SCRIPTS = 0x08949AA0, 0x08949AB4, 0x08949AC8
BLEND = 0x0894D7E4
SOUND = 0x0839DE0C                  # two events
PARTICLES = 0x0839DDD4


class Oblivion(Burst):
    IDS = (152, 182)
    BURST, BASE, ROW = SPRITE, 0x3B9, 6
    BLEND = BLEND
    SOUND = SOUND
    PARTICLES = PARTICLES
    COUNT = Num(0x080FEAE2, what='particles count')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.SEQUENCE = SEQUENCES[animation == 182]
        super().__init__(rom, None, x, y, palette)

    def load(self):
        self.load_sequence(self.SEQUENCE, 3)

    def _scripts(self):
        return self.scripts([(s, None) for s in SCRIPTS])

    def sounds(self):
        return [e for i in range(2) for e in self.song_events(SOUND + 8 * i)]
