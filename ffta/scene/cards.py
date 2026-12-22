"""The full screen cards of `picture` (func_0812C4E4, task 0x0812BD4C): the
staff roll's pages, a background blended over the scene.

`picture delay fade_in n hold fade_out notify` shows page `n` of the table
`0x083A832C`: nothing for `delay` frames, in over `fade_in`, `hold` frames at
full, out over `fade_out`.  The screen's darkening is off meanwhile.  The last
page (16) then waits for A in the game; a preview goes on.
"""

LAST_STEP = 16


def _ramp(k, frames):
    """The game's linear step (0x080076F4) from 0 to 16, `k` steps in."""
    if k >= frames:
        return LAST_STEP
    return min(LAST_STEP, (LAST_STEP * k + frames - frames // 2) // frames)


def length(delay, fade_in, hold, fade_out):
    """Frames a `picture` that waits takes."""
    return max(delay, 2) + fade_in + max(hold, 2) + fade_out + 5


def eva(since, delay, fade_in, hold, fade_out):
    """Sixteenths of the card on screen `since` frames after the instruction,
    or None when the card is not there."""
    k = since - 2 - max(delay, 2)
    if k < -max(delay, 2) or k > fade_in + 1 + max(hold, 2) + fade_out + 1:
        return None
    if k <= 0:
        return 0
    if k <= fade_in:
        return _ramp(k, fade_in)
    k -= fade_in + 1 + max(hold, 2)
    if k <= 0:
        return LAST_STEP
    return LAST_STEP - _ramp(k, fade_out)
