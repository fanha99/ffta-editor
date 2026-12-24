#!/usr/bin/env python3
"""Rebuild FFTA's BG tilemap (two 64x64 layers in one 0x4000-byte buffer).

Stream format: docs/formats/maps.md ("BG tilemap").
"""
import struct, sys
from ffta.core.lz77 import lz77

BASE, TABLE, REC, COUNT = 0x08000000, 0x08569104, 0x58, 162
TOFF = TABLE - BASE
BUF = 0x4000


def composite(buf, res):
    """func_0801ED24 with screen0 == screen1 == 0 (the unclipped path)."""
    header = struct.unpack_from('<I', res, 0)[0]
    has_table = header & 0x80000000
    wide = header & 0x40000000
    table_off = header & 0x0FFFFFFF
    p = 4
    while True:
        offset = res[p] | res[p+1] << 8
        p += 2
        d = offset
        if has_table:
            count = res[p]; p += 1
            for _ in range(count):
                if wide:
                    idx = res[p] | res[p+1] << 8; p += 2
                else:
                    idx = res[p]; p += 1
                e = table_off + idx * 2
                if e + 2 > len(res):
                    raise ValueError(f"table index {idx} out of range")
                pair = res[e] | res[e+1] << 8
                if pair & 0x8000:
                    hi = res[e+2] | res[e+3] << 8
                    pair = ((pair | (hi << 16)) & 0x7fff7fff)
                else:
                    pair = pair | ((pair + 1) << 16)
                if d + 4 <= BUF:
                    struct.pack_into('<I', buf, d, pair & 0xFFFFFFFF)
                d += 4
        else:
            count = (res[p] | res[p+1] << 8) >> 2; p += 2
            for _ in range(count):
                chunk = res[p:p+4]
                if d + 4 <= BUF and len(chunk) == 4:
                    buf[d:d+4] = chunk
                p += 4
                d += 4
        if p + 3 > len(res) or (res[p] | res[p+1]) == 0:
            return


def layer_buffer(rom, index, depth=0, toff=None):
    """Build the 0x4000 BG tilemap buffer (data_020091A0) for a map.

    Only arrangement_offset feeds it.  clipping_offset goes to a different buffer
    (data_0200D1A0, via func_0801EFB0) and must NOT be composited here.
    """
    buf = bytearray(BUF)
    _apply(rom, index, 0x04, buf, depth, toff)
    return buf


def _apply(rom, index, field, buf, depth, toff=None):
    if depth > 8:
        raise ValueError("indirection loop")
    toff = TOFF if toff is None else toff
    rel = struct.unpack_from('<I', rom, toff + index * REC + field)[0]
    if rel == 0:
        return
    o = (toff + rel) & 0xFFFFFFFF
    t = rom[o]
    if t == 0x10:
        data, _ = lz77(rom, o)
        n = min(len(data), BUF)
        buf[:n] = data[:n]
        return
    if t in (0x01, 0x11):
        ident = rom[o+1] | rom[o+2] << 8 | rom[o+3] << 16
        if ident != 0xFFFFFF:
            _apply(rom, ident, field, buf, depth + 1, toff)
        res = rom[o+4:] if t == 0x01 else lz77(rom, o + 4)[0]
        composite(buf, res)
        return
    n = min(0x2000, BUF)
    buf[:n] = rom[o+4:o+4+n]


def clip_buffer(rom, index, depth=0, toff=None):
    """The 0x2000 clipping buffer (data_0200D1A0) for a map.

    Two 0x1000 planes, 32 columns of u16; format: docs/formats/maps.md
    ("Clipping data").
    """
    if depth > 8:
        raise ValueError("indirection loop")
    toff = TOFF if toff is None else toff
    rel = struct.unpack_from('<I', rom, toff + index * REC + 0x08)[0]
    o = (toff + rel) & 0xFFFFFFFF
    t = rom[o]
    buf = bytearray(0x2000)
    if t == 0x10:
        data = lz77(rom, o)[0][:0x2000]
        buf[:len(data)] = data
        return buf
    if t not in (0x01, 0x11):
        buf[:] = rom[o+4:o+4+0x2000]
        return buf
    ident = rom[o+1] | rom[o+2] << 8 | rom[o+3] << 16
    if ident != 0xFFFFFF:
        buf = clip_buffer(rom, ident, depth + 1, toff)
    res = rom[o+4:o+4+0x8000] if t == 0x01 else lz77(rom, o + 4)[0]
    p = 0
    while True:
        offset = res[p] | res[p+1] << 8
        size = (res[p+2] | res[p+3] << 8) & ~1
        p += 4
        if offset + size > len(buf):
            raise ValueError("clipping record past the buffer")
        buf[offset:offset+size] = res[p:p+size]
        p += size
        if p + 2 > len(res) or (res[p] | res[p+1]) == 0:
            return buf


if __name__ == '__main__':
    from collections import Counter
    from ffta.core.ffta_lzss import decompress
    rom = open(sys.argv[1], 'rb').read()
    ok = bad = 0
    viol_tile = viol_pal = 0
    total = 0
    used_hist = Counter()
    for i in range(COUNT):
        o = TOFF + i * REC
        tiles_rel, pal_rel = struct.unpack_from('<I', rom, o)[0], struct.unpack_from('<I', rom, o+0x0C)[0]
        typ = rom[TOFF + tiles_rel]
        ntiles = len(decompress(rom, TOFF + tiles_rel + (8 if typ == 0x22 else 4))[0]) // 32
        if rom[TOFF + pal_rel] == 0x10:
            npal = len(lz77(rom, TOFF + pal_rel)[0]) // 32
        else:
            npal = (struct.unpack_from('<I', rom, TOFF + pal_rel)[0] >> 8) // 32
        try:
            buf = layer_buffer(rom, i)
            ok += 1
        except Exception as e:
            bad += 1
            print(f"  map[{i}] FAILED: {e}")
            continue
        entries = struct.unpack_from('<8192H', buf, 0)
        nz = [e for e in entries if e]
        used_hist[len(nz) // 1000] += 1
        for e in nz:
            total += 1
            if (e & 0x3FF) >= ntiles:
                viol_tile += 1
            if (e >> 12) >= npal:
                viol_pal += 1
    print(f"BG buffers built: {ok}/{COUNT}  failed: {bad}")
    print(f"\nvalidation over {total:,} non-zero BG entries:")
    print(f"  tile index >= tileset size : {viol_tile:,}  ({100*viol_tile/max(total,1):.3f}%)")
    print(f"  palette index >= palettes  : {viol_pal:,}  ({100*viol_pal/max(total,1):.3f}%)")
