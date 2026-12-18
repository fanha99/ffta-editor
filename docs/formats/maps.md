# Maps

[All formats](../formats.md)

Code: `tools/maps.py`, `tools/terrain.py`, `tools/bglayer.py`;
`tools/mapfields.py <rom>` checks the record layout.

## Map archive

`MapRecord data_08569104[]` at ROM `0x08569104`: **162 records of 0x58 bytes**,
ending `0x0856C8B4`. Offsets are relative to the table base. When the table
moves, adjust `offset` fields; leave `absolute` and `scalar` alone.

| Offset | Field | Class | Contents | Buffer | Set on |
|---|---|---|---|---|---|
| 0x00 | `tiles_offset` | offset | tile graphics, 4bpp 8x8 | 0x8000 | 162 |
| 0x04 | `arrangement_offset` | offset | BG tilemap | 0x2000 | 162 |
| 0x08 | `clipping_offset` | offset | clipping, *not* a second BG layer (name from the editor in `other/`, not confirmed end to end) | 0x2000 | 162 |
| 0x0C | `palette_offset` | offset | BGR555 palettes | 0x800 | 162 |
| 0x10 | `terrain_offset` | offset | 16x16 gameplay terrain grid | 0x400 | 162 |
| 0x14 | `anim0_data` | offset | animation 0: descriptor | | 83 |
| 0x18 | `anim0_graphics` | offset | animation 0: tiles | | 83 |
| 0x1C | `anim0_dest` | **absolute** (VRAM) | always `0x06000020` | | 83 |
| 0x20 | `anim_data[0..3]` | offset | animations 1..4 | | 6, 5, 3, 0 |
| 0x30 | `anim_graphics[0..3]` | offset | | | 6, 5, 3, 0 |
| 0x40 | `anim_dest[0..3]` | **absolute** (VRAM) | `0x06000020`..`0x060003A0` | | 6, 5, 3, 0 |
| 0x50 | `layer_data_offset` | offset, always 0 | `LayerData` block, dead in retail | | 0 |
| 0x54 | `normal` (u8) | scalar | `func_0801DB98` picks this or `alternate`; under 32 | | 162 |
| 0x55 | `alternate` (u8) | scalar | `normal + 16` on 157 maps, 0 on the other 5 | | 157 |
| 0x56 | `palette_index` (u8) | scalar | index into the 158-entry u16 offset tables at `0x08427A04` and `0x0842CC80`; `0xFF` on maps 29, 31, 144..146 | | 157 |
| 0x57 | pad (u8) | | always zero | | 0 |

Read by: `func_0801A518` (tiles, arrangement, clipping, terrain, animation 0),
`func_0801A42C` / `func_0801A320` (palette), `func_08019FC8` (animations 1..4:
adds the base to data and graphics, not to the destination), `func_080200C8` /
`func_08020274` (layer data). The two tables `palette_index` indexes each begin
with u16 `0x013C` (offset of the second entry).

Maps can share tiles and differ only in palette (maps 6..9 use `0x08582270`);
this is how terrain varies by time of day.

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

Flags take the values `0, 1, 2, 3, 4, 8, 9`. Per the Data Crystal wiki (not
checked by us): 0 walkable, 1 impassable, 2 water. The rest are unknown.

## BG tilemap

Buffer `0x020091A0`, 0x4000 bytes: two 64x64 layers of u16 entries at `0x0000`
and `0x2000`. Entry: bits 0-9 tile, 10 hflip, 11 vflip, 12-15 palette.

Only field +0x04 feeds this buffer (`func_0801F1A8` -> `func_0801ED24`).
Field +0x08 goes to `0x0200D1A0` (`func_0801EFB0`) in its own scatter format;
do not composite it into the BG map.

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

**Tile base:** type `0x22` tile resources (80 maps) load at a non-zero VRAM
offset. Subtract `dest / 32` from each tile index, where `dest` is the low 16
bits of the outer size. Type `0x20` maps (82) have base 0.

## Drawing order

**Layer 1 is the ground, layer 0 the props**, so layer 1 is drawn first. Colour
index 0 is transparent in every palette on both layers.

## Animation tiles

Raw tiles are DMA'd from the animation graphics to `anim0_dest` (`func_0801A518`
case 5), so they are BG tiles `1 .. size/32`, below the tileset base.

With animation 0 loaded, 237,420 of 237,940 non-zero BG entries resolve, and 95
of 162 maps render with nothing missing. Why the other 520 do not is unknown.
No palette index is out of range.
