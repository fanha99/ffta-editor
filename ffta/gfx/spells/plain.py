"""Skills that are only particle objects, palette scripts and songs on the
target (animations 79, 82, 109, 151, 172, 176, 180, 225, 226, 230, 253, 257,
261, 280, 285): routines 0x080F33A4, 0x080F3B00, 0x080F8C38, 0x080FE7BC,
0x080FF76C, 0x080FFCC0, 0x081007F0, 0x0810471C, 0x0810482C, 0x0810522C,
0x081064A4, 0x08106AF4, 0x08107130, 0x0810A55C, 0x0810B0DC.

Each loads its tiles, most have the attacker take its pose and wait for an
event of it, then start everything at once.  The units are
units.py's; the reaction of these skills is not drawn.
"""
from ffta.gfx.spell import ATTACKER, SWING, Frame, Spell, _at
from ffta.gfx.spells.numbers import Num, Own, read as number



# animation: loader (sequence, entries), particle objects (table, count),
# songs (table, events), pose (entries, animation facing 0, swing sound,
# frames waited after it, then if not the first the entry whose event it waits
# for and if not the captured caster's the sprite set posing) and palette
# scripts.  261, 280, 285 are monsters' skills (Goblin, Antlion, Tonberry; the
# captured caster has no such animation).  172 and 79 have other objects for a target that
# is not shown (0x080DD580); that is left out
TABLE = {
    79: ((0x0839AAFC, 3), (0x0839AB20, Num(0x080F34B2)), (0x0839AB6C, Num(0x080F34D0)),
         (0x0839AB64, 0x6C, True, 0), ()),
    82: ((0x0839AD48, 4), (0x0839AD78, Num(0x080F3BEC)), (0x0839ADDC, Num(0x080F3C58)),
         (0x0839ADD4, 0x28, False, 0), (0x0894AD30,)),
    109: ((0x0839C230, 2), (0x0839C248, Num(0x080F8D66)), (0x0839C2AC, Num(0x080F8D8E)),
          (0x0839C2A4, 0x6C, False, Own('wait.109', 3, '109: starts after, frames')), (0x0894ABF0,)),
    151: ((0x0839DC84, 4), (0x0839DCB4, Num(0x080FE896)), (0x0839DD18, Num(0x080FE8CC)),
          (0x0839DD10, 0x34, False, 0), ()),
    172: ((0x0839E3C0, 2), (0x0839E3D8, 1), (0x0839E420, 1),
          (0x0839E41C, 0x6C, True, Own('wait.172', 32, '172: starts after, frames')), ()),
    176: ((0x0839E540, 3), (0x0839E564, Num(0x080FFE02)), (0x0839E5DC, Num(0x080FFE4C)),
          (0x0839E5D8, 0x6C, True, Own('wait.176', 26, '176: starts after, frames')), (0x0894A5F0, 0x0894AC40)),
    180: ((0x0839E8B8, 3), (0x0839E8DC, Num(0x08100904)), (0x0839E954, Num(0x08100944)),
          (0x0839E950, 0x6C, True, Num(0x081008B4)), (0x0894848C,)),
    225: ((0x0839F5E4, 2), (0x0839F5FC, Num(0x081047AE)), (0x0839F658, Num(0x081047E4)), None, ()),
    226: ((0x0839F690, 3), (0x0839F6B4, Num(0x081048BE)), (0x0839F6F8, Num(0x081048F4)), None, ()),
    230: ((0x0839F8C0, 3), (0x0839F8E4, Num(0x081052BE)), (0x0839F9A0, Num(0x081052F4)), None, ()),
    253: ((0x083A03C0, 3), (0x083A03E4, Num(0x08106536)), (0x083A0440, Num(0x0810656C)), None, ()),
    257: ((0x083A0720, 4), (0x083A0750, Num(0x08106B86)), (0x083A07AC, Num(0x08106BBC)), None, ()),
    261: ((0x083A0A38, 3), (0x083A0A5C, Num(0x08107226)), (0x083A0B34, Num(0x0810725C)),
          (0x083A0B30, 0x54, False, 0, 0, Own('caster.261', 88, '261: sprite set of its caster')), ()),
    280: ((0x083A1B9C, 3), (0x083A1BC0, Num(0x0810A656)), (0x083A1C38, Num(0x0810A690)),
          (0x083A1C34, 0x5C, False, 0, 0, Own('caster.280', 93, '280: sprite set of its caster')), ()),
    285: ((0x083A1E48, 2), (0x083A1E60, Num(0x0810B1D2)), (0x083A1E94, Num(0x0810B208)),
          (0x083A1E8C, 0x54, False, 0, 1, Own('caster.285', 95, '285: sprite set of its caster')), ()),
}


def numbers():
    """[(Num, animation, what it is)] of TABLE."""
    out = []
    for animation, (_, table, songs, attack, _) in TABLE.items():
        for value, what in ((table[1], 'particles count'),
                            (songs[1], 'sound count'),
                            (attack and attack[3], 'starts after, frames')):
            if isinstance(value, Num):
                out.append((value, animation, what))
    return out


class Plain(Spell):
    SETUP = Own('setup.plain', 1, 'frame the skills of objects start on')
    IDS = tuple(TABLE)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = self.IDS[0] if animation is None else animation
        if animation not in TABLE:
            raise ValueError('animation %d is not of this routine' % animation)
        (self.loader, self.table, self.songs, self.attack,
         self.colours) = TABLE[animation]
        read = lambda v: number(rom, v)
        self.table = tuple(map(read, self.table))
        self.songs = tuple(map(read, self.songs))
        self.attack = self.attack and tuple(map(read, self.attack))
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
            return None, 0, self.SETUP
        entries, animation, _, wait, *rest = self.attack
        entry, unit = (rest + [0, ATTACKER[0]()][len(rest):])[:2]
        number = _at(self.rom, '<4B', entries + 4 * entry)[1]
        events, length = self.pose(self.holds(entries), (unit, animation + 1))
        ready = self.SETUP + events[number]
        return ready, self.SETUP + length, ready + wait

    def sounds(self):
        ready, _, begin = self._times()
        out = [(ready + 1, SWING())] if self.attack and self.attack[2] else []
        table, count = self.songs
        for i in range(count):
            tick, _, _, song, _ = _at(self.rom, '<H2B2H', table + 8 * i)
            out.append((begin + tick, song))
        return out

    def frames(self):
        _, over, begin = self._times()
        if self.attack:
            entries, animation, swings, _, *rest = self.attack
            entry, unit = (rest + [0, ATTACKER[0]()][len(rest):])[:2]
            self.struck(self.SETUP, self.SETUP, (unit, animation + 1),
                        self.holds(entries), bool(swings))
        objects = self.objects(self._particles(), begin=begin + 1)
        scripts = {begin + t: v for t, v in
                   self.scripts([(s, None) for s in self.colours]).items()}
        sounds, flash, out = self.sounds(), (0, 0, 0), []
        colours_now = list(self.bg_base) + list(self.obj_base)
        for t in range(max(max(objects) + 2, max(scripts, default=0) + 1,
                           over)):
            f = Frame()
            for first, colours, add in scripts.get(t, ()):
                colours_now[first:first + len(colours)] = colours
                flash = add or flash
            f.bg_palette, f.flash = colours_now[:256], flash
            f.obj_palette = colours_now[256:]
            f.objects = objects.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out
