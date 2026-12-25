"""The summons (0x080F082C, animations 66..73): the card panel, the
creature's appearance and attack, and the end.  A creature is one class with
`appear` and `attack`."""

from ffta.gfx.spell import ATTACKER, _at, _ramp
from ffta.gfx.spells.numbers import Num, Own
from ffta.gfx.spells.skills import NEVER, Map, Skill, Task

LOADERS = 0x0839A358
COUNTS = 0x0839A378
PANELS = 0x0839A3C0
END_FROM = 0x0839A4E4
END_TO = 0x0839A4E8
END_Y = 0x0839A4EC
PANEL_SOUND = 0x0839A4D4
END_SOUND = 0x0839A4DC
SINES = 0x08149568
TARGET_Y = Own('summon.target_y', 120,
               'screen y of the target once the camera has moved')
POSE = Own('summon.pose', 0x98,
           'animation the summoner holds, before the facing')


class Panel:
    """The card panel: where it is, its sequence and its priority."""

    def __init__(self):
        self.pieces = {}
        self.priority = 0
        self.sequence, self.since = 0, 0
        self.shown = True


class Summon(Skill):
    FIRST = 66
    TILE = Num(0x080F0C60, what='first tile of the panel', shift=2)
    RADIUS = Num(0x080F0CD8, what='radius the panels start at')
    ORBIT = Num(0x080F0CDC, 0x080F0CEA, what='frames of the orbit')
    ANGLE_FROM = Num(0x080F0CE8, what='angle the panels start at')
    ANGLE_TO = Num(0x080F0CE2, what='angle the panels end at', shift=1)
    X = Num(0x080F0CB8, 0x080F0B3C, what='x of the panel')
    Y = Num(0x080F0CBA, 0x080F0B46, what='y of the panel')

    def load(self):
        self.y = TARGET_Y()
        kind = self.ANIMATION - self.FIRST
        self.load_sequence(_at(self.rom, '<I', LOADERS + 4 * kind)[0],
                           _at(self.rom, '<B', COUNTS + kind)[0])
        self.card = _at(self.rom, '<I', PANELS + 4 * kind)[0]

    def piece(self, cell, x, y, priority):
        pieces = []
        for a0, a1, n, px, py in self.object_cell(self.card, cell):
            pieces.append(((a0 & 0xFF00) | (y + py) & 0xFF,
                           (a1 & 0xFE00) | (x + px) & 0x1FF,
                           self.TILE + n + (priority << 10)
                           + (self.ROW << 12)))
        return pieces

    def panel_cell(self):
        """The cell of the panel's sequence now."""
        age = self.t - self.panel.since
        steps = self.object_steps(self.card, self.panel.sequence)
        for cell, frames in steps:
            if age < frames:
                return cell
            age -= frames
        return steps[-1][0]

    def orbit(self):
        """0x080F0BFC: four panels spiral in, then one stays."""
        rom, began = self.rom, self.t
        length = self.ORBIT
        radius = [self.RADIUS] + _ramp(self.RADIUS, 0, length)
        angle = [self.ANGLE_FROM] + _ramp(self.ANGLE_FROM,
                                               self.ANGLE_TO, length)
        sine = [v for v, in (_at(rom, '<h', SINES + 2 * i)
                             for i in range(320))]
        self.song(PANEL_SOUND)
        yield
        while self.t - began <= length:
            k = self.t - began
            if k & 1:
                found = []
                for i in range(4):
                    a = angle[k] + 64 * i & 255
                    x = ((-sine[a + 64]) * radius[k] >> 8) + self.X
                    y = (sine[a] * radius[k] >> 8) + self.Y
                    depth = (y * 2 + 128 & 255) - 128
                    found.append((depth, i, self.piece(
                        0, x, y, self.panel.priority)))
                self.panel.pieces[self.t + 1] = [
                    p for _, _, one in sorted(found) for p in one]
            yield
        self.spawn(self.show_panel())

    def show_panel(self):
        while self.panel.shown:
            self.panel.pieces[self.t + 1] = self.piece(
                self.panel_cell(), self.X, self.Y,
                self.panel.priority)
            yield

    def toggle(self):
        self.panel.priority = self.turn
        self.turn ^= 1

    def toggling(self, creature):
        """`creature` phase by phase, the panel's priority turned about each
        frame after its first; its last frame is this one."""
        next(creature)
        yield
        for _ in creature:
            self.toggle()
            yield
        self.toggle()

    def leave(self):
        """0x080F0D58: four panels in turn over one another."""
        cell = self.panel_cell()
        self.panel.shown = False
        self.song(END_SOUND)
        rows = [(_at(self.rom, '<h', END_Y + 2 * i)[0], i,
                 _at(self.rom, '<B', END_FROM + i)[0],
                 _at(self.rom, '<B', END_TO + i)[0]) for i in range(4)]
        yield
        for timer in range(max(end for _, _, _, end in rows)):
            self.panel.pieces[self.t + 1] = [
                p for y, i, start, end in sorted(rows)
                if start <= timer < end and not (timer - start) & 1
                for p in self.piece(cell, self.X, y, 0)]
            yield
        yield

    def screen_particles(self, table, count, x, y):
        """Particle objects (0x080D6098) at a point of the screen."""
        end = self.t
        for i in range(count):
            entry = self.object_entry(table + 24 * i)
            found = self.objects([entry], (x, y), self.t + 1)
            self.oam.append(((self.t + entry['start'], len(self.oam)), found))
            end = max(end, max(found) + 1)
        return Task(end)

    def screen_box(self, layer, offset, place, x, y):
        """A map of the loader with the anchor of `place` at a point of the
        screen (0x080D7220)."""
        _, _, ax, ay = _at(self.rom, '<4B', place)
        picture = self.screen_map(offset), ((ax - x) & 511, (ay - y) & 511)
        one = Map(self.t, layer, lambda t: picture, NEVER)
        self.maps.append(one)
        return one

    def script_at(self, address, delay=None, row=None):
        """A palette script, moved to palette `row` (0x080D47C8)."""
        part = (address, delay)
        if row is not None:
            first = self._commands(address)[0]
            part += (first & ~0xF0 | row << 4,)
        found = self.scripts([part])
        self.lines.append([{self.t + k: v for k, v in found.items()}, None])
        return Task(self.t + self.script_length(address, delay))

    def routine(self):
        self.panel, self.turn = Panel(), 0
        self.oam.append(((-1, 0), self.panel.pieces))
        self.struck(0, 0, (ATTACKER[0](), POSE() + (ATTACKER[1]() & 3)), {})
        yield from self.begin()
        yield
        orbit = self.spawn(self.orbit())
        yield from self.until(orbit)
        yield from self.toggling(self.appear())
        yield
        self.toggle()
        self.panel.sequence, self.panel.since = 1, self.t
        length = sum(n for _, n in self.object_steps(self.card, 1))
        yield
        self.toggle()
        while self.t - self.panel.since <= length:
            yield
        yield from self.toggling(self.attack())
        yield
        self.toggle()
        yield
        end = self.spawn(self.leave())
        yield
        yield from self.until(end)


class Shiva(Summon):
    ANIMATION = 69
    BOX_X = Num(0x080F1770, what="x of Shiva's picture")
    BOX_Y = Num(0x080F1774, what="y of Shiva's picture")
    AT_X = Num(0x080F25A8, 0x080F25E2, what='x of the ice')
    AT_Y = Num(0x080F25AC, what='y of the ice particles')
    MAP_Y = Num(0x080F25D6, what='y of the ice picture')
    DELAY = Num(0x080F17C6, what='palette script delay')

    def appear(self):
        """0x080F173C."""
        self.screen_box(2, 0x5800, 0x088F54A0, self.BOX_X,
                        self.BOX_Y)
        blend = self.blend(0x0894D69C)
        scripts = [self.script_at(0x0894959C, row=self.ROW),
                   self.script_at(0x089495FC, row=self.ROW),
                   self.script_at(0x0894B268),
                   self.script_at(0x08948634),
                   self.script_at(0x08948684, self.DELAY)]
        self.song(0x0839A574)
        yield
        yield from self.until(blend)
        yield from self.until(*scripts)
        self.off(2)

    def attack(self):
        """0x080F2574."""
        x = self.AT_X
        ice = self.screen_particles(0x0839A79C, 2, x, self.AT_Y)
        self.screen_box(3, 0x5000, 0x088F5B4C, x, self.MAP_Y)
        blend = self.blend(0x0894DAE0, 8)
        script = self.script_at(0x0894B3B0, row=self.ROW + 1)
        self.song(0x0839A8B8, 2)
        yield
        yield from self.until(blend)
        yield from self.until(script)
        self.off(3)
        yield from self.until(ice)
