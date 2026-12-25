"""LV? S-Flare (300) and LV?D Holy (306), one routine (0x0810E8FC) with a
child a target (0x0810E738), four targets at a time; one target is drawn."""
from ffta.gfx.spells.numbers import Num
from ffta.gfx.spells.skills import Skill
from ffta.gfx.spells.summon import Summon

SEQUENCE = 0x083A2C54


class LvSpell(Skill):
    LOADER = SEQUENCE, Num(0x0810E952, what='loader entries')
    IDS = 300, 306
    PLACE = 0x088F46F0
    SCRIPTS = 0x08949F68, 0x0894CE14
    BLEND = 0x0894D69C
    PARTICLES = 0x083A2C90, Num(0x0810E81C, what='particles count')
    SOUND = 0x083A2CFC
    REACTIONS = 0x083A2CC0
    BOX_RISE = Num(0x0810E7CA, what='pixels of the box over the unit',
                   taken=True)
    RISE = Num(0x0810E816, what='pixels of the objects over the unit',
               taken=True)
    FIRST = Num(0x0810E808, what='first targets of the blend', most=63)
    DELAY = Num(0x0810E876, what='frames before the reaction', least=0)

    script_at = Summon.script_at

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        self.ANIMATION = self.IDS[0] if animation is None else animation
        self.kind = int(self.ANIMATION == self.IDS[0])
        super().__init__(rom, self.ANIMATION, x, y, palette)

    def routine(self):
        yield from self.begin()
        yield
        child = self.spawn(self.target())
        yield
        yield from self.until(child)

    def target(self):
        began = self.t
        clear = self.ROW * 16, [0] * 16, None
        self.lines.append([{self.t + 1: [clear]}, None])
        yield
        self.box(self.PLACE, down=-self.BOX_RISE)
        script = self.script_at(self.SCRIPTS[self.kind], row=self.ROW)
        blend = self.blend(self.BLEND, first=self.FIRST)
        objects = self.particles(*self.PARTICLES, lift=-self.RISE)
        self.song(self.SOUND)
        self.reacted(self.t, self.REACTIONS + 20 * self.kind, self.DELAY,
                     began)
        yield
        yield from self.until(blend, script)
        self.off(2)
        yield from self.until(objects)
