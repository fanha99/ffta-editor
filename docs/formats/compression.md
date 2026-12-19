# Compression and containers

[All formats](../formats.md)

## Two codecs

**FFTA's own LZSS-family codec** (`func_0800543C`) - used by tile graphics only.

Big-endian u32 decompressed length, then commands:

| Command | Length | Meaning |
|---|---|---|
| `c & 0x80` | `((c>>3)&15)+3` | back-ref, `disp = ((c&7)<<8) + b + 1` |
| `c & 0x40` | `(c&63)+1` | literal run |
| `c & 0x20` | `(c&31)+2` | zero fill |
| `c & 0x10` | `((c&15) \| ((h>>2)&0x30))+4` | back-ref, `disp = (((h&63)<<8) \| b) + 1` |
| `c == 0` | `b+5` | back-ref, `disp = ((h<<8) \| b) + 1` |
| `c == 1` | `b+3` | 0xFF fill |
| `c == 2` | `b+3` | zero fill |

Back-references copy byte by byte and may overlap their own output.

Resource types: `0x20` (stream at header+4) and `0x22` (stream at header+8,
destination offset in the low half of the outer 24-bit size).

Other headers in front of a resource (`ffta/field/maps.py`): `0x12` wrapped BIOS LZ77
(low half of the size = destination offset), `0x10` bare BIOS LZ77, `0x02`
wrapped and stored.

**All 162 maps use this; none uses BIOS LZ77 for tiles.** 162/162 decode.

**BIOS LZ77** - palettes (159 maps) and 783 other blobs. The other 3 palettes
are type `0x00`: 24-bit length, then raw.

## Two archive containers

Both are in `ffta/core/arcfmt.py`. In both, the first entry's offset equals the
directory's length.

Offset archive, per `func_080071A8` with its count from `func_080071E4`:

    +0  u8   type    2 selects u16 offsets, anything else u32
    +2  u16  count
    +4  count offsets, each relative to +4

'A7' archive, per `func_08005318`, every field big-endian:

    +0  'A7'
    +2  u16  count
    +4  u32  total size
    +8  u32 x count, offsets from the archive start

37 'A7' archives pass the check, 1,859 entries, 153 KiB, all between `0x083A`
and `0x0842`.

An 'A7' entry is not stored plainly. `func_08005318` hands it to
`func_080051C4` with a pointer just past the archive, where a codebook sits:

    +0  u8   mode
    +1  u8   bits
    +2  u16  output length, big-endian, only when mode <= 2
    then the dictionary

The entry is then a stream of two tokens:

    1nnnnnnn               nnnnnnn+1 literal bytes follow
    0lllllOO oooooooo      copy from the DICTIONARY, not from the output

`bits` splits the copy token: length is `((b << 1) >> (8 - bits)) + 3` and
offset is `((b << 8) | next) & (0xFFFF >> (bits + 1))`. At the `bits = 5` the
palette codebooks use, that is a 5-bit length of 3..34 and a 10-bit offset.
Decoding stops at the output length, which comes from the codebook when mode
is 0 and from a big-endian `u16` at the head of the entry when mode is 3.
`func_080051C4` returns 0 without writing for modes 1 and 2, and
`A7Archive.decode` refuses them the same way.

Copies come from the dictionary, so an entry read without its codebook can look
almost right. All 1,859 entries decode; every codebook is mode 0, `bits = 5`.

## What the asset code does

| Function | What it does |
|---|---|
| `func_0800543C(dest, src)` | FFTA's own LZSS codec |
| `func_080051C4(entry, codebook)` | decodes one 'A7' entry against its codebook |
| `func_08005318(a7, dest, first, n)` | extracts 'A7' entries |
| `func_0800588C(p)` | big-endian `u32` - a stream's decompressed size |
| `func_08000ADC(node, src, dst, n)` | queues a DMA3 transfer, `0x84000000 \| size` |
| `func_080071A8(archive, i)` | offset-archive entry pointer |
| `func_080071E4(archive)` | offset-archive count |
| `func_08006EC0` / `func_08007138` | heap allocator, blocks tagged `la` / `ps` |
| `func_0814186C(src, dst, n)` | copy to VRAM |
| `func_080CB808(unit)` | a character's portrait index |
| `func_080CB7C0(unit, k)` | a character's palette index |
| `func_080CB868` / `func_080CB8B4` | decompress a portrait |
| `func_080CB8D4(dest, i)` | picks a palette archive by a config byte |
