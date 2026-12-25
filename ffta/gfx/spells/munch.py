"""Munch (284): routine 0x0810ADF4.  The attacker's own pose with particles
on the target, the target's item pictured over it, and particles where it
goes; then the reaction."""
from ffta.core.arcfmt import A7Archive
from ffta.gfx import icons
from ffta.gfx.spell import _at
from ffta.gfx.spells import units
from ffta.gfx.spells.numbers import Num, Own
from ffta.gfx.spells.skills import Pose, Skill

UNIT_COLOURS = 0x08419D60
ICON_CELL = 0x083954B8
MUNCHER = Own('caster.munch', 12, 'sprite set posing for Munch')


class Munch(Skill):
    ANIMATION = 284
    LOADER = 0x083A1D64, 4
    DIRECTIONS = 0x08149F04
    EATEN = 0x083A1DC4, Num(0x0810B056, what='particles count')
    ENTRIES = 0x083A1E1C, 1
    SOUNDS = 0x083A1E20, 0x083A1E28
    SCRIPT = 0x0894A76C
    DELAY = Num(0x0810B010, what='delay of the colour script')
    POSE = Num(0x0810AEEE, what='attacker animation')
    TILE = 0x3D3
    ROW = 8
    ABOVE = Num(0x0810AFCA, what='the item from the target, down')
    BLINK = Num(0x0810AFEA, what='frames the item blinks')
    ITEM = Own('munch.item', 1, '284: item the target loses', 0, 375)
    REACTION = 0x083A1DF4, Num(0x0810B0A0, what='frames before the reaction',
                               least=0)

    def picture(self):
        """The item's icon in the object tiles and its colours."""
        data = A7Archive(self.rom, icons.ICONS).decode(self.ITEM)
        at = 0x10000 + 32 * self.TILE
        self.vram[at:at + len(data)] = data
        bank = icons.nibble(self.rom, icons.NIBBLES, self.ITEM)
        colours = _at(self.rom, '<16H', UNIT_COLOURS + 32 * bank)
        first = 256 + 16 * self.ROW + 1
        self.lines.append(({self.t + 1: [(first, colours[1:], None)]}, None))
        return list(colours[1:])

    def pieces(self):
        a0, a1, a2 = _at(self.rom, '<3H', ICON_CELL + 2)
        return [((a0 & 0xFF00) | (a0 + self.y + self.ABOVE) & 0xFF,
                 (a1 & 0xFE00) | (a1 + self.x) & 0x1FF,
                 a2 + self.TILE + (self.ROW << 12))]

    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.POSE, *self.ENTRIES, MUNCHER())
        yield
        yield from self.ready(pose)
        table = _at(self.rom, '<I',
                    self.DIRECTIONS + 4 * units.Units.FACING())[0]
        particles = self.particles(table, 1)
        self.song(self.SOUNDS[0])
        yield
        yield from self.until(particles)
        if self.ITEM:
            colours = self.picture()
            shown, start = {}, self.t
            self.oam.append(((self.t, len(self.oam)), shown))
            yield
            for t in range(start + 1, start + self.BLINK + 1):
                if not (t - start) & 1:
                    shown[t] = self.pieces()
            yield from self.wait(self.BLINK - 1)
            at = 16 * self.ROW + 1
            kept = self.obj_base[at:at + 15]
            self.obj_base[at:at + 15] = colours
            script = self.script(self.SCRIPT, self.DELAY)
            self.obj_base[at:at + 15] = kept
            self.song(self.SOUNDS[1])
            first = self.t + 1
            yield
            yield from self.until(script)
            for t in range(first, self.t + 1):
                shown[t] = self.pieces()
            particles = self.particles(*self.EATEN)
            yield
            yield from self.until(particles)
        self.reacted(self.t, self.REACTION[0] + 20 * (not self.ITEM),
                     self.REACTION[1])
        yield
        while not pose.done(self.t):
            yield
