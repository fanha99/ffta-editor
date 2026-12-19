#!/usr/bin/env python3
"""GBA BIOS LZ77 (SWI 0x11/0x12) decompressor and compressor.

Importable: `from lz77 import lz77`.
Run directly to probe fftadecomp's rom_layout.json asset segments:
    lz77.py <rom> <rom_layout.json>
"""
import json, sys


def lz77(buf, off=0):
    """Decode the BIOS LZ77 stream at buf[off]. Returns (data, bytes_consumed)."""
    if buf[off] != 0x10:
        raise ValueError(f"not LZ77: header byte 0x{buf[off]:02X} at 0x{off:X}")
    size = buf[off+1] | buf[off+2] << 8 | buf[off+3] << 16
    p = off + 4
    out = bytearray()
    while len(out) < size:
        flags = buf[p]; p += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                b0, b1 = buf[p], buf[p+1]; p += 2
                n = (b0 >> 4) + 3
                disp = (((b0 & 0xF) << 8) | b1) + 1
                if disp > len(out):
                    raise ValueError("backref before start of output")
                for _ in range(n):
                    out.append(out[-disp])
            else:
                out.append(buf[p]); p += 1
    return bytes(out[:size]), p - off


def compress(data):
    """BIOS LZ77 stream for `data`.  Matches reach at least 2 bytes back, so
    the result is also safe to unpack straight into VRAM."""
    data = bytes(data)
    n = len(data)
    out = bytearray([0x10, n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF])
    chains, i, at, bit = {}, 0, 0, 8
    while i < n:
        if bit == 8:
            at, bit = len(out), 0
            out.append(0)
        best, disp = 0, 0
        for pos in reversed(chains.get(data[i:i + 3], ())[-64:]):
            if i - pos > 0x1000:
                break
            if i - pos < 2:
                continue
            length, cap = 0, min(18, n - i)
            while length < cap and data[pos + length] == data[i + length]:
                length += 1
            if length > best:
                best, disp = length, i - pos
        if best >= 3:
            out[at] |= 0x80 >> bit
            out += bytes([((best - 3) << 4) | ((disp - 1) >> 8),
                          (disp - 1) & 0xFF])
            step = best
        else:
            out.append(data[i])
            step = 1
        for k in range(i, min(i + step, n - 2)):
            chains.setdefault(data[k:k + 3], []).append(k)
        i += step
        bit += 1
    out += b'\0' * (-len(out) % 4)
    return bytes(out)


def _probe(rom_path, layout_path):
    rom = open(rom_path, 'rb').read()
    segs = json.load(open(layout_path))['segments']
    BASE = 0x08000000
    for kind in ('asset_compressed', 'asset_gfx'):
        group = [s for s in segs if s['name'] == kind]
        ok = fail = 0
        for s in group:
            try:
                lz77(rom, int(s['rom_start'], 16) - BASE)
                ok += 1
            except Exception:
                fail += 1
        print(f"{kind:18s} n={len(group):4d}  LZ77 ok={ok:4d}  fail={fail:4d}")


if __name__ == '__main__':
    _probe(sys.argv[1], sys.argv[2])
