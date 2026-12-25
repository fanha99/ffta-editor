"""Bind (335): routine 0x0811A488.  Two sprites of the engine's on the target,
a third one after a wait, and the target's reaction."""
from ffta.gfx.spell import _at
from ffta.gfx.spells.numbers import Num
from ffta.gfx.spells.skills import Skill

SEQUENCE = 0x083A6650
ROPES, LAST = 0x084F6130, 0x084FE8B0


class Bind(Skill):
    ANIMATION = 335
    LOADER = SEQUENCE, 3
    SOUNDS = 0x083A6688, 0x083A6690
    ROPE_TILE = Num(0x0811A550, what='tile of the two sprites', shift=2)
    LAST_TILE = Num(0x0811A5DE, what='tile of the last sprite', shift=2)
    ANIMS = (Num(0x0811A55C, what='animation of a sprite'),
             Num(0x0811A578, what='animation of a sprite'))
    WAIT = Num(0x0811A5A4, what='frames before the last sprite')
    REACTION = 0x083A6674, Num(0x0811A61A, what='frames before the reaction',
                               least=0)

    def engine(self, resource, animation, tile, palette):
        """A sprite of the engine's (0x080D5E80), once through."""
        rel = _at(self.rom, '<H', resource + 2)[0]
        entry = dict(resource=resource, x=0, y=0, base=tile, palette=palette,
                     priority=2, start=0, window=False,
                     steps=self.steps(resource + rel, animation))
        return self.particles(None, 1, entries=[entry])

    def routine(self):
        yield from self.begin()
        yield
        ropes = [self.engine(ROPES, a, self.ROPE_TILE, 7)
                 for a in self.ANIMS]
        self.song(self.SOUNDS[0])
        yield
        yield from self.wait(self.WAIT)
        last = self.engine(LAST, 0, self.LAST_TILE, 6)
        self.oam[-1] = (0, 0), self.oam[-1][1]
        self.song(self.SOUNDS[1])
        self.reacted(self.t, *self.REACTION)
        yield
        yield from self.until(*ropes, last)
