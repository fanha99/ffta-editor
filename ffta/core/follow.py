"""Where an image has a block that a build moved.

    at = Follow(image, reference)
    at.follow(0x083E105C)       # its address in the image

`reference` is an image whose code still names the blocks by the addresses the
tools know (the shipped ROM, or the one a build started from): a moved block is
found by the word the image now has at the places that name it.
"""
import struct

from ffta.core.memo import of_rom

B = 0x08000000
CODE_END = 0x150000             # literals the game's code reads


@of_rom
def _literals(rom):
    """{word: [where the code has it]} of the words that are addresses."""
    found = {}
    for i, v in enumerate(struct.unpack_from('<%dI' % (CODE_END // 4), rom)):
        if B <= v < B + 0x2000000:
            found.setdefault(v, []).append(B + 4 * i)
    return found


class Follow:
    def __init__(self, rom, ref=None):
        self.rom = rom
        self.ref = rom if ref is None else ref
        self._same = self.rom == self.ref

    def follow(self, address):
        if self._same:
            return address
        for at in _literals(self.ref).get(address, ()):
            now = struct.unpack_from('<I', self.rom, at - B)[0]
            if now != address and B <= now < B + len(self.rom):
                return now
        return address
