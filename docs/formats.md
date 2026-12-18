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

## Topics

| File | Contents |
|---|---|
| [Maps](formats/maps.md) | Map archive, terrain grid, BG tilemap, animation tiles |
| [Compression and containers](formats/compression.md) | Codecs, archive containers, the asset routines |
| [Text and font](formats/text.md) | Messages, dialogue, glyph banks, the font |
| [Script engine](formats/scripts.md) | Cutscene scripts, the 114 opcodes, dialogue |
| [Battles](formats/battles.md) | Unit placement, map choice, battle records |
| [Game data](formats/game-data.md) | Jobs, abilities, items, missions, units, laws, world map, flags |
| [Graphics](formats/graphics.md) | Portraits, unit sprites, item icons, menu and title screens |
| [Save file](formats/save.md) | Save layout and contents |
| [Audio](formats/audio.md) | MP2K songs, voice groups, script audio ids |
| [Writing back and testing](formats/writing.md) | Rebuilding the ROM, growth, boot tests |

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

(The BGM/sound-id question that used to sit here is answered under
["Script audio ids are song-table indices"](formats/audio.md#script-audio-ids-are-song-table-indices).)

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
