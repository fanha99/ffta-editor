# FFTA ROM formats - what we have decoded

Baseline ROM (every offset below is meaningless against any other revision):

| | |
|---|---|
| File | `Final Fantasy Tactics Advance (USA).gba` (path is yours to supply) |
| Title / code | `FFTA_USVER.` / `AFXE`, version 0, 16 MiB |
| SHA-1 | `4ac05441f4de70a4ec3dd932116346c61b8783d9` |
| SHA-256 | `43fc8204c6dceee58828aebc7af0c72eb807e99f35ad641c8bb0a4fa8b6edc19` |

Derived by reading `vendor/fftadecomp`'s matched C for facts and verifying every
claim by decoding the real ROM. Implementations in `tools/` are our own.

## Map archive

`MapRecord data_08569104[]` at ROM `0x08569104`, **0x58 bytes per record, 162
records**, ending `0x0856C8B4`. Every offset inside a record is *relative to the
table base*, so the table is a self-relative archive.

Every one of the 22 words is classified, with the per-record evidence counted
by `python tools/mapfields.py <rom>` and asserted by `extract_all.py` stage 19.
**Class** is what a relocation has to know: `offset` must be adjusted when the
table moves, `absolute` must not be touched, `scalar` is not an address.

| Offset | Field | Class | Contents | Buffer | Set on |
|---|---|---|---|---|---|
| 0x00 | `tiles_offset` | offset | tile graphics, 4bpp 8x8 | 0x8000 | 162 |
| 0x04 | `arrangement_offset` | offset | the BG tilemap | 0x2000 | 162 |
| 0x08 | `clipping_offset` | offset | clipping, *not* a second BG layer | 0x2000 | 162 |
| 0x0C | `palette_offset` | offset | BGR555 palettes | 0x800 | 162 |
| 0x10 | `terrain_offset` | offset | **16x16 gameplay terrain grid** | 0x400 | 162 |
| 0x14 | `anim0_data` | offset | animation 0: the descriptor | | 83 |
| 0x18 | `anim0_graphics` | offset | animation 0: its tiles | | 83 |
| 0x1C | `anim0_dest` | **absolute** (VRAM) | always `0x06000020` | | 83 |
| 0x20 | `anim_data[0..3]` | offset | animations 1..4, the same three fields | | 6, 5, 3, 0 |
| 0x30 | `anim_graphics[0..3]` | offset | | | 6, 5, 3, 0 |
| 0x40 | `anim_dest[0..3]` | **absolute** (VRAM) | `0x06000020`..`0x060003A0` | | 6, 5, 3, 0 |
| 0x50 | `layer_data_offset` | offset, **always 0** | a `LayerData` block; dead in retail | | 0 |
| 0x54 | `normal` (u8) | scalar | the pair `func_0801DB98` picks between | | 162 |
| 0x55 | `alternate` (u8) | scalar | `== normal + 16` on 157 of 162 maps | | 157 |
| 0x56 | `palette_index` (u8) | scalar | index into two 158-entry tables | | 157 |
| 0x57 | pad (u8) | always zero | | | 0 |

Totals, by word: **13 offsets, 4 absolute addresses, 1 scalar word
(0x54..0x57), 4 always zero, 0 ambiguous.** The four always-zero words are
`anim_data[3]`, `anim_graphics[3]`, `anim_dest[3]` - slot 3 of the animation
arrays, which no map uses - and `layer_data_offset`.

The names for 0x04, 0x08 and the three arrays come from the community
editor's source in `other/` - see "Unit battle sprites" for what that is.
Two of them are checked here rather than taken on trust:

- **The animations.** 83 maps set `anim0`, and 6 of them set more. Map 4
  carries three, with one shared graphics blob and three distinct
  destinations - `0x06000020`, `0x060001A0`, `0x060002A0`, all object VRAM.
  Three parallel arrays of four, grouped as (data, graphics, destination),
  is the only reading that fits. The earlier guess here - `first[4]` as "up
  to 4 map objects, which load their own graphics" - had the shape right and
  the meaning wrong.
- **0x08 is not a BG layer.** That was already known the hard way:
  compositing it into the BG map produces noise. `clipping` is the editor's
  name for it and fits `func_0801ED24`, which takes a clipped path that
  `tools/bglayer.py` deliberately does not use (it passes
  `screen0 == screen1 == 0`). Not confirmed end to end.

### How each class was established

Two independent lines of evidence, and they agree on all 22 words.

**From the code.** Every base-relative field is reached as
`(const u8 *)data_08569104 + field`. `func_08019FC8` settles the three arrays
in three lines: it passes `base + first[i]` and `base + second[i]` but
`parameters[i]` *raw*, and `func_0801A518` case 6 does exactly the same with
the 0x14/0x18/0x1C triple, into the same `func_08020DA0`. So the destination is
an address the record states outright. Word 0x50 is read by seven functions -
`func_08020008`, `func_0802006C`, `func_08020628`, `func_0802066C` and
`func_080206C0` guard on `!= 0`, `func_080200C8` and `func_08020274` follow it -
and all of them compute `base + it`.

**From the ROM.** A word counts as an offset only if `base + word` decodes as
the resource that field is supposed to hold, through this repo's own readers
(`ffta_lzss`, `lz77`, `bglayer`, `terrain`) - never a fresh reimplementation.
That is 1,004 record-fields decoding, and 97 holding an object-VRAM address.

The control is a decoy table: slide the whole archive **0x2C bytes - half a
record - out of phase** and every word reads a real archive offset of the wrong
kind. All 1,004 decodes fail. Shifting one pointer at a time is *not* enough
and the numbers say so: a tile resource shifted by +4 still decodes on 80 of
162 maps (type `0x22` keeps its inner header exactly 4 bytes in), a palette
shifted by +2 on 94 of 162, and an animation descriptor shifted by +0x18 on 7
of 97, because 0x18 is the stride between siblings packed in front of a shared
blob. `mapfields.py` prints all of these rather than quoting only the clean one.

### The animation descriptor

Decoding 0x14 and 0x20.. meant decoding what they point at:

```
u16 bytes_per_frame            always a multiple of 32: whole 4bpp tiles
u16 frame_count                4 (79 slots), 8 (16) or 12 (2)
frame_count x { u16 duration; u16 tile_offset }
```

`func_08020DA0` reads `+0` as the object's identifier and `+6 << 5` as the
graphics extent; `func_0801A518` case 5 copies `+0 >> 2` words to the
destination, which is one frame. The graphics blob begins at
`data + 4 + 4 * frame_count` of the **last** descriptor pointing at it - on 89
of 97 slots that is the descriptor's own end, and on the other 8 two or three
descriptors are packed in front of one shared blob (maps 4, 5, 62, 63, 67).
97 of 97 check out against that arithmetic.

Frame tile offsets do **not** ascend: map 63 ping-pongs
(`0,0,0,0,28,28,56,...,28,28`), and three slots start part way into a blob they
share. What holds on 97 of 97 is that every offset is congruent to the first
modulo `bytes_per_frame / 32`.

### Bytes 0x54..0x57

Four u8 fields, no address among them. `func_0801DB98` picks between `0x54`
`normal` and `0x55` `alternate` - on this ROM `alternate == normal + 16` on 157
of 162 maps, and `alternate == 0` on the other five. Both stay under 32.

`0x56` `palette_index` is what `func_0801A42C` and `func_0801A320` use to index
the two u16 offset tables at `0x08427A04` and `0x0842CC80`. Both hold **158
entries** (each table's first u16 is `0x013C`), and the field runs `0..156` in
order with `0xFF` on maps 29, 31, 144, 145 and 146 - the same five maps whose
`alternate` is 0. This file used to say only that `0x56` "equals the map index
on only 29 of the 162 maps", which is true and much weaker than the truth: it
is a dense index into a parallel table, and the 29 agreements are just the
maps before the first `0xFF` at index 29.

`0x57` is zero on all 162 records.

### Wrong turns on the way to this table

- An earlier probe reimplemented the resource reader inline instead of using
  the repo's decoders and printed `type 11 dest FFFFFF len 0` for every
  record. It was reading the `+0x04` stream - whose header really is type
  `0x11` with the indirection id `0xFFFFFF` - with the *tile* reader, which
  expects `0x20`/`0x22`. Nothing was wrong with the ROM.
- "The decoded buffer must come out non-empty" looked free and cost a cycle:
  maps 62, 67 and 155 have a clipping stream that decodes cleanly and
  composites to all zeros, which made three good records - and word 0x08 with
  them - look ambiguous. Emptiness is not an error here.
- "The graphics blob is somewhere after its descriptor" passes a pointer
  shifted by 4, so it was replaced by the exact arithmetic above.

Tilesets are shared between maps with different palettes - maps 6..9 all point at
tiles `0x08582270`. That is how FFTA varies terrain by time of day.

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

**All 162 maps use this; none uses BIOS LZ77 for tiles.** 162/162 decode.

**BIOS LZ77** - used by palettes (159 maps) and by 783 other blobs across the

ROM. The remaining 3 palettes are type `0x00`: stored, 24-bit length then raw.

## Terrain grid - the one a campaign editor needs

`MapRecord.unknown_10` -> stream, dispatched on its first byte
(`func_0801F438`, mirrored by `func_0801F1A8` / `func_0801F2EC` for the two BG
layers, which use field +0x04 and +0x08 respectively):

- `0x10` - BIOS LZ77 straight into the grid

- `0x01` - 24-bit record id at +1; follow **that record's +0x10** and restart.

  `0xFFFFFF` means clear the grid instead

- `0x11` - same indirection, then BIOS LZ77 from +4 into scratch `0x02003CB0`

- otherwise - `0x80` words (512 bytes) of raw grid at +4

The scratch buffer is scattered into the grid by `func_0801F098`:

```

repeat { u16 offset; u16 count; count/2 x u16 values at grid+offset }

until the next offset halfword is 0

```

Grid is **16 x 16 cells of 2 bytes**: `{ u8 height; u8 flags }`, 512 bytes, at
`data_02007CB0`. Confirmed independently: every chunk start offset is a multiple
of 32 (= one 16-cell row), maps carry 13..16 chunks, and nothing reaches past
byte 506. 162/162 decode.

Heights run 1..31. The flags byte takes only 7 values - `0, 1, 2, 3, 4, 8, 9` -
so it is a 4-bit field (3 and 9 are `1|2` and `1|8`). **Its meaning is not yet
known**; likely surface type / passability. This is the next thing to RE.

## BG tilemap

Buffer `data_020091A0`, 0x4000 bytes, holding **both** layers:

`0x0000..0x1FFF` = layer 0, `0x2000..0x3FFF` = layer 1, each 64x64 u16 entries.

Entry: bits 0-9 tile index, bit 10 hflip, bit 11 vflip, bits 12-15 palette.

**Only `unknown_04` feeds this buffer** (`func_0801F1A8` -> `func_0801ED24`).

`unknown_08` writes to a *different* buffer, `data_0200D1A0`, through
`func_0801EFB0`, with its own scatter format. Compositing `unknown_08` into the

BG map corrupts it - that mistake cost us a render full of noise.

Stream dispatch on the first byte is as for the terrain grid (0x10 / 0x01 /

0x11 / raw). What the LZ77 yields is a *resource*:

```

u32 header

   bit31      a u16 lookup table lives at resource + (header & 0x0FFFFFFF)

   bit30      stream indices are u16 rather than u8

then at resource+4, until the next offset halfword is 0:

   { u16 offset; u8 count; count x index }

```

Each index expands through the table into a u32 = **two adjacent BG entries**:

if the u16 table entry has bit 15 set, pair it with the next table entry and
mask both with `0x7fff`; otherwise the pair is `v | ((v + 1) << 16)` - two
consecutive tiles. With bit31 clear there is no table and the stream carries
literal pairs: `{ u16 offset; u16 byte_count; byte_count/4 x u32 }`.

Observed across 162 maps: 112 are `(0x11, table, wide)`, 40 `(0x01, table,

8-bit)`, and 10 variants of those.

### Tile base - the trap

A type `0x22` tile resource is loaded into VRAM at a **non-zero offset**
(`first + dest`, `dest` = low 16 bits of the outer size), so a BG entry's tile
index must have `dest / 32` subtracted before indexing the tileset. 82 maps are
type `0x20` with base 0; the other 80 are type `0x22` with bases 5..116. Render
without this and exactly half the maps come out as noise.

### How far it validates

Over 237,940 non-zero BG entries: **zero** palette indices fall outside the
map's own palette count. Tile indices resolve for **99.703%** of entries on maps
with no animation data, against 93.0% on maps that have it - the shortfall is
animation tiles, which are DMA'd into the charblock separately (case 5 of
`func_0801A518`: `animation_source` -> `animation_parameters`, a VRAM address)

and are not loaded by our renderer yet. They show as magenta.

## Animation tiles

`animation_parameters` is **0x06000020 for all 83 animated maps** - a VRAM
address, i.e. charblock tile 1. The tiles are DMA'd there raw (uncompressed)

from `animation_source`, `AnimationHeader.size` bytes, so they occupy BG tile
indices `1 .. size/32`, *below* the map tileset's base.

This is why the two fit together: all 80 type-`0x22` maps have animation and a
tileset base of 5..116, leaving the low indices free for it; all but 3 of the
type-`0x20` maps (base 0) have none. Of 8,347 BG entries that pointed below the
tileset base, **8,347 land inside the animation block** - a perfect match.

With animation loaded, **237,420 / 237,940 BG entries resolve (99.781%)** and

95 of 162 maps render with nothing missing. The 520 stragglers are probably the
four map objects in `MapRecord.first[4]`, which load their own graphics.

## Text

Encoding, cracked by frequency analysis and confirmed against known strings:

```

0x80 <code>      one character          0x81 <code>   second bank (0x08 = '&')

0x40 0x73        space                  0x40 0x3C <n> kerning, renders as nothing

0x40 0x3E <n>    wide space             0x01          switch to single-byte mode

0x00             end of string                        (each later byte is <code>+1)

0xB0..0xC9 'A'..'Z'   0xCA..0xE3 'a'..'z'   0x30..0x39 '0'..'9'

0xE4 '.'   0xEA '?'   0xEB '!'   0xEC ','   0xF4 "'"   0xFE '-'

```

Nine string-pointer tables, **3,220 strings, 97.9% decoding with no unknown
codes**, dumped to `assets/text/`:

| Table | Count | Contents |
|---|---|---|
| `0x085567F0` | 767 | UI strings |
| `0x08526680` | 753 | unit / monster names |
| `0x085680DC` | 725 | character names |
| `0x0855A64C` | 512 | mission names |
| `0x08565F14` | 128 | clan names |
| `0x085516D0` | 107 | internal ids (`CRN_NONE`, `CRN_DEF`) |
| `0x08557E98` | 92 | misc |
| `0x085668B0` | 84 | status / symbol text |
| `0x08569034` | 52 | misc |

### Dialogue

Two archives, both self-relative:

| Archive | Shape |
|---|---|
| `0x084E8FD4` | single bank, 11 config messages |
| `0x089C1484` | two-level: u32 bank offsets, then 63 banks of u16 message tables |

An offset table's length is implied by its smallest offset, since every offset
must clear the table itself. That is why a 32-bit pointer scan found nothing:
**offsets are u16 (or u32 for banks), relative to the archive base.**

Per message (`func_08013E9C`):

```
u16 flags    bit0 = format, bit1 = compressed, bits 4-7 = mode
payload      FFTA LZSS (the same func_0800543C codec) when bit1 is set
```

Format 0 (`func_0801407C`) is already the expanded encoding. Format 1
(`func_08013F20`) is compact: bytes under 0x80 are characters, the rest are
controls expanded through `func_0801439C`'s map, reproduced in
`tools/messages.py`.

Controls, as `@`-escapes: `@s` space, `@n` newline, `@p` page break, `@a@c` end
of message, `@<` / `@>` kerning, `@r` substitute a name, `@%` a counted insert.
This is where the raw `0x40 0x73` and `0x40 0x61 0x40 0x63` byte pairs we first
saw come from - `0x40` is literally `@`.

**4,492 distinct story messages** (plus 402 unused table slots that repeat an
earlier offset). Of the 3,108 that render, **3,100 come out with no unknown
code at all**: 2,173 in Latin script and 927 in Japanese, which is kana and
kanji that survived into the US cartridge rather than a decoding fault. The
eight that still show a stray byte are all in bank 61, the bank that is junk
for other reasons too.

It did not read that way until recently, and the reason is worth keeping.
"About 42% of story messages carry control bytes we have not identified" is
what this file used to say, and it was wrong twice: they were not control
bytes, and they were not unidentified. `tools/messages.py` rendered a glyph
by reading `0x80 <code>` only, while a glyph index is fifteen bits wide - see
"Sixteen glyph banks, not two" immediately below, which this same file had
already worked out and `tools/textcodec.py` had already implemented. Every
one of the 14,214 escapes was a glyph `textcodec.CHARS` could name. One stale
renderer and one stale line in a to-do list made a solved thing look open for
as long as nobody measured it.

From bank 1, the opening snowball fight:

```
Aww, man! \nWhy do I get stuck\non the weak team?@p@c...
Hey, @r.\nWhere's your little\nbear today?@a@c
```

### Sixteen glyph banks, not two

The reader above knew `0x80` and `0x81` and treated `0x82..0x8F` as stray
bytes. They are not stray. All sixteen are the same thing - `0x8N <code>` is
one glyph, index `(N << 8) | code` - and the proof is that reading them any
other way desynchronises the walk and starts misreading letters as controls.
Walking the whole corpus:

| Reading of `0x80..0x8F` | Entries that parse cleanly |
|---|---|
| `0x80`/`0x81` only, rest stray | 71.90% |
| all sixteen as `<bank><code>` | **100% of well-formed entries** |

378 distinct glyphs are in use across banks 0 to 12.

One honest qualification, from reading `func_0801407C` in the decompilation:
the renderer does not validate the lead byte at all. Its loop is "if the byte
is `@`, dispatch on the next one; **otherwise copy two bytes**". So the game
would happily draw a pair led by any byte, and `0x80..0x8F` is a property of
the data, not a rule the code enforces. Our tokeniser is deliberately stricter
than the ROM, because that strictness is what separates a real message from a
table slot pointing into the middle of one. The same function also shows a
control we have never seen stored - `@S`, which copies two NUL-terminated
strings and has no fixed width. It appears in **0** archive entries, so
nothing here depends on it. The entries that still
refuse to parse - 53 of 2,945 format-0 ones - every single one has a flag word
outside the family the archive actually uses (`0x10 0x11 0x12 0x20 0x22 0x30
0x32`), because their table slot points into the middle of another message.
**Zero entries with an in-family flag word fail to parse**, which is what makes
the reading believable rather than merely better.

Control widths were not guessed either. `expand_format1` emits each control
from the ROM's own format-1 table, and what it emits fixes the width: 2 bytes
for `@a @b @c @k @n @p @s @u @w @x @y`, 3 for `@! @% @< @> @g @l @r @t`, and 4
for `@f`, which carries a fixed `L`/`R` discriminator before its parameter.

### Writing text back

`tools/textcodec.py` is the inverse of all of the above, and
`tools/dialogue.py` exports the lot to one editable file:

```
[story 1:10 flags=32 comp=1]
You should speak@nup. Tell them your@nname, at least.@p@cYou can't be the@n"new kid" forever!@a@c@0
```

Spaces are written as spaces - a space has exactly one encoding, so that stays
reversible and the text stays readable. Glyphs with no known character survive
as `{bank:code}` escapes, so a message can be carried through the file and back
without understanding every byte in it.

Measured over the real archives, not a fixture:

| Claim | Result |
|---|---|
| format-0 entries the codec parses | 2,892 |
| `untokens(tokens(x)) != x` | **0** |
| `loads(dumps(x)) != x` | **0** |
| entries whose every glyph has a name | 1,925 of 2,863 |
| entries using a glyph bank above 0 | 875 |
| payloads that fail to survive a recompress | **0** |

The padding needed accounting for before any of that was true. An entry
decompressed from LZSS can carry bytes past its terminator: 859 entries carry
exactly one, every one of them zero, and no entry carries more. The message is
what precedes the terminator; the rest is the compressor's block size and is
not ours to reproduce. Claiming a round trip without separating the two fails
on 859 entries, which is exactly how this was found.

### Format 1 is refused, not guessed

226 in-family entries use format 1 and `compact()` will not write it. Under the
reading of `func_08013F20` in `messages.py`, a format-1 byte below `0x80`
becomes glyph code `<b>` itself - but bank-0 letters live at `0xB0..0xE3`, so
that reading cannot express a single letter. Brute-forcing a constant offset
gets 58.0% of bytes onto a letter glyph against a 20.3% chance baseline: better
than nothing and nowhere near an answer. Either the reader's character case is
wrong or format 1 carries no prose, and we have not settled which. So new
dialogue is written as format 0, which is proven byte for byte, and format-1
entries we do not touch keep their original bytes.

### Running it: the edit reaches the screen

For the text variants the verdict inverts. Everywhere else in this project a
frame hash matching the original is the pass; here it is the failure, because
dialogue that changed without the screen changing proves nothing. Three
images, three checkpoints, `--demo --sav`:

| Image | 3,600 | 9,000 | 18,000 |
|---|---|---|---|
| original | `b6fbaf39fbf4e0f3` | `803998bb0acbf883` | `0e90ec8658c5268e` |
| `textnull` | same | same | same |
| `text` | **`36459847fd89428e`** | same | same |

At 3,600 frames the game is part-way through the opening snowball fight, one
character at a time into the message box. The original draws `What's yo`; the
edited image draws `WHAT'S Y`. DISPCNT `1f40`, 140 colours, no unhandled SWIs
and no flat frame in either - the game is running normally and simply drawing
different text. 9,000 and 18,000 match because what is on screen there is not
driven by these messages.

`textnull` matching is not evidence of anything by itself - it is byte-identical
to the source, so it is a check on the harness, not on the codec. The codec's
own proof is that it comes out byte-identical at all, over 1,798 messages
decoded and re-encoded in place.

### Writing dialogue longer than the slot it shipped in

A glyph is two bytes whatever it says, so substituting characters one for one
cannot change a length and needs nothing moved - that is what `make_mod.py
text` does, in place, to 1,798 messages. Writing *new* dialogue is a different
matter: a longer line changes its entry's offset, every later offset in its
bank, and the bank offsets above that. The archive has to be rebuilt and
relocated. `tools/dlgarc.py` does that, and `make_mod.py dlggrow` is it
running end to end.

**It is done, and it is on screen.** The opening line went from 63 bytes of
payload to 117 - a third line of text the original archive had no room for -
and the game drew it:

| | original | `dlggrow` |
|---|---|---|
| frame 3,600 | `What's yo` | `What's yo` (identical: the edit is later in the line) |
| frame 3,720 | `Le` (already on the next speaker) | **`What's your problem,` / `new kid? Lost in` / `the snow, are you?`** |
| frame 3,900 | - | hash `30dbfffb68c748ad`, which is the **original's frame 3,720** |

That last row is the part worth keeping. The modded run does not merely survive
the longer line; it reaches a state the original also reaches, bit for bit,
180 frames later - exactly the delay a longer line of typewriter text costs.
Nothing downstream is damaged, it is just behind.

#### The four obstacles, and what each turned out to be

The previous version of this section listed four measured obstacles. Three
were real and are handled. **One was an artifact of our own misreading**, and
that is the more useful entry:

| Obstacle | What it turned out to be |
|---|---|
| Bank offsets are **not monotonic** (out of order at 1, 37, 42, 44, 55) | Real, and harmless once banks are packed in *address* order rather than slot order. The rebuilt table keeps every slot pointing where it did. |
| A sentinel offset marks unused slots | Real: `0xFFFF`, 56 of them over the 54 distinct banks, and 53 banks end with one. It is copied through as the raw number it is, never recomputed as an offset. |
| Slot indices are load-bearing | Real, and the strictest constraint here: every `0x0F` operand names a *slot*, and 1,471 of the 4,028 slots deliberately repeat an offset so two events can share a line. Slot count, slot order and slot sharing all survive a rebuild unchanged; `selftest.py` asserts that no message lands under a different index. |
| Per-bank offsets are u16, so a bank cannot exceed 64 KB - "one bank has **288 bytes of headroom**" | **Artifact.** That 288 came from bank 61, which is reached as a message bank but is not one: read as a u16 slot table it gives 240 decode errors in its first 400 slots, and its "offsets" are plainly u32 values whose high half counts 3, 3, 3, 4, 4 as you walk it. The largest offset in a bank that *does* decode is bank 1's `0x4104`, so a real message bank has about **48 KB of headroom**, not 288 bytes. |

Bank 61 is why `dlgarc.rebuild()` copies banks **verbatim by default** and only
takes one apart when something inside it changes. A structure nobody has
decoded must not be re-serialised - and it does not need to be, because its
offsets are relative to its own base, so moving the bytes is enough.

#### Two more things the shipped ROM does that our readers did not allow

Both were found by relocating, not by reading:

**Nine bank offsets are even but not 4-aligned** (`0x252EE`, `0x2560E`,
`0x256C2`, `0x2839A`, `0x29F8E`, `0x2AADE`, `0x2BA36`, `0x2C632`, `0x2DAFE`).
`_implied_count()` required every offset to be a multiple of the table's entry
width, so it aborted at bank 37 - and still returned 63, because by then the
bound was already the minimum. **The right answer by luck.** Relocate the
archive so those banks shift by an odd multiple of 2 and the luck runs out:
the walk breaks at bank 0 and reports one bank out of 63. The engine never
cared; it loads the offset as a u32 from the table, which *is* aligned, and
what the offset points at only needs u16 alignment. `_implied_count` now takes
`align` separately from `width`.

The order that happened in is worth recording. The relocated images had
**already booted and played correctly** when our own reader declared the
archive broken. The emulator was right and the reader was wrong, which is the
opposite of the usual direction and the reason this was caught at all.

**The top-level count cannot use slot 0.** Inside a bank, slot 0 is the lowest
offset, so `u16[bank] / 2` is the slot count. At the top level slot 0 is bank
0, which sits at `+0x30974`, two thirds of the way in - taking the same
shortcut gives **49,757 bank slots** instead of 63. The count has to come from
the smallest offset, which means walking the table.

#### Eleven messages that were never in the game

Relocating the archive a second time, to join it to the authoring path,
exposed a third reader bug - the worst of the three, because it had been
feeding the editable dump all along.

A slot holding `0xFFFF` is unused. `dlgarc.entries()` has always skipped
those; `dialogue.py`, `text_roundtrip.py` and `messages.read_bank` did not.
`bank + 0xFFFF` lands in whatever follows the bank, so each one decoded as a
message - usually the **tail of a real message in the next bank**, which is
exactly why nobody noticed:

| Slot | Decoded as |
|---|---|
| `story 9:9` | `decision.@a@c@0` |
| `story 13:31` | ` mythril ore!@a@c@0` |
| `story 44:52` | `po!@a@c@0` |

53 story slots are sentinels and 13 more point inside their own bank's slot
table (all in bank 61); 11 of the 66 survived the codec and reached the dump
as editable messages. The dump is now **2,881 messages, not 2,892**.

Two consequences worth stating plainly:

* `make_mod.py text` was **writing to two of them.** One landed in the middle
  of `story 61:38`, a **format-1** entry - the one format `textcodec`
  deliberately refuses to touch - and uppercased glyph bytes over it. That
  image had been boot-tested and passed, because the corruption is nowhere
  near the opening scene. It is fixed, and the rebuilt image is otherwise
  byte-identical to the one that was tested.
* The count of format-0 entries that **fail** to tokenise falls from 53 to
  **5**. Most of our "unreadable messages" were never messages.

The rule now lives in one place, `messages.entry_slots()`, and all three
readers call it.

#### A reader pinned to the shipped layout

The same relocation found a fourth. `cutscenes.raw_scripts()` and
`dlgarc.banks()` both default their `end` argument to where the archive stops
*in the shipped ROM*. Follow the literal into a relocated archive and that
default is below the whole structure: `raw_scripts` raised a `KeyError` three
frames deep, and `banks` silently returned the last bank as **zero bytes**.

Nothing in this ROM records where a structure ends - that is the extent rule
this whole project runs on - so a relocated archive genuinely cannot be
walked without being told its size. Both now say so instead of guessing, and
`scriptasm.apply()` returns the size for exactly this reason.

### The font

`tools/font.py`. Found by reading the consumer, not by scanning for
tile-shaped bytes - `func_0801344C` is four lines long and gives up both
addresses at once:

```c
const u8 data_08433330[][128];      /* the glyph bitmaps   */
const u8 data_084966B0[];           /* one width per glyph */

u8 func_0801344C(void *destination, s16 index)
{
    data_0836D4BC[0](destination, data_08433330[index], 128);
    if (g_state_020020D0.mode != 0)
        return 16;                  /* fixed-width mode    */
    return data_084966B0[index];
}
```

The two addresses check each other: `0x084966B0 - 0x08433330 = 0x63380`,
exactly 3,175 glyphs of 128 bytes with nothing left over, and the highest index
any message uses is `0xC28` - inside that range and close to its end. Every
width is 3..12, none zero and none above the 16 the fixed-width path returns.
Uncompressed, so glyph *n* is simply at `0x08433330 + n * 128`.

The arrangement is two 8x16 halves, not one 16-wide raster, because that is how
the 128 bytes reach VRAM: bytes 0..63 are the left eight columns, four per row,
low nibble leftmost, and 64..127 the right. Reading it as one 16-wide raster
draws every glyph twice side by side - a Latin glyph is at most 8 wide, so its
right half is zero and the mistake shows up as clean duplication rather than
noise. Only four of the sixteen 4bpp levels are used; drawing all non-zero
levels as solid ink turns a kana into an unreadable blob.

### What the font says

Bank 0 is a **Japanese font with Latin bolted on**:

| Range | Contents |
|---|---|
| `0x00`-`0x50` | 81 hiragana, JIS order, minus the archaic wi and we |
| `0x51`-`0xA1` | the same 81 katakana |
| `0xA2`-`0xA5` | vu, ideographic comma and stop, long-vowel mark |
| `0xA6`-`0xAF` | **the digits 0-9** |
| `0xB0`-`0xE3` | `A`-`Z`, `a`-`z` |
| `0xE4`-`0xFE` | Latin punctuation |
| `0x123`+ | kanji, to the end of the 3,175 |

**This overturned a mapping we had been using all along.** `text.char` put
`0`-`9` at `0x30`-`0x39` - a frequency-analysis result that happens to look
like ASCII. Those ten glyphs are hiragana (pa hi bi pi fu bu pu he be pe). The
real digits are at `0xA6`-`0xAF`, immediately before `A`. `func_080142DC`
agrees from the other direction: it builds numbers with
`glyph = (digit + 0xE8) | 0x8000`, which lands on `0x118`-`0x121`, a second
digit set in bank 1. 52 glyphs of dialogue had been decoding as digits that are
nothing of the kind. The string tables turned out not to use that range at all,
so no extracted figure moved - but the mapping was wrong either way and is
fixed in `text.py`.

It also corrected one of the four guesses made from context. `{0:EE}` was read
as an ellipsis from "I ask again..."; the font shows a **colon**, and "let me
explain:" reads at least as well. `{0:F6}` = `"` and `{0:F1}` = `/` were right.
**Three of four context guesses survived contact with the font, which is about
the hit rate that kind of evidence deserves.**

| | before the font | after |
|---|---|---|
| named glyphs | 72 | **257** |
| unnamed indices in use | 307 | 155 |
| unnamed glyph *uses* | 18,669 | **1,628** |
| messages with every glyph named | 1,855 | **2,306** of 2,863 |
| bank-0 glyphs still unnamed | 141 | **0** |

Everything still unnamed is kanji, and it only appears in Japanese that
survived in the US cartridge: development cut labels (`KATTO BANGOU 001`, from
`0x9F2` = ban and `0x512` = gou) and untranslated dialogue, moogle *kupo* and
all. None of it is in the way of writing an English campaign.

The codec was re-verified after every one of these changes: `loads(dumps(x))`
still differs on **0** of 2,892 entries, and `textnull.gba` - every uncompressed
message decoded and encoded straight back - still comes out byte-identical to
the cartridge.

### Naming the glyphs

68 glyph names come from `text.char`. Four more were read off their context in
otherwise fully readable messages:

| Glyph | Character | The message that shows it |
|---|---|---|
| `{0:F6}` | `"` | `I know some "little girls" who can kick...` (132 uses, always paired) |
| `{1:09}` | `*` | `No problem! *hick* I feel great!` (14 uses, always paired) |
| `{0:F1}` | `/` | `Turn attack name display during battle ON/OFF.` |
| `{0:EE}` | `...` | `I ask again...` / `let me explain...` |

That is weaker evidence than rendering the font, and it is marked as inferred
in the source. Getting one wrong costs a wrong-looking character in the dump
and nothing else - the escape it replaced was already lossless, and the round
trip has to pass either way. The remaining 307 unnamed glyph indices, 18,669
uses, need the font rendered and read off.

## Encounters and unit placement

**442 encounter records of 0x28 bytes at ROM `0x0854CD54`.** This is
fftadecomp's `g_table_0854CD54`, and both the base and the stride are proven
from code, not guessed: `src/08092784.c` declares
`extern u8 g_table_0854CD54[][40]`, and the script opcode handler at
`0x08122D20` indexes it with `idx*40` off a literal `0x0854CD54`.

**Indices are 1-based.** Record 0 overlaps unrelated coordinate data; the
first real encounter is index 1 at `0x0854CD7C`. The game's own index comes
from `func_0800A018()`, which returns `g_state_020020D0.index`.

| Offset | Field |
|---|---|
| +0x00 | u16 unit count |
| +0x02 | u8 map id, 1..162 |
| +0x04 | u32 pointer to `count` unit records |
| +0x10 | u32 pointer to a list of `(u8 x, u8 y)` coordinates, or 0 |
| +0x1C | u32 pointer to a second coordinate list, or 0 |

Coordinate lists are packed back to back in `0x0854BBxx`, so a list's length is
implied by the next pointer in address order - the same trick the map and text
archives use.

The record boundary is pinned by a check that admits no slack: **the gap
between consecutive unit pointers is exactly `count * 0x30` for all 441
consecutive pairs, with no exceptions.** `tools/encounters.py` asserts this on
every run. An earlier framing of this table was 0x38 off and still passed
weaker checks, so this one is worth re-running.

### Unit record, 0x30 bytes

| Offset | Field |
|---|---|
| +0x01 | job, index into the job table (`0x08521A14`); the name is that record's u16 at +0 |
| +0x03 | level, 0..99 |
| +0x05, +0x06 | x, y |
| +0x07 | facing, 0..3 |
| +0x08 | u16[5] equipped item ids, 0 for empty |
| +0x14..+0x27 | mastered-ability bitmask: bit b = entry b+1 of the race learn list |
| +0x28, +0x29 | equipped reaction and support, as learn-list indices |

**2,850 unit placements across 442 encounters, referencing 133 of the 162
maps.** The job byte was long documented here as a string id into
`units.json`. It is an index into the job table: every value landed in range
under both readings, so a range check could not tell them apart, and 2,821 of
2,850 units carried the wrong name. What does tell them apart is that the gear
of generic playable units fits the job's equipment mask under this reading
(2,332 of 2,355, the misses all shields) and about half the time one job off.
Encounters 1 and 2 are test battles - all units at level 1, encounter 2 being
nine of them in a 4x4 block, five facing 0 and four facing 2, which is also
what confirms +0x05/+0x06 as coordinates and +0x07 as facing.

### What is not established

The mission *names* (512 of them) do not align one-to-one with these 442
records; the link is byte +0x45 of the mission record (see "Missions").
Fields +0x08, +0x0C, +0x14, +0x18, +0x20 and +0x24 are unidentified.

## How a battle picks its map

This is solved, and the chain is closed end to end.

`func_0801A100` is the map setter, and it settles the numbering convention:

```c
void func_0801A100(u16 index, u8 value)
{
    if (index == 0) index = 0xFF;   // no map
    else            index--;        // 1-based -> 0-based
    data_02007F10.index = index;
```

**Map ids in data are 1-based, and 0 means "no map".** Everything downstream
reads `data_08569104[data_02007F10.index]`.

Its one caller is the battle-setup state machine, `src/080241B4.c:82`, in
mode 0xA:

```c
func_0801A100(func_080C95A8(7), 0);
```

`func_080C95A8(7)` is `g_state_02000000.values[7]`, a single RAM byte at
`0x02002037`. So the map is **not** read from the encounter record at load
time: it is read from a state slot that something wrote earlier. That is why
no field of the encounter record correlates with map geometry - the question
was wrong, not just the statistics.

Slot 7 is read in exactly one place. To find the writer, scan the ROM for
Thumb `BL` pairs targeting the setter `func_080C95C0` and disassemble the
instruction that last defines `r0` at each site. There are 51 call sites and
exactly two pass index 7, both inside one function at `0x08122D20`, which
fftadecomp has not recovered:

```
08122D20  push {lr}
08122D22  ldrb r0, [r1, #1]     ; instruction[1]
08122D24  cmp  r0, #0
08122D26  bne  0x8122d48
08122D28  bl   0x800a018        ; func_0800A018() -> encounter index
08122D30  lsls r1, r0, #2
08122D32  adds r1, r1, r0
08122D34  lsls r1, r1, #3       ; idx * 40
08122D36  ldr  r0, [pc, #0xc]   ; = 0x0854CD54
08122D3A  ldrb r1, [r1, #2]     ; record field +0x02
08122D3C  movs r0, #7
08122D3E  bl   0x80c95c0        ; state[7] = record[+0x02]
08122D42  b    0x8122d50
08122D48  ldrb r1, [r1, #1]     ; literal from the script
08122D4A  movs r0, #7
08122D4C  bl   0x80c95c0        ; state[7] = instruction[1]
08122D50  ldr  r1, [pc, #0xc]
08122D52  movs r0, #0xa
08122D54  strb r0, [r1]         ; battle mode = 0x0A
```

In C:

```c
if (instruction[1] == 0)
    state[7] = g_table_0854CD54[func_0800A018()][0x02];  /* record default */
else
    state[7] = instruction[1];                           /* script override */
battle_mode = 0x0A;
```

So **the encounter record supplies the map at field +0x02, and a cutscene
script may override it with a literal.** Setting the mode to 0x0A is what hands
control to `src/080241B4.c`, which reads the slot back out.

An independent check agrees: with map = `+0x02 - 1`, **2,849 of 2,850 spawn
coordinates land on a tile that has a height - 99.96%, against a chance
baseline of 89.67%** measured by assigning each encounter a random map. The
single exception is a level-1 White Mage at (8,8) in encounter 19, a filler
slot. The earlier framing of this table scored 89.5% against 85.9%, which is
how a wrong answer looks when the test has no power.

## The script engine

There are two engines, both with `{u16 length, u32 handler}` opcode tables. The
small one is a side show; the large one runs the cutscenes.

| | small VM | cutscene engine |
|---|---|---|
| opcode table | `0x0836D5A4`, 17 entries | `0x083A7EE4`, 114 entries |
| interpreter | `func_0800A154` | not located |
| loader | `func_0800A10C` | `func_0812237C` |
| archive | `0x08A1A908`, ~3.6 KB | **`0x089A5D54`**, 62 groups |
| terminator | opcode `0x00` | opcode `0x02` |

Walk either table by requiring `1 <= length <= 32` and an odd ROM handler
pointer; the large one runs `0x083A7EE4..0x083A8190`, and a secondary table
begins immediately at `0x083A8190`. Handlers are called as
`(r0 = context, r1 = instruction)`. Lengths include the opcode byte.

### The cutscene archive

Two levels, u32 offsets at both, **group numbers 1-based**:

```c
group  = base + u32[base + (group_no - 1) * 4];
script = group + u32[group + script_no * 4];
```

A group's script count is implied by its first offset divided by 4 - the same
self-relative trick the map and text archives use. **62 groups, 233 slots.**

A script's **length comes from the pointers, not from a terminator**: it runs
to the next stop address, where the stops are every other script address *and
every group table*, because the tables are interleaved with the scripts rather
than gathered at the front. That gives 111,328 bytes across 213 distinct
addresses (20 slots share an address with another), plus 1,180 bytes of
tables, filling the 112,432-byte block from `0x089A5D54` up to the dialogue
archive at `0x089C1484`.

Walking a script until opcode `0x02` is **not** how to find its end. For 229
of the 232 consecutive pairs, the first `0x02` falls well short of where the
next script begins - **45,868 bytes, 41% of the archive, lie past those
terminators**. What a `0x02` ends is one execution path, not the stored
script.

An **event directory** at `0x08A19970` holds `{u8 group; u8 script; u8 bank;
u8 zero}` per entry, index 0 a dummy because groups are 1-based. It enumerates
every `(group, script)` pair in archive order.

`tools/cutscenes.py` reads all of this and dumps `assets/scripts/cutscenes.json`.

### How this was validated

Three checks, none of them a curve fit:

1. **All 227 operands of opcode `0x0C` land in 0..162** - the exact battle-map
   count - with 0, "use the encounter record's map", the most common single
   value. For random bytes that is `(163/256)^227`.
2. **The 233 slot extents tile the archive block exactly**, from the base to
   the dialogue archive, with no overlap and nothing left over. A wrong base
   or a wrong stride does not tile.

   This replaces an earlier check - "199 of 233 slots terminate on opcode
   `0x02`" - which **measured nothing**. Walking a script is unbounded, so a
   walk that ran off the end of its own script simply continued into the next
   one and found a `0x02` there. The statistic described where `0x02` bytes
   happen to sit in the archive, not where scripts end, and it is the reason
   the first rebuild dropped 41% of the content. See "A second wrong turn"
   below.
3. **The event directory's 233 entries reproduce the two-level walk exactly and
   in order.** Two unrelated structures agreeing pair for pair.

### Opcodes identified

| Opcode | Len | Meaning |
|---|---|---|
| `0x00` | 4 | jump, target = `length + i16(operand[1..2])`, condition `operand[0]` |
| `0x01` | 3 | spawn a sub-script at `length + i16(operand[0..1])` |
| `0x02` | 1 | end; frees `context+8` |
| `0x0C` | 2 | **select battle map**: 0 = encounter record `+0x02`, else literal |
| `0x0F` | 4 | **show a dialogue bubble**: `[message, speaker, offsets]` |
| `0x13` | 1 | spawns a task via `func_0812640C` (closes/advances the bubble) |
| `0x15` | 2 | wait, operand in frames (`0x3C` = 60); the most common opcode |
| `0x20` | 5 | place an actor (id, position, facing) - inferred from usage |
| `0x47` | 7 | two u16 fields, a mode and an amount; indexes `0x083A8190` |
| `0x49` | 2 | decompresses a resource with the FFTA LZSS codec |

Verified in this pass, each one read from its handler and then tested against
every script in the archive (see "Verifying the wiki's opcode page" below):

| Opcode | Len | Meaning |
|---|---|---|
| `0x06` | 4 | fade; **a no-op when the scene mode is 3** |
| `0x11` | 2 | display a message, one-byte index |
| `0x12` | 2 | notice; **bit 7 of the operand picks one of two categories**, index = operand − `0x80` when set |
| `0x18` | 2 | predefined event; `0x0A` set Marche's name, `0x0B` set the clan name, `0x0E` save, and cases 3, 6, 7, 9 exist too |
| `0x1F` | 6 | place actor: `[id][pos nibbles][facing][two nibbles][byte]` |
| `0x25` | 4 | change facing (actor, facing, third operand) |
| `0x26` | 3 | look at actor (actor, target) |
| `0x2F` | 4 | teleport, absolute: `[actor][x][z]`; **`0xFF` in a coordinate keeps the current one**; tiles convert by `>> 5`, so **1 tile = 32 subunits** |
| `0x48` | 2 | set map type; the setter switches on **cases 0..6 - seven types** |
| `0x4B` | 2 | set BGM; the operand is a **direct song-table index** (see "Script audio ids are song-table indices"); **`0xFF` means "use the scene default"**, from encounter record **`+0x26`** |
| `0x4C` | 4 | play sound: **u16 little-endian id** in operands 1-2, also a **direct song-table index**; operand 3 a **mode** that picks the driver player (`0xFF`→1, `2`→1, `4`→2) |
| `0x54` | 2 | set weather; only `0`, `1`, `2` ever used |
| `0x5A` | 2 | show clip; **ids are 1-based** - the handler subtracts 1 |

### Verifying the wiki's opcode page

Data Crystal's `:Scripting` page describes 75 opcodes where we had 10. None of
it was adopted on trust. Two independent routes were used for each claim.

**Route one - read the handler.** The table at `0x083A7EE4` gives a handler
address per opcode, and **110 of the 114** handlers exist in fftadecomp's
`src/`, including 20 of the 22 opcodes a campaign needs. Facts only, never
their code.

**Route two - test the operand values.** Each description predicts something
falsifiable about the operands, checked across all 213 scripts. (The next
paragraph is as it stood while our walk was wrong; see the note after it.)

That second route came with a trap worth recording. Walking **all** 213
scripts, opcode `0x48` showed values up to 8 and **28 violations** of the
wiki's "0..3", which looked like a clean refutation. Restricted to the **181
scripts that walk cleanly**, `0x48` takes only `{0: 151, 1: 45}` and violates
nothing. **Every one of those 28 came from the 31 desynchronised walks.** So
the refutation was an artifact - the third time the desync nearly produced a
false conclusion in this area - and the contamination is itself evidence that
those 31 walks really are garbage rather than legitimately different. Every
figure below is from clean scripts only.

**Correction.** The 31 walks were not garbage: they had run past a `0x17`
("Where a script ends", below). With every script walked by extent, `0x48`
takes `{0: 136, 1: 55}` and then 2..8 once each, so the wiki's "0..3" *is*
violated. The handler switches on 0..6; what 7 and 8 do is not established.

**Confirmed.** Facing in `0x1F`/`0x20` is exactly `0..3` across 910 uses with
zero exceptions. `0x5A` has **zero** zero-operands in 375 uses, which is what
makes the handler's `-1` meaningful. `0x54` uses exactly `{0, 1, 2}`. `0x0C`
never exceeds 162. `0x4C`'s id really is a little-endian u16. `0x18`'s three
named events each have their own dedicated call, and `func_0812B208` /
`func_0812B230` sit `0x28` apart like two parallel name-entry routines.

**Where we now know more than the page.** Seven map types rather than four
(`func_08123E00` switches on 0..6). `0x4B`'s `0xFF` default and the encounter
field `+0x26` that supplies it - a field we had not identified, which has only
11 distinct values in 0..41, and which reaches the same two setters as a
literal operand. `0x2F`'s `0xFF` "keep current" and the 32-subunits-per-tile
conversion. `0x5A`'s 1-based ids, the same convention as map ids. `0x12`'s
high-bit category select. `0x4C`'s mode byte, which the page calls unknown.
`0x06`'s no-op path. And in `0x1F`, operand 4 is two nibbles with operand 5
separate, not the single u16 the page describes; in `0x20`, only the low nibble
of operand 4 reaches the callee.

**Still unsettled.** The unit of `0x15`'s delay: we read frames, the page says
hundredths. The handler only stores the byte into a timer, so it cannot decide.
Operand frequencies lean our way - 30 dominates with 771 uses, then 20, 60 and
10, which are the half-second and one-second values at 60 fps - but that is
suggestive, not proof. The page's labels for map types `0x02` "pub" and `0x03`
"Monster farm" also stay unverified, because clean scripts only ever use 0 and
1; both carry the page's own "needs verification" marker.

A typical script opens by setting up, selecting its map, placing its cast, then
waiting and spawning sub-scripts:

```
1A 80 05 01
53 01 00
0C 00              select map 0 -> use the encounter record's own map
20 0f 53 00 01     place actor
20 10 63 02 01     place actor
...
15 3c              wait 60 frames
01 0e 00           spawn sub-script
02                 end
```

### How the engine actually dispatches, and why there is no terminator

`func_08122ABC` is the whole interpreter loop:

```c
typedef struct { u16 length; CommandHandler handler; }
    __attribute__((packed)) CommandEntry;

const CommandEntry *entry = &table[*command];    /* table = 0x083A7EE4 */
result = entry->handler(state, command);
state->position += entry->length;
/* repeats while result == 0x110 */
```

Three things follow, and each one corrected something we believed.

**The length table reading is confirmed.** A packed `{u16, pointer}` is a
6-byte entry with the length at offset 0, which is exactly what
`opcode_lengths()` reads and exactly how the engine advances. Where Data
Crystal's wiki lists a different length - `0x16`, `0x2B`, `0x2E`, `0x3C`,
`0x65` - ours comes from the structure the game itself indexes, so those five
are wiki transcription errors. Their other 67 lengths agree with the ROM and
are a free cross-check.

**There is no bounds check.** The loop indexes `table[*command]` for any byte
value, with no range test against the 114 entries. A stray `0xFF` would read
255 entries in and call whatever that garbage decodes to as a function
pointer.

**Two opcodes end a script.** The dispatcher has no terminator of its own: it
loops while a handler returns `0x110` and hands any other status to the task
callback at `0x08121FB8`. That callback answers 3, "task finished", for
`0x11D` and `0x11E`. `0x02` (`0x08122B8C`) returns `0x11E` and `0x17`
(`0x08122E50`) returns `0x11D`. No other handler builds either constant
(`tools/probe_script_end.py`).

This confirms from the code what the write side had already found by running
the game: `selftest.py` records that rebuilding the archive from disassembled
instructions "silently drops everything past each script's first `0x02` - 41%
of this archive - because a script does not end there", a bug that booted fine
and then froze the opening cutscene.

### Where a script ends

A script's extent runs to the next pointer, and everything in it is code:
what follows a `0x02` or `0x17` is usually a sub-script that `0x00`/`0x01`
starts. Up to three `0xFF` bytes at the end are alignment padding. Six of the
213 distinct addresses are empty slots: four point at the next group's offset
table and two hold only padding.

Walked that way, **all 207 non-empty extents decode, 34,395 instructions, with
no failure**. Checks on it (`tests/script_roundtrip.py` part 13):

| check | result |
|---|---|
| lengths shuffled among the opcodes (control) | at least 195 of 213 fail |
| `0x00`/`0x01` targets landing on an instruction in the same extent | 2,245 of 2,245 |
| `0x19`, `0x64`..`0x6A`, `0x6C`..`0x71` targets, the same | 2,681 of 2,681 |
| `0x0F` ids outside their resolved bank | 0 of 2,432 |

The instruction count matches ffta-composer's census (`related-work.md`).

**The wrong turn.** `disassemble()` used to stop at the first `0x02`, and 32 of
213 walks never met one before an unknown byte, 31 of them `0xFF`. We called
them desynchronised and gave 85.0% as the real figure. They had ended on
`0x17`, run through the padding or into the next bytes, and stopped there.
`0xFF` is indeed not a terminator - adding it as one was tried, and with `0x00`
also accepted, random length tables beat the real one - but the question was
wrong: it assumed `0x02` was the only end.

### Authoring scripts: tools/scriptasm.py

The assembler is the counterpart of `dialogue.py`, and it is held to the same
standard: `assemble(disassemble(x))` must return `x` for **all 213 extents**,
and it does. 34,505 items decode (table bytes of the empty slots included),
all under a name from the table below, and 90 loose bytes become `.byte` - so
every byte is accounted for.

Three design rules, each forced by something recorded above.

**Lengths come from the ROM, never from the tool.** `check_spec()` compares
every operand layout it names against the width the dispatch table gives, and
refuses to load on any disagreement. Naming a field wrongly is therefore a
startup error, not a corrupted build. The proof script breaks this on purpose
and confirms the refusal.

**An extent is not a script.** The unit of work is the pointer-sliced extent,
so the 41% of the archive past each first `0x02` survives, and padding comes
back verbatim as `.byte`.

**`scriptasm apply` relocates a length change** rather than refusing it.
Extents are sized by distance to the next pointer, so a longer one cannot be
written where it sits; `apply` notices and rebuilds the whole archive in free
space, repointing `0x081223C0`. It refuses only a change that would break a
jump written as a number - see "Where it is safe to make a script longer". `--relocate never` brings
back the old behaviour.

What it looks like - the opening snowball fight, group 1 script 0:

```
000B: setmap scene
000D: maptype 1
0010: place5 15 3/5 0 1
...
003D: bgm 24
0057: brightness 19 60 100
005B: wait 60
005D: spawn @L006E
@L006E:
006E: camera 152 102 1 130
...
007C: end
@L007D:
007D: wait 28
```

`setmap scene` is operand 0, which the handler resolves to the encounter
record's own map; `end` at `007C` with code continuing at `007D` is the extent
rule made visible.

Verified end to end: an unedited document rebuilds the source ROM **byte for
byte** (sha1 `4ac05441f4de70a4ec3dd932116346c61b8783d9`, the same null-edit
control used for the text codec), and changing `bgm 24` to `bgm 11` moves
**exactly one byte**, at `0x089A5EAA`.

**Verified on screen.** Doubling every `wait` in the opening script (60 bytes,
one extent) and booting it headlessly under gba-recomp: at frame 3,600 the
original draws `What's yo` and the edit draws `He didn't wa` - an earlier line
of the same conversation, with a different speaker and portrait - while frame
9,000 has reconverged. No unhandled SWIs, no flat frames, 140 colours both
ways. The engine executes what the assembler emits.

Getting there needed a second attempt, and the first one is the instructive
part. The original edit rotated the cast's facings: 9 bytes changed, the image
booted cleanly, and the frame hash was **identical** to the original at both
checkpoints. The edit was real but invisible, because the same script sets
facings again later with `0x25`, so the value written at placement never
survives to be drawn. A `wait` cannot be overridden that way - every
instruction after it happens at a different time. **An edit that changes bytes
and boots proves nothing about the engine; only an edit the engine cannot
overwrite does.**

### Jumps and labels

Sixteen opcodes take as their last two bytes a signed distance from the end of
the instruction: `0x19` jumps, `0x00`/`0x01` start a child script, and
`0x64`..`0x6A`, `0x6C`..`0x71` branch on a condition. `scriptasm` dumps the
distance as `@name`, with `@name:` in front of the instruction it lands on, and
computes it again on the way back. A line added before a `@name:` is skipped by
jumps to it; one added after it runs.

**Group bases must stay 4-byte aligned.** The game reads a group's offset
table with a 32-bit load, and all 62 bases in the shipped archive are aligned.
The rebuild packed them end to end, which every earlier boot test survived by
growing each extent by 16 bytes. It now pads each group with `0xFF`, and
`apply` takes the old padding off the extents of a resized group first.

Booted (`python tests/test.py labels --boot`), a two-byte insertion at
`+0x007D` of the opening script, archive relocated and the original wiped,
compared with the original at frames 3,600 and 9,000:

| image | result |
|---|---|
| `wait 0`, labels | same at both |
| `wait 255`, labels | differs at 3,600: the inserted line runs |
| `wait 0`, the same jumps as numbers (control) | differs at both |
| groups 2 bytes off alignment (control) | one frame at both: frozen |

### The 114 opcodes

The names `scriptasm` writes. The last column says how far to trust the
description: **screen** (9) - its effect has been seen in the emulator;
**handler** (76) - read from the handler and what it calls; **unclear** (29) -
the handler was read but what it is for is not known, and the name says only
what it does. Operand types: `nib` is two 4-bit values written `x/y`, `keep` is
a byte where 0xFF means unchanged. Label operands are `i16`.

`hide` and `show` were settled by inserting `0x24` and `0x23` for actors 15,
16 and 17 into the opening: with `0x24` the three vanish from frames 2,400 and
3,600, with `0x23` nothing changes.

| op | name | operands | what it does | evidence |
|---|---|---|---|---|
| `00` | `spawn_as` | `u8 i16` | start a child script of this kind at the label | handler |
| `01` | `spawn` | `i16` | start a child script (kind 128) at the label | handler |
| `02` | `end` |  | end this script | handler |
| `03` | `wait_kind` | `u8` | wait for child scripts of one kind (255 any) | handler |
| `04` | `wait_all` |  | wait for every child script | handler |
| `05` | `stop_children` |  | release all 16 child script slots | handler |
| `06` | `brightness` | `u8 u8 u8` | brightness task: mode, frames, level; waits | handler |
| `07` | `brightness_default` |  | the same task with no operands | unclear |
| `08` | `blend_on` |  | write 0, 3, 16, 0 to the blend registers | handler |
| `09` | `blend_off` |  | clear the blend registers | handler |
| `0A` | `actor_sprite_value` | `u8 u8` | pass a value to the actor's two sprite objects | unclear |
| `0B` | `fade_alpha` | `u8 u8 u8` | interpolate the two BLDALPHA weights over frames; waits | handler |
| `0C` | `setmap` | `map` | load a map | screen |
| `0D` | `scene_state_12` |  | set scene state 12 and wait for 14 | unclear |
| `0E` | `show_bg01` | `u8` | set or clear display bits for BG0 and BG1 | handler |
| `0F` | `message` | `u8 u8 u8` | dialogue: text, speaker, flags | screen |
| `10` | `set_state_a4` | `u16` | store a halfword in mission state +0xA4 | unclear |
| `11` | `message_centered` | `u8` | centred message | handler |
| `12` | `notice` | `u8` | notice box | handler |
| `13` | `message_advance` |  | task that closes or advances the bubble | unclear |
| `14` | `await_signal` | `u8` | wait for a completion nothing here starts; unused | handler |
| `15` | `wait` | `u8` | wait frames | screen |
| `16` | `wait_long` | `u16` | wait frames, 16-bit | handler |
| `17` | `finish` | `u8` | set the scene control mode and end the script | handler |
| `18` | `event` | `u8` | named event or transition | handler |
| `19` | `goto` | `i16` | jump to the label | screen |
| `1A` | `set_flag` | `u16 u8` | set or clear a story flag | handler |
| `1B` | `set_var` | `u16 u8` | write a story variable; unused | handler |
| `1C` | `queue_scene` | `u16` | append a scene to the queue (4 entries, unchecked) | handler |
| `1D` | `set_byte_2190` | `u8` | write the same byte to 0x02002190 and 0x02002191 | unclear |
| `1E` | `set_location` | `u8` | make a world map location the current one | handler |
| `1F` | `place` | `u8 nib u8 nib u8` | create an actor on the map | screen |
| `20` | `place5` | `u8 nib u8 u8` | create an actor, shorter form | screen |
| `21` | `actor_to_spot` | `u8 u8` | put an actor on encounter position n | handler |
| `22` | `remove_actor` | `u8` | destroy an actor (0: all), then wait the countdown | unclear |
| `23` | `show` | `u8` | clear the actor's hidden bit | screen |
| `24` | `hide` | `u8` | set the actor's hidden bit | screen |
| `25` | `facing` | `u8 u8 u8` | turn with animation; waits | handler |
| `26` | `lookat` | `u8 u8` | turn the first actor towards the second; waits | handler |
| `27` | `animate` | `u8 u16 u8` | actor, animation, mode; waits | handler |
| `28` | `refresh` | `u8` | redraw the actor from its unit's facing | handler |
| `29` | `set_facing` | `u8 u8` | write the facing byte, no redraw | handler |
| `2A` | `restore` | `u8` | current HP and MP back to maximum | handler |
| `2B` | `actor_palette` | `u8 u8 u8 u8` | timed palette override task | unclear |
| `2C` | `actor_task_2c` | `u8 u8 u8` | small actor task, callback 0x08126910 | unclear |
| `2D` | `set_unit_bit` | `u8 u8 u8` | set or clear bit n at unit +0xE8; n 0 also zeroes HP, MP | handler |
| `2E` | `move_by` | `u8 i16 i16 i16` | add to the actor's position: x, y, height | handler |
| `2F` | `teleport` | `u8 keep keep` | put on a tile; keep leaves a coordinate | handler |
| `30` | `actor_flags` | `u8 u8 u8` | actor, group, value: bits of actor +0x30 | unclear |
| `31` | `set_animation` | `u8 u16 u8` | change animation without waiting | handler |
| `32` | `reset_palette` | `u8` | restore the actor's own palette | handler |
| `33` | `spawn_actor` | `u8 u8 u8 u8 u8 u8 u8 u8` | type, unit, three tiles: first free one | handler |
| `34` | `select_unit` | `u8 u8` | save a unit into selection slot 0..2 | unclear |
| `35` | `bind_selected` | `u8 u8` | bind saved selection n to an actor binding | handler |
| `36` | `unit_result` | `u8` | enter the reward or unit result sequence | unclear |
| `37` | `mark_unit` | `u8` | set bit 0x100 of unit +0x28 | handler |
| `38` | `change_height` | `u8 u16 u8 u16` | raise or lower an actor over time; waits | handler |
| `39` | `slide_by` | `u8 i16 i16 u8 u16` | actor, dx, dy, mode, speed; waits | handler |
| `3A` | `slide_to` | `u8 i8 i8 u8 u16` | the same towards a tile; waits | handler |
| `3B` | `nop8` | `u8 u8 u8 u8 u8 u8 u8` | does nothing; unused | handler |
| `3C` | `nop6` | `u8 u8 u8 u8 u8` | does nothing; unused | handler |
| `3D` | `walk_by` | `u8 i16 i16 u8 u8 u16` | actor, dx, dy, facing, route, speed; waits | handler |
| `3E` | `walk_to` | `u8 u8 u8 u8 u8 u16` | actor, x, y, facing, route, speed; waits | handler |
| `3F` | `path_line` | `nib nib u8` | straight path x/y to x/y into a path slot | handler |
| `40` | `path_line_from` | `u8 nib u8` | the same from the actor's tile | handler |
| `41` | `path_walk` | `u8 u8 u8` | actor walks a cached path; waits | handler |
| `42` | `path_walk_range` | `u8 u8 u8` | the same, repetitions from a nibble range; waits | handler |
| `43` | `path_join` | `nib u8` | join two cached paths into a third | handler |
| `44` | `path_move` | `u8 u8 u8 nib` | move an actor along a path; waits | handler |
| `45` | `path_load` | `u16 u8` | load a path from the ROM into a slot | handler |
| `46` | `camera_on` | `u8 u8 u8` | camera to an actor: mode, amount | handler |
| `47` | `camera` | `u16 u16 u8 u8` | camera to x, y: mode, amount | handler |
| `48` | `maptype` | `u8` | map scene type | handler |
| `49` | `decompress` | `u8` | nonzero: rebuild scene graphics | unclear |
| `4A` | `spawn_encounter_units` |  | build the encounter's units and put them on the map | handler |
| `4B` | `bgm` | `ff` | music | screen |
| `4C` | `sfx` | `u16 u8` | sound effect | handler |
| `4D` | `volume` | `u8 u16 u8` | fade volume: level, frames, channels; waits | handler |
| `4E` | `load_units` |  | build the units of the scene | handler |
| `4F` | `units_refresh` | `u8 u8` | walk the scene units, by selector | unclear |
| `50` | `task_50` | `u8` | task, callback 0x0812803C; waits | unclear |
| `51` | `call_51` |  | calls 0x0809A260 and 0x080A9548 | unclear |
| `52` | `clear_law_marks` |  | clear per-battle law flags on units | handler |
| `53` | `set_battle` | `u16` | select a battle entry by id | handler |
| `54` | `weather` | `u8` | weather | handler |
| `55` | `layer_effect` | `u8 u8 u8 u8` | start a background effect: which, three values | unclear |
| `56` | `layer_effect_off` |  | stop both | unclear |
| `57` | `clip_open` |  | load the clip system; waits | unclear |
| `58` | `clip_close` |  | unload it; waits | unclear |
| `59` | `clip_actor` | `u8` | actor the next clip is about | unclear |
| `5A` | `clip` | `u8` | play clip n (1-based) | handler |
| `5B` | `clip_wait` |  | wait for the clip, then free it | unclear |
| `5C` | `ui_5c` | `u16` | screen task, callback 0x0812B5F8 | unclear |
| `5D` | `set_state_a6` | `u8 u8` | store two bytes in mission state +0xA6, +0xA7 | unclear |
| `5E` | `ui_5e` |  | screen task, callback 0x0812BA08; waits | unclear |
| `5F` | `ui_5f` | `u8` | screen task about an actor, callback 0x0812B7F0; waits | unclear |
| `60` | `ui_60` |  | screen task that waits for a key; waits | unclear |
| `61` | `var13_done` |  | if variable 13 is 1: clear it and signal the deploy screen | unclear |
| `62` | `ui_62` | `u8 u8 u8 u8 u8 u8 u8 u8` | screen task; the last byte makes it wait | unclear |
| `63` | `reset_view` |  | clear the scene's video buffers, wait the countdown | handler |
| `64` | `if_unit_ok` | `u8 i16` | branch if the unit passes two state checks | handler |
| `65` | `if_flag` | `u16 i16` | branch if the story flag is set | handler |
| `66` | `if_unit_bit` | `u8 u8 i16` | branch if bit n of unit +0x28 is set | handler |
| `67` | `if_above_21b4` | `u8 i16` | branch if the byte at 0x020021B4 is greater | handler |
| `68` | `if_location` | `u8 i16` | branch on the location in the current slot (0: any of 1..6) | handler |
| `69` | `if_battle_bit0` | `i16` | branch if bit 0 of the battle entry's +8 is set | handler |
| `6A` | `unless_battle_bit1` | `i16` | branch if bit 1 of it is clear | handler |
| `6B` | `nop` |  | does nothing; unused | handler |
| `6C` | `if_unit_free` | `u8 i16` | branch if the unit passes five state checks | handler |
| `6D` | `if_no_enc22` | `i16` | branch if the encounter's byte +0x22 is 0 | handler |
| `6E` | `if_var13` | `i16` | branch if story variable 13 is 1 | handler |
| `6F` | `if_hp_above` | `u8 u8 i16` | branch if HP is above n (10 and up: percent) | handler |
| `70` | `if_none_left` | `i16` | branch if no eligible unit remains | handler |
| `71` | `if_first_choice` | `i16` | branch if the first menu choice was taken | handler |

### Data Crystal's opcode page as a reference

`Final_Fantasy_Tactics_Advance:Scripting` describes **75 opcode rows** with
operand meanings. We had 10. It is the fastest available route to the
authoring vocabulary a new campaign needs - set map (`0x0C`), set map type
(`0x48`), place character (`0x1F`, `0x20`), teleport (`0x2F`), facing (`0x25`,
`0x26`), sprite (`0x27`, `0x31`), move (`0x39`, `0x3A`, `0x3D`, `0x3E`),
camera (`0x46`, `0x47`), fade (`0x06`), BGM (`0x4B`), sound (`0x4C`), weather
(`0x54`), clip (`0x5A`), message (`0x0F`, `0x11`, `0x12`), and predefined
events (`0x18`, where `0x0A` sets Marche's name, `0x0B` the clan name).

Treat every one of those as **unverified** until checked against the ROM, on
the evidence above: of the 72 lengths it gives, five are wrong, and many rows
carry the page's own "needs verification" marker. The page gives **no ROM
address for the script archive** and no pointer table - we found those
ourselves - so the two sources are complementary rather than overlapping.

### Dialogue

**Opcode `0x0F`, length 4, is the dialogue opcode:**

```
[0x0F, message, speaker, offsets]
```

The engine never calls the text system directly, which is why a plain `BL`
call graph shows no connection at all - it **spawns a task**. `func_0812638C`
queues `func_08125A5C` with a 0xB4-byte payload whose descriptor is the
instruction itself, so the handler reads the three operands straight off the
bytecode:

| Operand | Meaning |
|---|---|
| `message` | message id, resolved by the two-bank rule below |
| `speaker` | actor id; `func_08125578` resolves a live actor, and ids 2..0x80 that are not live fall back to `g_table_085273D8[speaker]` |
| `offsets` | bubble position, `x = -(offsets & 7)`, `y = -((offsets >> 3) & 7)` |

`func_08125A5C` calls `func_0801174C(window, 3, message, ...)`, and that `3` is
the `kind` argument of `func_08018028`, whose `case 3` is the story-archive
branch. The chain closes.

**The two-bank rule**, from `func_08009A24` and `func_08009A90`:

```c
if (id < 0xF0) { bank = field_02 of this group's event; index = id; }
else           { bank = field_02 of event 0xAA;         index = id - 0xF0; }
```

This also settles what the event directory's third byte is: `func_08009A24`
indexes the story archive with `entry->field_02` directly, so **it is the
dialogue bank**, not merely correlated with the group number.

Bank 60 is a shared bank of generic lines - the clan-member departure
messages, for instance - which is why ids in the `0xF0` range appear all over
the archive. 358 of the 2,432 dialogue instructions resolve there.

A caveat worth keeping: `func_08125A5C` adjusts the id with
`message += func_08125994(object)` when the speaker is a live actor. Every id
we resolved came out coherent, so that term is 0 in the common case, but what
`cutscenes.py` reports is the static mapping, not necessarily what renders.

### How the dialogue mapping was validated

The code trace was not taken on trust. The rule above predicts, for all 2,432
uses of opcode `0x0F`, which bank the id resolves in and whether that index
exists. **It is never out of range.** While the walk stopped at the first
`0x02` there were 1,201 uses and one exception, which had been put down to our
message count; it came from the walk.

The baseline is what makes this worth stating. Permuting the group-to-bank
assignment gives 11.4% violations on average, and the best of 500 permutations
still had 31. An earlier version of the test, checking only "the id fits in
the group's own bank" without the `0xF0` rule, gave 24.6% against a 36.1%
permuted baseline - better than chance, but nowhere near an invariant. That
gap is exactly what sent us back to the code to find the second bank.

### Where this stops

The small archive at `0x08A1A908` is still only half decoded - its bank header
is clean (first offset 16, so 8 banks), but inside a bank the first u16 is not
the smallest offset, so the implied-count trick fails there. At 3.6 KB it never
held the scenarios anyway.

### A wrong turn worth recording

Scanning the whole ROM for byte runs that parse under the 114-opcode table
pointed confidently at a 396 KB block around `0x08433000`, which fftadecomp
labels `asset_gfx`. A shuffle control looked encouraging - 70.6% of offsets
began a 40-instruction parse against 22.5% for the same bytes shuffled. It was
wrong: the block has **17 distinct byte values, every nibble in 0..3**. It is
4bpp tile graphics, and that `asset_gfx` label is correct. With 114 of 256
byte values being valid opcodes, "it parses" is close to vacuous, and the
shuffle lift came from runs of transparent zeros, not from code.

The archive was found instead by reading the loader, `func_0812237C`, which
fftadecomp had decompiled all along.

### A second wrong turn, caught only by running the game

Everything above about the cutscene archive was correct, and the write side
still produced a ROM that froze. The rebuild reconstructed each script by
re-serialising the instructions the disassembler had walked - and the walk
stops at the first `0x02`. 41% of the archive sat past those terminators and
was silently dropped. Every static check still passed: the archive parsed,
the event directory still agreed pair for pair, every slot resolved, both
patch formats round-tripped. The structure was consistent; it was just
missing half its content.

What found it was a size comparison that only became possible once a real
image existed - the rebuilt archive came out 53 KB against the original's
112 KB - and then the emulator, where the opening cutscene drew its first
scene and stopped forever.

The lesson is narrow and worth stating exactly: **a format description that
is right about structure can still be wrong about extent**, and no amount of
re-reading our own output catches that, because the reader and the writer
share the mistake. Extents in this ROM come from pointers. They did for the
unit lists, for the map archive, for the message banks - and they do here.

## Writing it back

`tools/build.py` is the inverse of everything above. It works on a copy of the
ROM in memory and hands back a patch; it never writes to your ROM file.

### Three structures, three strategies

| Structure | Pointers to it | Strategy |
|---|---|---|
| encounter table `0x0854CD54` | **31** - 27 to the base, 4 into it | edit in place, or move all 31 to gain slots |
| map archive `0x08569104` | 29, all to the base | fixed stride; all 22 record words now classified, so a move is no longer a guess |
| cutscene archive `0x089A5D54` | **1** (`0x081223C0`) | rebuild whole, relocate, repoint |
| story dialogue `0x089C1484` | **1** (`0x08009A88`) | rebuild whole, relocate, repoint |
| story config `0x084E8FD4` | **1** (`0x080094B8`) | relocatable in principle, never run |
| event directory `0x08A19970` | **1** (`0x08009A20`) | rebuild whole, relocate, repoint |

That the self-relative archives are each reached through exactly one literal
is what makes arbitrary script and dialogue growth possible: every offset
inside them is relative to their own base, so the archive can be rebuilt
anywhere and hooked up by patching one pointer.

The counts come from `tools/literals.py`, which keeps a word only if a Thumb
or ARM **PC-relative load would actually read it** - the literal-pool
addressing mode is exact, so this is not a statistical filter. On this ROM
every word that holds one of these addresses survives the test, which is
worth knowing: the plain value scan was not over-counting. The encounter
table's four extra pointers hold the address of **record 1** (twice) and
**record 29** (twice), and missing those would leave two accessors reading a
table that is no longer there.

### Making a fixed-stride table longer

`base + index * stride` needs the records contiguous, so a table gains a slot
only by moving somewhere with room. Three facts decide whether that is
possible, and all three were measured rather than assumed:

**Nothing bounds either index.** Every encounter accessor is the same five
instructions - `bl func_0800A018` for the id, zero-extend it to 16 bits,
`idx*4 + idx` then `<<3` for `idx*0x28`, add the base - with no compare
anywhere. The constant **442 does not appear in the code region at all**: not
as a word literal, not as an immediate (it does not fit Thumb's 8 bits), and
not as the one cheap two-instruction build of it. The map accessors read a
u16 index and `muls` by 0x58, likewise unchecked. So the ceiling is free
space and whatever supplies the id, not the table.

**The encounter record's pointers are absolute.** Fields +0x04 (unit list),
+0x10 and +0x1C (coordinate lists) hold full ROM addresses - every non-zero
value in all three is a valid one - so moving the table does not invalidate
anything inside it. Nothing in the records needs rewriting.

**Slot 0 is not a dummy record.** It looks like one, because encounters are
numbered from 1. It is 0x28 bytes of *coordinate data*, and encounters 440,
441 and 442 point into it with five absolute pointers. The first relocation
copied it and wiped the original; the game's own reader still found all 442
records, the unit-pointer invariant still held, and three encounters had
silently lost their coordinate lists. Diffing the read-back caught it. The
bytes are now copied to the new base so index 0 reads what it always did, and
the originals are left in place because those five pointers are absolute.

#### The encounter table moved, boot-tested

| image | what it does | result |
|---|---|---|
| `enctabwreck` | **control**: records 1..442 wiped where they sit, nothing relocated | **Dead.** Flat frame - one colour, DISPCNT `0140` - at 3,720, 9,000 and 14,000, PC wandering in `0x080C89xx`. The table is read during boot, so this control has as much power as a control can have. |
| `enctab` | the table copied to free space, all 31 pointers repointed, **original wiped** | **identical hash to the original at all three checkpoints** |
| `enctabgrow` | the same, plus 8 appended records | **identical too** - a longer table is inert |
| `enctabmap` | the same relocation, encounter 1's map changed in the relocated copy only | identical to the original, which means **this one proves nothing**: encounter 1's map is not drawn in the frames sampled. Recorded because a variant with no power is worth saying so about, not quietly dropping. |

`enctabwreck` dying is what makes the other two mean something. The table is
live from boot, the original is gone, and the game still plays frame for
frame as it shipped - so all 31 pointers are reaching the new copy, including
the four that name records 1 and 29.

#### Relocating the map table

The table at `0x08569104` holds **162 records** (0..161); the first tile data
starts at base + 162 * 0x58. Sixteen words of each record are offsets from the
table base and are rewritten by a move, the data staying put (see
`tools/mapfields.py` for the classification). 29 literals reach the table.
`maptabwreck` / `maptab` / `maptabgrow` boot-test this; see `progress.md`.

### Growth: both archives, boot-tested

"One literal" is a claim about the ROM, and a claim like that is cheap until
something tries to break it. Seven images do. Each is paired with a control,
because a relocation that is simply *ignored* boots and plays perfectly:

| image | what it does | result |
|---|---|---|
| `dlgwreck` | **control**: dialogue archive wiped to `0xFF` where it sits, nothing relocated | **Frozen.** Hash `14059137404eb42f` at 3,600 *and* 9,000 - the same frame twice. The scene sets up, the portrait appears, and then nothing: no bubble, ever. PC sits in `0x08012Axx` instead of the idle loop. The archive is unquestionably live in these frames. |
| `dlgnull` | relocated and repointed, original left intact | matches the original at both checkpoints |
| `dlgmoved` | relocated and repointed, **original wiped**, no text changed | **matches the original at both checkpoints.** With the original gone, the repointed literal is the only path to a single line of text, and the game plays frame for frame as it shipped. |
| `dlggrow` | the same, plus the opening line grown 63 -> 117 bytes | boots, draws the longer three-line bubble, and reaches the original's frame 3,720 state at its own frame 3,900 |
| `scriptgrow0` | every one of 233 script extents 16 bytes longer, archive relocated, **original wiped** | **identical hash at both checkpoints.** 3,728 bytes of new script space, every offset at both levels recomputed, and behaviour is byte-exact. |
| `scriptgrow` | the opening script with eight `wait 255` prepended, same relocation and wipe | differs at both checkpoints - the scene visibly lags, which is what proves the *grown* copy is the one executing |
| `dlgpack` | the `dlggrow` line again, but stored **compressed** (flags bit 1 set) in a slot that shipped uncompressed | **the same hashes as `dlggrow` at both checkpoints**, `f54ac69b81c0bc8d` and `fff31749c530c718`. Our LZSS encoder had only ever been checked against our own decoder; here the game inflated the stream and drew the right three lines. |

`dlgwreck` is the one that gives the rest their meaning. Without it,
`dlgmoved` matching the original is equally consistent with "the relocation is
exact" and "nothing read the archive during these frames". It froze, so the
second reading is out.

#### Where it is safe to make a script longer

Instructions can go anywhere, because jumps are written as labels ("Jumps and
labels", below). The rest of this subsection is about a jump written as a
number, as dumps made before labels have them. Then appending and prepending
are safe and inserting in the middle is not:

- *Appending* moves nothing, so no operand changes meaning. `scriptgrow0`
  appends `0x02` - the opcode whose handler ends a script - rather than `0xFF`
  filler, so that anything running on lands on an end.
- *Prepending* moves the whole body by a constant, so every distance inside it
  is unchanged.
- *Inserting in the middle* breaks every jump that spans the insertion point.
  `scriptasm.growth_risk()` recognises the two safe shapes and refuses this
  one, for an extent with a numeric jump, unless `force` is passed.

The measurement that makes per-extent growth meaningful at all: **all 2,245
jump and spawn targets in the shipped archive land inside their own extent**,
and `scriptgrow0` growing all 233 extents and still playing frame-identically
for
9,000 frames is the stronger evidence.

### Authoring: the dump-and-apply cycle

`dialogue.py apply` and `scriptasm.py apply` used to refuse any change in
length. Both now decide for themselves:

| | in place | relocated |
|---|---|---|
| **dialogue** | every edit keeps its length and is uncompressed | anything else; *all* story edits then go through the rebuild, because once the literal is repointed the original bytes are dead |
| **scripts** | no extent changed size | any extent did (`growth_risk()` checks numeric jumps) |

`--no-relocate` forces the old behaviour. Compressed entries are no longer
refused: re-compressing all 1,094 gives a stream of exactly the shipped size
in 1,087 cases and one byte longer in 7.

Two things are still refused rather than relocated. **The config archive**
(`0x084E8FD4`, 10 option descriptions) may only shrink or stay the same size -
it is reached through exactly one literal, `0x080094B8`, measured as the only
hit in the whole ROM, so the same relocation would work, but it has never
been run and an untested mechanism does not belong behind a default. And
**format 1**, which `textcodec` does not claim to invert.

How this inherits a boot test instead of needing one: `selftest.py` section
[7] runs the full dump-edit-apply cycle and checks the result is **byte-
identical** to `dlggrow` and to `scriptgrow0`, the two images that were run in
an emulator and watched frame by frame. Same bytes, same test.

One trap the authoring path has to handle that the hand-built images did not.
Nine of the 63 bank slots are aliases for a single block, and slots 0 and 60
for another. Two edits can therefore name different "banks" and mean the same
bytes; taking the last one quietly is how an edit to bank 40 stops being an
edit to bank 41. `dlgarc.rebuild()` raises instead, naming every slot in the
alias group.

### Free space

5,924,516 bytes of `0xFF` filler at `0x08A3991C`. The run stops before
`0x08FE068C`, where real ARM code resumes, so the arena is bounded well short of
the end of the ROM. `arena_clear()` asserts the exact thing - every byte of the
arena is `0xFF` in the source ROM - and refuses to build otherwise.

It deliberately does **not** assert "no pointer in code targets the arena".
That scan returns 326 hits, but almost all are instruction pairs that merely
look like pointers: the same scan over equally sized windows covering regions
that are definitely in use returns 1,080 to 2,061. **326 is the noise floor of
that test, below its own control**, so it is weak corroboration and is reported
as such rather than used as a gate.

### Unit lists and an invariant worth preserving

An encounter's unit list hangs off record `+0x04`. Relocating one longer list
works - and breaks the property that pinned this table in the first place: in
the original ROM the gap between consecutive unit pointers is exactly
`count * 0x30` for all 441 pairs, because the lists are packed back to back in
record order.

Whether the game depends on that is **not established** - every record carries
an explicit count at `+0x00`, and that is what our reader uses. But a
whole-archive property that exact is not worth betting against for no gain, so
`set_units()` only stages a change and `commit_units()` rewrites all 442 lists
contiguously and repoints all 442 records. `check_layout()` then still passes
on the modified ROM, and `selftest.py` asserts that it does.

### The compressor

`ffta_lzss.compress()` inverts the decoder command for command. Round-tripped
against all **162 real tile resources: 162/162 identical**, and the output is
**within +0.1% of the size the game's own compressor achieved** (2,090,756
bytes against 2,088,244 for the same 2,811,200 raw bytes), so re-encoded data
fits in roughly the space it came from. Tile graphics are reached by a
table-relative offset rather than an absolute pointer, so `set_tiles()` refuses
rather than silently relocate if a re-encoded stream grows.

### Patches

`tools/patch.py` writes IPS and BPS, each paired with an applier. `verify()`
builds the patch, applies it to the source and byte-compares; nothing is
returned unverified.

Prefer **BPS**: it stores CRC32s of the source ROM, the target and the patch, so
applying it to the wrong file fails loudly. IPS has no checksums, cannot address
past 16 MiB, and cannot represent truncation - `make_ips()` raises on all three
rather than emit a patch that would be wrong.

### What is verified, and what is not

`tests/selftest.py` makes real edits, emits both formats, then re-reads the
**modified** ROM with the same readers that validated the original, following
the same pointer literals the game follows. All checks pass.

Round-tripping through our own decoders shows the structures are internally
consistent. It does not show the game accepts them - the reader and the writer
share any mistake, so they agree with each other while both being wrong. That
is exactly how 41% of the cutscene archive went missing with every check
green.

## Running it

`tests/boot_test.py` boots images headlessly with gba-recomp's CLI:

```sh
python tools/make_mod.py  "rom.gba" OUTDIR            # emit the variants
python tests/boot_test.py "rom.gba" OUTDIR --demo --sav "rom.sav"
```

`recomp frames` prints a frame hash plus DISPCNT, PC, CPU mode and the
unhandled-SWI count, and writes the final frame; `tools/ppm2png.py` converts
it. A crashed image is unmistakable: CPU mode `Und`, PC somewhere like
`0x019c858c`, and a frame with one distinct colour.

### The variants are a ladder, and two of them are controls

`make_mod.py` emits images that each add one more mechanism:
`null` (no edits - must come out byte-identical), `map` (one byte in place),
`units` (all 442 unit lists repacked into the arena), `full` (plus the
cutscene archive rebuilt and relocated).

That ladder alone proves nothing, and the first run showed why. All four
booted identically to the original - and so did `wreck`, an image with the
**entire 112 KB archive overwritten with `0xFF`**. The archive is not read
during the attract loop, so the test had no power at all: an image with a
broken repoint would have passed too.

With `--demo --sav` the game reaches content that uses the archive, and the
controls separate:

| Image | What it is | Result |
|---|---|---|
| `wreck` | archive wiped where it sits, nothing relocated | **dies** - mode `Und`, flat frame |
| `moved0` | archive relocated and repointed, **original wiped**, no edits | **frame-hash identical to the original** at 3,600 / 9,000 / 18,000 |

`wreck` dying is what gives the test power; `moved0` matching is the result.
With the original bytes gone, the only path to a working script is the
repointed literal, so the relocation is genuinely being followed.

The full ladder, run in one pass (9 images x 3 checkpoints, `--demo --sav`):
all eight edited images report the original's hashes - `b6fbaf39fbf4e0f3` at
3,600, `803998bb0acbf883` at 9,000, `0e90ec8658c5268e` at 18,000, DISPCNT
`1f40`, 140/114/114 distinct colours - while `wreck` sits frozen on
`d17fc597c1fb9325`, DISPCNT `0740`, one colour, mode `Und`, at all three.

**Still not shown:** that an *edited* script behaves as intended. `moved`
carries one, but the demo input does not reach it, so it reports the same
hash as the original - a null result, not a pass.

## Character portraits

103 portraits, 32 px wide, 8bpp, at `0x083E105C`. `tools/portraits.py` writes
them to `assets/portraits/`.

### Finding them

Worth recording, because four of the five leads were dead ends.

The map tilesets are reached through a ResourceHeader - `u32` with the type in
the low byte and a 24-bit size above it, type `0x20`/`0x22` meaning the
`func_0800543C` codec. Scanning the whole ROM for that header, with the
header's size required to equal the big-endian size the stream carries for
itself, finds 50 resources and all of them are in the map archive. So nothing
else in the ROM is wrapped that way.

What does exist elsewhere is the same codec with **no header at all**: the
stream's own big-endian length and nothing before it. Scanning for that - the
length must be under 1 MiB, and the stream must decompress to exactly it -
finds 2,347 streams, 1.77 MiB decompressed, in clusters at `0x0842`,
`0x0849`-`0x084F`, `0x083E`-`0x0841` and `0x089C`-`0x08A1`.

The `0x083E`-`0x0841` cluster is the portraits. It was picked out by looking
for runs of ascending `u32` that could be an archive directory, which turned
up 103 entries at `0x083E1060` whose first offset is 412 = 4 x 103, the
directory's own length. All 103 decode, and every decoded length is a multiple
of 64.

Then `0x083E105C` - four bytes earlier - turns out to be a literal in four
functions at `0x080CB808`, which is what confirmed the container rather than
leaving it a guess.

### Wrong turns

- `func_08006EC0` / `func_08007138` look like an archive indexer and sit next
  to a graphics pointer in the same literal pool. They are the **heap
  allocator**: 12-byte block headers tagged `la` and `ps`, and the `r1` that
  looked like a table is an allocation size.
- `0x0841CCB8` was reported by the ascending-offset scan as 86 entries
  spanning 5.4 MiB. It is a table of `u16` pairs whose second half counts
  0, 1, 2, 3 ... so reading it as `u32` gives a perfectly ascending sequence
  that means nothing.
- The large `asset_gfx` runs the decompilation marks - `0x0842F460`,
  `0x08490000`, `0x0878F7FA` - render as noise at every bit depth and width.
  They are compressed, not raw tiles. A per-block entropy survey calls them
  graphics-like, which is exactly the trap.
- The portraits read as 4bpp tiles, as linear 8bpp, and as 8bpp in 16x16 OBJ
  cells all come out scrambled. 8bpp tiles is right, but a portrait is not
  one rectangle, and no single width fits all 103 - taking the first width
  that worked and applying it to every entry is how portrait 58 shipped with
  blank bands through its face. Measuring the width per entry is better and
  still wrong: it cannot place the tiles past the first 32, and portrait 97
  resolves at no width. The frame archive at `0x08417F88` settles both, and
  it was there the whole time.

### Layout

| What | Where |
|---|---|
| portrait archive | `0x083E105C`, offset archive, 103 entries |
| entry | bare `func_0800543C` stream, 8bpp tiles |
| frame archive | `0x08417F88`, offset archive, 103 entries |
| frame | `u16 count`, then `count` x 6 bytes of OAM attributes |
| character records | `0x085273D8`, 14 bytes, `+0x0B` portrait, `+0x0C`/`+0x0D` palette |
| palette archives | `0x083D5A1C`, `0x083D965C`, `0x083DD360`, 165 'A7' entries each |

### A portrait is a group of sprites

Nothing measures a portrait's width, because a second archive states it. At
**`0x08417F88`** sits another offset archive, 103 entries, one per portrait,
read by `func_080CB968` through the same `func_080071A8`. Each entry is a
frame: `u16 count`, then `count` x 6 bytes that are the three halfwords the
hardware reads out of OAM.

| field | bits | meaning |
|---|---|---|
| attr0 | 0-7 | Y, wrapping, so usually negative here |
| attr0 | 13 | 1 = 8bpp; every portrait sprite has it set |
| attr0 | 14-15 | shape: 0 square, 1 wide, 2 tall |
| attr1 | 0-8 | X, wrapping |
| attr1 | 14-15 | size, which with the shape gives the pixel size |
| attr2 | 0-9 | first tile, counted in 32-byte units |

Tiles within a sprite run in 1D mapping order, row-major across its width, so
an 8bpp tile advances attr2 by two. 576 sprites over the 103 frames, 5.6 to a
portrait, and the sizes they add up to run from 48x56 to 64x104 - nineteen
distinct sizes, not one.

This is the second answer here, and the first was wrong twice over. It
assumed one rectangle a portrait and measured the width from how often a
pixel equals the pixel below it across tile-row seams. That reading gets most
portraits right, but portrait 97 resolves at no width at all - 4, 5, 6, 8,
10, 12, 15, 16, 20 and 30 across, 2x2 OBJ cells, vertical 8x32 strips, and
shifted by leading blanks were all tried - and the tiles past the first 32
were written off as patches for a second expression. They are not. They are
the rest of the body, drawn by further sprites at their own coordinates, and
the frame places them exactly. Portrait 97 is a 64x88 Viera and comes out
clean.

What sent it back for a second look was a reported bug: portrait 58 rendered
as a face with blank bands through it. The bands are in the index data, not
the palette, which is what made it read as a colour fault.

The frame archive was found by scanning the ROM for offset archives that pass
their own self-check, not by reading code. There are exactly two in the whole
ROM: the portraits and this.

Every portrait uses palette indices `0x61`..`0x90`, 48 colours, so colour 0
sits at index `0x61` and index 0 is transparent. The character table has 99
usable records naming 48 distinct portraits; the other 55 are the generic job
portraits, which `func_080CB808` takes from a unit field instead.

### Colour

A palette is an 'A7' entry behind `func_080051C4`'s codec, described under
"Two archive containers". All three archives use the same codebook settings -
mode 0, 5 bits, 96 bytes out - and all 165 entries of all three decode to
exactly 96 bytes, which is the 48 colours a portrait needs.

Reading an entry as bare colours instead agrees with the real thing on only
26 of 165 in `0x083D965C`, 20 of 165 in `0x083DD360` and 6 of 165 in
`0x083D5A1C` - the all-literal ones. That is the trap worth naming: the wrong
read produces a picture, not noise, and on portrait 71 it gets the hair right
and blotches the face.

All 103 come out in colour. 48 of them are named by a special unit and the
other 55 by a job - see "Who uses which set" under unit battle sprites, where
the job table is laid out; a job carries its portrait at +0x0D and the two
palette entries at +0x0E and +0x0F, the same three fields in the same order a
special unit has at +0x0B..+0x0D. Between the two tables every portrait is
named and none twice.

What follows is what was believed before that table was found, kept because
the reasoning was sound and the conclusion wrong:
`func_080CB7C0` falls back to unit field `0x0A` through `func_080C92F0`, as
`func_080CB808` falls back to field `0x09` for the portrait itself. Pairing
generic portrait N with palette N does not work - most come out garish - so
those 55 are written in greyscale only.

## Two archive containers

Both are in `tools/arcfmt.py`, and both carry a check that a false positive
fails within a few bytes: the first entry's offset must equal the directory's
own length.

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

Copying from a static dictionary rather than from the output is what makes
this unlike every other codec in the ROM, and it is why a bare read of an
entry can look almost right: an all-literal entry *is* its own payload. Of the
1,859 entries only 96 are like that.

All 1,859 decode, each stopping exactly on the length its codebook declares,
with no mode the decoder refuses and nothing left over. Every codebook in the
ROM is mode 0 with `bits = 5`; the declared lengths are 64, 96, 128, 192, 256,
320, 640, 768, 1,472, 3,840 and 6,144 bytes. That is the whole correctness
claim: 1,859 independent streams that all land on their stated length.

## What the asset code does

Collected while tracing the portraits; the decompilation has no function
names, so every line here came from reading Thumb.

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

## Unit battle sprites

248 sprite sets, 5,917 animated actions, 34,714 frames. Found, and the honest
version of how is: not from the ROM. `other/FFTA_AIO_2020` is a community
editor that ships its C# source, and its sprite loader names the four
pointers. What follows was re-derived against the cartridge and every figure
is measured by `extract_all`, but the tile base is the one thing the blind
search below could not have reached, and it came from there.

### The chain

Four pointers sit in the code and are read out of it rather than hard-coded,
so a ROM whose tables have moved still works:

| literal | points to | holds |
|---|---|---|
| `0x0802102C` | `0x08390E44` | 248 pointers, one a sprite set |
| `0x08021048` | `0x0869B89C` | 4bpp tile data |
| `0x08021050` | `0x08852E7C` | OAM frame lists |
| `0x080CBA80` | `0x08419D60` | unit palettes, 16 colours each |

Then for sprite set `s`, action `a`, frame `f`:

    actions = u32[0x08390E44 + 4*s]      a table of 12-byte records
    anim    = u32[actions + 12*a]        0 where the action is unused
    count   = u16[anim]
    rec     = anim + 4 + 0x14*f          20 bytes a frame

    tiles   = 0x0869B89C + u32[rec + 0]
    oam     = 0x08852E7C + u32[rec + 4]

A set's action count is not stated anywhere: its action table runs to where
the next set's begins, which gives 0 to 118 actions a set.

`oam` is the same frame format the portraits use - a count, then six bytes of
object attributes a sprite. The difference is depth. Unit sprites are 4bpp out
of a 16-colour bank, portraits 8bpp, so attr2's tile number, which counts
32-byte units either way, is a whole tile here and half a tile there.

The remaining three words of a frame record go unread. The third is small
(`0x0101`..`0x0110`), the fourth reads as two signed 16-bit numbers in -4..10,
so they are most likely a duration and a per-frame nudge. The picture does not
need them.

### Who uses which set

| table | records | sprite | palette |
|---|---|---|---|
| jobs | `0x08521A14`, 116 x `0x34` | u16 at +0x07 | +0x0B, low nibble player, high enemy |
| special units | `0x085273D8`, indices 2..0x5E x `0x0E` | u16 at +0x04 | +0x08 |

121 of the 248 sets are named by one or the other. A palette nibble of 0..2
indexes the table above; higher means the unit carries its own, chosen at run
time from a second table (`0x080CBBC0` -> `0x0841A560`).

### Where the junk is

401 of the 34,714 frames fail two independent tests at once: their tile offset
is not a whole number of 4bpp tiles, and their OAM list is one the hardware
would refuse. They are the same 401 records both times, and they live in 60
sets that nothing names. Treating them as junk rather than as a format we have
not understood is the reading those two agreeing tests support.

### What the blind search had, and what it missed

Before the editor's source was read, scanning alone had found the animation
index at `0x08390E44`, the 12-byte action records at `0x0836DAA4`, the 20-byte
frame records, and the 4bpp palette banks at `0x08419D60`. It had also
established that the first word of all 6,715 frame records examined was a
multiple of 32, which is what said it was a tile offset at all.

What it could not do was find the base. Only 17 words in the whole code region
point anywhere into `0x086E`..`0x0888`, and the tile base `0x0869B89C` is not
one of them - it is reached through a literal at `0x08021048`, which the
search for pointers *into the graphics* could never see. Every asset region
big enough to hold the largest offset was tried as the base and none rendered
a sprite; the guess that the offset must therefore be into a decompressed RAM
buffer was wrong. It was a plain ROM offset the whole time, from a base 0x1D7A
past where the region scan put the boundary.

Worth keeping from that search anyway: the unit tiles are not compressed. A
whole-ROM scan finds 665 bare `func_0800543C` streams of 32 bytes or more,
1.46 MiB, all accounted for by the portraits and the map archive, and 783 BIOS
LZ77 blobs, 1.03 MiB, none of which is a unit. And the ROM's last 6 MiB, from
about `0x08A39800`, is filler - entropy 0.01 bits a byte. A mod has room.


## Jobs and abilities

### Abilities

`tools/abilities.py` extracts all of this and re-runs the checks.

| table | ROM | records | stride |
|---|---|---|---|
| action abilities | `0x0855187C` | 347 (id 0 empty) | 0x1C |
| effects | `0x08553E70` | 209 | 4 |
| effect routines | `0x083A87B0` | 93 | 12 |
| target / hit / power functions | `0x083A8604` / `0x083A8678` / `0x083A86F8` | 29 / 32 / 46 | 4 |
| race learn lists (pointers) | `0x0851BA84` | 24 | 4, entries 8 |
| equipment grants | `0x08520080` | 225 | 0x14 |
| items (for reference) | `0x0851D180` | 376 | 0x20 |

Ability record (getter `func_080CCD50(id, selector)`):

| off | field |
|---|---|
| +0x00 | u16 name, index into the string table `0x085567F0` |
| +0x02 | element: 0 none, 1 fire, 2 wind, 3 earth, 4 water, 5 ice, 6 lightning, 7 holy, 8 dark |
| +0x03 | AP cost / 10 |
| +0x04 | MP cost |
| +0x05 | 0 own power; 1 uses the weapon; 2 item type 0x0F; 3 item type 0x0D/0x0E |
| +0x06, +0x07 | range, vertical tolerance (+0x06 bit 7: use the weapon's) |
| +0x08 | cursor/area shape, 1..7 (not individually named) |
| +0x09, +0x0A | area size (low 6 bits), vertical tolerance (0x40/0x80 are special shapes) |
| +0x0B | power: final damage is scaled by power/100 when +0x05 = 0 |
| +0x0C..+0x0E | three effect ids (0/1 = none); +0x0F is 1 on 340 of 347, unread |
| +0x10 | u32 flags |
| +0x14 | u16 animation id |
| +0x16 | u16, unique per ability; read at `0x080B5CF2`, meaning unverified |
| +0x18 | special result class (steal, summon, judge cards...), inferred from membership |
| +0x19, +0x1A | AI class (2 = status) and AI use chance in percent |

Flags: bit 0 may target self; 7 reflectable; 9 usable while silenced; 11 blue magic;
13 usable while confused; 16 thrown item; 18 physical (weapon attack/defence instead of magic).
Bits 5, 6, 8, 10, 12, 14, 15, 17, 19, 20 are read by code but not named. Bits 1-4 are never set.

Effect record: `{target condition, routine, hit formula, power formula}`, each an index into a
function table above. A routine record is `{u32 code, u8 stat (0 none/status, 1 HP, 2 MP, ...),
s8 sign (+1 harmful, -1 beneficial)}`. Cure is two effects: heal HP for the living, damage HP for
the undead. Fire is one.

Damage (`0x0812FE38`): base from attack and defence, times power/100 (or a weapon term), then the
target's resistance to the element: 0 weak x1.5, 1 normal, 2 immune, 3 absorb, 4 half; then variance.

Race learn list entry: `u16 name, u16 (unread), u16 ref, u8 type, u8 AP/10`. Type 1 and 4: `ref` is
an ability id. Type 2 reaction, 3 support, 5 combo: `ref` is that family's own id (what those do is
code, not decoded here). List 0 is the item commands, 1..5 the playable races (Human 142, Bangaa 77,
Nu Mou 95, Viera 85, Moogle 88 entries), 6..23 monsters. Lengths are a switch in `func_080C9ED8`.
Job record `+0x2E`/`+0x2F` = first and last list index the job owns; `+0x04` = race.

Encounter unit mask (+0x14, `func_080C9F88`): bit b set = list entry b+1 starts mastered.

Equipment teaches through item `+0x1D`, a grant record: `u8 count, u8 0, {u8 job, u8 list index}[9]`.

Authoring: a new spell that recombines existing target/routine/hit/power functions, with its own cost,
power, range, area, element, flags, animation and name, is data only. A new status, formula or
targeting rule needs code.

### Jobs

`0x08521A14`, **116** records of 0x34 (0..115), ending at the unlock table
`0x085231A4`. `python tools/jobs.py <rom>`. The field getter is
`func_080C8570(job, other_job, selector)`.

| Off | Field | Read by |
|---|---|---|
| 0x00 u16 | name, 'units' string id | sel 0 |
| 0x02 u16 | 1..4 on jobs 112..115, else 0 | no reader found |
| 0x04 u8 | race; picks learn list `0x0851BA84` | sel 1 |
| 0x05 u8 | redirect: 0 none, 0xFF use the unit's other job, else that job | sel 2 |
| 0x06 u8 | 1 or 2 (2 on monsters, totemas, objects) | sel 3 |
| 0x07 u16 | sprite set | sel 4 |
| 0x09 u16 | second sprite set, 0xFFFF none | sel 5 |
| 0x0B u8 | palette nibbles, player / enemy | sel 6, 7 |
| 0x0C u8 | always 0 | sel 8 |
| 0x0D..0F | portrait, two portrait palettes | sel 9..11 |
| 0x10 u8 | command set: 4-byte records at `0x08527244`, u16 'ui' string | sel 12 |
| 0x11 u8 | innate element 1..8, 0 none | sel 13 |
| 0x12 u32 | 8 x 3 bits from bit 3: resistances fire, wind, earth, water, ice, lightning, holy, dark; 0 weak, 1 normal, 2 and 3 stronger | sel 14..21 |
| 0x16 u8 | low 7: status resistance %; bit 7: blocks a list of effects (`0x0812C97C`) | sel 22 |
| 0x17..19 | base HP, MP, speed | sel 23..25 |
| 0x1A..1F | 4 x 12 bits: base attack, defence, magic power, resistance | sel 26..29 |
| 0x20..26 | growth in tenths: HP, MP, speed, attack, defence, power, resistance | sel 41..47 |
| 0x27 u8 | equals +0x26 on all live records | no reader found |
| 0x28..2A | move, jump, evade | sel 30..32 |
| 0x2B u8 | movement, two nibbles (values not decoded) | sel 34, 35 |
| 0x2C u8 | learn-list index a new unit has mastered (monsters) | sel 33 |
| 0x2D u8 | equipment set: u32 item-type mask at `0x0851D0F4` (bit = type - 1) | sel 36 |
| 0x2E..2F | first, last learn-list index of the job | sel 37, 38 |
| 0x30 u8 | index into `0x085231A4`, 20 x {job, count, job, count} | sel 39 |
| 0x31 u8 | flags: 1 monster, 2 immobile object, 4 schoolchild | sel 40 |
| 0x32 u8 | AI percent of the plain attack (job side of ability +0x1A) | `0x0813413C` |
| 0x33 u8 | unarmed attack power | `0x0812FE38`, `0x08130820` |

Unlocking (`func_080C8A24`): a job of the unit's race unlocks when, for each
{job, count}, the unit has mastered at least count action abilities (type 1)
in that job's range. No entries: always unlocked.

Levelling (`func_080C9B8C`): each stat gains growth/10, plus 1 with
probability (growth%10)/10; capped at 999; level capped at 50.

Job behaviour hardcoded in code (not from the table):
- jobs 68, 69 (Zombie, Vampire) get unit flag 0x800 (`0x080CA22C`).
- job 24 (Alchemist) gets the Item command (`0x080C8228`, `0x080C8C24`).
- jobs 44..67 map by family to ids 0xE5..0xED (`0x0812EDF0`).
- jobs above 82 are treated differently by `0x0812E5B4`.
- death/hit sound is chosen by race and a few job ids (`0x080DF640`).
- `0x080CABA8` tests jobs 2, 3, 13, 27, 28, 37, 83, 112..115 (purpose unknown).
- `0x080C9078` skips 80..82 and 85 and adds 77 for humans.
- hair ornaments (type 22) and items 0x11F/0x137/0x13C are race-4 only,
  whatever the mask says (`0x080CB5A8`).
- character kind 12 sets the unlock flag of job 35 (Sniper); kinds 9, 10, 94
  get no job list (`0x080C8A24`).
This list is what a scan of accessor callers and the matched C turned up; it is
not an exhaustive proof.

### Items - `0x0851D180`, 376 records of 0x20 (record 0 empty)

| off | type | field |
|---|---|---|
| +0x00 | u16 | name, 'units' strings (item id + 123) |
| +0x02 | u16 | description message id (item id + 706) |
| +0x04 / +0x06 | u16 | buy / sell price; sell is also the discount floor |
| +0x08 | u8 | type 1..29, 30 consumable |
| +0x09 | u8 | element 0..8 |
| +0x0A | u8 | range |
| +0x0B | u8 | slot: 1 one hand, 2 two hands, 3 head, 4 body, 5 feet, 6 arms, 7 accessory |
| +0x0C | u8 | flags: 1 Doublehand takes both hands, 3 discountable, 4/5/6 in shop at rank 0/1/2, 7 in the random pool at any rank; 0 and 2 have no reader found |
| +0x0D | u8 | battle weapon palette |
| +0x0E | u16 | battle weapon graphic (0 on non-weapons) |
| +0x10..+0x13 | s8 | attack, defence, magic power, resistance |
| +0x14..+0x17 | s8 | speed, evade, move, jump |
| +0x18 | u8 | "unidentified" class 1..30; ui string 686+n; price u16[`0x08528968`+4n+2]*200 |
| +0x1A..+0x1C | u8 | properties while equipped |
| +0x1D | u8 | ability-grant record (`0x08520080`) |
| +0x0F, +0x19, +0x1E, +0x1F | | zero in all records |

Property codes: 1..40 = `1 + 5*(element-1) + k`, k = absorb, null, half, weak,
enhance. 41..55 immunity to frog, stop, slow, charm, immobilize, disable,
berserk, blind, confuse, doom, sleep, petrify, KO, silence, poison. 56 all.
57 KO/petrify/confuse/berserk/stop/charm/sleep. 58 zombie/blind/silence/frog/
poison/slow/immobilize/disable/doom. 59 petrify/frog/confuse/poison/blind/
silence. 60 better steal, 61 drain HP, 62 removes doom, 63 heals target,
64 auto-raise, 65 auto-reflect.

A grant entry with job 0xFF sets the unit's movement type to its second byte
(`func_080CCF44`): Feather Boots 5, Galmia Shoes 4, Fairy Shoes 6. This
resolves the "three boots; meaning unknown" comment in `tools/abilities.py`
(check_grants).

Descriptions: 376-message bank at `0x084D276C` (literal `0x0836D6CC`), message
= item id - 1. Ids are split into (bank, index) by `func_08019A50` through the
8-byte records at `0x0836DA1C`; items are bank 21, ids 707..1081. These text
banks are not among those `messages.py` reads.

Data versus code:

- Data: stats, price, element, properties, shop rank, grants, graphic.
- Code, by type: plain-attack reach (`func_0812E1A8`). Spear: 1 tile, or 2 in a
  straight line - **the range byte is not read**. Bows/guns (13, 14, 19):
  Manhattan distance <= range. Others: adjacent; range byte not read.
- Code, by item id: Sequence 51 (attack), Sapere Aude 148 (magic), Acacia Hat
  286 (resistance), Peytral 302 (defence) add a save counter at 0x02002030+n
  (`func_080CA7A4`); items 287, 311, 316 and all hair ornaments are viera-only
  (`func_080CB5A8`).
- Outside the record: icon, indexed by item id (`0x083C83FC`, palette nibble
  from `0x083C7FE4`, `func_080CB980` / `func_080CB99C`).
- There is no per-weapon hit rate and no on-hit status.

Support ids used by equip and damage code (= ref of the learn-list entry):
6 Monkey Grip, 7 Doublehand (x307/256 on a plain one-hand attack), 8 Double
Sword, 15 Shieldbearer.

### Missions - `0x0855AE4C`, 512 records of 0x46

`python tools/missions.py <rom>` reads them; `stats.py` writes them
(`missions.tsv`). Record n holds n in its first u16 and is named by string n of
the mission-name table `0x0855A64C`. The table ends at `0x08563A4C`, where the
next one starts. Field boundaries come from the getter `func_080CE4DC`
(selectors 0..64); meanings from its callers and the direct readers.

| Where | Field | Read by |
|---|---|---|
| +0x02 bits 0..2 | **type**: 0 dispatch, 1 takes a place on the world map, 2 battle, 3 story-line battle, 4 only dummies, 5 scripted story | `080D0B48`, `080D1C94` |
| +0x02 bits 3..5 | icon / category | `080CEBF8` |
| +0x02 bits 12..14 (from 16) | rank; 0 = never listed. **inferred** | `080CFCD0` |
| +0x02 bits 15..17 | which pub lists it. **inferred** | `080D0590` |
| +0x05, +0x08, +0x0B | three conditions `{u16 flag, u8 value}`: flag < 0x600 is a story bit that must equal value; else variable `flag - 0x600` must be >= value | `080CFCD0` |
| +0x0E bits 0..2 | month restriction, compared with save byte 0x2FBA. **inferred** | `080CFCD0` |
| +0x0E bits 3..10 | days it stays listed, 0 = for ever | `080CFCD0` |
| +0x0E bits 19..21, 22..29 | how a dispatch completes (1, 2, 3) and the amount | `080D1C94` |
| +0x12 4 x 4 | effects, two on success then two on failure: `{u16 target, u8 op, s8 amount}`; op 1 add, 2 subtract, 3 set | `080D1E70`, `080D0F74` |
| +0x22, +0x24 | reward items; 0xFFF1.. pick at random from `0x08529494[n][20]`, 0xFFFF from row 7 | `080CFCD0` |
| +0x26, +0x28 | reward law cards, 0xFF at random | `080CFCD0` |
| +0x2A, +0x2B..0x32 | experience for the clan level, then Combat, Magic, Smithing, Craft, Appraise, Gather, Negotiate, Track | `0x08046204` |
| +0x33 | gil reward / 200 | `0x08047890` |
| +0x34 | a second reward, scaled by the same kind of bonus; unit unknown | `0x080478F8` |
| +0x35 | recruit pool: who may join on completion (150 Ezel, 152 Babus, 154 Ritz, 158 Cid); 0 none | `080D241C` |
| +0x36, +0x37 | required mission items: item id is 375 + value | `080CEECC` |
| +0x38 bits 0..10 | required clan skill (1..8) and level | `080CEECC`, `0805DF94` |
| +0x38 bits 11..16 | job that must be sent (key into `0x085231F4`) | `080611F0` |
| +0x38 bits 17..27 | clan skill and level that give score x1.05 | `080CF310` |
| +0x38 bits 28..33, 34..39 | job with score x1.2; job that fails | `080CF310` |
| +0x3D | mission item that makes it fail | `080CF310` |
| +0x3E | fee / 200 | `080CEC78` |
| +0x3F, +0x40 | wait before it returns, after success / failure | `080D1E70` |
| +0x41 u16 | flags: 1 listed first, 8 repeatable, 0x10 / 0x20 item 1 / 2 is consumed, 0x400 not listed | `080CFCD0`, `080CF118`, `080D0590` |
| +0x43 u16 | score a dispatched unit has to beat | `080CF310` |
| +0x45 | **record of the 12-byte table `0x08563A70`**, whose +2 is the encounter | `080D0B48`, `08019758` |

**This is the link between a mission name and a battle** that was missing. All
175 non-zero values of +0x45 lead to an encounter id in 1..442; every record of
type 1, 2 and 3 has one and no dispatch does. Mission 1 "Snowball Fight" leads
to record 1 and encounter 30, the one the opening plays.

Flag `0x2FF + id` marks mission `id` as done.

Two fields read separately agree, which is the evidence that the experience
columns and the skill bits are placed right: the skill that gives a dispatch
its bonus is the skill the mission trains most, in 90% of the 161 that have
both (the check in the tool; one column off it falls below half). Only the
first experience byte has been followed to the save data in the disassembly;
the eight after it are read from their position.

Not established: +0x02 bits 6..11, +0x0E bits 11..18.

The dispatch result is a grade, not a yes or no: 0 is failure, and 1..5 are
successes of falling likelihood (`0x08527E4A`, four bytes per grade, the first
the chance in 256).

## Special units (named characters)

`0x085273D8`, 14-byte records. The index is unit field +0x04 and byte +0x00 of an
encounter unit record. 0 = no unit, 1 = generic unit, **2..0x5E = 93 records**.
`python tools/specials.py <rom>`.

| Off | Field | Read by |
|---|---|---|
| 0x00 u8 | name: index into 107 string pointers at `0x085516D0`; 0 = random name, 2 = the player's typed name (`0x02001F1C`) | `func_080C9644` -> `func_080CA0BC`; `func_080CEA80` |
| 0x01 u8 | the character's own job record -> unit +0x05 | `func_080C9644` |
| 0x02 u8 | current job -> unit +0x07, only when the creator names none | `func_080C9644`; job-screen preview `0x08087C5C` |
| 0x03 u8 | job of the second command set -> unit +0x08, same condition | `func_080C9644` |
| 0x04 u16 | sprite set | `func_080CB714` |
| 0x06 u16 | sprite set in water | `func_080CB750` <- `0x0809801C` |
| 0x08 u16 | bits 0-3 palette bank (player), 4-11 own palette (1-based, 0 none), 12-15 palette bank (enemy) | `func_080CB65C`, `func_08071704` |
| 0x0A u8 | own palette, enemy side | same |
| 0x0B u8 | portrait | `func_080CB78C`, `808`, `868`, `928`; speaker fallback `func_08125A5C` |
| 0x0C u8 | portrait palette, player | `func_080CB7C0`; `func_08125A5C` |
| 0x0D u8 | portrait palette, enemy | `func_080CB7C0` |

"Enemy" means unit flags +0x28 bit 0x8000. Own palettes are 32-byte entries at
`0x0841A560` (or `0x0841BB40`/`0x0841B060`, chosen by `0x02002FC2 & 3`), loaded into
the named bank. All records use one only in banks 3 and 4.

**Jobs.** Job data come from unit +0x05. Jobs 80, 81, 82 and 85 have redirect 0xFF,
so for Marche, Ritz, Montblanc and Shara the data follow unit +0x07, the job they
are changed to. The sprite, portrait and name come from this table whatever the job.

**Creation.** An encounter unit record with +0x01 != 0 puts that job in unit +0x07
and its +0x02 in unit +0x08; unit +0x05 is still the special record's +0x01. All 249
special placements in encounters name a job, so +0x02/+0x03 matter only for script
placements and similar. Other encounter-unit bytes `func_080C9644` reads:
+0x05..07 -> unit +0xF6..F8 (x, y, facing), +0x2A flags (ORed), +0x2C name override
(index into `0x085516D0`), +0x2D job-title override (unit +0x100, a 'units' string id).

**Selection from scripts.** Actor selectors are one byte: 0..0x7F = the live unit with
that special index (`func_080C83CC`), 0x80..0xFE = a scene binding, 0xFF = the unit
flagged 0x400 (`func_08125578`). Opcode `0x1F` (`0x08122F58` -> `0x081242A0`) is
`[index, x|y, facing, team|mode, job]`; it reuses the unit with that index or builds
one from the 48-byte default at `0x0852324C` (job > 1 overrides +0x02). Indices
0x14..0x17 are instead copied from encounter 29's four units. A dialogue speaker
2..0x80 with no live unit takes +0x0B/+0x0C from this table.

Encounter 29 is that template list (indices 0x14..0x17, the judges). Encounter
record +0x21 (values 0..4) picks one of them, 1-based (`0x0812BA08`, `0x080BAB90`).

**Indices the code knows by number** (none of this follows to a new record):
2 (Marche), 4, 9, 10, 12, 0x5E (recruit flags; 9, 10, 0x5E get no job list; 12
unlocks job 35), 6, 8, 0xD, 0x35 (tests not all traced), 0x14..0x17 (fixed stats,
unit flag 0x1000), 0x4D..0x50 (script placement sets object flag 4), 0x52 (battle
setup clears unit +0xF8). `func_080C8194(unit, index)` has 66 callers, 47 of them
with a constant (2, 4, 6, 8, 9, 0xA, 0xC, 0x5E) and 19 not read.

**Growing the table.** Fourteen code literals hold `0x085273D8` (listed in
`tools/specials.py`), all the base, none interior. The table is followed directly by
a zero record, 2 bytes of padding and other data, so it has to move. Copy from
index 0: records 0 and 1 are the tail of the preceding data, and their byte 0 must
stay zero because unit creation and `func_080CEA80` read it for empty and generic
units. No count is checked (`func_080C817C` only tests index > 1). The ceiling found
is 0x7F, from script selectors: 33 new records. Names are a separate limit: 107
pointers ending where the ability table starts, and `func_080CA0F8` scans exactly
107. **Not boot-tested.**

## Recruitment (partial)

`func_080D241C(mission, unit)` builds a recruit. Called from `0x080488E8` and, with
fixed mission ids, from `0x08122328`.

* Pool = mission record +0x35 (`func_080CE4DC` selector 0x1D). If that is 0 or 1, the
  two items sent with the mission supply it instead (`func_080D2380`: row +0x0E of
  the 16-byte table at `0x08521214`; `func_080D2300` adds row +0x0D as a bonus).
  A field of 1 with no better item pool gives pool 0x5E (94, a generic pool).
* Records at `0x08529764`, 12 bytes, 160 of them: +0 weight, +1 level offset + 3,
  +2 type (0 ends a pool), +3 job, +4/+6 u16 learned-ability numbers, +8 looks like
  the cumulative weight left (no reader seen).
* Selection walks from the pool's first record: roll mod the remaining total (starts
  at 100) against weight + bonus. Weight is doubled for missions 0x7B..0x7F and
  0x168..0x16D.
* Level = clan average + (+1) - 3, clamped to 1..99.

Five special units are written into the code, not the table:

| Pool | Index | Who | Job | Blocked by flag | Also blocked by | except mission |
|---|---|---|---|---|---|---|
| 150 | 0x0A | Ezel | 0x54 | 0x258 | 0x26A | 0x180 |
| 152 | 0x09 | Babus | 0x53 | 0x259 | 0x26B | 0x181 |
| 154 | 0x04 | Ritz | 0x1C Fencer | 0x25A | 0x26C | 0x182 |
| 156 | 0x0C | Shara | 0x23 Sniper | 0x25B | 0x26D | none |
| 158 | 0x5E | Cid | 0x73 Judgemaster | 0x25C | 0x26E | 0x183 |

Their abilities and equipment are immediates too. Recruitment also fails if the
party already holds that index. Flags 0x258..0x25C are set when the unit is added
(`0x08080824`) and cleared when it is dismissed (`0x08086EFC`), so they read as
"in the clan". Mission 0x17F is hidden once any of the five is set (`0x080CFEF8`).
Who sets 0x26A..0x26E was not found.

Pools 138, 140, ... 148 give generic units with fixed names (index into
`0x085516D0`, from code): Eldena, Littlevili, Cheney, Pallanza, Quin, Lini. They are
not special units.

Not established about special units: that "enemy" is what flag 0x8000 means (an
analogy with the job palette nibbles); what unit +0xFD is; how the permanent
story joins are triggered; whether a save keeps the whole index byte. `+6` being
the in-water sprite is inferred from how sets 231..238 look. Checked by
`python tools/specials.py <rom>`.

## Laws

Law records: `0x08528F34`, 86 x 0x10, indexed by law id (0 empty). The name is
'units' string 625 + id.

| Off | Contents |
|---|---|
| 0x00 | rank 1..7 (an "Rn Antilaw" removes laws of rank n) |
| 0x01 | paired "recommended" law |
| 0x02 | u16: 0x80 has a law card, 0x40 has an antilaw card; rest unread |
| 0x04 | test type (switch in func_081343C8, jump table 0x0813442C) |
| 0x05 | seven parameter bytes: command sets, elements, item types, status bits or races |
| 0x0C | 0 yellow only, 1 red if the target is downed, 3 extra test |
| 0x0D | yellow-card penalty 1..8 ('ui' string 716 + n), 9 none |
| 0x0E | card-market category |

Calendar: `0x08528E1C`, 7 sets x 20 u16 law ids. Set = story progress
(`0x02001F6A`), column = (day - 1) % 20; one, two or three consecutive columns as
the story advances. Byte `0x02002190` (cutscene op_1D) = 1 means no laws, 2 means
only 'Items'; four tourney missions force their own.

Law cards (save `0x02001F3C`, 20 x u16): 1..85 law card, 86..170 antilaw of
id - 85, 171..176 R1..R6 Antilaw, 177 Allmighty.

Penalty tier is from yellow + 2*red (under 3, 7, 12, more). Prison term is half
that, plus one, in battles.

What a card is worth at the card keeper (**read**, func_080CC218): the card you
take costs 2 x rank points (4 x if its market category is the hot one, 1 x if
the cold one; antilaw cards R1..Allmighty: 4 x, 8 x or 2 x by category 9), and
each card you hand over pays its rank. No change is given (080CCA20, the gate
at 080531AC). The price has not been seen on screen: the trade screen opens and
lists the clan's cards, but a hand-built save has no keeper stock.

**Judges and jagds.** A law binds only while a judge is on the map. Encounter
record +0x21 says which judge the battle gets (1..4, a unit of encounter 29);
0 means none, and every law test, card, judge-point award, card menu and Laws
menu first asks for the judge (08099544). All jagd encounters have 0 (**checked**,
30/30). The day's law list is still built there; nothing enforces it.

`python tools/laws.py <rom>` checks the tables; `dump DIR` / `apply DIR OUT`
edit them as spreadsheets. **Boot-tested:** setting every day of every calendar
set to law 1 turns the world-map Law list into that law on every row.

## World map

Decoded by `tools/worldmap.py`, which carries the checks; `dump DIR` /
`apply DIR OUT` edit ten spreadsheets, writing only changed values.

A **slot** (1..30) is a fixed place on the picture; a **location** (1..30,
Bervenia Palace..Ambervale, units string 717+n) is what the player puts in one.
The pairing is save data: 12-byte records at 0x02002CC0, one per location,
+1 flags (1 placed, 2 freed, 4 treasure, 8 attacked), +3 slot, +8..+0xB
treasure codes.

| address | stride x count | indexed by | contents |
|---|---|---|---|
| `0x08391E40` | 20 x 30 | slot | x/8, y/8, 4 x {path, neighbour slot-1, 0, 0} |
| `0x083931B0` | 8 x 45 | path | {u8 points, u32 ptr to s8 dx,dy} from the lower slot |
| `0x08391CA4` | 4 x 30 | location | area type 1..8 (7 town, 8 jagd) |
| `0x0839191C` | 2 x 31 | location | description message id (1586..1615) |
| `0x08391DE4`, `0x08391E02` | 1, 2 x 30 | location | name banner width-5, tile offset |
| `0x08563A70` rec 225+n | 12 | location | +2/+4 the two clan-battle encounters |
| `0x085653F0` | 38 x 31 | location | turf: interval, days, "Help" mission, odds |
| `0x08391D1C` | 8 x 5 | location-2 | pub, shop, prison, card keeper, monster bank |
| `0x08528984` | 96 | location | town discounts, new items, mission cost |
| `0x08391BBC` / `BD0` / `BE8` / `C08` / `C78` | | | treasure rewards |
| `0x08563A50` | 1 x 30 | location | wandering-clan weight |

Slots 9 and 28 are reserved for Ambervale and Bervenia Palace. A new game puts
Giza Plains in slot 20 and Cyril in slot 18, then hands over Sprohm. Every
other location is awarded by one mission, through a mission effect that sets
variable 0x80 (id 0x680 at record +0x12); 27 missions, 27 places, no overlap.
Flag 0x580+n marks area n as waiting to be freed.

Byte +0 of a 0x08563A70 record is a location id, and mission record +0x45
indexes that table.

Rules, **seen in the emulator**: walking one path advances the date one day and
standing still does not; day 20 is followed by day 1 of the next month; editing
`facilities` changes the town menu; with the clan story gate at 0 and spawn
chance 100% a wandering clan appears after one day's walk in a new game
(unedited: none), lasting `clan_lifetime_days` (6 as shipped).

Rules **read from code only** (the instructions are asserted by
`tests/worldmap_data_check.py`): 5 months of 20 days; clans do not move on odd
days, behaviour jump table takes 0..5; clans spawn only with at most 3 about;
shop rank steps at 10 and 20 (`0x02001F6C`), selecting item flags
0x10 / 0x20 / 0x40; card stock refill gives 10..20 cards with tiers cut at 65,
90 and 95 percent, from 08035F70 and 08124F68. Town discounts, mission cost,
turf, treasure and paths are checked byte for byte on write, not booted.

The card keeper entry of a town menu is drawn only when story flag `0x5A8` is
set (0803CE5C), whatever the facility byte says. A new-game save loads at day 0
with no town placed; `world_save()` in `tests/worldmap_data_boot.py` places
Cyril, Sprohm and Giza for testing.

## Battle records: entries, offers, encounters

The three tables that decide which battle happens. `tools/battles.py`
(`check`, `dump` to `assets/battles/`, `apply`, `roundtrip`);
`tools/battles_consumers.py` lists who reads and writes them;
`tools/disasm_range.py` disassembles a range, stepping over literal pools.

**checked** = a script run over the ROM backs it (with a control where one was
possible). **read** = taken from the routine that consumes the field, not run.
**guess / unknown** = as it says. Only what "Boot tests" lists has been seen in
the game.

### The chain

    world map -> u16 at window+0xA4 -> 12-byte entry (0x08563A70)
      entry+1  event id  -> event directory 0x08A19970 -> cutscene script
      entry+2  encounter -> map, deployment tiles
      entry+4  encounter -> enemy units, if nonzero
      entry+6  offer     -> 27-byte record (0x08564670): the "do you want to" menu

### 12-byte entry, 0x08563A70, 257 records

| off | field | meaning | confidence |
| --- | --- | --- | --- |
| +0 | location | 1..30, 0 none. Place name is units string 717+n. Missions are listed and matched by it | read (08019758, 080CFCD0, 080D0590, 080D1218, 080D17C4) |
| +1 | event | **the event id**: row of the event directory, so it picks the cutscene script that runs the battle. Script op 0x53 also searches it, from record 255 down to 1, so the highest duplicate wins | read (08009C18 -> 08009AFC; 08123898); checked: 210 of 220 entries with a battle name a script containing a unit load (op 0x4A/0x4E), against 85 with event+1 |
| +2 | encounter | u16; map and positions come from this record | read (stored at 0x02002170, getter 0800A018) |
| +4 | roster | u16, nonzero in 49 records; replaces the units only (see below) | read (08009C18, 081237D0, 08124BB4) |
| +6 | offer | row of the 27-byte table. Rows used: 0..50, 115..122 | read |
| +7 | no_escape | 0/1. Battle menu option index 4 is disabled when set; 08122160 also reads it | read (08027B2C, 08028FF4). The NAME is a guess: the menu label was not identified |
| +8 | flags | u8, only bits 0..3 (values 0,1,3,4,8,12) | checked |
| +9 | | 0 in all records | checked |
| +10 | unk_0A | u16, 0 in all records | checked |

battles.py treats +8..+9 as one u16 called `flags`.

Flags:

- bit0: script op 0x69 (08123BC8) takes its branch if set. read
- bit1: script op 0x6A (08123C0C) jumps if NOT set. read
- bit2: at scene end 081253CC enables the special unit with index 2
  (080C83CC(2), 080CE380(unit,1)). Set on records 1..26, 51, 116, 216..220. read
- bit3: 08023AF4 builds its request from the entry's own index instead of the
  pending mission. Set on 216..255. read

**+4, the two-record battle.** When +4 is nonzero, 08009C18 replaces the id in
+2 by the one in entry `225 + L` (L = location in the current map slot) and
keeps +4 as an override (0x02002172; getter 0800A024 returns the override when
there is one). Script op 0x4E then takes the units from the +4 encounter and
the positions from the +2 encounter (enemy spawn spots +0x14, facing target =
first tile of +0x10). So one layout per location serves many enemy parties.
The BGM op 0x4B, the objective banner, op 0x6D, the objective text and the win
check ask 0800A024; the map and deployment lists ask 0800A018.

Special records: **211** (index 0xD3) is the "no battle" entry used when a
mission arrives with no entry of its own. 174 and 211..215 are all zero.
**226..255** are wandering clans: location = offer = index-225, event 168
(checked).

### Which entry a world-map mission plays (the +0xA4 question)

Read from code; `battles_consumers.py` lists the writers.

`(*0x03002810)->+4 ->+0xA4` is a u16 holding an entry index.

1. Pub / pending-mission menu, func_0803AE80 cases 9 and 10 (0803B616,
   0803B7DE): `A4 = mission[id].+0x45`, save 0x3C28 = id, 0x3C2A = A4, then
   func_0800A040(&entry[A4]).
2. Arriving on a location, 08044B8C calls func_080D17C4(location = window+0xAB,
   slot, &kind), first match wins:
   a. a world-map marker on the slot (five 6-byte records at EWRAM 0x2E34):
      its `resource` byte is the entry (kind 3);
   b. held missions of type 4/5 (only if func_0800A5D4(1)): mission +0x45
      (kind 2), or the mission id if +0x45 is 0 (kind 1);
   c. held missions of type 4/5 whose entry +0 is this location: +0x45.
   For kind 1 the caller stores A4 = 0xD3 and the mission id in window+0x20.
3. World-map state machine 0803197C: 08032628 (A4 = 0xD3) and 080326B6, which
   does `A4 = mission[value returned by 080D1A18].+0x45`. For kind 2 that
   value is already an entry index, so it works only because every type 4/5
   mission with an entry has entry == its own id (checked, 9 of 9; with id+1,
   0). **Modding rule: keep +0x45 == id on those missions.**

The state machine then copies A4 to save byte 0x3C2A and calls
func_0800A040(entry) at 08034456 / 08034500 / 08034590; that is
func_08009C18(entry, func_08036350(u8[0x02001F69])). So 0x1F69 is the current
map slot and func_08036350 gives the location placed in it, which answers the
other open question in encchain.py. A4 is parked in +0xA6 while the marker's
offer menu is open (flag talk_first below).

Wandering clans get their entry from 080CF7F4, which creates a marker with
resource = 225 + location.

### Encounter record, 0x0854CD54, 442 records of 0x28

| off | field | meaning | confidence |
| --- | --- | --- | --- |
| +0x00 | unit_count | u16 | known before |
| +0x02 | map | | known before |
| +0x04 | units | pointer, 0x30 each | known before |
| +0x08..+0x0B | facing0..3 | 0..3, facing of units placed from lists 0..3 | 0 and 2 read (080B9826: unit+0xF8 = rec[8+k]); 1 and 3 by symmetry. Range checked |
| +0x0C..+0x0F | counts | lengths of the four lists | checked: 691 lists tile 0x0854BB30..0x0854CD7C with no gap |
| +0x10 | deploy | (x,y) tiles where the player may place units | read (080B8414) |
| +0x14 | enemy_spots | enemy spawn tiles, one picked at random per unit; 10 each in 34 records | read (08124BB4) |
| +0x18 | deploy_p2 | second deployment zone, used when story var 13 != 0 and bit 3 of 0x030028A0 is clear; 12 records | read; "link battle player 2" is a guess |
| +0x1C | judge_spot | one (x,y): where the judge stands, unless story flag 0x253 is set | read (080C84F4, 080C8530) |
| +0x20 | deploy_limit | most units the player may deploy | read (080B91DC, 0802BA40, 08075574) |
| +0x21 | judge | 0 none, else 1-based unit of encounter 29 | read (080BC7AC, 080BAB90, 0812BA08); range checked |
| +0x22 | objective | 0 "Defeat @!", 1 "Defeat all enemies!", 2 "Survive a few turns!", 3 "Destroy all targets!", other = as 1. Also picks the banner picture and the win test (08009E9C) | read |
| +0x23 | turns | nonzero only on record 54 (10), the one survive battle | **guess**, no reader found |
| +0x24 | defeat_check_off | the defeat test 0809A7B8 runs only when 0; always 0 | read |
| +0x26 | bgm | | known before |
| +0x03, +0x25, +0x27 | | always 0 | checked |

Objective counts: 1 -> 196 records, 0 -> 239, 3 -> 5 (39, 47, 305, 318, 323),
2 -> 1 (54), 5 -> 1 (30, the opening).

### 27-byte offer record, 0x08564670, 128 records (ends 0x085653F0)

The world-map marker: its title, its menu and what it costs and pays.

| off | field | meaning | confidence |
| --- | --- | --- | --- |
| +0 | name_index | title, pointer table 0x08565F14 | checked readable |
| +1 bit0 | talk_first | there is a dialogue / choice menu | read (080338E4) |
| +1 bit1 | no_gil | if clear, the battle adds [0x0201F510] to money | read (08046A4C) |
| +1 bits2..4 | marker_type | 2 and 4 move along a route | read (080445DC) |
| bits 13..20 | marker_dest | destination location; bit 7 = it is a slot | read (08045424, 080CF7F4, 080D0B48) |
| bits 29..35 | choices | message in archive 0x084B64A4: two labels split at "@c" | checked (16 non-dummy talking offers) |
| +4.4 / +5.4 | speaker1 / line1 | bits 36..43 / 44..51. Speaker <= 0x7F = job id, above = special unit; line = message in bank `[12]` of table 0x0836D678 (0x084B5374) | read; line ids checked in range |
| +0x0E / +0x0F | speaker2 / line2 | bank `[13]` (0x084B5A10), shown on accept | read |
| +0x10 / +0x11 | speaker3 / line3 | bank `[14]` (0x084B6128) | read |
| +7 / +9 | cost_item / cost_count | see codes | read (0803E3B4) |
| +0x0A / +0x0C | reward / reward_qty | qty is signed | read |
| +0x0D | result_a..d | four 2-bit codes: a no reader seen; b == 2 applies the mission's lose effects (080330DE); c selects window mode 6 (2) or 4 (3), or takes the item (1); d selects mode 7 (2) or 5 (3) | read; meaning only partly known |
| +0x12 / +0x15 | set_flag / set_flag_value | story flag written when the marker ends with result 6 (0804834E) | read |
| +0x14 | unk_b14 | 3 where a flag is set; same place as an opcode in mission effects, not read here | unknown |
| +0x16..+0x19 | unk_b16 | 0 in all 128 rows | counted |
| +0x1A | unk_b1A | nonzero in 53 rows, equal to the row number in most of them; no reader found | unknown |

Item codes: 0 none; 0x8000 gil in units of 200; 0x4000|n law card n; >= 376
mission item, name = units string 0x1F2 + (code-375); otherwise item id. The
decompilation notes a game bug: paying with a mission item removes every copy
(rows 44, 46). Not verified here.

### Write path

`dump` to TSV, edit, `apply` to a copy of the ROM. No pointer is moved: a tile
list can shrink, not grow; unit_count is read-only (units belong to
encounters.py). Columns starting with `_` are labels. checked by `roundtrip`:
an unedited dump applies byte-identically; single-field edits change only their
bytes; a longer list, a read-only column and an out-of-range value are refused.

### Not known

- +0x23 (turns) has no reader; record 54 is the only sample.
- The menu option that entry +7 disables.
- Which result_* code corresponds to which button; offer +0x14 and +0x1A.
- Offer name rows 121..124 and offers no entry names were not traced.
- The write path cannot add records or lengthen lists.

### Wrong turns

- The decompilation calls two arguments of func_080354AC `x` and `y`; we first
  took them for screen coordinates. They are a window kind and a message index.
- Its struct names for the 27-byte record (`second_selection = y`) are
  misleading for the same reason.
- encchain.py's "+8 is a u16 of 0/4/8/12" was carried along until a whole-table
  dump showed 1 and 3, i.e. bits 0 and 1 are used.
- +1 looked like a mere identifier because op 0x53 searches for it. Its reader
  in 08009C18 shows it starts the event.
- The script dispatch table has 6-byte entries (u16 length, u32 handler), not 4.
- A linear capstone disassembly stops at the first literal pool; hence
  tools/disasm_range.py. A scratch script named dis.py shadowed Python's `dis`
  and broke `import capstone`.
- The first control for the choice labels was run including the 'dummy' rows
  and failed for the real claim too.

### Boot tests

Run 2026-12-18 with `tests/battles_boot.py` (new game, frames 7000..16000; the
opening battle, encounter 30, is on screen at 16000).

| image | edit | result |
| --- | --- | --- |
| null | entry 1 encounter written back as 30 | same frames as original |
| entry1enc | entry 1 encounter 30 -> 31 | black screen from frame 7000 |
| (by hand) | 30 -> 2 and 30 -> 23 (9+ units, other maps) | same black screen |
| obj30 | encounter 30 objective 5 -> 2 | same frames: **not seen** |
| judge30 | encounter 30 judge_spot 4,6 -> 8,7 | same frames: **not seen** |

So the only thing shown in game is that entry +2 is read: changing it changes
what happens.  It is **not** shown that another encounter can be swapped into
the opening; every value tried hangs it (PC around 080C7BFC, a list search).
Nothing else in this file has been seen in the game.

The key script has to answer the name entry's "Confirm action. OK?" with
Left (the default is No); the earlier script looped on that screen.

Also found: `encounters.py`'s `coords_a` is wrong in 46 records. It sizes a
list by the next pointer, so it swallows the +0x14 / +0x18 lists (record 170:
12 tiles printed, 6 real). The counts at +0x0C..+0x0F are exact.

## Story flags and variables

Storage (the save is a copy of EWRAM from 0x02000000): flag n is bit n&7 of
byte `0x02001F70 + n//8` (n < 0x600); variable n is byte `0x02002030 + n`. In
mission records and other condition tables a u16 >= 0x600 means variable
(u16 - 0x600).

`python tools/flags.py <rom>` (about 45 s, default `build/D5/`) collects every
reference from code (all calls of the six accessors, with r0 propagated),
cutscene ops 0x1A / 0x1B / 0x65, the trigger VM at `0x08A1A908`, missions and
ROM tables; `--show flag 0x265` prints one. 716 flags and 53 variables are used;
of 589 accessor call sites none is unresolved without a hand rule
(`flags_rules.py`). `free.txt` lists numbers with no reference. It is **not**
proof they are free: a number can be built at run time.

**Seen in the emulator:** setting flag 0x5A8 in a save by the formula above,
with a card keeper in the town, makes Card Keeper appear in the menu; either
alone does not. Variable storage and any flag's story meaning have not been seen.

## Item icons

`python tools/icons.py <rom>` writes `assets/icons/`. Item icons: 'A7' archive
at `0x083C83FC`, entry = item id, 128 bytes = 16x16 4bpp as four 8x8 tiles
(func_080CB980). Palette: high nibble of `0x083C7FE8 + 2*id` (func_080CB99C)
picks one of three 16-colour banks at `0x0841A100`, loaded as BG palettes
13..15. A second set of 38 UI icons is at `0x083D3D64` (func_080CB9B0); its
nibble table `0x083D3D18` holds the BG palette number itself. **Boot-tested:**
icons 288, 303, 304, 323 match the item list pixel for pixel. Export only; ids
past 501 have no name at 'units' id+123.

## World map, title, opening, menu and ending graphics

Addresses and loaders are in `tools/screens_assets.py`, codecs and write-back
in `tools/screens_codec.py`. `screens_export.py <rom>` writes 38 pictures and 18
sheets to `assets/screens/`; `screens_import.py <rom> DIR OUT.gba` writes edited
tile pixels back (not palettes or tilemaps). `tools/screens_probe/` (Rust, needs
a local gba-recomp checkout) dumps video memory and traces loaders.

An unedited import is byte-identical. **Boot-tested:** storing every compressed
block again, several relocated to `0x08E00000`.., draws the same boot logo,
title, world map and party screen; recolouring `worldmap/island` and
`title/picture` shows on screen. Ending, menu sheets one by one, opening
pictures and book pages have not been seen. Which pictures are still missing
from the catalogue is unknown.

`title/obj_logo_letters` is 0x2C00 bytes: a longer figure runs into the
compressed `opening/panel_1`. Three pairs of raw blocks overlap by a few bytes
(at 0x089569F8, 0x08960EC0, 0x08964838); import writes raw blocks byte by byte
and refuses an edit to a shared byte.

## Save file

`tools/savefile.py` checks, shows, edits and (with the emulator) creates them.

64 KiB flash, 16 sectors of 0x1000. One save = 4 sectors in any order.
Header, at the start of its first sector:

| off | size | meaning |
|---|---|---|
| 0x00 | 10 | "FFTEX0000\0" (8 bytes are compared) |
| 0x08 | u32 | save counter; highest per slot wins |
| 0x0C | u32 | CRC-32 (= zlib.crc32) |
| 0x10 | u8 | slot 0, 1, 2 (2 = battle save) |
| 0x12 | u8x4 | sector of each quarter, in order |
| 0x17 | u8 | 1 for slot 2, else 0 |
| 0x18, 0x19 | u8 | 1, 1 |
| 0x1A | 20 | hero name (load menu copy) |
| 0x2E | u8 | hero level |
| 0x30..0x31 | bits | play time shown in the menu |
| 0x52 | 20 | clan name |
| 0x74 | u16 | clan level |
| 0x76 | u16 | missions cleared |

The quarters concatenated are a copy of EWRAM from 0x02000000. CRC covers
0x2FC4 bytes (slots 0, 1) or 0x3CA8 (slot 2) with 0x0C..0x0F and 0x12..0x16
zeroed. A bad newest copy is not replaced by an older one: the loader retries
the same sectors three times.

Unit names are stored as table indices, not pointers: the game converts on the
way out (080CA0F8) and back (080CA1BC). Byte +0x106 of a unit says which table
(0: 085680DC, 1: 085516D0, other: the hero's name buffer at 0x1F1C).

### Contents (offsets in the concatenated data)

"Checked" = seen in a file the game wrote and consistent with what the game
then showed, or read from a routine. "Note" = third-party EWRAM note in other/
only.

| off | contents | status |
|---|---|---|
| 0x0080 | 24 units x 0x108 | checked (6 occupied; level, HP, job, items) |
| 0x1940 | inventory, 361 x {u16 id, u8 owned, u8 equipped} | checked |
| 0x1EE4 | consumables, 4 bytes each | note |
| 0x1F1C | hero name | checked |
| 0x1F3C | law cards, 20 x u16 | note (tools/laws.py agrees) |
| 0x1F64 | u32 gil | checked in game (edited value displayed) |
| 0x1F70 | story flags, LSB first (080C9540) | read |
| 0x1FD0 | mission-done = flags 0x2FF + id | read (0813B9F8 counts them) |
| 0x2030 | story variables, bytes (080C95A8/C0) | read |
| 0x2182 | u8, which kind of place the save is from | partly |
| 0x21A0 | clan name | checked |
| 0x21B4 | clan level, +1 points | checked (level) |
| 0x21C8 | mission data used when building the list | partly |
| 0x25C8, 0x28C8, 0x2E34 | runtime mission state (0x28C8 = list head pointer) | partly |
| 0x2CC0 | 30 locations x 12 bytes (tools/worldmap.py) | not checked here |
| 0x2E78 | 20 x 16-byte compact unit records (name ref converted like units) | read, contents unknown |
| 0x2FBA | u8 read by the mission list builder (month?) | guessed |
| 0x2FBC | u16 hours, u8 minutes, u8 seconds (0813BBB8) | read |
| 0x2FC4 | slot 2 only: 12 more unit records, then battle state | read, contents unknown |

Unit record (from 0x0080 + i*0x108): +0 name ref, +4 occupied, +5 portrait,
+6 race, +7 job, +8 second job, +9 level, +0xA exp, +0x18/+0x1A HP/max,
+0x1C/+0x1E MP/max, +0x20 attack, +0x22 defence, +0x24 power, +0x26
resistance, +0x2A..+0x33 five item ids. The status screen's W.Atk is +0x20
plus the weapon's attack from the ROM item table (96 + 19 = 115).

The emulator never writes a save back, so `savefile.py newgame` patches a hook
(`tools/savehook.s`) into a temporary ROM: the game's own save routine runs and
the flash is drawn on screen, then decoded. The result is the state at boot
(Marche + 5 members, 5000 gil, day 0), not a playthrough. Only slot 0 has been
written and loaded.

### Seeing a `stats.py` edit in the game

With that save, on the unit status screen (frame 8600): job 33's move 4 -> 7
shows Move 7, item 162's attack 19 -> 99 takes Weapon Atk from 115 to 195, and
editing a job and an item the unit does not use leaves the frame identical to
the original's. Keys, as `gba-input v1` (load slot 1, open Party, pick a unit):

```
gba-input v1): Start at title, Load, slot 1,
dismiss the world-map notices, Start, Party, pick the unit shown.
```

```
python tools/savefile.py newgame <rom> build/new.sav --recomp <recomp.exe>
cp build/new.sav build/run.sav
<recomp.exe> frames <rom or mod> --frames 8600 --input status.keys \
             --sav build/run.sav --out build/status.ppm
```

## Still undecoded

Gameplay data:

- the terrain cell flags byte - it takes exactly 7 values (0, 1, 2, 3, 4, 8, 9)
  across all 162 maps, so it is a small enum, but which one is unknown
- encounter records: nothing reads +0x23 (turns) outside one sample; the menu
  option that entry +7 disables; offer +0x14 and +0x1A
- mission record +0x02 bits 6..11, +0x0E bits 11..18, and the unit of the
  reward at +0x34
- what `MapRecord+0x54` `normal` and `+0x55` `alternate` are indices *into*.
  Their class is settled - small scalars, never addresses, `alternate ==
  normal + 16` on 157 of 162 maps - and `func_0801DB98` picks between them on
  the same day/night flag as the palette, but what the chosen number then
  selects has not been traced past that function's callers
- the `LayerData` block `MapRecord+0x50` would point at. `func_080200C8` and
  `func_08020274` read it as three offsets, a `variable_counts` flag, an
  index array and an array of signed `(x, y)` scroll positions - but the word
  is **zero on all 162 shipped records**, so nothing in the retail game ever
  takes that path and the format has never been exercised against real bytes

Graphics:

- the clipping data at `MapRecord+0x08` and the buffer it feeds,
  `data_0200D1A0` (via `func_0801EFB0`). Not a second BG layer - compositing
  it into the BG map produces noise - and `func_0801ED24`'s clipped path,
  which would use it, has not been traced
- 520 of 237,940 BG entries (0.219%) do not resolve to a tile in the map's own
  tileset; 95 of 162 maps are completely clean
- the last three words of a unit sprite's 20-byte frame record. The two that
  matter are read; the third is `0x0101`..`0x0110` and the fourth reads as two
  signed 16-bit numbers in -4..10, so a duration and a nudge is the guess
- what the 127 sprite sets no job and no special unit names are for

Text and script:

- bank 61 of the story archive is a directory, not a bank: 26 u32 offsets from
  the archive base, each to a u16 message bank (6,120 messages, 0 decode
  errors; `battles.py check`). `messages.py` does not read it that way yet and
  copies it verbatim
- the per-bank script table length in the small archive at `0x08A1A908`

Audio:

- the track event streams. 454 songs name 2,935 tracks between them and not
  one byte of a track is decoded here, so there is no MIDI and no way to
  rebuild a song. The inventory below is what exists
- the lookup table between the voice groups and the song table, 964 bytes at
  `0x0814B768`, which begins `0x57 x28, 0x56 x10, 0x55 ...` - a descending
  run, so it is a table and not filler. One keysplit voice points into it at
  `0x0814B834`
- which of the 186 dead song slots were ever songs. The live ones fall in
  bands by player, and the dead ones fall in nine runs (`50..99`, `169..199`,
  `512..599` and six shorter), so a dead slot is not random - but nothing
  read so far says whether those are cut content, alignment, or space the
  driver never touches

(The BGM/sound-id question that used to sit here is answered below, under
"Script audio ids are song-table indices".)

## MP2K audio

The sound driver is Nintendo's M4A, usually called MP2K or Sappy, which is
what nearly every GBA game from a Japanese publisher uses. So almost nothing
here is FFTA's own format. What is FFTA's own is **where** the table sits,
and that did not come from us: the community editor in `other/` carries a VG
Music Studio config that names it by game code - `AFXE_00`, song table
`0x14BB48`, 640 entries. Looked up, not derived, and it saved the search
entirely. Verified against the cartridge, which is the part that matters.

```
song table, 0x0814BB48, 640 entries of 8 bytes
    u32 header        the song header, or junk in an unused slot
    u16 player        which of the driver's players owns it
    u16 reserved

song header
    u8  tracks        1..16
    u8  blocks
    u8  priority
    u8  reverb
    u32 voicegroup
    u32 track[tracks]

voice, 12 bytes
    u8  type          0x00/0x08 PCM, 0x01..0x04 the GB channels,
                      0x40 keysplit, 0x80 percussion
    u8  base_key
    u8  pan / sweep
    u8  (type-dependent)
    u32 a             PCM: the sample. keysplit/percussion: a sub-group.
    u32 b             PCM: ADSR, a byte each. keysplit: the key table.

PCM sample
    u32 flags         bit 30 set = looped
    u32 pitch         the base rate times 1024
    u32 loop_start
    u32 length
    s8  data[length]
```

**454 of the 640 slots hold a song.** Four voice groups, plus one percussion
sub-group reached from the first: 499 voices in all, 285 distinct PCM
samples, 1.90 MiB of 8-bit audio. `tools/audio.py` writes every sample as a
WAV with the sign flipped, because 8-bit WAV is unsigned and GBA PCM is not.
None of the 285 is silent and the median peak is full scale.

### A voice group has no stated length

The driver indexes a group by whatever program number a track asks for, so
nothing in the ROM says where a group ends. Reading a flat 128 voices - the
conventional size - walks off the end of two of them, and the symptom was a
voice of "type 0x57" with `a` and `b` both `0x57575757`. Each group is cut
three ways: at the next group's address, at 128, and at the first slot whose
type byte is not one this ROM uses. That gives 69 + 48, 128, 127, 127.

### The filter that invented four holes

Samples lie end to end, aligned to 4, which makes the reading check itself:
every boundary must land inside the padding. The first run had **283 of 287
boundaries 1 to 4 bytes apart and four holes** of 3.5 KB, 25 KB, 59 KB and
116 KB, with 89.5% of the region accounted for. The holes were not in the
ROM. `sample()` required the rate to be between 2 and 48 kHz, on the
reasoning that nothing plays faster, and that threw away 11 samples whose
pitch field reads 50 kHz to 176.4 kHz - four of which named voices point
straight at. The driver pitch-shifts from that value rather than playing at
it, so a high number is no contradiction, and 176400 is 44100 x 4 exactly.
With the ceiling gone: 285 samples, **every one of the 284 boundaries 1 to 4
bytes apart, 99.96% of the span accounted for.**

A validity check belongs in a reader only when the format requires it.
This one encoded what seemed reasonable instead, and a filter like that does
not fail loudly - it deletes data and leaves a tidy-looking gap where the
data used to be.

### Script audio ids are song-table indices

**A cutscene's BGM id (opcode `0x4B`) and sound id (opcode `0x4C`) are direct
indices into the 640-slot song table. Slot = id, with no offset and no
indirection table.** `tools/songmap.py` prints the mapping with its evidence
and writes `assets/audio/songmap.json`; stage 18 of `tools/extract_all.py`
asserts every figure below.

This is **proven from the code**, not inferred from the operand values. Both
sound-driver entry points load `0x0814BB48` out of their own literal pool and
shift the id left by three - one 8-byte slot:

```
opcode 0x4C, handler 0x08123770 (4 bytes)
    r5 = instr[1] | instr[2] << 8          the u16 id, untouched
    r4 = instr[3]                          the mode byte
    0xFF -> func_08141570(1, id)
    0x02 -> func_08141570(1, id)
    0x04 -> func_08141570(2, id)
    else -> func_08141570(mode, id)

func_08141570(player, id)   @ 0x08141570
    r2 = gMPlayInfo[player]                0x0200F2E0 for 1, 0x0200F320 for 2
    ldr r1, =0x0814BB48                    <- the word at 0x081415BC
    lsls r0, r4, #3                        <- id * 8
    adds r0, r0, r1                        &songTable[id]
    ldr  r1, [r0]                          the song header
    bl   0x081458AC                        MPlayStart(info, header)

opcode 0x4B, handler 0x08123694 (2 bytes)
    id = instr[1]; 0xFF -> encounter record +0x26 instead
    func_08121D80(id); func_081416DC(id)

func_081416DC(id)   @ 0x081416DC
    if (*(u8 *)0x020084D8 & 1) { func_081451C0(id); *(u16 *)0x020084D4 = id; }

func_081451C0(id)   @ 0x081451C0      - stock m4aSongNumStart
    lsls r0,#16; lsrs r0,#13               (id & 0xFFFF) * 8
    r0 += 0x0814BB48                       <- the word at 0x081451E8
    r3 = songTable[id].player               ldrh [r0, #4]
    r1 = gMPlayTable[r3].info               table at 0x0814BB24, 12 B an entry
    MPlayStart(r1, songTable[id].header)
```

The two routes differ in exactly one thing - **which player gets the song:**

| | player comes from |
|---|---|
| `0x4B` BGM | the slot's own `player` field (stock `m4aSongNumStart`) |
| `0x4C` sound | the opcode's mode byte; the field is **not read** |

`gMPlayTable` sits at `0x0814BB24`, `0x24` below the song table - three
records of 12 bytes, immediately followed by it, which is why the `player`
field only ever holds 0, 1 or 2:

| player | MusicPlayerInfo | init | max tracks | role |
|---|---|---|---|---|
| 0 | `0x0200F2A0` | `0x03005670` | 16 | music |
| 1 | `0x0200F2E0` | `0x03005B70` | 6 | sound A |
| 2 | `0x0200F320` | `0x03005D50` | 3 | sound B |

#### The operands agree, independently

The disassembly is the proof; the data is the check, and four separate id
sources all land where the rule says they should. The 454 live slots split
into clean bands by player - 45 on player 0 (slots `0..49`), 327 on player 1,
82 on player 2 - and that is what gives the check power:

| id source | ids | where they land |
|---|---|---|
| opcode `0x4B`, 166 uses | 29 distinct, `11..48` | **29/29 live, 29/29 player 0** |
| opcode `0x4C`, 258 uses | 44 distinct, `122..639` | **44/44 live, 0/44 player 0** |
| encounter `+0x26` default | 10 distinct, `0..41` | **10/10 live, 10/10 player 0** |
| immediates compiled into `func_081416DC` calls | 7 distinct (`2, 6, 10, 12, 15, 42, 49`), 21 of 29 call sites | **7/7 live, 7/7 player 0** |

Only 45 of 640 slots are a live player-0 slot, so `0x4B` hitting one 29 times
out of 29 is `0.0703^29` by chance - about `4e-34`. A one-off bias is excluded
too: `0x4C` id 600 sits on the bottom edge of the `600..639` sound band and
**slot 599 is dead**, so `slot = id - 1` would start a song that is not there.

#### Semantics, as a last sanity check

Group 1 of the cutscene archive is the St. Ivalice snowball fight ("This is
practically my first snowball fight..."), and its script 0 - the group's
opener - holds the archive's **only** use of BGM id 24. A third party's VG
Music Studio playlist calls slot 24 "Snow Dancing in the Schoolyard". Under
the same names, BGM 15 ("At the Bar") appears in the pub scenes where missions
are taken, 21 ("Prison") in the jail visit, 30 ("Ritz") in Ritz's scenes, and
the encounter record's default-BGM field holds almost exactly the contiguous
battle-music run `33..41`. That playlist independently names slots 0, 2..17,
19..42, 45, 47..49 and nothing else - **exactly the 45 live player-0 slots
measured here.** It was read to sanity-check the mapping and is deliberately
not copied into this repo or into `songmap.json`; it is their research, and
`other/` is readable locally for anyone who wants it.

#### Two things that do not fit the tidy story

- `0x4C` ids **122..167** sit in the player-2 band, yet their mode
  byte is mostly `0xFF`, which routes them to player 1. Not a contradiction -
  `func_08141570` never reads the slot's `player` field - but it means the
  field is advisory for sound effects. A campaign that moves a sound between
  bands has to fix the mode byte too.
- The counts here were 22 and 22 while the walk was wrong ("Where a script
  ends"). The ids it now adds all pass the same test.

#### What was not established

Nothing says what the `0x4C` mode byte *means* beyond which player it picks,
and nothing here decodes `func_08121D80`, the second setter `0x4B` calls
alongside the driver - a `0x4B` operand reaches both, so one of them is
presumably bookkeeping for "what is playing" rather than playback itself.
Fanfares never appear in a `0x4B` operand; they are started from compiled
code, which is where the 7 immediates above come from, so "a victory fanfare
in a scene that follows a win" could not be checked from the script archive
at all. Neither gap affects the mapping.

#### A wrong turn worth recording

The search began looking for an indirection table, on the theory that a 2-byte
`0x4C` id spanning `122..639` beside `0x4B`'s single byte in `11..48` meant two
id spaces behind one translation layer. There is none: the operands differ in
width because they index different parts of the same flat table, and one byte
cannot reach slot 600. Time also went into disassembling `func_08141570`
straight through with capstone, which happily decodes its literal pool -
`0x08141590`, `0x08141598`, `0x081415B8` and `0x081415BC` are all data - as
`strh`/`ssat16`/`cbnz`. The `ldr rN, [pc, #k]` operands have to be resolved by
hand before the function reads as code at all, and `0x0814BB48` appearing in
that pool is the entire answer. It is invisible otherwise.

### What this does not do

No track events, so no MIDI and no rebuilding. For a campaign that only
needs to choose music, the index is the useful half: `assets/audio/index.json`
lists every song with its track count, priority, reverb and voice group, and
`assets/audio/songmap.json` says which slot a script id reaches.

## Other projects in this space

`docs/related-work.md` is the survey: gba-recomp (which we test with),
fftadecomp (which we read for facts and never copy), ffta-recomp (a PC port
that already exists, via static recompilation), FFTAUtils (an abandoned 2014
map editor) and the Data Crystal wiki. It records what each one covers, the
licence position on each, and the two facts the wiki gave back to us - the
terrain permission values, and why its "163 maps" and our 162 are the same
number counted differently.

## Caveat on provenance

`vendor/fftadecomp` has **no LICENSE file** - all rights reserved. We read it for
facts (offsets, struct layouts, stream formats) and write our own code. Do not
copy its C into this project. Asking the author to add a license is an open task.
