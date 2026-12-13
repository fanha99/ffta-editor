#!/usr/bin/env python3
"""Classify every word of FFTA's MapRecord: offset, address, scalar or zero.

    python -I tools/mapfields.py "path/to/Final Fantasy Tactics Advance (USA).gba"

Why this exists
---------------
The map archive at `0x08569104` is 162 records of 0x58 bytes = 22 words.
`build.relocate_table('maps')` refuses to move it because a record mixes
*offsets from the table base* - which must be rewritten when the table moves -
with *absolute addresses* and plain scalars, which must not.  Rewriting the
wrong word corrupts a map; leaving the right one alone makes the record point
at nothing.  This script puts every one of the 22 words in exactly one class
and counts how many of the 162 records back that class.

The record, as the ROM's own code reads it
------------------------------------------
Every base-relative field is reached as `(const u8 *)data_08569104 + field`,
which is what makes the table a self-relative archive.

| Word        | Field                 | Read by                          |
|-------------|-----------------------|----------------------------------|
| 0x00        | `tiles_offset`        | `func_0801A518` case 1/2/3       |
| 0x04        | `arrangement_offset`  | `func_0801A518` case 6 (2nd arg) |
| 0x08        | `clipping_offset`     | `func_0801A518` case 6 (3rd arg) |
| 0x0C        | `palette_offset`      | `func_0801A42C`, `func_0801A320` |
| 0x10        | `terrain_offset`      | `func_0801A518` case 6 (1st arg) |
| 0x14        | `anim0_data`          | `func_0801A518` case 5 / 6       |
| 0x18        | `anim0_graphics`      | `func_0801A518` case 5 / 6       |
| 0x1C        | `anim0_dest`          | **not** added to the base        |
| 0x20..0x2C  | `anim_data[4]`        | `func_08019FC8` `first[index]`   |
| 0x30..0x3C  | `anim_graphics[4]`    | `func_08019FC8` `second[index]`  |
| 0x40..0x4C  | `anim_dest[4]`        | `func_08019FC8` `parameters[]`   |
| 0x50        | `layer_data_offset`   | `func_080200C8`, `func_08020274` |
| 0x54        | four u8 scalars       | `func_0801DB98`, `func_0801A42C` |

`func_08019FC8` is the whole argument for the 0x20/0x30/0x40 split in three
lines: it passes `base + first[i]` and `base + second[i]` but `parameters[i]`
raw.  `func_0801A518` case 6 does the same thing for the 0x14/0x18/0x1C triple,
calling the same `func_08020DA0`.  The destination is therefore an address the
record states outright, and on this ROM it is always object VRAM.

Word 0x50 is the one the previous pass could not name.  Five functions read it
(`func_08020008`, `func_0802006C`, `func_08020628`, `func_0802066C`,
`func_080206C0` guard on `!= 0`; `func_080200C8` and `func_08020274` follow it)
and all of them compute `base + it`, so it is base-relative - but it is **zero
on all 162 shipped records**, so the whole layer-data path is dead code in the
retail game.  That costs nothing for relocation: a zero stays zero.

Bytes 0x54..0x57 are four u8 fields, not an address:
  0x54 `normal`, 0x55 `alternate` - the pair `func_0801DB98` picks between,
       on this ROM always `alternate == normal + 16`, except on the five maps
       below where `alternate == 0`.  Both stay under 32.
  0x56 `palette_index` - `func_0801A42C`/`func_0801A320` use it to index the
       two u16 offset tables at `0x08427A04` and `0x0842CC80`.  Both tables
       hold 158 entries (their first u16 is 0x013C), and the field runs 0..156
       in order with `0xFF` on maps 29, 31, 144, 145 and 146 - the same five
       maps whose `alternate` is 0.  `docs/formats.md` used to say only that
       it "equals the map index on only 29 of 162 maps", which is true and
       much weaker than what it is: a dense index into a parallel table.
  0x57 - zero on all 162 records.

The animation descriptor, decoded here because the check needed it
-----------------------------------------------------------------
Proving 0x14 and 0x20.. are offsets means decoding what they point at:

    u16 bytes_per_frame      (a multiple of 32: whole 4bpp tiles)
    u16 frame_count          (4, 8 or 12 on this ROM)
    frame_count x { u16 duration; u16 tile_offset }

`func_08020DA0` reads `+0` as the object's identifier and `+6 << 5` as the
graphics extent; `func_0801A518` case 5 copies `+0 >> 2` words to the
destination, which is one frame.  The graphics blob follows the descriptor,
usually at `data + 4 + 4 * frame_count` exactly (89 of 97 slots); the other 8
are descriptors packed in front of a blob two or three of them share.

Wrong turns, recorded so the next pass does not repeat them
-----------------------------------------------------------
1. An earlier throwaway probe reimplemented the resource reader inline instead
   of using the repo's decoders, and printed "type 11 dest FFFFFF len 0" for
   every record: it was reading the +0x04 stream - whose header really is type
   0x11 with the indirection id 0xFFFFFF - with the tile-resource reader, which
   expects type 0x20/0x22.  Nothing was wrong with the ROM.  Everything below
   decodes through `ffta_lzss`, `lz77`, `bglayer` and `terrain`.
2. "Frame tile offsets ascend" rejected 9 of 97 descriptors.  They do not:
   map 63 ping-pongs (0,0,0,0,28,28,56,...,28,28) and three slots start part
   way into a shared blob.  What holds on 97 of 97 is that every offset is
   congruent to the first modulo `bytes_per_frame / 32`.
3. "The buffer must come out non-empty" looked like a free sanity check and
   cost a cycle: maps 62, 67 and 155 have a clipping stream that decodes
   perfectly and composites to all zeros, so three good records were reported
   ambiguous and word 0x08 with them.  Emptiness is not an error here.
4. "The blob is somewhere after its descriptor" passes a pointer shifted by 4,
   so it was replaced by the exact arithmetic - and the exact rule needed the
   shared-blob groups to be collected first (see `ok_anim_gfx`).
5. The shift controls have blind spots, and they are printed rather than
   hidden: a tile pointer shifted by +4 still decodes 80 of 162 times (type
   0x22 keeps its inner header exactly 4 bytes in), a palette shifted by +2
   decodes 94 of 162, and an animation descriptor shifted by +0x18 validates 7
   of 97 because that is the stride between packed siblings.  The control that
   does have power across the board is the decoy table: slide the whole table
   0x2C bytes out of phase and every base-relative count falls to 0 of 162.
"""
import os
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ffta_lzss import decompress
from lz77 import lz77
import bglayer
import terrain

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
        # see the docstring: never non-zero on a shipped record, so this arm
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

    (normal, alternate, palette_index, pad) - see the docstring.  Returned as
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
