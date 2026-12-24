"""The console's colour arithmetic, on 5-bit channels and BGR555 words."""
import numpy as np


def scaled(c, percent):
    """A 5-bit channel at `percent` of its colour: 0 black, 100 as it is,
    200 white."""
    if percent == 200:
        return 31
    return min(31, c * percent // 100)


def between(a, b, k, n):
    """`k` of `n` steps from `a` to `b`, to the nearest, halves toward `a`."""
    step = (abs(b - a) * k * 2 + n - 1) // (2 * n)
    return a + step if b >= a else a - step


def blend(top, under, eva, evb):
    """The alpha blend of BGR555 words, or uint16 or wider arrays of them:
    `eva` sixteenths of top and `evb` of under added, each channel cut to 31."""
    out = 0
    for at in (0, 5, 10):
        c = ((top >> at & 31) * eva + (under >> at & 31) * evb) >> 4
        c = np.minimum(c, 31) if isinstance(c, np.ndarray) else min(c, 31)
        out |= c << at
    return out
