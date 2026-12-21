"""Spell animations.

assets  who plays what; dump and apply their colours and tiles
fire    Fire, Fira, Firaga played in Python (one file per routine)
thunder Thunder, Thundara, Thundaga
blizzard  Blizzard, Blizzara, Blizzaga
cure      Cure, Cura, Curaga
life      Life, Full-Life, Revive
holy      Holy
water     Water
barrier   Barrier
aero      Aero, White Wind
blind     Blind
astra     Astra
poison    Poison

The part the routines share is ffta/gfx/spell.py.
"""

import importlib

# animation id -> (module, class) of the routines that are written
_FILES = {**{a: ('cure', 'Cure') for a in (2, 3, 4)},
          **{a: ('life', 'Life') for a in (6, 7, 102)},
          12: ('holy', 'Holy'),
          13: ('barrier', 'Barrier'),
          16: ('water', 'Water'),
          **{a: ('aero', 'Aero') for a in (17, 303)},
          19: ('blind', 'Blind'),
          59: ('astra', 'Astra'), 64: ('poison', 'Poison'),
          **{a: ('fire', 'Fire') for a in (24, 25, 26)},
          **{a: ('thunder', 'Thunder') for a in (27, 28, 29)},
          **{a: ('blizzard', 'Blizzard') for a in (30, 31, 32)}}
PLAYABLE = tuple(sorted(_FILES))


def effect(rom, animation, x=120, y=96, palette=None):
    """The player of animation id `animation`, its target at (x, y)."""
    if animation not in _FILES:
        raise ValueError('animation %d is not written yet' % animation)
    module, name = _FILES[animation]
    made = getattr(importlib.import_module('ffta.gfx.spells.' + module), name)
    return made(rom, animation, x, y, palette)
