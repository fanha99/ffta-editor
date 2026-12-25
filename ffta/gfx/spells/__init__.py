"""Spell animations.

assets  who plays what; dump and apply their colours and tiles
fire    Fire, Fira, Firaga played in Python (one file per routine)
thunder Thunder, Thundara, Thundaga
blizzard  Blizzard, Blizzara, Blizzaga
cure      Cure, Cura, Curaga
esuna     Esuna
autolife  Auto-Life, Aura
silence   Silence
stop      Stop, Stillness
flare     Flare
meteor    Meteor
gigaflare  Giga Flare, Explode
raising   Raise
bio       Bio
protect   Shell, Protect
reflect   Reflect
life      Life, Full-Life, Revive
holy      Holy
water     Water
barrier   Barrier
aero      Aero, White Wind
blind     Blind
astra     Astra
poison    Poison
sleep     Sleep
speed     Slow, Haste
matra     Matra Magic
judge     Judge, Judge Sword
death     Death, LV5 Death
swords    Fire, Bolt and Ice Sword
summon    the summons: the shared part and Shiva
twister   Twister, Sandstorm
beastmaster  the Beastmaster's skills
lvspells  LV? S-Flare, LV?D Holy
blowup    Meltdown, Blowup
bind      Bind
cards     Yellow Clip and Yellow Card: a moving sprite
heartrender Heart Render: the attacker goes and returns
checkmate  Checkmate: a picture stretched on a rotated background
munch     Munch: the target's item over it
aim       Aim: Armor, Weapon and Wallet
aimlimb   Aim: Legs, Arm
steal     the Thief's Steal skills
breaks    Powerbreak and the other breaks
potion    Potion, Hi-Potion, X-Potion
veils     the five Veils
morph     the Morpher's morphs
gadgeteer  the Gadgeteer's skills
subdue  Subdue, Drop Weapon, Hunting
confushot  Confushot to Stopshot
mogguard  Mog Guard, Mog Shield
dispel    Dispel, Holy Sign
sensor    Sensor, Blitz, Mog Peek, Take Aim
greased   Greased Bolt, Faster
ultima    the Ultima attacks
plain     skills of particle objects, palette scripts and songs only
skills    Nurse and the skills of one pose and a child a target
casting   the casting effect before a spell (no animation id; `before`)

The part the routines share is ffta/gfx/spell.py.
"""

import importlib

_FILES = {**{a: ('cure', 'Cure') for a in (2, 3, 4)},
          5: ('esuna', 'Esuna'), 8: ('autolife', 'AutoLife'),
          96: ('autolife', 'AutoLife'),
          **{a: ('life', 'Life') for a in (6, 7, 102)},
          61: ('death', 'Death'),
          279: ('death', 'Level5Death'),
          **{a: ('protect', 'Protect') for a in (9, 10)},
          12: ('holy', 'Holy'),
          13: ('barrier', 'Barrier'),
          16: ('water', 'Water'),
          **{a: ('aero', 'Aero') for a in (17, 303)},
          19: ('blind', 'Blind'), 20: ('raising', 'Raise'), 22: ('bio', 'Bio'), 33: ('sleep', 'Sleep'),
          36: ('reflect', 'Reflect'), 38: ('stop', 'Stop'),
          313: ('stop', 'Stop'), 41: ('silence', 'Silence'),
          63: ('flare', 'Flare'), 62: ('meteor', 'Meteor'),
          **{a: ('gigaflare', 'GigaFlare') for a in (21, 312)},
          59: ('astra', 'Astra'), 64: ('poison', 'Poison'),
          **{a: ('speed', 'Speed') for a in (35, 42)},
          283: ('matra', 'Matra'),
          **{a: ('judge', 'Judge') for a in (14, 334, 338)},
          **{a: ('twister', 'Twister') for a in (273, 278)},
          **{a: ('fire', 'Fire') for a in (24, 25, 26)},
          **{a: ('thunder', 'Thunder') for a in (27, 28, 29)},
          **{a: ('blizzard', 'Blizzard') for a in (30, 31, 32)},
          **{a: ('beastmaster', 'Beastmaster') for a in range(186, 199)},
          **{a: ('steal', 'Steal') for a in range(160, 168)},
          **{a: ('breaks', 'Breaks')
             for a in (75, 76, 77, 78, 120, 138, 142, 289)},
          **{a: ('potion', 'Potion') for a in range(247, 250)},
          **{a: ('veils', 'Veil') for a in range(146, 151)},
          **{a: ('morph', 'Morph') for a in range(199, 208)},
          **{a: ('gadgeteer', 'Gadgeteer') for a in range(239, 247)},
          **{a: ('subdue', 'Subdue') for a in (87, 92, 181)},
          **{a: ('confushot', 'Confushot') for a in range(234, 239)},
          **{a: ('mogguard', 'MogGuard') for a in (130, 133)},
          **{a: ('dispel', 'Dispel') for a in (11, 104)},
          **{a: ('aimlimb', 'AimLimb') for a in (170, 171)},
          **{a: ('lvspells', 'LvSpell') for a in (300, 306)},
          266: ('blowup', 'Blowup'), 98: ('blowup', 'Meltdown'),
          318: ('heartrender', 'HeartRender'), 139: ('checkmate', 'Checkmate'),
          284: ('munch', 'Munch'),
          335: ('bind', 'Bind'),
          337: ('cards', 'YellowClip'), 339: ('cards', 'YellowCard'),
          **{a: ('sensor', 'Sensor') for a in (81, 134, 112, 174)},
          **{a: ('greased', 'Greased') for a in (83, 175)},
          **{a: ('ultima', 'Ultima') for a in (23, 116, 136, 159, 183, 315)},
          15: ('shatter', 'Break'),
          **{a: ('guard', 'Guard') for a in (37, 97)},
          **{a: ('oblivion', 'Oblivion') for a in (152, 182)},
          **{a: ('breath', 'Breath') for a in (124, 125, 126)},
          **{a: ('timed', 'Timed')
             for a in (74, 86, 90, 108, 178, 282, 111, 118, 132, 135, 140, 169, 177,
                       215, 216, 217, 224, 228, 250, 252, 254, 255, 256, 258,
                       259, 270, 271, 274, 286, 288, 293, 298, 302, 304,
                       336)},
          **{a: ('plain', 'Plain')
             for a in (79, 82, 109, 151, 172, 176, 180, 225, 226, 230,
                       253, 257, 261, 280, 285)}}
_FILES.update({a: ('aim', 'Aim') for a in range(220, 223)})
_FILES.update({231: ('shot', 'Fireshot'), 232: ('shot', 'Boltshot'),
               233: ('shot', 'Iceshot'),
               297: ('devilgaze', 'DevilGaze'),
               251: ('elixir', 'Elixir'),
               260: ('cureall', 'Cureall'),
               65: ('toad', 'Toad')})
_FILES.update({85: ('skills', 'Nurse'),
               95: ('skills', 'MowDown'),
               99: ('skills', 'Whirlwind'),
               100: ('skills', 'EarthRender'),
               329: ('skills', 'Firestream'),
               105: ('skills', 'AirRender'),
               131: ('skills', 'MogLance'),
               106: ('skills', 'FarFist'),
               327: ('skills', 'BreathOfGod'),
               107: ('skills', 'AirBlast'),
               110: ('skills', 'WildSwing'),
               117: ('skills', 'Warcry'),
               127: ('skills', 'Wyrmkiller'),
               184: ('skills', 'Sidewinder'),
               128: ('skills', 'BangaaCry'),
               141: ('skills', 'Swallowtail'),
               143: ('skills', 'Piercethrough'),
               113: ('swords', 'Sword'),
               114: ('swords', 'Sword'),
               115: ('swords', 'Sword'),
               69: ('summon', 'Shiva')})
PLAYABLE = tuple(sorted(_FILES))


def effect(rom, animation, x=120, y=96, palette=None):
    """The player of animation id `animation`, its target at (x, y)."""
    if animation not in _FILES:
        raise ValueError('animation %d is not written yet' % animation)
    module, name = _FILES[animation]
    made = getattr(importlib.import_module('ffta.gfx.spells.' + module), name)
    return made(rom, animation, x, y, palette)


def before(rom, animation, x=120, y=96, palette=None):
    """The casting effect the battle plays before animation id `animation`
    (effect 0x159, started at 0x080A6A30), on a caster at (x, y); None for
    none, or for a kind that is not written."""
    from ffta.gfx.spells import assets, casting
    word = assets.read_animations(rom)[animation - 1]['param']
    if word == 0x7FFF or word >> 12 or word >> 8 in (0xB, 0xD) \
            or word & 0xFF not in casting.KINDS:
        return None
    return casting.Casting(rom, word, x, y, palette)
