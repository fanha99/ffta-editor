"""Subdue, Drop Weapon and Hunting (animations 87, 92, 181): routine
0x080F4614.

Two particle objects on the target and a song; Hunting adds a third with its
own song.  Drop Weapon loads two other object colour rows.  The attacker's pose
before the effect and its movement are not drawn.
"""
from ffta.gfx.spell import Sparks, _at
from ffta.gfx.spells.numbers import Num

LOADER = 0x0839B0C4, 4
COLOURS = 0x088EA7F0, 0x088E9C70    # Drop Weapon's object rows 6 and 7
OBJECTS = 0x0839B0F4                # two
THIRD = 0x0839B124                  # Hunting's
SOUND, SECOND = 0x0839B180, 0x0839B188


class Subdue(Sparks):
    IDS = (87, 92, 181)
    SEQUENCE, LOADED = LOADER
    PARTICLES, SOUND = OBJECTS, SOUND
    COUNT = Num(0x080F4788, what='particles count')

    # 0x080DCFE4's scripts, 20 bytes each, and the frames before it
    SCRIPTS = {181: 0x0839B13C, 87: 0x0839B150, 92: 0x0839B164}
    DELAY = Num(0x080F47CA, what='frames before the reaction', least=0)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        self.animation = 87 if animation is None else animation
        super().__init__(rom, animation, x, y, palette)
        self.REACTION = self.SCRIPTS[self.animation], self.DELAY

    def load(self):
        super().load()
        if self.animation == 92:
            for row, block in zip((6, 7), COLOURS):
                self.load_palette(block, self.obj_base, row * 16 + 1)

    def _particles(self):
        out = super()._particles()
        # the game shows it for a target with a flag (0x080A8858, 3); played
        if self.animation == 181:
            out.append(self.object_entry(THIRD))
        return out

    def sounds(self):
        out = self.song_events(SOUND)
        if self.animation == 181:
            out += self.song_events(SECOND)
        return out
