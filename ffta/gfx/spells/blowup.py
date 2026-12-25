"""Meltdown and Blowup (0x080F6520): the caster blows up."""
from .numbers import Num
from .skills import CASTER, Pose, Skill

SEQUENCE = 0x0839B800
ENTRIES = Num(0x080F65B8, what='loader entries')
PLACE = 0x088F58EC
MODEL = 0x088EF6CC
BEFORE = 0x0894A07C, 0x0894A0B0
AFTER = 0x0894A0E8, 0x0894AAB0
BLEND = 0x0894D69C
FIRST_SONG, BOX_SONG, BLOW_SONG, LAST_SONG = (0x0839B8BC, 0x0839B8C4,
                                              0x0839B8CC, 0x0839B8D4)


class Blowup(Skill):
    ANIMATION = 266
    LOADER = SEQUENCE, ENTRIES
    POSE = Num(0x080F6622, what='attacker pose')
    HELD = Num(0x080F6638, what='event')
    FREED = Num(0x080F67EE, what='event')
    FRAMES = Num(0x080F67A2, what='frames before the pose goes on')
    BASE = Num(0x080F673A, what='first tile', shift=2)
    ROW = Num(0x080F6740, what='palette row', most=15)
    DELAY = Num(0x080F6762, what='palette script delay')
    FIRST = 0x0839B848, Num(0x080F6772, what='particles count')
    LAST = 0x0839B860, Num(0x080F683C, what='particles count')

    def routine(self):
        yield from self.begin()
        pose = self.stand()
        yield
        if pose:
            yield from self.ready(pose)
            yield
        self.box(PLACE)
        scripts = [self.script(a) for a in BEFORE]
        blend = self.blend(BLEND)
        self.song(BOX_SONG)
        yield
        yield from self.until(*scripts)
        self.off(2)
        picture = self.sprite(MODEL, self.BASE, self.ROW)
        scripts = [self.script(AFTER[0]), self.script(AFTER[1], self.DELAY)]
        first = self.particles(*self.FIRST)
        self.song(BLOW_SONG)
        frames = self.FRAMES if pose else 0
        yield
        while True:
            if frames:
                frames -= 1
                if not frames:
                    pose.resume(self.t, (2, self.FREED, 0, 0))
            if picture.done(self.t):
                self.off(2)
                if all(one.done(self.t) for one in [blend] + scripts):
                    break
            yield
        last = self.particles(*self.LAST)
        self.song(LAST_SONG)
        yield
        yield from self.until(first, last)

    def stand(self):
        self.song(FIRST_SONG)
        return Pose(self, self.t, self.POSE, [(2, self.HELD, 0, 0)], None,
                    CASTER())


class Meltdown(Blowup):
    ANIMATION = 98
    POSE = Num(0x080F6602, what='attacker pose')

    def stand(self):
        Pose(self, self.t, self.POSE, [], None)
