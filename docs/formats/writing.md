# Writing back and testing

[All formats](../formats.md)

## Writing it back

`ffta/core/build.py` edits a copy of the ROM in memory and returns a patch; it never
writes to your ROM file.

### Three structures, three strategies

| Structure | Pointers to it | Strategy |
|---|---|---|
| encounter table `0x0854CD54` | **31**: 27 to the base, 2 to record 1, 2 to record 29 | edit in place, or move all 31 to add records |
| map archive `0x08569104` | 29, all to the base | fixed stride; to move it, rewrite the offset fields ([maps](maps.md)) |
| cutscene archive `0x089A5D54` | 1 (`0x081223C0`) | rebuild, relocate, repoint |
| story dialogue `0x089C1484` | 1 (`0x08009A88`) | rebuild, relocate, repoint |
| story config `0x084E8FD4` | 1 (`0x080094B8`) | relocatable in principle, never run, so it may only shrink or keep its size |
| event directory `0x08A19970` | 1 (`0x08009A20`) | rebuild, relocate, repoint |

`ffta/core/literals.py` counts the pointers. All relocations above except story
config have been boot-tested.

### Making a fixed-stride table longer

- Nothing bounds-checks an encounter or map index.
- Encounter record pointers (+0x04, +0x10, +0x1C) are absolute, so records need
  no rewriting when the table moves.
- **Encounter slot 0 is not a dummy:** it is coordinate data that encounters
  440..442 point into. Copy it to the new base and leave the original in place.
- The map table has 162 records (0..161); tile data follows immediately.

### Where it is safe to make a script longer

Anywhere, when jumps are labels (["Jumps and labels"](scripts.md#jumps-and-labels)).
With numeric jumps (old dumps), appending and prepending are safe but inserting
in the middle breaks jumps that span it; `scriptasm.growth_risk()` refuses that
unless `force`.

### Authoring: the dump-and-apply cycle

`dialogue.py apply` and `scriptasm.py apply` choose by themselves:

| | in place | relocated |
|---|---|---|
| dialogue | every edit keeps its length and is uncompressed | otherwise; then all story edits go through the rebuild |
| scripts | no extent changed size | any extent did |

`--no-relocate` forces in place. Format 1 text is refused.

9 of the 63 dialogue bank slots share one block, and slots 0 and 60 another.
`dlgarc.rebuild()` raises on edits that name two slots of one group.

### Free space

5,924,516 bytes of `0xFF` at `0x08A3991C`, ending before code at `0x08FE068C`.
`arena_clear()` refuses to build if the arena is not all `0xFF` in the source.

### Unit lists and an invariant worth preserving

Encounter record +0x04 points at the unit list, count at +0x00. In the original
ROM the lists are packed in record order (gap = `count * 0x30`). Whether the game
depends on this is unknown, so `set_units()` + `commit_units()` rewrite all 442
lists contiguously.

### The compressor

`ffta_lzss.compress()` round-trips all 162 tile resources, within 0.1% of the
original size. `set_tiles()` refuses a stream that grew.

### Patches

`ffta/core/patch.py` writes and verifies IPS and BPS. Prefer BPS: it has checksums;
IPS also cannot address past 16 MiB or truncate.

## A new map slot with its own data

`ffta/field/mapdata.py` exports a shipped map to editable files and imports a
directory as map id 163 onwards.

```sh
python -m ffta.field.mapdata export "rom.gba" 1 mymap
python -m ffta.field.mapdata import "rom.gba" out.gba mymap --encounter 30
```

| File | Holds |
|---|---|
| `tiles.png` | 8x8 tiles, 16 a row; the pixel value is the colour within a bank (the PNG shows bank 0) |
| `palette.txt` | BGR555, one 16-colour bank a line |
| `layer0.tsv`, `layer1.tsv` | 64x64 BG entries in hex: props, ground |
| `clip0.tsv`, `clip1.tsv` | 64 rows of 32 clipping values |
| `terrain.tsv` | 16x16 `height/flags` |
| `animK.png`, `animK.tsv` | animation K (0..4): its tiles; `dest bytes_per_frame`, then `duration first_tile` per frame |
| `map.json` | template map id, tile base, tile count, whether to keep the animations |

The data goes to free space and the table moves once (`add_maps`, one call per
build). Encodings written, all forms the game ships:

| Resource | Form |
|---|---|
| tiles | type 0x20, or 0x22 when there is a tile base; FFTA LZSS |
| palette | BIOS LZ77 |
| arrangement | `01 FFFFFF`, tile-pair table, u16 indices |
| clipping, terrain | `11 FFFFFF` + BIOS LZ77 records |

Limits: tile base + tiles <= 1024; layer entries use palette banks 0..7 (shipped
maps have 2..8); `palette_index` is the template's, the sky gradients are
`"sky": [day, night]` of `map.json` (0..31) or else the template's, and so are
the animations when the directory has no `anim` files. A layer entry counts from the start of tile VRAM, so it includes the
tile base.

Booted: encounter 30 on a new slot plays frame for frame as shipped with a
re-encoded copy, and each of the five resources edited shows on screen
(`tests/mapdata_test.py --boot`). A new mission's battle on a new slot is won
(`tests/campaign_test.py --boot`).

### A map in Tiled

How to edit one without the import refusing it (Vietnamese):
[tiled.md](../tiled.md).

`ffta/field/tmx.py export MAPDIR TILEDDIR` writes `map.tmx` and `tileset.png`
(1024 tile numbers in each of 8 palettes); `import TILEDDIR/map.tmx MAPDIR`
writes the layers `ground` (BG layer 1) and `props` (layer 0) back, and new
tiles and palettes. A missing MAPDIR starts as a copy of the exported folder;
importing over an existing added map changes it.

- Untouched, all 162 maps come back byte for byte; Tiled 1.12 draws map 1 and a
  file it saved imports the same.
- Animations are not in the Tiled map.
- `terrain` is an object layer, off until wanted: a diamond per cell where the
  picture shows it, named `height` or `height/flags`. Only names changed since
  `export` are read back. Clipping keeps the heights it names.
- Clipping is two object layers, `hide_ground` (plane 1) and `hide_props`
  (plane 0), switched off in Tiled until wanted. A rectangle is named
  `x,y,height`; each 16x8 cell whose middle it holds takes that word, the last
  rectangle winning. Its `home` property is where `export` put it: moved by
  whole tiles with the name untouched, it names the tile it lands on, at the
  same height. A file without these layers leaves the folder's clipping.
- Tiles of other tilesets (another map's export, own 8x8 art) are converted by
  pixel. New palettes are added up to 8; a tile no palette holds takes the
  nearest colours, and `import` counts them. Pasted animated tiles stand still.
- New tiles skip numbers that animations use or that a cell names without there
  being a tile (shipped maps have such cells, drawn as nothing).

Not booted: what it writes is a map folder as above.

### An empty map from a tile set

`ffta/field/tilesets.py`: the map table holds 50 different tile resources, each
with one or more palettes. A new empty map copies the tiles, palette,
animations and sky of a map of the set; the layers are blank, to be drawn in
Tiled. An added picture (8x8 tiles, at most 256x248) becomes a map's tiles in
place, tile number `32 + row * 32 + column`; the map folder keeps it as
`sheet.png`, which `tmx.py export` adds as a second tileset. The window keeps
added pictures in `tilesets/tNN.png`, id 50 + NN.

### A map from pictures

`ffta/field/picmap.py <rom> GROUND.png DIR X0 Y0 X1 Y1 [--heights FILE] [--prop
THING.png X Y H]...` writes a map directory from 512x512 pictures. The ground
goes on layer 1; each thing goes on layer 0, marked in clipping plane 0 as
standing H height units tall on tile (X, Y), so it hides lower units there and
behind. Tile (x, y) at height h is the 32x16 diamond centred on pixel
`(256 + 16*(x-y), 244 + 8*(x+y) - 8*(h-2))`. Limits: 1023 different tiles and
8 palettes of 15 colours over all pictures; hiding is by 16x8 cells.
Nothing draws the sides of a raised tile: they are part of the pictures, and a
raised tile hides a unit behind it only if it is also a `--prop`.

Every tile gets terrain flags 0; water, no-standing and out-of-play bits are set
in the written `terrain.tsv` ([terrain grid](maps.md#terrain-grid)).

Booted (`tests/picture_test.py --boot`): in a scene, and in a battle. There the
cursor takes each tile's height, the move range leaves out a wall too high to
jump and a hole (height 0), a unit walks up stairs, a closed tile is not
entered and the battle is won. Water on such a map is not booted.

## A test image that opens on new content

`demo/make.py <rom> OUT.gba`: New Game goes to a drawn map where two new
characters talk, then stay there. It replaces the opening script (event 1),
special units 86 and 87, portraits 86 and 102, sprite sets 112 and 117.

## One build of every edit

`ffta/campaign.py rom campaign.json out` runs every write tool on one
`RomBuilder` (keys: [tools](../tools.md#building-a-campaign)). Order: sprites, stats,
laws, world map, AI, spells, battles, dialogue, scripts, portraits, screens, maps, encounter maps, new
battles: in-place edits come before the steps that move a table, so the moved
table carries them.

- A TSV step writes only the values that differ from the source ROM, so a full
  unedited dump does not undo another step.
- The build is refused when two steps change the same byte below the arena
  (`laws` and `battles` both write an encounter's judge).
- Each step may run once: the archives it rebuilds are read from the source.

## Running it

```sh
python -m research.make_mod  "rom.gba" OUTDIR            # emit the variants
python tests/boot_test.py "rom.gba" OUTDIR --demo --sav "rom.sav"
python tests/selftest.py                              # edit, patch, re-read
```

Boot tests use gba-recomp's `recomp frames` (frame hash, CPU mode);
`ffta/core/ppm2png.py` converts the frame. A crash shows CPU mode `Und` and a
one-colour frame.

- `--demo --sav` is needed: the attract loop never reads the cutscene archive.
- Every boot test needs a control that wipes the original data and must fail.
- Passing our own readers does not prove the game accepts an image: reader and
  writer can share a mistake.

Not yet shown: the edited script in the `make_mod.py` ladder is not reached by
the demo input. (Script edits were seen on screen separately, with a `wait`
change.)
