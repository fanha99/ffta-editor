#!/usr/bin/env python3
"""The resources tools/screens_*.py read and write: raw, BIOS LZ77, FFTA LZSS
and 'A7' archives, with write-back into a copy of the ROM."""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arcfmt import A7Archive
from ffta_lzss import compress, decompress
from lz77 import lz77

BASE = 0x08000000
CODE_END = 0x150000
# Relocated resources go here.  build.py fills the free space from its start
# (0x08A3991C) and savefile.py hooks 0x08FFF800; this stays clear of both.
ARENA, ARENA_END = 0x08E00000, 0x08F00000


def lz77_compress(data):
    """BIOS LZ77, safe for the VRAM variant (never a distance of 1)."""
    out = bytearray(struct.pack('<I', 0x10 | len(data) << 8))
    seen = {}
    i, n = 0, len(data)
    while i < n:
        flags, chunk = 0, bytearray()
        for bit in range(8):
            if i >= n:
                break
            best, dist = 0, 0
            for j in reversed(seen.get(data[i:i + 3], ())):
                if i - j > 4096:
                    break
                if i - j < 2:
                    continue
                k = 0
                while k < 18 and i + k < n and data[j + k] == data[i + k]:
                    k += 1
                if k > best:
                    best, dist = k, i - j
                    if k == 18:
                        break
            step = best if best >= 3 else 1
            if best >= 3:
                flags |= 0x80 >> bit
                d = dist - 1
                chunk += bytes(((best - 3) << 4 | d >> 8, d & 255))
            else:
                chunk.append(data[i])
            for p in range(i, i + step):
                seen.setdefault(data[p:p + 3], []).append(p)
            i += step
        out.append(flags)
        out += chunk
    while len(out) & 3:
        out.append(0)
    return bytes(out)


def literals(rom, addr):
    """Word-aligned pointers to addr in the code region."""
    want = struct.pack('<I', addr)
    return [o for o in range(0, CODE_END, 4) if rom[o:o + 4] == want]


class Writer:
    """A copy of the ROM being modified."""

    def __init__(self, rom, builder=None):
        """With a build.RomBuilder, write into its image and free space."""
        self.src = rom
        self.builder = builder
        self.rom = bytearray(rom) if builder is None else builder.buf
        self.next = ARENA
        self.log = []

    def put(self, addr, data):
        if self.builder is not None:
            self.builder.write(addr, data)
            return
        o = addr - BASE
        self.rom[o:o + len(data)] = data

    def relocate(self, old, blob, what):
        refs = literals(self.src, old)
        if not refs:
            raise ValueError('%s grew and nothing in the code points at it, '
                             'so it cannot be moved' % what)
        if self.builder is not None:
            at = self.builder.alloc(blob)
            for r in refs:
                self.builder.repoint(BASE + r, at, expect=old)
            self.log.append('%s: moved 0x%08X -> 0x%08X (%d bytes, %d pointer(s))'
                            % (what, old, at, len(blob), len(refs)))
            return
        o = self.next - BASE
        if (self.next + len(blob) > ARENA_END
                or self.src[o:o + len(blob)] != b'\xff' * len(blob)):
            raise ValueError('no free space for %s' % what)
        self.rom[o:o + len(blob)] = blob
        for r in refs:
            struct.pack_into('<I', self.rom, r, self.next)
        self.log.append('%s: moved 0x%08X -> 0x%08X (%d bytes, %d pointer(s))'
                        % (what, old, self.next, len(blob), len(refs)))
        self.next = (self.next + len(blob) + 3) & ~3


class Resource:
    """One stored block.  .data is the decoded bytes, edited in place."""

    def __init__(self, rom, addr, codec, size=None):
        self.addr, self.codec = addr, codec
        o = addr - BASE
        if codec == 'raw':
            data, self.packed = rom[o:o + size], size
        elif codec == 'lz77':
            data, self.packed = lz77(rom, o)
        elif codec == 'ffta':
            data, self.packed = decompress(rom, o)
        elif codec == 'a7':
            self.arc = A7Archive(rom, addr)
            self.entries = [self.arc.decode(i) for i in range(self.arc.count)]
            data, self.packed = b''.join(self.entries), self.arc.total
        else:
            raise ValueError(codec)
        self.original = bytes(data)
        self.data = bytearray(data)

    def store(self, w, force=False):
        """Write the block back if it changed.  Returns True if it did."""
        data = bytes(self.data)
        if data == self.original and not (force and self.codec != 'raw'):
            return False
        name = '%s 0x%08X' % (self.codec, self.addr)
        if self.codec == 'raw':
            # only the changed bytes: a few raw blocks overlap their neighbours
            for i, (a, b) in enumerate(zip(self.original, data)):
                if a != b:
                    w.put(self.addr + i, data[i:i + 1])
        elif self.codec == 'a7':
            self._store_a7(w, data, force)
        else:
            blob = (lz77_compress if self.codec == 'lz77' else compress)(data)
            back = (lz77 if self.codec == 'lz77' else decompress)(blob, 0)[0]
            if back != data:
                raise AssertionError('%s: compressor round trip failed' % name)
            if len(blob) <= self.packed:
                w.put(self.addr, blob)
                w.log.append('%s: recompressed in place, %d of %d bytes'
                             % (name, len(blob), self.packed))
            else:
                w.relocate(self.addr, blob, name)
        return True

    def _store_a7(self, w, data, force):
        """Changed entries become literal runs; the codebook moves with them."""
        arc, pos, body = self.arc, 0, []
        mode = arc.codebook()[0]
        for i, old in enumerate(self.entries):
            new = data[pos:pos + len(old)]
            pos += len(old)
            if new == old and not force:
                body.append(bytes(arc.entry(i)))
                continue
            e = bytearray(struct.pack('>H', len(new)) if mode == 3 else b'')
            for k in range(0, len(new), 128):
                run = new[k:k + 128]
                e.append(0x80 | (len(run) - 1))
                e += run
            body.append(bytes(e))
        head = 8 + 4 * len(body)
        offs, at = [], head
        for e in body:
            offs.append(at)
            at += len(e)
        at4 = (at + 3) & ~3
        book = w.src[arc.addr - BASE + arc.total:][:4 + 1024 + 34]
        blob = (b'A7' + struct.pack('>HI', len(body), at4)
                + b''.join(struct.pack('>I', x) for x in offs)
                + b''.join(body) + bytes(at4 - at) + book)
        w.relocate(arc.addr, blob, 'a7 0x%08X' % arc.addr)
