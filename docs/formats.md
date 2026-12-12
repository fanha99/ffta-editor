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



| Offset | Field | Contents |

|---|---|---|

| 0x00 | `tiles_offset` | tile graphics, 4bpp 8x8 |

| 0x04 | `unknown_04` | BG tilemap layer |

| 0x08 | `unknown_08` | BG tilemap layer |

| 0x0C | `palette_offset` | BGR555 palettes |

| 0x10 | `unknown_10` | **16x16 gameplay terrain grid** |

| 0x14 | `animation_offset` | tile animation |

| 0x18 | `animation_source` | |

| 0x1C | `animation_parameters` | |

| 0x20 | `first[4]` | up to 4 map objects |

| 0x30 | `second[4]` | |

| 0x40 | `parameters[4]` | |

| 0x50 | 8 bytes | |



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

**3,423 distinct story messages** (plus 1,471 unused table slots that repeat an
earlier offset), of which 1,997 render with no unknown codes. The rest still
carry control bytes we have not identified. From bank 1, the opening snowball
fight:

```
Aww, man! \nWhy do I get stuck\non the weak team?@p@c...
Hey, @r.\nWhere's your little\nbear today?@a@c
```

## Encounters and unit placement

**441 encounter records of 0x28 bytes at ROM `0x0854CD8C`.** fftadecomp calls
this `g_table_0854CD54` and types it `ScriptRecord`; records only line up with
a pointer at +0x1C when read from `0x0854CD8C`, so either that symbol is 0x38
early or the table carries a header.

| Offset | Field |
|---|---|
| +0x00 | u32 pointer to a list of `(u8 x, u8 y)` coordinates, or 0 |
| +0x0C | u32 pointer to a second coordinate list, or 0 |
| +0x18 | u16 unit count |
| +0x1A | u16, 1..162, purpose unproven |
| +0x1C | u32 pointer to `count` unit records |

The unit count is not a guess: the gap between consecutive unit pointers is
exactly `count * 0x30` at every record we checked (0x1B0 for 9 units, 0x60 for
2, 0x180 for 8, 0x120 for 6).

### Unit record, 0x30 bytes

| Offset | Field |
|---|---|
| +0x01 | job / unit id |
| +0x03 | level, 0..99 |
| +0x05, +0x06 | x, y |
| +0x07 | facing, 0..3 |
| +0x0A, +0x0C, +0x0E, +0x10, +0x12 | five equipment slots, each with a 0/1 present flag at +1 |
| +0x14..+0x25 | 18 bytes of ability bitmask |

**2,842 unit placements across 441 encounters.** The job id is confirmed, not
inferred: it indexes `assets/text/units.json` directly and every one of the
2,842 lands in range, yielding real FFTA names - Blue Mage, White Mage,
Assassin, Illusionist, Alchemist, Tonberry, Coeurl, New Kid. Encounter 0 is a
test battle: nine level-1 units in a 4x4 block, five facing 0 and four facing
2, which is also what confirms +0x05/+0x06 as coordinates and +0x07 as facing.

### What is not established

`+0x1A` spans 1..162, exactly the number of battle maps, which is tempting.
It does not hold up: checking each encounter's spawn coordinates against map
`+0x1A - 1` puts 89.5% of them on occupied terrain, against a chance baseline
of 85.9% averaged over all maps - a lift of only 3.6 points, because maps fill
about 60% of the grid and spawns cluster centrally. Every encounter also has
*some* map that fits all of its spawns, so that test cannot discriminate.
**The encounter-to-map link is still open.** Finding it needs the code that
consumes this table, not statistics.

Mission *names* (512 of them) also do not align one-to-one with these 441
records; the two index spaces are linked by something we have not found.

## How a battle picks its map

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

This does raise the standing of encounter field `+0x1A`: it spans 1..162,
which is exactly the 1-based convention `func_0801A100` expects. That is
corroboration, not proof, and it stays unproven here.

Slot 7 is read in exactly one place and written in none that fftadecomp has
recovered - but it is only 94.79% matched, so the writer may simply be missing.

## The script VM

The likely writer is script bytecode. `func_0800A154` is a small interpreter:

```c
opcode = script[position]
if (opcode == 0) stop
entry = table[opcode]          // {u16 length, u32 handler}
handler(context, instruction)
position += entry.length
```

The opcode table is at **`0x0836D5A4`**: 17 entries of `{u16 length, u32
handler}`, lengths 1/3/4/5. Opcode `0x02` sets a flag bit, opcode `0x03`
sets a state byte - `0x03` with slot 7 is precisely how a map would be chosen.
`tools/script_vm.py` dumps the table and disassembles a script.

Its context is `{u8 bank; u8 index; s16 position; const u8 *script;}`, resolved
by `func_0800A10C` from a two-level self-relative archive at **`0x08A1A908`**:

```c
bank   = base + base_u16[bank];
script = bank + bank_u16[index];
```

### Where this stops

The bank header is clean - first offset 16, so 8 banks. Inside a bank it is
not: the first u16 is *not* the smallest offset, so the implied-count trick
that worked on every other table here fails. Both rules tried produce
nonsense - 1,546 scripts inside 3.6 KB, 2.3 bytes each, and only 52.5% ending
on opcode 0 - and no script writes slot 7 under either. The per-bank table
length is unsolved, and until it is, the encounter-to-map link stays open.

The archive is also only ~3.6 KB, far too small to hold FFTA's scenarios, so
this is probably a minor script set and the cutscene engine is elsewhere.

## Still undecoded



- the flags byte above

- `unknown_04` / `unknown_08` BG tilemap layers - the streams decode (162/162 via

  the same dispatch) but the entry format is not yet parsed, so rendered tiles

  still use palette 0 and have correct shapes with wrong colours

- unit/encounter placement, the event script tables `g_table_08563A70`

  (`ScriptEntry`, 12 B) and `g_table_0854CD54` (`ScriptRecord`, 0x28 B)

- text encoding / character map

- audio: engine is MP2K/M4A, not yet extracted



## Caveat on provenance



`vendor/fftadecomp` has **no LICENSE file** - all rights reserved. We read it for

facts (offsets, struct layouts, stream formats) and write our own code. Do not

copy its C into this project. Asking the author to add a license is an open task.

