# FFTA ROM formats - what we have decoded

Baseline ROM (every offset below is meaningless against any other revision):

| | |
|---|---|
| File | `Final Fantasy Tactics Advance (USA).gba` (path is yours to supply) |
| Title / code | `FFTA_USVER.` / `AFXE`, version 0, 16 MiB |
| SHA-1 | `4ac05441f4de70a4ec3dd932116346c61b8783d9` |
| SHA-256 | `43fc8204c6dceee58828aebc7af0c72eb807e99f35ad641c8bb0a4fa8b6edc19` |

Derived by reading `vendor/fftadecomp`'s matched C for facts and verifying every
claim by decoding the real ROM. Implementations in `ffta/` are our own.

## Topics

| File | Contents |
|---|---|
| [Maps](formats/maps.md) | Map archive, terrain grid, BG tilemap, animation tiles |
| [Compression and containers](formats/compression.md) | Codecs, archive containers, the asset routines |
| [Text and font](formats/text.md) | Messages, dialogue, glyph banks, the font |
| [Script engine](formats/scripts.md) | Cutscene scripts, the 114 opcodes, dialogue |
| [Battles](formats/battles.md) | Unit placement, map choice, battle records |
| [Game data](formats/game-data.md) | Jobs, abilities, items, missions, units, laws, world map, flags |
| [Battle engine](formats/battle-engine.md) | Status bits and durations, turn order, enemy AI, spell animations |
| [Graphics](formats/graphics.md) | Portraits, unit sprites, item icons, menu and title screens |
| [Save file](formats/save.md) | Save layout and contents |
| [Audio](formats/audio.md) | MP2K songs, voice groups, script audio ids |
| [Writing back and testing](formats/writing.md) | Rebuilding the ROM, growth, boot tests |

## Still undecoded

Gameplay data:

- encounter records: the use of +0x23 (no effect as a turn limit); the menu
  option that entry +7 disables; offer +0x14 and +0x1A
- mission record +0x02 bits 6..11
- the `LayerData` block of `MapRecord+0x50`: zero on all 162 records, so no
  shipped data uses it (`func_080200C8` and `func_08020274` read three offsets, a
  flag, an index array and signed `(x, y)` scroll positions)

Graphics:

- 520 of 237,940 BG entries (0.219%) do not resolve to a tile in the map's own
  tileset; 95 of 162 maps are completely clean
- frame record bytes +0x10 and +0x13 of a unit sprite; the weapon palette
  (item +0x0D); what sprite sets 185 and 187 are for

Text and script:

- script opcodes `0x1D`, `0x30` ([scripts](formats/scripts.md))

Where each table and archive lies, with diagrams of what points at what:
[rom-map.md](rom-map.md) (in Vietnamese).

ROM areas (`python research/rom_map.py`: 59.6% accounted, 36.1% padding, 4.4%
unknown):

- the largest unaccounted stretches: `089F830E..08A1926C`,
  `08985078..089951A0`, `0841C620..08422C04` ([list](rom-map.md))
- 30 'A7' archives and FFTA streams (84 KB, between `08397218` and `08424F4C`)
  are reached by a pointer; what uses them is not known

Audio:

- why 186 song slots are empty, in nine runs (`50..99`, `169..199`, `512..599`
  and six shorter)

## Other projects in this space

[related-work.md](related-work.md) indexes the other projects by topic, with
their licences and what each is good for.

## Caveat on provenance

`vendor/fftadecomp` has **no LICENSE file** - all rights reserved. We read it for
facts (offsets, struct layouts, stream formats) and write our own code. Do not
copy its C into this project. Asking the author to add a license is an open task.
