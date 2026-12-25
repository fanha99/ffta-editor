"""Fire, Bolt and Ice Sword: the attacker's swing, a flame, bolt or ice of
the engine's sprites on it, and the target's reaction.

Animation and routine: 113, 114 and 115 0x080F8E3C.

The routine is a generator written as skills.py's are.  `LATE` is measured in
mGBA; the camera is not drawn and the target's answer to 0x080D8858 is taken as yes.  The reaction's
effect id is one the routine writes into its copy of the script, `EFFECTS`.
"""
from ffta.gfx.spell import _at
from ffta.gfx.spells.numbers import Num, Own
from ffta.gfx.spells.skills import CASTER, FarFist, Pose, Skill, Task

LATE = Own('late.swords', 1, 'frames the pose starts after the sprite')
LOADERS = 0x0839C354
MODELS = 0x0839C388
TILES = 0x0839C394
PALETTES = 0x0839C360
SOUNDS = 0x0839C3A0
FACING_STEPS = 0x08149D64


class Sword(Skill):
    COUNT = 2
    STANCE = Num(0x080F8F22, what='attacker pose')
    HOLDS = 0x0839C39C
    ROW = Num(0x080F8F66, what='object palette row of the sprite', most=15)
    DELAY = Num(0x080F8F8E, what='palette script delay')
    REACTION = 0x0839C36C, Num(0x080F902E, what='frames before the reaction',
                               least=0)
    EFFECTS = 0x0839C380
    NUMBER = FarFist.NUMBER
    FACING = 1

    IDS = 113, 114, 115

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = animation or self.IDS[0]
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.ANIMATION = animation
        self.index = animation - self.IDS[0]
        super().__init__(rom, animation, x, y, palette)
        self.reaction_effect = _at(rom, '<H',
                                   self.EFFECTS + 2 * self.index)[0]

    def load(self):
        entry = _at(self.rom, '<I', LOADERS + 4 * self.index)[0]
        self.load_sequence(entry, self.COUNT)

    def blade(self):
        """The engine sprite (0x080D5CC0) on the attacker, played once."""
        model = _at(self.rom, '<I', MODELS + 4 * self.index)[0]
        facing = _at(self.rom, '<B', FACING_STEPS + self.FACING)[0]
        steps = self.object_steps(model, facing)
        found = self.objects([{
            'resource': model, 'steps': steps, 'x': 0, 'y': 0,
            'base': _at(self.rom, '<H', TILES + 2 * self.index)[0],
            'palette': self.ROW, 'priority': 0, 'start': 0,
            'window': False}], (self.x, self.y), self.t + 1)
        self.oam.append(((self.t, len(self.oam)), found))
        return Task(max(found) + 1)

    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t + LATE(), self.STANCE, self.HOLDS, 1,
                    CASTER())
        blade = self.blade()
        script = self.script(
            _at(self.rom, '<I', PALETTES + 4 * self.index)[0],
            self.DELAY)
        self.song(SOUNDS + 8 * self.index)
        yield
        yield from self.ready(pose)
        address, delay = self.REACTION
        self.reacted(self.t, address, delay)
        number = Task(self.t + delay + self.NUMBER)
        yield
        yield from self.until(number, script, blade, pose)
