"""`clip 29`, `33` and `34` of a scene: an ability's effect on the unit of the
clip's record (effects 391, 395, 396).  The effect is the spell player's
(ffta.gfx.spells.scene); here is which unit it goes on and when.  Frames count
from the `clip` instruction.

LEAD is the loader's frames; `clip 29` then has the unit strike as its weapon
does (the game's action 7: animation by the weapon's kind, here the sword of
the one unit the table names) and starts at the second event of those pictures.
The weapon is a sprite set of its own, under the unit, on the same clock
(func_0809836C); which one is measured (`strike.set`, the sword's).  The unit stands at the picture before the first event while the effect runs (as
seen; the pose's own stop is 30 frames at its second, func_080DDA94).
"""
from ffta.gfx.spell import _at
from ffta.gfx.spells import scene

CUES = 0x083A8194           # 4 bytes a `clip`: kind, actors
CLIPS = scene.CLIPS
OR_ELSE = 3                 # record kind: the first actor there is
POSE = {29: 21}             # the unit's animation before the effect
SWING = 1                   # the weapon's animation in action 7
EVENT = 2                   # of its pictures: the one the effect starts at


def units(rom, n):
    """The actors of clip `n`'s record, the one to use first."""
    kind, first, second = _at(rom, '<3B', CUES + 4 * (n - 1))
    return (first, second) if kind == OR_ELSE else (first,)


def image(data):
    """The image the effects are read from, None when the play image lacks
    them (an export made before them)."""
    rom = data.effect_image()
    if rom is None:
        return None
    lacking = any(rom[at:at + 4] == b'\xff' * 4 for at in
                  (CUES + 4 * (n - 1) - 0x08000000 for n in CLIPS))
    return None if lacking else rom


def record(rom):
    """Read all this reads beyond the effects', for ffta.playdata."""
    for n in CLIPS:
        units(rom, n)
