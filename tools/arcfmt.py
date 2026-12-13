#!/usr/bin/env python3
"""FFTA's two generic archive containers, read off the ROM's own readers.

Offset archive - func_080071A8, with its count from func_080071E4:

    +0  u8   type    (2 selects u16 offsets, anything else u32)
    +2  u16  count
    +4  count offsets, each relative to +4

    func_080071A8(archive, i) returns archive + 4 + offset[i], or 0 when i is
    past the count, which is where the layout above comes from.

'A7' archive - func_08005318, all fields big-endian:

    +0  u8 'A', u8 '7'
    +2  u16  count
    +4  u32  total size of the archive
    +8  u32 x count, each the offset of an entry from the archive start

    Entry i runs to the next offset, the last to the total size. Both readers
    are self-checking: offset[0] has to equal the directory's own length,
    which is 4 + 4*count here and 8 + 4*count for 'A7'. A random 'A7' in the
    ROM fails that within a few bytes.

The payload of an 'A7' entry is *not* decoded here. func_08005318 hands each
entry to func_080051C4 together with a pointer just past the archive, so the
entries share a codebook that sits there; that codec has not been written yet.
Entries whose length is exactly 1 + 2*48 are stored plainly and `colors()`
reads those.
"""
import struct

BASE = 0x08000000


def _u32le(rom, o):
    return struct.unpack_from('<I', rom, o)[0]


def _u16le(rom, o):
    return struct.unpack_from('<H', rom, o)[0]


def _u16be(rom, o):
    return struct.unpack_from('>H', rom, o)[0]


def _u32be(rom, o):
    return struct.unpack_from('>I', rom, o)[0]


class OffsetArchive:
    """func_080071A8's container."""

    def __init__(self, rom, addr):
        self.rom = rom
        self.addr = addr
        o = addr - BASE
        self.type = rom[o]
        self.count = _u16le(rom, o + 2)
        self.width = 2 if self.type == 2 else 4
        self.base = o + 4
        read = _u16le if self.width == 2 else _u32le
        self.offsets = [read(rom, self.base + i * self.width)
                        for i in range(self.count)]

    def check(self):
        """The directory's own length must be where the first entry starts."""
        want = self.count * self.width
        if not self.offsets or self.offsets[0] != want:
            return 'first offset %d, expected %d' % (
                self.offsets[0] if self.offsets else -1, want)
        for i in range(1, self.count):
            if self.offsets[i] < self.offsets[i - 1]:
                return 'offset %d goes backwards' % i
        if self.base + self.offsets[-1] > len(self.rom):
            return 'last offset past end of ROM'
        return None

    def entry_offset(self, i):
        return self.base + self.offsets[i]

    def entry_addr(self, i):
        return self.entry_offset(i) + BASE


class A7Archive:
    """func_08005318's container."""

    def __init__(self, rom, addr):
        self.rom = rom
        self.addr = addr
        o = addr - BASE
        self.magic = rom[o:o + 2]
        self.count = _u16be(rom, o + 2)
        self.total = _u32be(rom, o + 4)
        self.offsets = [_u32be(rom, o + 8 + 4 * i) for i in range(self.count)]
        self.o = o

    def check(self):
        if self.magic != b'A7':
            return 'no A7 magic'
        want = 8 + 4 * self.count
        if not self.offsets or self.offsets[0] != want:
            return 'first offset %d, expected %d' % (
                self.offsets[0] if self.offsets else -1, want)
        for i in range(1, self.count):
            if self.offsets[i] < self.offsets[i - 1]:
                return 'offset %d goes backwards' % i
        if self.offsets[-1] > self.total or self.o + self.total > len(self.rom):
            return 'runs past the archive'
        return None

    def entry(self, i):
        s = self.offsets[i]
        e = self.offsets[i + 1] if i + 1 < self.count else self.total
        return self.rom[self.o + s:self.o + e]

    def codebook_addr(self):
        """Where func_08005318 points func_080051C4 for the shared codebook."""
        return self.addr + self.total

    PLAIN_LEN = 1 + 2 * 48

    def colors(self, i, n=48):
        """The entry's colours, for entries that are stored plainly.

        Returns None when the entry is shorter than 1 + 2*n, which means it
        went through func_080051C4's codec and we cannot read it yet.
        """
        raw = self.entry(i)
        if len(raw) < 1 + 2 * n:
            return None
        body = raw[1:]
        out = []
        for k in range(n):
            v = body[2 * k] | body[2 * k + 1] << 8
            out.append(((v & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3))
        return out


def find_a7(rom):
    """Every 'A7' archive in the ROM that passes its own check."""
    out = []
    pos = rom.find(b'A7')
    while pos != -1:
        if pos % 4 == 0:
            try:
                a = A7Archive(rom, pos + BASE)
                if 0 < a.count < 4096 and a.check() is None:
                    out.append(a)
            except Exception:
                pass
        pos = rom.find(b'A7', pos + 1)
    return out


if __name__ == '__main__':
    import sys
    rom = open(sys.argv[1], 'rb').read()
    arcs = find_a7(rom)
    print("'A7' archives that pass the self-check: %d" % len(arcs))
    print('  entries in all: %d   bytes: %d'
          % (sum(a.count for a in arcs), sum(a.total for a in arcs)))
    for a in sorted(arcs, key=lambda x: -x.total)[:8]:
        print('  0x%08X  %4d entries  %7d B  codebook at 0x%08X'
              % (a.addr, a.count, a.total, a.codebook_addr()))
