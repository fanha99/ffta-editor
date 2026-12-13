# Progress against the goal

The goal, from the first day: **ship a new campaign for Final Fantasy Tactics
Advance** - a different story told with the game's own maps, sprites, text and
music - and get there by building tools, not by hand-patching bytes.

This file is the scoreboard. It is the only file in the repository that is
allowed to say "mostly" or "not yet"; everything in `docs/formats.md` is a
claim with a check behind it. Figures here are reproduced by
`python tools/extract_all.py <rom>` (read side) and `python tools/selftest.py
<rom>` (write side), and the boot results by `python tools/boot_test.py`.

Last updated 2026-12-13.

## What a new campaign needs, and where each piece stands

| # | Capability | State | Where |
|---|---|---|---|
| 1 | Read every map, tileset, palette, terrain grid | **done** | `maps.py`, `terrain.py`, `render_maps.py` |
| 2 | Read every message and re-encode it byte for byte | **done** | `textcodec.py`, `dialogue.py` |
| 3 | Read the cutscene scripts and write them back | **done** | `cutscenes.py`, `scriptasm.py` |
| 4 | Read encounters and unit placement | **done** | `encounters.py` |
| 5 | Change which map an encounter loads | **done, boot-tested** | `build.set_map` |
| 6 | Change who fights in it | **done, boot-tested** | `build.set_units` |
| 7 | Change dialogue, same length | **done, boot-tested** | `dialogue.py apply` |
| 8 | Change a cutscene instruction, same length | **done, boot-tested** | `scriptasm.py apply` |
| 9 | Dialogue **longer** than it shipped | **done, boot-tested** | `dlgarc.py`, `build.rebuild_dialogue` |
| 10 | Cutscenes **longer** than they shipped | **done, boot-tested** | `build.rebuild_two_level` |
| 11 | Author 9 and 10 from the text dumps | **done, boot-tested** | `dialogue.py apply`, `scriptasm.py apply` |
| 12 | Insert instructions in the *middle* of a script | **refused, by design** | `scriptasm.growth_risk` |
| 13a | Add a new **encounter** slot | **done, boot-tested** - 31 pointers repointed, table grows | `build.relocate_table`, `literals.py` |
| 13b | Add a new **map** slot | **blocked again** - fields classified, but the relocation is ignored and the game reads the old table | `mapfields.py`, `make_mod.py` |
| 13c | Make the game *reach* a new slot | **traced, not built** - the whole write path is known; what is missing is a record that names the slot | `encchain.py`, `whowrites.py` |
| 14 | Change sprites and tiles | **partly** - read yes, write only if it re-compresses no larger | `build.set_tiles` |
| 15 | Anything to do with audio | **read side done** - 454 songs, 285 samples as WAV, and script ids are direct song-table indices | `audio.py`, `songmap.py` |

Rows 1-11 are what "a new campaign on the existing assets" actually requires,
and they are done. Rows 13-15 are what a new campaign would *like*.

## What "boot-tested" means here

The images below have been run headlessly through gba-recomp's CLI and
compared frame by frame against the unmodified ROM, each paired with a control
that proves the test had the power to fail. (`make_mod.py` builds eight more -
`map`, `units`, `full`, `wreck`, `moved`, `moved0`, `full0`, `text` - which
were boot-tested earlier for the in-place and relocation mechanisms.)

| Image | What it does | Result |
|---|---|---|
| `null`, `textnull`, `scriptnull` | rebuild with no edits | byte-identical to the source |
| `dlgwreck` | **control**: wipe the dialogue archive in place | **freezes** - portrait drawn, no bubble, same hash twice |
| `dlgmoved` | relocate it and wipe the original | identical to the original at both checkpoints |
| `dlggrow` | and the opening line 63 -> 117 bytes | new three-line bubble on screen |
| `dlgpack` | the same line **compressed**, in a slot that shipped plain | identical frames to `dlggrow` |
| `scriptgrow0` | all 233 script slots 16 bytes longer, original wiped | identical to the original at both checkpoints |
| `scriptgrow` | plus 8 `wait 255` in the opening | the scene lags, as it must |
| `enctabwreck` | **control**: encounter records wiped in place | **dead** - flat frame from 3,720 on, the table is read at boot |
| `enctab` | table moved, 31 pointers repointed, original wiped | identical at 3,720 / 9,000 / 14,000 |
| `enctabgrow` | the same, plus 8 appended records | identical - a longer table is inert |

The pattern every one of these follows: a relocation that is quietly ignored
boots and plays perfectly, so a relocation image is worthless without a wipe
control next to it. `dlgwreck` freezing is what makes `dlgmoved` matching
mean something.

**Not tested on hardware**, and not tested past the ~9,000-frame mark. A
campaign-length playthrough has never been run.

## The authoring cycle, end to end

```
python tools/dialogue.py  dump  <rom> assets/text/dialogue.txt
# edit the text, any length
python tools/dialogue.py  apply <rom> assets/text/dialogue.txt build/mod.gba

python tools/scriptasm.py <rom> dump  -o assets/scripts/cutscenes.txt
# edit the scripts, add instructions at the head or the tail
python tools/scriptasm.py <rom> apply -i assets/scripts/cutscenes.txt \
                                      --rom-out build/mod.gba
```

Both decide for themselves whether the edit fits where it sits or needs the
archive moved. Neither writes to your ROM. `selftest.py` section [7] checks
that this cycle lands on the exact bytes of `dlggrow` and `scriptgrow0`, which
is how the authoring path inherits their boot test rather than needing its
own.

## What is still missing before a campaign can be written

**You can rewrite the game, and the encounter table can now grow. What is
still missing is a way to make the game *look* at a new slot.**

The encounter table moves: all 31 pointers are found by confirming a
PC-relative load reaches them, the table is copied to free space with any
number of extra records appended, and the original is wiped so the test has
power - and it has real power here: wiping the table without relocating it
kills the game outright at boot, a flat one-colour frame, while the relocated
copy plays frame for frame as it shipped at 3,720, 9,000 and 14,000.
Crucially, **nothing in the code bounds either index** - 442 appears nowhere
in the code region in any encodable form, and every accessor is
`u16 index * stride + base` with no compare. So a 443rd encounter record
*exists and is readable*; what nobody has found yet is what writes the
encounter id (a u16 in RAM reached through `func_0800A018`), which is what
would have to name it.

The map archive is a different problem and is still **not** relocated, but it
is no longer a guess. `tools/mapfields.py` puts all 22 words of the 0x58-byte
record in exactly one class each and counts the records behind every verdict:
**13 offsets from the table base, 4 absolute object-VRAM addresses, 1 scalar
word (the four bytes 0x54..0x57), 4 always zero, 0 ambiguous.** A move must
rewrite 16 words - `0x00 0x04 0x08 0x0C 0x10 0x14 0x18 0x20 0x24 0x28 0x2C
0x30 0x34 0x38 0x3C 0x50` - and must not touch `0x1C 0x40 0x44 0x48 0x4C 0x54`.
The two previously unnamed fields turned out to be a `layer_data` offset
(`0x50`, base-relative by code, zero on all 162 shipped records) and a pair of
u8 indices plus a palette index and a pad byte (`0x54`..`0x57`).

`relocate_table('maps')` still refuses, because nobody has *passed it that
tuple and booted the result*. The classification is the input it asks for; the
remaining work is a relocation image with a wipe control next to it, exactly
as `enctabwreck`/`enctab` did for the encounter table.

In rough order of how much they block a campaign:

1. **Nothing names a new encounter yet** (row 13c). The slot can exist and
   the write path is no longer a mystery: the id is the u16 at 0x02002170,
   written from exactly one instruction, 0x08009C0A, and both of the paths
   that reach it read fields +2 and +4 of a 12-byte record in the table at
   0x08563A70. Two questions are left, and they are questions rather than a
   search: what structure carries the `u16 +0xA4` that picks the record, and
   what `func_08036350` does to the progress byte at 0x02001F69. A 443rd
   encounter needs a record pointing at it, and nothing yet writes a record.
2. **The map archive cannot be moved** (row 13b). Its 22 record words are
   classified with 0 ambiguous, and the arithmetic of a move is exact - 1020
   of 1020 rewritten words resolve to the byte they named before. The move
   still does not take. `maptab` relocates the records, repoints all 29
   pointers and wipes the original, and it lands on the *same frame hash as
   the wipe control*: the map is gone, flat green under the portrait and the
   dialogue box. `maptabnowipe`, which relocates and repoints but leaves the
   original intact, is byte-identical to the unmodified ROM. Those two
   together say the game reads the **old** records and the relocation is
   ignored, which is the failure this file has warned about all along.

   What that rules out: a missed pointer is not the explanation in the
   obvious form, because no 4-aligned word anywhere in the 16 MiB holds an
   address inside the table beyond the 29, and all 29 are repointed in the
   image. The address must be reached some other way. It also means the
   relocated copy has never been read, so nothing is known about whether its
   offsets - which have to reach backwards to data left behind, as huge
   unsigned values that only work if the add wraps at 32 bits - would work
   at all. The archive is one self-relative block of records *and* data,
   0x08569104 to about 0x08698330, 1.18 MiB; moving the whole block would
   leave every offset correct without touching one, and is the next thing
   to try.

3. **Insertion in the middle of a script is refused** (row 12). Jump operands
   are distances from their own instruction, and there is no label pass, so
   an insertion silently retargets every jump spanning it. Appending and
   prepending are free; this is the honest gap, not a bug.
4. **Bank 61 is undecoded.** It is reached as a message bank by 20 dialogue
   instructions and is not one - read as a u16 slot table it gives 240 decode
   errors in 400 slots. It is copied verbatim and never rebuilt.
5. **31 of 213 script extents desynchronise** under our instruction walk.
   They round-trip verbatim, so nothing is lost, but they cannot be edited
   instruction by instruction.
6. **Audio can be read but not rebuilt** (row 15). The song table, its voice
   groups and all 285 samples are decoded, and a cutscene's BGM and sound
   ids are plain indices into the 640 slots, so a scene can be pointed at a
   song that already exists. No track events are decoded, so no song can be
   written or lengthened.
7. Smaller holes are listed under "Still undecoded" in `docs/formats.md`.

## The recurring lesson, in one line

Four times now, the thing that was wrong was **our reader, not the ROM**:
`_implied_count` demanding 4-byte alignment the hardware does not; the
"288 bytes of headroom" that was an artifact of reading bank 61 as a message
bank; three readers decoding `0xFFFF` sentinel slots into 11 phantom messages;
and `raw_scripts`/`dlgarc.banks` pinned to the shipped archive end so they
crashed or silently returned nothing on a relocated ROM. Each was exposed by
*moving* something, which is why the relocation work paid for itself twice.

Full accounts are in README.md, "What we got wrong, and how we found out".
