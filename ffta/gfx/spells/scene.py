"""The ability effects a scene's `clip` plays on a unit: effect 0x16B + n - 1,
the last variant of an ability's routine, with the unit of the clip's record
(0x083A8194) as caster and target.

    effect(rom, clip, x, y, palette)    (x, y): that unit on the screen,
                                        palette: the map's 256 colours

gives a spell (frames(), compose(), sounds()).  Frame 0 is the one the first
thing shows; the loader's frames and the unit's pose before are the caller's.

29  effect 391 of Ultima (0x08115D74): only the particles that gather on the
    unit, and their song
33  effect 395 of Break (0x080E5F50)
34  effect 396 of Expert Guard (0x080E9554)
"""
from ffta.gfx.spells import guard, shatter, ultima


def effect(rom, clip, x=120, y=96, palette=None):
    if clip not in _CLIPS:
        raise ValueError('clip %d is not written here' % clip)
    return _CLIPS[clip](rom, None, x, y, palette)


_CLIPS = {29: ultima.Gather, 33: shatter.SceneBreak,
          34: guard.SceneGuard}
CLIPS = tuple(_CLIPS)
