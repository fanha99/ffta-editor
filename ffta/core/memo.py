"""What was last read of a ROM, kept while the same image is asked for again."""
import functools


def of_rom(function):
    """function(rom) once for the same `bytes` object.  Anything else (a
    builder's bytearray, the recorder of playdata) is read every time.  The
    result is shared: callers do not change it."""
    last = [None, None]

    @functools.wraps(function)
    def kept(rom):
        if type(rom) is not bytes:
            return function(rom)
        if rom is not last[0]:
            last[0], last[1] = None, function(rom)
            last[0] = rom
        return last[1]

    return kept
