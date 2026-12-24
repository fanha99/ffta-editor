#!/usr/bin/env python3
"""Classify every word of FFTA's MapRecord: offset, address, scalar or zero.

    python -m ffta.field.mapfields <rom>

A relocation of the map archive must rewrite the base-relative words and leave
the rest, so this puts every one of the 22 words in exactly one class and counts
how many of the 162 records back it.  Each class is tested by decoding with the
repo's own readers, with shifted-pointer and shifted-table controls.

The record and what reads each field: docs/formats/maps.md.
"""
import os
import struct
import sys
from collections import Counter


from ffta.core.memo import of_rom
from ffta.core.ffta_lzss import decompress
from ffta.core.lz77 import lz77
from ffta.field import bglayer
from ffta.field import terrain

B = 0x08000000
TABLE, REC, COUNT = 0x08569104, 0x58, 162
TOFF = TABLE - B
WORDS = REC // 4                        # 22
TABLE_BYTES = REC * COUNT               # 0x37B0: the data begins right after

# GBA memory map regions an absolute address can name.
REGIONS = ((0x02, 'EWRAM'), (0x03, 'IWRAM'), (0x06, 'VRAM'), (0x08, 'ROM'))

# class -> how it must be treated by a relocation
BASE, SCALAR, ZERO, AMBIG = 'base-relative', 'scalar', 'zero', 'ambiguous'

FIELDS = [
    (0x00, 'tiles_offset',       'tiles'),
    (0x04, 'arrangement_offset', 'stream'),
    (0x08, 'clipping_offset',    'stream'),
    (0x0C, 'palette_offset',     'palette'),
    (0x10, 'terrain_offset',     'stream'),
    (0x14, 'anim0_data',         'anim_data'),
    (0x18, 'anim0_graphics',     'anim_gfx'),
    (0x1C, 'anim0_dest',         'anim_dest'),
    (0x20, 'anim_data[0]',       'anim_data'),
    (0x24, 'anim_data[1]',       'anim_data'),
    (0x28, 'anim_data[2]',       'anim_data'),
    (0x2C, 'anim_data[3]',       'anim_data'),
    (0x30, 'anim_graphics[0]',   'anim_gfx'),
    (0x34, 'anim_graphics[1]',   'anim_gfx'),
    (0x38, 'anim_graphics[2]',   'anim_gfx'),
    (0x3C, 'anim_graphics[3]',   'anim_gfx'),
    (0x40, 'anim_dest[0]',       'anim_dest'),
    (0x44, 'anim_dest[1]',       'anim_dest'),
    (0x48, 'anim_dest[2]',       'anim_dest'),
    (0x4C, 'anim_dest[3]',       'anim_dest'),
    (0x50, 'layer_data_offset',  'layer_data'),
    (0x54, 'index_bytes',        'bytes'),
]

# the data field each anim_gfx word is paired with
GFX_PARTNER = {0x18: 0x14, 0x30: 0x20, 0x34: 0x24, 0x38: 0x28, 0x3C: 0x2C}


def u32(rom, index, field):
    return struct.unpack_from('<I', rom, TOFF + index * REC + field)[0]


def set_u32(rom, index, field, value):
    struct.pack_into('<I', rom, TOFF + index * REC + field, value)


def rel_u16(rom, rel):
    return struct.unpack_from('<H', rom, TOFF + rel)[0]


def in_data_region(rom, value):
    """Could `value` be an offset into the archive's data at all?

    The data starts immediately after the 0x37B0 bytes of records - map 0's
    tileset is at exactly that offset - and cannot reach past the ROM.  This
    is only the cheap precondition; the decode below is the evidence.
    """
    return TABLE_BYTES <= value and TOFF + value < len(rom)


# ------------------------------------------------------------ the decoders
#
# Each returns True only if the repo's own reader for that field accepts the
# bytes at base+value.  None of them is reimplemented here: tiles go through
# ffta_lzss, palettes through lz77, the three map streams through bglayer and
# terrain, which read the record out of `rom` themselves - which is why the
# controls below patch a copy of the ROM rather than calling with a fake value.

def ok_tiles(rom, index, field):
    rel = u32(rom, index, field)
    if not in_data_region(rom, rel):
        return False
    typ = struct.unpack_from('<I', rom, TOFF + rel)[0] & 0xFF
    if typ not in (0x20, 0x22):         # 162/162 shipped records use these
        return False
    try:
        data, _ = decompress(rom, TOFF + rel + (8 if typ == 0x22 else 4))
    except Exception:
        return False
    return bool(data) and len(data) % 32 == 0


def ok_palette(rom, index, field):
    rel = u32(rom, index, field)
    if not in_data_region(rom, rel):
        return False
    try:
        if rom[TOFF + rel] == 0x10:
            pal, _ = lz77(rom, TOFF + rel)
        elif rom[TOFF + rel] == 0x00:   # stored: 24-bit length then raw
            size = struct.unpack_from('<I', rom, TOFF + rel)[0] >> 8
            pal = rom[TOFF + rel + 4:TOFF + rel + 4 + size]
            if len(pal) != size:
                return False
        else:
            return False
    except Exception:
        return False
    return bool(pal) and len(pal) % 32 == 0


def ok_stream(rom, index, field):
    """The +0x04 / +0x08 / +0x10 streams, through bglayer and terrain.

    Every shipped record dispatches on 0x01 or 0x11; the raw-bytes fallback
    fires on none of the 486, so the type byte is a real discriminator and not
    a formality - which is what gives the shift control its power, because the
    fallback itself can never raise.  Both live types carry a 24-bit record id
    at +1 that must name a real map or be the 0xFFFFFF "no parent" sentinel,
    and 0x11 carries an LZ77 stream at +4 that must decode; between them a
    shifted pointer has three ways to be caught.

    What is deliberately *not* required is that the result be non-empty.  That
    was the first criterion tried here and it is wrong: maps 62, 67 and 155
    have a clipping stream that decodes cleanly and composites to an all-zero
    buffer, which made three perfectly good records look ambiguous.
    """
    rel = u32(rom, index, field)
    if not in_data_region(rom, rel):
        return False
    typ = rom[TOFF + rel]
    if typ not in (0x01, 0x11):
        return False
    ident = rom[TOFF + rel + 1] | rom[TOFF + rel + 2] << 8 \
        | rom[TOFF + rel + 3] << 16
    if ident != 0xFFFFFF and ident >= COUNT:
        return False
    try:
        if typ == 0x11 and not lz77(rom, TOFF + rel + 4)[0]:
            return False
        if field == 0x10:
            return len(terrain.grid_of(rom, index)) == terrain.GRID
        buf = bytearray(bglayer.BUF)
        bglayer._apply(rom, index, field, buf, 0)
    except Exception:
        return False
    return True


def ok_anim_data(rom, index, field):
    rel = u32(rom, index, field)
    if not in_data_region(rom, rel):
        return False
    try:
        size, frames = rel_u16(rom, rel), rel_u16(rom, rel + 2)
        if not size or size % 32 or not 1 <= frames <= 64:
            return False
        per = size // 32
        first = rel_u16(rom, rel + 6)
        for k in range(frames):
            duration = rel_u16(rom, rel + 4 + 4 * k)
            offset = rel_u16(rom, rel + 4 + 4 * k + 2)
            if duration == 0 or (offset - first) % per:
                return False
    except Exception:
        return False
    return True


def ok_anim_gfx(rom, index, field):
    """The blob starts exactly where the descriptors that share it end.

    "After its descriptor" is too weak to be worth printing - a pointer
    shifted by 4 passes it.  The exact rule, which holds on 97 of 97 slots, is
    that a graphics blob begins at `data + 4 + 4 * frame_count` of the *last*
    descriptor pointing at it: maps 4, 5, 62, 63, 67 pack two or three
    descriptors in front of one shared blob, so the group has to be collected
    before the arithmetic can be checked.
    """
    rel = u32(rom, index, field)
    if not in_data_region(rom, rel):
        return False
    group = [g for g, d in GFX_PARTNER.items()
             if u32(rom, index, g) == rel and u32(rom, index, d)]
    if field not in group:
        return False
    last = max(group, key=lambda g: u32(rom, index, GFX_PARTNER[g]))
    data = u32(rom, index, GFX_PARTNER[last])
    if not ok_anim_data(rom, index, GFX_PARTNER[last]):
        return False
    size, frames = rel_u16(rom, data), rel_u16(rom, data + 2)
    if rel != data + 4 + 4 * frames:
        return False
    far = max(rel_u16(rom, data + 4 + 4 * k + 2) for k in range(frames))
    return TOFF + rel + far * 32 + size <= len(rom)


DECODERS = {'tiles': ok_tiles, 'palette': ok_palette, 'stream': ok_stream,
            'anim_data': ok_anim_data, 'anim_gfx': ok_anim_gfx}


# ------------------------------------------------------------ classification

def absolute_region(value):
    """The GBA region `value` names, or None if it names none."""
    top = value >> 24
    for prefix, name in REGIONS:
        if top == prefix:
            return name
    return None


def classify_word(rom, index, field, kind):
    """One record, one word -> exactly one class."""
    value = u32(rom, index, field)
    if kind == 'bytes':
        return SCALAR
    if value == 0:
        return ZERO
    if kind == 'anim_dest':
        region = absolute_region(value)
        return 'absolute:' + region if region else AMBIG
    if kind == 'layer_data':
        # base-relative by code (five readers guard it, two follow it), but
        # docs/formats/maps.md: never non-zero on a shipped record, so this arm
        # is unreachable on the retail ROM and says so rather than guessing.
        return BASE if in_data_region(rom, value) else AMBIG
    if DECODERS[kind](rom, index, field):
        return BASE
    if absolute_region(value):
        return 'absolute:' + absolute_region(value)
    if value < 0x10000:
        return SCALAR
    return AMBIG


def classify(rom):
    """field offset -> Counter of per-record classes, over all 162 records."""
    return {field: Counter(classify_word(rom, i, field, kind)
                           for i in range(COUNT))
            for field, _, kind in FIELDS}


def verdict(counts):
    """Collapse one word's per-record classes into its single class.

    A word is its one non-zero class if every record that sets it agrees.  A
    word no record sets is `zero`; a word with two live classes is ambiguous
    and must not be rewritten by a relocation.
    """
    live = {c: n for c, n in counts.items() if c != ZERO}
    if not live:
        return ZERO
    if len(live) > 1:
        return AMBIG
    return next(iter(live))


def controls(rom, shifts=(1, 2, 4, -2, 0x10, 0x18, 0x100)):
    """Does the decode test have the power to fail?

    Shift each decoded offset by a few bytes in a copy of the ROM and re-run
    the same reader on it.  A test that accepts a shifted pointer proves
    nothing about the unshifted one, so this is reported per field kind rather
    than as one number: a weak test hiding behind four strong ones would
    average out of sight.  Returns {kind: {shift: (accepted, tried)}}.
    """
    buf = bytearray(rom)
    out = {}
    for kind in DECODERS:
        out[kind] = {}
        for shift in shifts:
            accepted = tried = 0
            for field, _, k in FIELDS:
                if k != kind:
                    continue
                for i in range(COUNT):
                    value = u32(buf, i, field)
                    if not value:
                        continue
                    tried += 1
                    set_u32(buf, i, field, (value + shift) & 0xFFFFFFFF)
                    try:
                        if DECODERS[kind](buf, i, field):
                            accepted += 1
                    finally:
                        set_u32(buf, i, field, value)
            out[kind][shift] = (accepted, tried)
    return out


def index_bytes(rom):
    """The four u8 fields at 0x54..0x57, per record.

    (normal, alternate, palette_index, pad) - see docs/formats/maps.md.  Returned as
    data rather than described, because the only interesting things about them
    are relations between records.
    """
    return [tuple(rom[TOFF + i * REC + 0x54:TOFF + i * REC + 0x58])
            for i in range(COUNT)]


def alt_palette_tables(rom, addresses=(0x08427A04, 0x0842CC80)):
    """{address: entry count} for the two tables `palette_index` indexes.

    Each is a u16 offset table that begins with the offset of its own second
    entry, so the first u16 divided by 2 is the length.
    """
    return {a: struct.unpack_from('<H', rom, a - B)[0] // 2 for a in addresses}


def decoy(rom, shift=0x2C):
    """A copy of the ROM whose map table is slid `shift` bytes out of phase.

    The shift controls above move one pointer at a time, and two of them turn
    out to be weak: a tile resource shifted by 4 still decodes 80 times out of
    162, because type 0x22 keeps a second header exactly 4 bytes in, and a
    palette shifted by 2 decodes 94 times, because an LZ77 header is mostly
    zeroes and a neighbouring byte is often 0x10 as well.  This is the control
    that answers for all of them at once: half a record (0x2C) of slide makes
    every word read a *different* field of a real record, so every decoder is
    handed a real archive offset of the wrong kind.  If the classification is
    measuring the format rather than just "a plausible number", the
    base-relative counts have to collapse here.
    """
    buf = bytearray(rom)
    src = TOFF + shift
    buf[TOFF:TOFF + TABLE_BYTES] = rom[src:src + TABLE_BYTES]
    return buf


@of_rom
def summary(rom):
    """{class -> number of the 22 words in it}, plus the per-word verdicts."""
    counts = classify(rom)
    verdicts = {field: verdict(counts[field]) for field, _, _ in FIELDS}
    tally = Counter()
    for field, _, _ in FIELDS:
        v = verdicts[field]
        tally['absolute' if v.startswith('absolute:') else v] += 1
    return counts, verdicts, tally


def rewrite_set(verdicts):
    """The words a relocation has to adjust: base-relative, plus the all-zero
    words whose live siblings in the same array are base-relative."""
    out = []
    for field, _, kind in FIELDS:
        if verdicts[field] == BASE:
            out.append(field)
        elif verdicts[field] == ZERO and kind in ('anim_data', 'anim_gfx',
                                                  'layer_data'):
            out.append(field)
    return tuple(out)


def main(argv):
    rom = open(argv[0], 'rb').read()
    counts, verdicts, tally = summary(rom)

    print('MapRecord at 0x%08X: %d records x 0x%02X bytes = %d words, '
          'data from +0x%04X' % (TABLE, COUNT, REC, WORDS, TABLE_BYTES))
    print()
    print('  word  field                 verdict               evidence over '
          'the %d records' % COUNT)
    for field, name, kind in FIELDS:
        ev = ', '.join('%s %d' % (c, n)
                       for c, n in sorted(counts[field].items()))
        print('  0x%02X  %-20s  %-20s  %s' % (field, name, verdicts[field], ev))

    print()
    for cls in (BASE, 'absolute', SCALAR, ZERO, AMBIG):
        print('  %-14s %2d of %d words' % (cls, tally[cls], WORDS))

    print()
    print('controls - the same reader on a pointer shifted by n bytes:')
    for kind, per_shift in controls(rom).items():
        bits = ', '.join('%+d:%d' % (s, a) for s, (a, _) in per_shift.items())
        tried = next(iter(per_shift.values()))[1]
        print('    %-10s of %4d shifted pointers, accepted  %s'
              % (kind, tried, bits))

    print()
    decoy_counts = classify(decoy(rom))
    print('control - the same classification on a table slid half a record '
          '(0x2C) out of phase:')
    for field, name, kind in FIELDS:
        if kind not in DECODERS:
            continue
        print('    0x%02X %-20s base-relative %3d -> %3d of %d'
              % (field, name, counts[field][BASE], decoy_counts[field][BASE],
                 COUNT))

    rewrite = rewrite_set(verdicts)
    print()
    print('a relocation must rewrite %d words: %s'
          % (len(rewrite), ', '.join('0x%02X' % f for f in rewrite)))
    print('and must leave alone: %s'
          % ', '.join('0x%02X' % f for f, _, _ in FIELDS
                      if f not in rewrite))
    if tally[AMBIG]:
        print('BLOCKED: %d word(s) are still ambiguous' % tally[AMBIG])
    else:
        print('nothing is ambiguous: relocate_table(\'maps\') can be '
              'implemented with that tuple')
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
