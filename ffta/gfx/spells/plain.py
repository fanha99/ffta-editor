"""Skills that are only particle objects, palette scripts and songs on the
target (animations 151, 180, 225, 226, 230, 253, 257): routines 0x080FE7BC,
0x081007F0, 0x0810471C, 0x0810482C, 0x0810522C, 0x081064A4, 0x08106AF4.

Each loads its tiles, for 151 and 180 has the attacker take its pose and waits
for an event of it, then starts everything at once.  The attacker and the
target's reaction are not drawn.
"""
from ffta.gfx.spell import SWING, Frame, Spell, _at, boxed

SETUP = 1                   # the frame it starts on

# animation: loader (sequence, entries), particle objects (table, count),
# songs (table, events), pose (entries, animation facing 0, swing sound,
# frames waited after it) and palette scripts
TABLE = {
    151: ((0x0839DC84, 4), (0x0839DCB4, 3), (0x0839DD18, 1),
          (0x0839DD10, 0x34, False, 0), ()),
    180: ((0x0839E8B8, 3), (0x0839E8DC, 4), (0x0839E954, 3),
          (0x0839E950, 0x6C, True, 20), (0x0894848C,)),
    225: ((0x0839F5E4, 2), (0x0839F5FC, 3), (0x0839F658, 2), None, ()),
    226: ((0x0839F690, 3), (0x0839F6B4, 2), (0x0839F6F8, 2), None, ()),
    230: ((0x0839F8C0, 3), (0x0839F8E4, 7), (0x0839F9A0, 2), None, ()),
    253: ((0x083A03C0, 3), (0x083A03E4, 3), (0x083A0440, 3), None, ()),
    257: ((0x083A0720, 4), (0x083A0750, 3), (0x083A07AC, 3), None, ()),
}


class Plain(Spell):
    IDS = tuple(TABLE)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = self.IDS[0] if animation is None else animation
        if animation not in TABLE:
            raise ValueError('animation %d is not of this routine' % animation)
        (self.loader, self.table, self.songs, self.attack,
         self.colours) = TABLE[animation]
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(*self.loader)

    def _particles(self):
        table, count = self.table
        return [self.object_entry(table + 24 * i) for i in range(count)]

    def _times(self):
        """(frame the pose shows its event, the one the pose stops on, the
        one the objects and songs are made on)."""
        if not self.attack:
            return None, 0, SETUP
        entries, animation, _, wait = self.attack
        number = _at(self.rom, '<4B', entries)[1]
        events, length = self.pose(self.holds(entries), (31, animation + 1))
        ready = SETUP + events[number]
        return ready, SETUP + length, ready + wait

    def sounds(self):
        ready, _, begin = self._times()
        out = [(ready + 1, SWING)] if self.attack and self.attack[2] else []
        table, count = self.songs
        for i in range(count):
            tick, _, _, song, _ = _at(self.rom, '<H2B2H', table + 8 * i)
            out.append((begin + tick, song))
        return out

    def frames(self):
        _, over, begin = self._times()
        objects = self.objects(self._particles(), begin=begin + 1)
        scripts = {begin + t: v for t, v in
                   self.scripts([(s, None) for s in self.colours]).items()}
        sounds, bg, flash, out = self.sounds(), list(self.bg_base), (0, 0, 0), []
        for t in range(max(max(objects) + 2, max(scripts, default=0) + 1,
                           over)):
            f = Frame()
            for first, colours, add in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
                flash = add or flash
            f.bg_palette, f.flash = list(bg), flash
            f.obj_palette = list(self.obj_base)
            f.objects = objects.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return [('particles %d' % (i + 1), boxed(
            [self.object_dots(e, k)
             for k in dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(self._particles())]
