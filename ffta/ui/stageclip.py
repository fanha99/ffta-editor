"""The scene effects a `clip` instruction plays (battle animations).  Only
effects 45 and 46 are drawn: 45 takes the map and the sky down to half their
brightness, 46 brings them back; the units stay as they are.  The level lasts
until the other one, or the next `setmap`.

    table = shade(stage)            None, or a byte table for bytes.translate
    image = shaded(image, table)    a map layer in those colours
    value = table[channel]          a sky channel

Each 5-bit channel goes between c and c >> 1 by the game's integer ramp over
20 frames, the first step 3 frames after the instruction.
"""
from PySide6.QtGui import QImage

DARKEN, RESTORE = 45, 46
FRAMES = 20
LATE = 2                        # frames from the instruction to step 0


def _level(stage):
    """(effect, frames since it) of the last 45 or 46 on this map, or None."""
    for frame, _, name, args, _ in reversed(stage.seen):
        if name == 'setmap':
            break
        if name == 'clip' and args[0] in (DARKEN, RESTORE):
            return args[0], stage.frame - frame
    return None


def _ramp(start, target, step):
    """The value `step` of FRAMES frames from start to target."""
    gone = -((FRAMES // 2 - abs(target - start) * step) // FRAMES)
    return start + (gone if target > start else -gone)


def shade(stage):
    """The table that colours the map and the sky on this frame, or None."""
    found = _level(stage)
    if found is None:
        return None
    effect, since = found
    step = max(0, min(FRAMES, since - LATE))
    if (effect == DARKEN and not step) or (effect == RESTORE and step == FRAMES):
        return None
    table = bytearray(256)
    for value in range(256):
        c = value >> 3
        ends = (c, c >> 1) if effect == DARKEN else (c >> 1, c)
        table[value] = _ramp(*ends, step) << 3
    return bytes(table)


def shaded(image, table):
    """`image` (32 bits a pixel) through `table`, its alpha kept."""
    if table is None:
        return image
    data = bytearray(bytes(image.constBits()))
    alpha = data[3::4]
    data = data.translate(table)
    data[3::4] = alpha
    return QImage(bytes(data), image.width(), image.height(),
                  image.format()).copy()
