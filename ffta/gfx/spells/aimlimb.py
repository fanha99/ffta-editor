"""Aim: Legs and Arm (animations 170 and 171): routine 0x080FF5C8, child
0x080FF2C4.

The archer shoots, then a box with three particle objects comes over the
target and goes three ways to the limb aimed at.  A generator written as
skills.py's are; the camera is not drawn.  The units are units.py's.
"""
from ffta.gfx.spell import ATTACKER, _at, _ramp
from ffta.gfx.spells.numbers import Num, Own
from ffta.gfx.spells import units
from ffta.gfx.spells.skills import Map, NEVER, Skill

SEQUENCE = 0x0839E2BC
POSE = 0x0839E354
PARTICLES = 0x0839E2F8
PLACE = 0x088F5A48
BLEND = 0x0894D95C
SCRIPT = 0x0894AD30
SOUNDS = 0x0839E38C
WAYS = 0x0839E358
DURATIONS = 0x0839E388
REACTION_SCRIPT = 0x0839E340
FACED = Own('facing.aimlimb', 1, '170, 171: way the target faces', 0, 3)


class AimLimb(Skill):
    LOADER = SEQUENCE, Num(0x080FF622, what='loader entries')
    BEFORE = Num(0x080FF69E, what='frames after the pose event')
    AGAIN = Num(0x080FF6BE, what='frames before the targets')
    DELAY = Num(0x080FF71A, what='frames before the reaction')
    COUNT = Num(0x080FF346, what='particles count')
    ABOVE = Num(0x080FF318, what='box above the target', taken=True)
    WAIT = Num(0x080FF37C, what='frames the box stays')
    FADE = Num(0x080FF364, what='palette script delay')

    IDS = 170, 171

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = animation or self.IDS[0]
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.ANIMATION = animation
        self.index = animation - self.IDS[0]
        super().__init__(rom, animation, x, y, palette)

    def routine(self):
        yield from self.begin()
        holds = self.holds_one(POSE)
        start = self.t + 1
        self.struck(start, start, (ATTACKER[0](), ATTACKER[1]()), holds, True)
        events, length = self.pose(holds)
        event = _at(self.rom, '<4B', POSE)[1]
        stand = (ATTACKER[0](), units.STAND)
        self.stands(start + events[min(events)], stand,
                    start + length)
        yield
        while self.t < start + events[event]:
            yield
        yield from self.wait(self.BEFORE)
        yield
        yield from self.wait(self.AGAIN - 1)
        self.reacted(self.t, REACTION_SCRIPT, self.DELAY)
        child = self.spawn(self.limb())
        yield
        yield from self.until(child)
        while self.t < start + length - 1:
            yield

    def stands(self, back, unit, end):
        cycle = self.pose({}, (unit[0], unit[1] + units.Units.FACING()))[1]
        for start in range(back - back % cycle, end + cycle, cycle):
            self.struck(max(start, back), start - units.Units.LAG(), unit, {})

    def holds_one(self, entry):
        kind, event, _, delay = _at(self.rom, '<4B', entry)
        return {event: delay} if kind else {}

    def path(self, x, y):
        """The box's place on each frame of its three moves."""
        way = WAYS + 24 * self.index + 12 * (FACED() >> 1)
        out = [(x, y)]
        for leg in range(3):
            dx, dy = _at(self.rom, '<2h', way + 4 * leg)
            frames = _at(self.rom, '<B', DURATIONS + leg)[0]
            out += list(zip(_ramp(x, x + dx, frames),
                            _ramp(y, y + dy, frames)))
            x, y = x + dx, y + dy
        return out

    def limb(self):
        start = self.t
        x, y = self.x, self.y - self.ABOVE
        path = self.path(x, y)
        moving = start + self.WAIT + 1

        def place(t):
            return path[max(0, min(t - moving, len(path) - 1))]

        _, _, ax, ay = _at(self.rom, '<4B', PLACE)
        picture = self.screen_map(0x5800)

        def shown(t):
            px, py = place(t)
            return picture, ((ax - px) & 511, (ay - py) & 511)

        box = Map(start, 2, shown, NEVER)
        self.maps.append(box)
        blend = self.blend(BLEND)
        entries = [self.object_entry(PARTICLES + 24 * i)
                   for i in range(self.COUNT)]
        found = self.objects(entries, (x, y), start + 1)
        for t, pieces in found.items():
            px, py = place(t)
            found[t] = [(a0 & 0xFF00 | a0 + py - y & 0xFF,
                         a1 & 0xFE00 | a1 + px - x & 0x1FF, a2)
                        for a0, a1, a2 in pieces]
        self.oam.append(((start, len(self.oam)), found))
        script = self.script(SCRIPT, self.FADE)
        for i in range(2):
            tick, _, _, song, _ = _at(self.rom, '<H2B2H', SOUNDS + 8 * i)
            self.songs.append((start + tick, song))
        yield
        while (self.t < moving + len(path) - 1 or self.t <= max(found)
               or not blend.done(self.t) or not script.done(self.t)):
            yield
        box.close(self.t)
