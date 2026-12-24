"""Fireshot, Boltshot and Iceshot (animations 231..233): the routines of Fire,
Thunder and Blizzard (0x080E7F4C, 0x080E8384, 0x080E87C0) with another start.

The attacker first strikes its pose (0x080DDF68); a few frames after the
pose's event the spell's child is started on the target, as for the spell of
the first strength.  The units are units.py's.
"""
from ffta.gfx.spell import ATTACKER, SWING, Burst, Frame
from ffta.gfx.spells.blizzard import Blizzard
from ffta.gfx.spells.fire import Fire
from ffta.gfx.spells.numbers import Num, Own
from ffta.gfx.spells.thunder import Thunder


class Shot:
    """The spell, variant 0, after the attacker's pose."""

    ANIMATION = POSES = 0           # the two {type, event, repeat, delay}
    SETUP = Own('setup.shot', 1, '231..233: frame the pose starts on')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, self.ANIMATION):
            raise ValueError('animation %s is not of this routine' % animation)
        super().__init__(rom, None, x, y, palette)
        self.under = list(palette or [0] * 256)     # before the child's colours

    def _ready(self):
        """The frame the pose shows its event."""
        events, _ = self.pose(Burst.holds(self, self.POSES))
        return self.SETUP + events[2]

    def _lead(self):
        """Frames before the spell's first."""
        return self._ready() + self.AFTER + 2

    def frames(self):
        ready, lead = self._ready(), self._lead()
        before = []
        for t in range(lead):
            f = Frame()
            f.bg_palette, f.obj_palette = list(self.under), list(self.obj_base)
            f.flash = (0, 0, 0)
            f.sounds = [SWING()] if t == ready + 1 else []
            before.append(f)
        rest = super().frames()
        self.hits = {lead + at: (script, delay, lead + began)
                     for at, (script, delay, began) in self.hits.items()}
        self.struck(self.SETUP, self.SETUP, (ATTACKER[0](), ATTACKER[1]()),
                    Burst.holds(self, self.POSES), True)
        rest[0].bg_palette = list(self.under)
        return before + rest


class Fireshot(Shot, Fire):
    ANIMATION, POSES = 231, 0x08397CFC
    AFTER = Num(0x080E8070, what='frames after the pose')


class Boltshot(Shot, Thunder):
    ANIMATION, POSES = 232, 0x08397F90
    AFTER = Num(0x080E84A8, what='frames after the pose')


class Iceshot(Shot, Blizzard):
    ANIMATION, POSES = 233, 0x08398200
    AFTER = Num(0x080E892C, what='frames after the pose')
