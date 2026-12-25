"""Yellow Clip (337, 0x0811A7C0) and Yellow Card (339, 0x0811A97C): a map
sprite that moves up or down to the target while a blend sequence runs."""
from ffta.gfx.spells.numbers import Num
from ffta.gfx.spells.skills import Skill


def glide(start, end, frames):
    """The positions of 0x080E0608 / 0x080E064C, the start first."""
    step, distance = (-1, start - end) if end < start else (1, end - start)
    current, error, out = start, frames >> 1, [start]
    for _ in range(frames):
        error -= distance
        while error < 0:
            current += step
            error += frames
        out.append(current)
    return out


class Card(Skill):
    """The sprite, the blend and the sounds; then the target's reaction."""
    def rise(self):
        yield from self.begin()
        yield
        path = glide(*(self.y + d for d in self.span()), self.FRAMES)
        began = self.t

        def place(t):
            return self.x, path[max(0, min(t - began - 1, len(path) - 1))]

        picture = self.sprite(self.MODEL, self.TILE, place=place)
        fade = self.blend(self.BLEND)
        return picture, fade

    def close(self, picture, fade):
        yield from self.until(fade, picture)
        picture.close(self.t - 1)


class YellowClip(Card):
    ANIMATION = 337
    LOADER = 0x083A6774, 2
    MODEL, BLEND = 0x088F3334, 0x0894DE94
    TILE = Num(0x0811A8D4, what='tile of the sprite', code='H', most=1023)
    UNDER = Num(0x0811A860, what='pixels under the unit at the start')
    FRAMES = Num(0x0811A86A, what='frames moving')
    FLASH = Num(0x0811A8AE, what='flash effect')
    SOUND = 0x083A678C

    def span(self):
        return self.UNDER, 0

    def routine(self):
        picture, fade = yield from self.rise()
        self.flashed(self.t, self.FLASH)
        self.song(self.SOUND, 2)
        yield
        yield from self.close(picture, fade)


class YellowCard(Card):
    ANIMATION = 339
    LOADER = 0x083A67B4, 2
    MODEL, BLEND = 0x088F3604, 0x0894DEA8
    TILE = Num(0x0811AA46, what='tile of the sprite', shift=2)
    OVER = Num(0x0811AA1E, what='pixels over the unit at the start')
    UNDER = Num(0x0811AA24, what='pixels under the unit at the end')
    FRAMES = Num(0x0811AA2A, what='frames moving')
    SOUNDS = 0x083A67E0, 0x083A67E8
    REACTION = 0x083A67CC, Num(0x0811AAF0, what='frames before the reaction',
                               least=0)

    def span(self):
        return self.OVER, self.UNDER

    def routine(self):
        picture, fade = yield from self.rise()
        self.song(self.SOUNDS[0])
        yield
        yield from self.close(picture, fade)
        self.reacted(self.t, *self.REACTION)
        self.song(self.SOUNDS[1])
        yield
