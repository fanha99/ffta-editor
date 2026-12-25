#!/usr/bin/env python3
"""Parse FFTA's map archive at 0x08569104, per func_0801A518's MapRecord layout.

All MapRecord offsets are relative to the table base (the code does
`(const u8 *)data_08569104 + record->tiles_offset`), so the table doubles as a
self-relative asset archive.
"""
import json, struct, sys
from ffta.core.lz77 import lz77

ROM = open(sys.argv[1], 'rb').read()
BASE = 0x08000000
TABLE = 0x08569104
TOFF = TABLE - BASE
REC = 0x58
FIELDS = ('tiles_offset', 'arrangement_offset', 'clipping_offset',
          'palette_offset', 'terrain_offset', 'anim0_data', 'anim0_graphics',
          'anim0_dest')

def record(i):
    o = TOFF + i * REC
    head = struct.unpack_from('<8I', ROM, o)
    data = struct.unpack_from('<4I', ROM, o + 0x20)
    graphics = struct.unpack_from('<4I', ROM, o + 0x30)
    dest = struct.unpack_from('<4I', ROM, o + 0x40)
    r = dict(zip(FIELDS, head))
    r.update(anim_data=data, anim_graphics=graphics, anim_dest=dest, index=i)
    return r

def plausible(r):
    return (0 < r['tiles_offset'] < len(ROM) - TOFF
            and 0 <= r['palette_offset'] < len(ROM) - TOFF
            and r['arrangement_offset'] < len(ROM) - TOFF
            and r['clipping_offset'] < len(ROM) - TOFF)

count = 0
while count < 1024 and plausible(record(count)):
    count += 1
print(f"MapRecord table @ 0x{TABLE:08X}, record size 0x{REC:02X} -> {count} plausible records")
print(f"table spans 0x{TABLE:08X}..0x{TABLE + count*REC:08X}\n")

def resource(rel):
    """Decode the ResourceHeader chain at table-relative offset `rel`."""
    o = TOFF + rel
    raw = struct.unpack_from('<I', ROM, o)[0]
    typ, size = raw & 0xFF, raw >> 8
    if typ == 0x12:
        data, consumed = lz77(ROM, o + 4)
        return typ, size & 0xFFFF, data, consumed
    if typ == 0x10:
        data, consumed = lz77(ROM, o)
        return typ, 0, data, consumed
    if typ == 0x02:
        inner = struct.unpack_from('<I', ROM, o + 4)[0]
        isz = inner >> 8
        return typ, size & 0xFFFF, ROM[o+8:o+8+isz], isz
    if typ in (0x20, 0x22):
        return typ, size & 0xFFFF, None, 0
    return typ, 0, ROM[o+4:o+4+size], size

print("=== decoding tile resources ===")
from collections import Counter
types = Counter()
good = bad = 0
samples = []
for i in range(count):
    r = record(i)
    try:
        typ, dest, data, consumed = resource(r['tiles_offset'])
        types[typ] += 1
        if data is not None:
            good += 1
            if len(samples) < 6:
                samples.append((i, typ, dest, len(data), consumed, r))
        else:
            bad += 1
    except Exception as e:
        types['err'] += 1
        bad += 1

print(f"  resource type histogram: {dict(types)}")
print(f"  decoded ok: {good}   needs func_0800543C codec: {bad}\n")
print("=== samples ===")
for i, typ, dest, n, consumed, r in samples:
    layers = n / 2 / 4096
    print(f"  map[{i:3d}] type 0x{typ:02X} dest 0x{dest:04X}  packed {consumed:6d} -> {n:6d} B"
          f"  = {layers:.2f} x (64x64 u16 layer)")
    print(f"           tiles@0x{TABLE + r['tiles_offset']:08X}  pal@0x{TABLE + r['palette_offset']:08X}"
          f"  anim@{'0x%08X' % (TABLE + r['anim0_data']) if r['anim0_data'] else '-'}"
          f"  extra anims={sum(1 for v in r['anim_data'] if v)}")
