"""BGR555 words and the (r, g, b) a PNG or the screen holds.  No NumPy: the
tools that only extract and build use it too."""


def rgb(word):
    """(r, g, b) of 0..255 from a BGR555 word."""
    return tuple(c << 3 | c >> 2
                 for c in (word & 31, word >> 5 & 31, word >> 10 & 31))


def word(colour):
    """The BGR555 word of an (r, g, b)."""
    r, g, b = colour[:3]
    return r >> 3 | g >> 3 << 5 | b >> 3 << 10


def same(a, b):
    """Whether two (r, g, b) are one colour of the GBA.  PNGs exported before
    have other low bits."""
    return word(a) == word(b)
