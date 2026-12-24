# Maps

[All formats](../formats.md)

Code: `ffta/field/maps.py`, `ffta/field/terrain.py`, `ffta/field/bglayer.py`; writing:
[`ffta/field/mapdata.py`](writing.md#a-new-map-slot-with-its-own-data);
`ffta/field/mapfields.py <rom>` checks the record layout.

## Map archive

`MapRecord data_08569104[]` at ROM `0x08569104`: **162 records of 0x58 bytes**,
ending `0x0856C8B4`. Offsets are relative to the table base. When the table
moves, adjust `offset` fields; leave `absolute` and `scalar` alone.

| Offset | Field | Class | Contents | Buffer | Set on |
|---|---|---|---|---|---|
| 0x00 | `tiles_offset` | offset | tile graphics, 4bpp 8x8 | 0x8000 | 162 |
| 0x04 | `arrangement_offset` | offset | BG tilemap | 0x2000 | 162 |
| 0x08 | `clipping_offset` | offset | clipping: which terrain tile each BG cell belongs to | 0x2000 | 162 |
| 0x0C | `palette_offset` | offset | BGR555 palettes | 0x800 | 162 |
| 0x10 | `terrain_offset` | offset | 16x16 gameplay terrain grid | 0x400 | 162 |
| 0x14 | `anim0_data` | offset | animation 0: descriptor | | 83 |
| 0x18 | `anim0_graphics` | offset | animation 0: tiles | | 83 |
| 0x1C | `anim0_dest` | **absolute** (VRAM) | always `0x06000020` | | 83 |
| 0x20 | `anim_data[0..3]` | offset | animations 1..4 | | 6, 5, 3, 0 |
| 0x30 | `anim_graphics[0..3]` | offset | | | 6, 5, 3, 0 |
| 0x40 | `anim_dest[0..3]` | **absolute** (VRAM) | `0x06000020`..`0x060003A0` | | 6, 5, 3, 0 |
| 0x50 | `layer_data_offset` | offset, always 0 | `LayerData` block, dead in retail | | 0 |
| 0x54 | `normal` (u8) | scalar | sky gradient by day, 0..24 | | 162 |
| 0x55 | `alternate` (u8) | scalar | sky gradient by night: `normal + 16` on 157 maps, 0 on the other 5 | | 157 |
| 0x56 | `palette_index` (u8) | scalar | index into the 158-entry u16 offset tables at `0x08427A04` and `0x0842CC80`; `0xFF` on maps 29, 31, 144..146 | | 157 |
| 0x57 | pad (u8) | | always zero | | 0 |

Read by: `func_0801A518` (tiles, arrangement, clipping, terrain, animation 0),
`func_0801A42C` / `func_0801A320` (palette), `func_08019FC8` (animations 1..4:
adds the base to data and graphics, not to the destination), `func_080200C8` /
`func_08020274` (layer data). The two tables `palette_index` indexes each begin
with u16 `0x013C` (offset of the second entry).

Maps can share tiles and differ only in palette (maps 6..9 use `0x08582270`);
this is how terrain varies by time of day.

### Sky gradient

`normal` / `alternate` index the u16 offset table at `0x08425104` (32 entries;
`func_0801D980`, picked by `func_0801DB98` on the day/night flag). An entry is
`{ u16 160; u16 160; u16 0; u16 colour[160] }`: one BGR555 colour per screen
line, fed to palette colour 0 (`0x0801DB3C`). Booted: other numbers written
into map 1's record change the sky of the first scene (both bytes were set alike, so which
of the two is day is from the code only).

The data of both lies before the font: the skies at `08425144..08427A04` (326
bytes each), then the map palettes, the two tables at `08427A04..08431A59`. Text
does not use this area: a glyph is at `08433330 + 128 x index`.

### Animation descriptor

```
u16 bytes_per_frame     multiple of 32 (whole 4bpp tiles)
u16 frame_count         4, 8 or 12
frame_count x { u16 duration; u16 tile_offset }
```

The graphics blob starts at `data + 4 + 4 * frame_count` of the **last**
descriptor pointing at it: maps 4, 5, 62, 63 and 67 pack several descriptors in
front of one shared blob. Frame tile offsets need not ascend, but all are
congruent to the first modulo `bytes_per_frame / 32`. `func_08020DA0` takes +0
as the object identifier and `+6 << 5` as the graphics extent.

## Terrain grid

Field +0x10. The first byte of the stream selects the format (`func_0801F438`):

| Byte | Meaning |
|---|---|
| `0x10` | BIOS LZ77 straight into the grid |
| `0x01` | u24 record id at +1: use that record's stream; `0xFFFFFF` clears the grid |
| `0x11` | same indirection, then BIOS LZ77 from +4 into scratch `0x02003CB0` |
| other | 512 bytes of raw grid at +4 |

The scratch buffer is scattered into the grid (`func_0801F098`):
`repeat { u16 offset; u16 count; count/2 x u16 }` until the next offset is 0.

The grid is at `0x02007CB0`: **16 x 16 cells** of `{ u8 height; u8 flags }`.
Heights are 1..31.

Flags are bits (shipped values `0, 1, 2, 3, 4, 8, 9`):

| Bit | Cells | Meaning | Read by |
|---|---|---|---|
| 1 | 1,633 | no standing; movement types 2 and 3 may cross | `08097504`, `08097814`, `0812E3E8` |
| 2 | 910 | water: terrain modes 2..4 only, mode 2 sinks one level | `08097814`, `0801CC38`, `0809801C` |
| 4 | 216, maps 130 and 151..154 | only terrain mode 4 may stand | `08097814` |
| 8 | 1,045 | out of play: no unit, no cursor | `08097814`, `08024B40` area |

Movement types and modes: [game data](game-data.md#movement). `0812E3E8` tests
movement *type* 4 for bit 4, which no job or item gives.

## BG tilemap

Buffer `0x020091A0`, 0x4000 bytes: two 64x64 layers of u16 entries at `0x0000`
and `0x2000`. Entry: bits 0-9 tile, 10 hflip, 11 vflip, 12-15 palette.

Only field +0x04 feeds this buffer (`func_0801F1A8` -> `func_0801ED24`).
Field +0x08 is [clipping data](#clipping-data); do not composite it.

The stream's first byte dispatches as for terrain. The LZ77 output is:

```
u32 header
    bit31: u16 lookup table at resource + (header & 0x0FFFFFFF)
    bit30: stream indices are u16, not u8
at resource+4, until the next offset is 0:
    { u16 offset; u8 count; count x index }
```

Each index gives **two adjacent BG entries**: if table entry `v` has bit 15 set,
`v` and the next entry, both masked with `0x7fff`; otherwise `v` and `v + 1`.
With bit31 clear there is no table:
`{ u16 offset; u16 byte_count; byte_count/4 x u32 }`.

**Entry 0** of a layer shows nothing, also in maps 63 and 67, whose own tile 0
is not blank (63 seen in mGBA); no layer names tile 0 otherwise.

**Tile base:** type `0x22` tile resources (80 maps) load at a non-zero VRAM
offset. Subtract `dest / 32` from each tile index, where `dest` is the low 16
bits of the outer size. Type `0x20` maps (82) have base 0.

## Clipping data

Field +0x08, loaded to `0x0200D1A0` (`func_0801F2EC`, `bglayer.clip_buffer`).
The first byte dispatches as for terrain; the stream has no header:

```
{ u16 offset; u16 byte_count; u16 value[byte_count / 2] } until the next offset is 0
```

Two planes of 0x1000 bytes, 32 u16 a row: one u16 per pair of BG tiles.
Value 0 is nothing; otherwise bits 0-4 terrain x, 5-9 height, 10-14 terrain y
of the tile that picture belongs to. The sprite code reads plane 0 to decide
what hides a unit (`0x0801D7A8`, `0x0801E742`): a cell under the sprite hides it
when the cell's height is above the unit's and its tile is level with the unit's
or in front of it (booted, `tests/picture_test.py --boot`). One height unit is
8 pixels. 112,734 of 119,842 values name
a tile at its own terrain height.

### On screen in a scene

The screen's corner is at the camera position on the map picture. A unit of
tile (x, y) and height h is at (256 + 16(x-y), 248 + 8(x+y) - 8(h-2)); its
frame's pieces, moved by the frame record's offsets, are placed from there. A
piece is drawn behind layer 0 where a clipping cell under it hides it, else in
front of both layers. `camera_on` puts the unit at (120, 100) on screen.

## Drawing order

**Layer 1 is the ground, layer 0 the props**, so layer 1 is drawn first. Colour
index 0 is transparent in every palette on both layers.

## Animation tiles

Raw tiles are DMA'd from the animation graphics to `anim0_dest` (`func_0801A518`
case 5), so they are BG tiles `1 .. size/32`, below the tileset base.

With animation 0 loaded, 237,420 of 237,940 non-zero BG entries resolve, and 95
of 162 maps render with nothing missing. Why the other 520 do not is unknown.
No palette index is out of range.
