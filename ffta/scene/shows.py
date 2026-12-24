"""The `clip` effects a scene plays from their files
(ffta.scene.effectfiles): one module an effect family, each with

    CLIPS                           the `clip` numbers it plays
    of(data, n)                     the Show of `clip n`, or None when the
                                    export lacks its files

A Show gives `actors` (ids, the one it is placed on first), `length` (frames
of the clip), `sounds` [(frame, song)], `act(stage, units, k)` (what it does to
the units `k` frames after the instruction) and `player(x, y, colours)`: a
Spell for the unit at (x, y) of the screen, and its frames.
"""
from ffta.scene import arrivalfx
from ffta.scene import departfx
from ffta.scene import descentfx
from ffta.scene import grimoirefx
from ffta.scene import quenchfx
from ffta.scene import raysfx
from ffta.scene import recolourfx
from ffta.scene import ripplefx
from ffta.scene import ritualfx
from ffta.scene import shatterfx
from ffta.scene import swallowfx
from ffta.scene import whiteoutfx

_MODULES = (swallowfx, arrivalfx, raysfx, ritualfx, departfx,
            grimoirefx, recolourfx, whiteoutfx,
            ripplefx, shatterfx, quenchfx, descentfx)
CLIPS = {n: module for module in _MODULES for n in module.CLIPS}


def of(data, n):
    """The Show of `clip n`, None when there is none or its files lack."""
    module = CLIPS.get(n)
    return module and data._once(('show', n), lambda: module.of(data, n))
