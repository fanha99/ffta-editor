"""Heart Render (318): routine 0x08116CB0.  The attacker goes; particles
where they stood, two bursts on the target with the reaction, and particles
again where the attacker comes back."""
from ffta.gfx.spells import units
from ffta.gfx.spells.numbers import Num
from ffta.gfx.spells.skills import Skill
from ffta.gfx.spell import _at


class HeartRender(Skill):
    ANIMATION = 318
    LOADER = 0x083A4D1C, 6
    LEAVE = 0x083A4FD4, Num(0x08116D9C, what='particles count')
    FIRST = 0x083A4D64, Num(0x08116E2E, what='particles count')
    SECOND = 0x083A4EB4, Num(0x08116E7E, what='particles count')
    RETURN = 0x083A4FE4, Num(0x08116F12, what='particles count')
    SOUNDS = 0x083A500C, 0x083A5014, 0x083A501C
    BEFORE = Num(0x08116D74, what='frames before the attacker goes')
    GONE = Num(0x08116DDA, what='frames after the particles')
    STRUCK = Num(0x08116EA8, what='frames before the return')
    REACTION = 0x083A4FF8, Num(0x08116EE8,
                               what='frames before the reaction', least=0)

    def facing_particles(self, pair):
        """The particles of the attacker's facing, where it stands."""
        table, count = pair
        entries = _at(self.rom, '<I', table + 4 * units.Units.FACING())[0]
        return self.particles(entries, count,
                              place=self.stands or (self.x, self.y))

    def routine(self):
        yield from self.begin()
        yield from self.wait(self.BEFORE)
        gone = self.t
        particles = self.facing_particles(self.LEAVE)
        self.song(self.SOUNDS[0])
        yield
        yield from self.until(particles)
        yield from self.wait(self.GONE - 1)
        particles = self.particles(*self.FIRST)
        self.song(self.SOUNDS[1])
        yield
        yield from self.until(particles)
        particles = self.particles(*self.SECOND)
        self.song(self.SOUNDS[2])
        yield
        yield from self.until(particles)
        self.reacted(self.t, *self.REACTION)
        yield from self.wait(self.STRUCK - 1)
        particles = self.facing_particles(self.RETURN)
        self.song(self.SOUNDS[0])
        yield
        yield from self.until(particles)
        self.unseen = gone, self.t + 1
