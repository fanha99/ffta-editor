"""Aim: Armor, Weapon and Wallet (animations 220..222): routine 0x08103E14.

The picture of the thing aimed at (the item's icon, or the coin) blinks beside
the unit with a sight over it, the archer shoots, the picture moves over the
target's head and bursts.  The units are units.py's.
"""
from ffta.core.arcfmt import A7Archive
from ffta.gfx import icons
from ffta.gfx.spell import ATTACKER, SWING, Frame, Spell, _at
from ffta.gfx.spells.numbers import Num, Own

FIRST = 220
SEQUENCE = 0x0839F31C, 7
BUBBLE_ENTRY, PICTURE_ENTRY = 1, 4
BUBBLE, COIN = 0x08502630, 0x085028E0
OFFSETS = 0x08149E30
PARTICLES, TARGET, COINS = 0x0839F370, 0x0839F3A0, 0x0839F3D0
POSES = 0x0839F424
UNIT_COLOURS = 0x08419D60
SCRIPT = 0x0894A76C
SOUND, FOUND, COINSOUND = 0x0839F428, 0x0839F430, 0x0839F438
REACTIONS = 0x0839F3E8


class Aim(Spell):
    IDS = range(FIRST, FIRST + 3)
    SETUP = Own('setup.aim', 1, '220..222: frame the pose starts on')
    ARMOR = Own('aim.armor', 288, '220: item pictured', 1, 374)
    WEAPON = Own('aim.weapon', 1, '221: item pictured', 1, 374)
    FACING = Own('aim.facing', 1, '220..222: way the attacker faces', 0, 3)
    BLINK = Num(0x08103FB6, what='bubble palette row, frames of the first blink')
    ROW = Num(0x08103F4C, what='palette row of the picture')
    ABOVE = Num(0x08103F40, what='the picture above the target')
    AGAIN = Num(0x0810409E, what='frames of the second blink')
    SHOWN = Num(0x08104112, what='frames from the pose to the picture')
    MOVED = Num(0x08104190, what='the moved picture above the target')
    FADE = Num(0x081041A0, what='frames the picture waits to fade')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + tuple(self.IDS):
            raise ValueError('animation %d is not of this routine' % animation)
        self.kind = (FIRST if animation is None else animation) - FIRST
        super().__init__(rom, x, y, palette)

    def _tile(self, entry):
        dest = _at(self.rom, '<I', SEQUENCE[0] + 12 * entry + 8)[0]
        return (dest - 0x06010000) >> 5, dest - 0x06000000

    def load(self):
        self.load_sequence(*SEQUENCE)
        if self.kind < 2:
            item = (self.ARMOR, self.WEAPON)[self.kind]
            data = A7Archive(self.rom, icons.ICONS).decode(item)
            at = self._tile(PICTURE_ENTRY)[1]
            self.vram[at:at + len(data)] = data
            bank = icons.nibble(self.rom, icons.NIBBLES, item)
            colours = _at(self.rom, '<16H', UNIT_COLOURS + 32 * bank)
            self.obj_base[16 * self.ROW + 1:16 * self.ROW + 16] = colours[1:]

    def _piece(self, resource, tile, row, x, y):
        return [((a0 & 0xFF00) | (y + py) & 0xFF,
                 (a1 & 0xFE00) | (x + px) & 0x1FF,
                 (tile + n + (row << 12)) & 0xFFFF)
                for a0, a1, n, px, py in self.object_cell(resource, 0)]

    def _picture(self, x, y):
        tile = self._tile(PICTURE_ENTRY)[0]
        if self.kind == 2:
            return self._piece(COIN, tile, self.ROW, x, y)
        return [((y - 8) & 0xFF, 0x4000 | (x - 8) & 0x1FF,
                 tile + (self.ROW << 12))]

    def _entries(self, address, count):
        return [self.object_entry(address + 24 * i) for i in range(count)]

    def _times(self):
        """(particles of the cast, their end, the picture hidden, shown, the
        burst)."""
        first = self.objects(self._entries(PARTICLES, 2), begin=-1)
        done = max(first) + 2
        hidden = done + self.AGAIN
        ready = hidden + self.SETUP + self.pose(self.holds(POSES))[0][3]
        shown = ready + self.SHOWN
        burst = shown + self.script_length(SCRIPT, self.FADE)
        return first, done, hidden, shown, burst

    def sounds(self):
        _, _, hidden, shown, burst = self._times()
        swing = self.pose(self.holds(POSES))[0][0]
        out = self.song_events(SOUND)
        out += [(hidden + self.SETUP + swing, SWING())]
        out += [(shown + t, s) for t, s in self.song_events(FOUND)]
        if self.kind == 2:
            out += [(burst + t, s) for t, s in self.song_events(COINSOUND)]
        return out

    def frames(self):
        first, done, hidden, shown, burst = self._times()
        entries = self._entries(TARGET, 2)
        if self.kind == 2:
            entries += self._entries(COINS, 1)
        second = self.objects(entries, begin=burst)
        end = max(second) + 1
        scripts = {shown - 1 + t: v
                   for t, v in self.scripts([(SCRIPT, self.FADE)]).items()}
        offset = _at(self.rom, '<h', OFFSETS + 2 * self.FACING)[0]
        near = self.x + offset, self.y + self.ABOVE
        over = self.x, self.y + self.MOVED
        bubble = self._piece(BUBBLE, self._tile(BUBBLE_ENTRY)[0], self.BLINK,
                             self.x, self.y)
        colours, out = list(self.bg_base) + list(self.obj_base), []
        for t in range(end + 1):
            f = Frame()
            for at, line, _ in scripts.get(t, ()):
                colours[at:at + len(line)] = line
            f.bg_palette, f.obj_palette = colours[:256], colours[256:]
            f.objects = first.get(t, []) + second.get(t, [])
            if t < hidden:
                blink, length = (t - done, self.AGAIN) if t >= done \
                    else (t + 1, self.BLINK)
                if blink >= length or blink & 1:
                    f.objects += self._picture(*near) + bubble
            elif shown <= t < burst:
                f.objects += self._picture(*over)
            out.append(f)
        caster = ATTACKER[0]()
        self.struck(hidden + self.SETUP, hidden + self.SETUP,
                    (caster, ATTACKER[1]()), self.holds(POSES), True)
        self.struck(shown + 1, shown + 1 - self.pose({})[1],
                    (caster, ATTACKER[1]()), {})
        self.reacted(end, REACTIONS + 20 * self.kind, 0)
        return out
