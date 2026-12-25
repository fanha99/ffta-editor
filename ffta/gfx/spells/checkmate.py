"""Checkmate (139): routine 0x080FBC1C.  The attacker's pose, then a
picture on a rotated background over the target that stretches by two tables of
scales, with a palette script and the target's reaction."""
from ffta.gfx.spell import ATTACKER, SWING, _at, bg_affine
from ffta.gfx.spells.numbers import Num
from ffta.gfx.spells.skills import ONCE, AirRender, Pose, Turned


class Checkmate(AirRender):
    ANIMATION = 139
    LOADER = 0x0839CF58, 3
    ENTRIES = 0x0839CF90, Num(0x080FBCDE, what='attacker pose entries')
    AIM = Num(0x080FBD04, what='frames from the pose to the picture')
    PICTURE = 0x088F5AFC
    BLEND = 0x0894DA80
    FLASH = 0x0894848C
    FLASH_DELAY = Num(0x080FBD8C, what='palette script delay')
    REACTION = 0x0839CF7C, Num(0x080FBDA6,
                               what='frames before the reaction', least=0)
    HOLD = Num(0x080FBDC0, what='frames before the stretch')
    ACROSS, DOWN = 0x0839CF9C, 0x0839D014
    LAST = Num(0x080FBE30, what='last scale of the stretch', most=59)

    def stand(self):
        return ATTACKER[1]()

    def swing(self):
        return SWING()

    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.stand(), *self.ENTRIES)
        self.spawn(self.swung(pose))
        yield
        yield from self.ready(pose)
        yield from self.wait(self.AIM - 1)
        began = self.t
        picture = Turned(began, [self.affine_screen(0x5800)])
        self.turned.append(picture)
        texture = _at(self.rom, '<2B', self.PICTURE + 2)
        self.stretch(picture, texture, ONCE, ONCE)
        self.blend(self.BLEND)
        script = self.script(self.FLASH, self.FLASH_DELAY)
        self.reacted(began, *self.REACTION)
        self.song(0x0839CF94)
        yield
        yield from self.wait(self.HOLD)
        count = self.LAST + 1
        across = _at(self.rom, '<%dh' % count, self.ACROSS)
        down = _at(self.rom, '<%dh' % count, self.DOWN)
        picture.cells *= self.t + count - began
        for sx, sy in zip(across, down):
            self.stretch(picture, texture, sx, sy)
            picture.end = self.t
            yield
        yield from self.until(pose, script)

    def stretch(self, picture, texture, sx, sy):
        picture.matrices[self.t] = bg_affine(texture, (self.x, self.y),
                                             (sx, sy), 0)
