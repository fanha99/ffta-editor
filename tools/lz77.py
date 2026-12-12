#!/usr/bin/env python3
"""GBA BIOS LZ77 (SWI 0x11/0x12) decompressor.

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
