#!/usr/bin/env python3
"""FFTA's own LZSS-family codec (the one func_0800543C implements).

Written from the documented stream format, not ported from any source:
  header   big-endian u32 = decompressed length
  commands
    c & 0x80   len = ((c>>3)&15)+3          disp = ((c&7)<<8) + b + 1
    c & 0x40   len = (c&63)+1               literal run, len bytes follow
    c & 0x20   len = (c&31)+2               zero fill
    c & 0x10   h = b; len = ((c&15) | ((h>>2)&0x30)) + 4
                                            disp = (((h&63)<<8) | b) + 1
    c == 0     len = b+5;  h = b;           disp = ((h<<8) | b) + 1
    c == 1     len = b+3                    0xFF fill
    c == 2     len = b+3                    zero fill
Back-references copy byte by byte, so they may overlap their own output.
"""


def decompress(buf, off=0, limit=1 << 22):
    size = int.from_bytes(buf[off:off+4], 'big')
    if size > limit:
        raise ValueError(f"implausible output size {size}")
    p = off + 4
    out = bytearray()

    def backref(disp, length):
        if disp > len(out):
            raise ValueError("back-reference before start of output")
        for _ in range(length):
            out.append(out[-disp])

    while len(out) < size:
        c = buf[p]; p += 1
        if c & 0x80:
            disp = ((c & 7) << 8) + buf[p] + 1; p += 1
            backref(disp, ((c >> 3) & 15) + 3)
        elif c & 0x40:
            n = (c & 63) + 1
            out += buf[p:p+n]; p += n
        elif c & 0x20:
            out += b'\0' * ((c & 31) + 2)
        elif c & 0x10:
            h = buf[p]; p += 1
            n = ((c & 15) | ((h >> 2) & 0x30)) + 4
            disp = (((h & 63) << 8) | buf[p]) + 1; p += 1
            backref(disp, n)
        elif c == 0:
            n = buf[p] + 5; p += 1
            h = buf[p]; p += 1
            disp = ((h << 8) | buf[p]) + 1; p += 1
            backref(disp, n)
        elif c == 1:
            out += b'\xff' * (buf[p] + 3); p += 1
        elif c == 2:
            out += b'\0' * (buf[p] + 3); p += 1
        else:
            raise ValueError(f"unknown command 0x{c:02X} at 0x{p-1:X}")
    return bytes(out[:size]), p - off
