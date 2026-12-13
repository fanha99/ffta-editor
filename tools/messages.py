#!/usr/bin/env python3
"""FFTA dialogue archive reader.

Implements func_08013E9C (entry), func_08013F20 (format 1), func_0801407C
(format 0) and func_0801439C (the format-1 control map).

An archive is self-relative:

    u16 offsets[]        at the base, each relative to the base
    entry = base + offsets[index]
        u16 flags        bit0 format, bit1 compressed, bits 4-7 mode
        payload          FFTA-LZSS compressed when bit1 is set

The entry count is implied: offsets[0] is where the table ends, so
count = offsets[0] / 2.

Format 0 is already the expanded encoding: 0x80 <char> for characters, and
0x40 <code> for an @-control.  Format 1 is compact - bytes below 0x80 are
characters, the rest are controls that expand through CONTROL below.

The story archive (0x089C1484) has one more level: it starts with a u32 table
of bank offsets, and each bank is an ordinary u16 archive.  That table's length
is implied the same way, by its smallest offset.

Controls, as the ROM emits them:
    @s space   @n newline   @p page break   @a@c end of message
    @< @>      kerning      @r              substitute a name
"""
import struct
import sys

sys.path.insert(0, __file__.rsplit('\\', 1)[0].rsplit('/', 1)[0])

from ffta_lzss import decompress
from text import char

#: The full glyph table lives in textcodec, which imports this module for
#: CONTROL and expand_format1, so it cannot be bound here at import time.
_CHARS = None


def glyph(index):
    """Glyph index -> character, over the whole font, not just the Latin part.

    `text.char` covers A-Z, a-z, 0-9 and six punctuation marks, which is all
    the mission and clan name tables need. A story message also uses the
    brackets, the ellipsis, the colon, the quotes and - in the Japanese lines
    that survived into the US cartridge - kana and kanji. Rendering with the
    short table left 992 of 3,108 messages peppered with {XX} escapes and the
    docs called those unidentified control bytes. They were neither: every
    one of the 14,214 was a glyph textcodec already named.
    """
    global _CHARS
    if _CHARS is None:
        import textcodec
        _CHARS = textcodec.CHARS
    return _CHARS.get(index, char(index))

B = 0x08000000
MAX_ENTRIES = 4096
SENTINEL = 0xFFFF

# func_0801439C: format-1 control byte -> the @-letter the renderer emits
CONTROL = {
    0x80: 0x25, 0x81: 0x67, 0x82: 0x6C, 0x83: 0x66, 0x84: 0x66,
    0x86: 0x74, 0x87: 0x72, 0x88: 0x6E, 0x89: 0x73, 0x8A: 0x63,
    0x8B: 0x78, 0x8C: 0x75, 0x8D: 0x61, 0x8E: 0x70, 0x8F: 0x62,
    0x90: 0x77, 0x91: 0x6B, 0x93: 0x3C, 0x94: 0x3E, 0x95: 0x79,
    0x96: 0x21,
}
# controls that carry no parameter byte (func_08013F20's first switch arm)
NO_PARAM = {0x88, 0x89, 0x8A, 0x8B, 0x8C, 0x8D, 0x8E, 0x8F, 0x90, 0x91, 0x95}
# controls that carry one parameter byte
ONE_PARAM = {0x80, 0x81, 0x82, 0x86, 0x87, 0x93, 0x94, 0x96}
# 0x83 and 0x84 expand to @f with a fixed discriminator then a parameter
TWO_PART = {0x83: 0x4C, 0x84: 0x52}

# @-controls that take no parameter in the expanded stream (func_0801407C)
CTRL_NONE = set(b'abcknpsuwxy')
CTRL_TWO = set(b'f')


def expand_format1(buf):
    """func_08013F20: compact form -> the expanded 0x80/0x40 encoding."""
    out = bytearray()
    i = 0
    n = len(buf)
    while i < n and buf[i] != 0xFF:
        b = buf[i]
        if b < 0x80:
            out += bytes((0x80, b))
            i += 1
            continue
        mapped = CONTROL.get(b)
        if mapped is None:
            out += bytes((0x40, b))
            i += 1
        elif b in NO_PARAM:
            out += bytes((0x40, mapped))
            i += 1
        elif b in TWO_PART:
            i += 1
            param = buf[i] if i < n else 0
            out += bytes((0x40, mapped, TWO_PART[b], param))
            i += 1
        else:
            i += 1
            param = buf[i] if i < n else 0
            out += bytes((0x40, mapped, param))
            i += 1
    return bytes(out)


def render(buf):
    """Expanded encoding -> readable text, @-controls shown as written."""
    out = []
    i = 0
    n = len(buf)
    while i < n:
        b = buf[i]
        if b == 0x00:
            break
        if 0x80 <= b <= 0x8F:
            # A glyph index is 15 bits: the low nibble of this byte is its
            # high half. 0x80 0x12 is glyph 0x12 and 0x81 0x23 is 0x123,
            # which is where the kanji start - reading only 0x80 dropped
            # every one of them on the floor as a stray byte.
            if i + 1 >= n:
                break
            out.append(glyph(((b & 0x0F) << 8) | buf[i + 1]))
            i += 2
        elif b == 0x40:
            if i + 1 >= n:
                break
            c = buf[i + 1]
            if c == 0x73:        # @s
                out.append(' ')
                i += 2
            elif c == 0x6E:      # @n
                out.append('\n')
                i += 2
            elif c in (0x3C, 0x3E):
                out.append(' ' if c == 0x3E else '')
                i += 3
            elif c in CTRL_TWO:
                out.append('@f')
                i += 4
            elif c in CTRL_NONE:
                out.append('@' + chr(c))
                i += 2
            else:
                label = chr(c) if 32 <= c < 127 else f'{c:02X}'
                out.append('@' + label)
                i += 3
        else:
            out.append(f'<{b:02X}>')
            i += 1
    return ''.join(out)


def _implied_count(rom, base, width, align=None):
    """Entry count of a self-relative offset table, from its smallest offset.

    Every offset must clear the table itself, so the table holds
    min(offsets) / width entries.  Walking the prefix and shrinking the bound
    as we go terminates at that count without trusting any single word.

    `align` is what an offset in this table has to be a multiple of, and it
    is **not** the same thing as the table's own entry width.  It defaulted
    to `width`, which was wrong for the story archive's bank table: nine of
    its 63 u32 offsets are even but not 4-aligned, because what they point at
    is a u16 table and 2 is all the engine needs.  The walk aborted at bank
    37 and still returned 63, because by then the bound was already the
    minimum - the right answer by luck.  Relocate the archive so those banks
    shift by an odd multiple of 2 and the luck runs out: the walk breaks at
    bank 0 and reports one bank out of 63.  That is how this was found.
    """
    align = width if align is None else align
    bound = None
    k = 0
    while k < 1 << 16:
        off = base - B + k * width
        if off + width > len(rom):
            break
        v = (struct.unpack_from('<H', rom, off)[0] if width == 2
             else struct.unpack_from('<I', rom, off)[0])
        if v < width or v % align:
            break
        bound = v if bound is None else min(bound, v)
        if (k + 1) * width > bound:
            break
        k += 1
    return (bound // width) if bound else 0


def entry_slots(rom, base, limit=MAX_ENTRIES):
    """[(slot, offset)] for the slots of a u16 archive that name an entry.

    Two kinds of slot are **not** entries, and decoding them anyway invents
    messages the archive does not contain:

    * **0xFFFF, an unused slot.**  There are 56 in the story archive, and 53
      of its 54 banks end with one.  `bank + 0xFFFF` lands in whatever
      follows the bank, so it reads as a message - usually the tail of a real
      one in the next bank, which is why it looks plausible.  Eleven such
      phantoms were in the dump this project shipped, including slot 9:9
      reading as 'decision.@a@c@0'.
    * **an offset inside the slot table itself.**  1,312 slots in bank 61,
      which is reached as a message bank but is not one.

    `dlgarc.entries()` has applied this rule from the start, and that is how
    the discrepancy surfaced: relocating the archive moves what follows its
    last bank, so seven of the eleven phantoms changed when the archive did
    and the other readers disagreed with it.
    """
    first = struct.unpack_from('<H', rom, base - B)[0]
    out = []
    for k in range(min(first // 2, limit)):
        off = struct.unpack_from('<H', rom, base - B + k * 2)[0]
        if off == SENTINEL or off < first:
            continue
        out.append((k, off))
    return out


def read_bank(rom, base, limit=None):
    """Decode every message in a u16-offset archive at ROM address `base`."""
    if not (B <= base < B + len(rom) - 4):
        raise ValueError("bank base outside the ROM")
    first = struct.unpack_from('<H', rom, base - B)[0]
    if first < 2 or first % 2:
        raise ValueError(f"implausible first offset 0x{first:04X}")
    count = first // 2
    if count > MAX_ENTRIES:
        raise ValueError(f"implausible entry count {count}")

    msgs = []
    seen = {}
    real = dict(entry_slots(rom, base))
    for k in range(count):
        if k not in real:
            msgs.append({'index': k, 'unused': True})
            continue
        off = real[k]
        if off in seen:
            # an unused table slot: it repeats an offset already decoded
            msgs.append({'index': k, 'duplicate_of': seen[off]})
            continue
        seen[off] = k
        e = base - B + off
        if not (0 <= e < len(rom) - 4):
            msgs.append({'index': k, 'error': 'offset outside the ROM'})
            continue
        flags = struct.unpack_from('<H', rom, e)[0]
        fmt, comp = flags & 1, (flags >> 1) & 1
        try:
            if comp:
                payload = decompress(rom, e + 2)[0]
            else:
                term = rom.find(b'\xff' if fmt else b'\x00', e + 2, e + 2 + 0x4000)
                payload = rom[e + 2: (term + 1) if term >= 0 else e + 2 + 0x4000]
            buf = expand_format1(payload) if fmt else payload
            msgs.append({'index': k, 'flags': flags, 'fmt': fmt,
                         'mode': (flags & 0xF0) >> 4,
                         'compressed': bool(comp), 'text': render(buf)})
        except Exception as ex:
            msgs.append({'index': k, 'flags': flags, 'error': str(ex)[:48]})
        if limit and len(msgs) >= limit:
            break
    return count, msgs


def read_archive(rom, base):
    """Two-level archive: u32 bank offsets, each bank a u16 message table.

    `align=2` because nine shipped bank offsets are even but not 4-aligned;
    see _implied_count.
    """
    nbanks = _implied_count(rom, base, 4, align=2)
    banks = []
    for i in range(nbanks):
        off = struct.unpack_from('<I', rom, base - B + i * 4)[0]
        try:
            count, msgs = read_bank(rom, base + off)
        except Exception as ex:
            banks.append({'bank': i, 'offset': f'0x{off:06X}',
                          'error': str(ex)[:48]})
            continue
        banks.append({'bank': i, 'offset': f'0x{off:06X}',
                      'count': count, 'messages': msgs})
    return nbanks, banks


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    count, msgs = read_bank(rom, 0x084E8FD4)
    print(f"=== config archive 0x084E8FD4: {count} messages ===")
    for m in msgs[:4]:
        print(f"  [{m['index']:3d}] {m.get('text', m.get('error'))!r}")
    nbanks, banks = read_archive(rom, 0x089C1484)
    total = sum(len(b['messages']) for b in banks if 'messages' in b)
    print(f"\n=== story archive 0x089C1484: {nbanks} banks, {total:,} messages ===")
    for b in banks[:3]:
        if 'messages' in b:
            print(f"  bank {b['bank']} @{b['offset']}: {b['count']} messages")
            for m in b['messages'][:2]:
                print(f"     {m.get('text', m.get('error'))!r}")
