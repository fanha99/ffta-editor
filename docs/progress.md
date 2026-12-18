# Progress against the goal

The goal, from the first day: **ship a new campaign for Final Fantasy Tactics
Advance** - a different story told with the game's own maps, sprites, text and
music - and get there by building tools, not by hand-patching bytes.

This file is the scoreboard. It is the only file in the repository that is
allowed to say "mostly" or "not yet"; everything in `docs/formats.md` is a
claim with a check behind it. Figures here are reproduced by
`python tools/extract_all.py <rom>` (read side) and `python tests/selftest.py
<rom>` (write side), and the boot results by `python tests/boot_test.py`.

Tests are run by `python tests/test.py all [--boot]` (the `ffta-test` skill).

Last updated 2026-12-18.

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
| 12 | Insert instructions in the *middle* of a script | **refused** - a way round is known (jump out to the tail and back), not built | `scriptasm.growth_risk` |
| 13a | Add a new **encounter** slot | **done, boot-tested** - 31 pointers repointed, table grows | `build.relocate_table`, `literals.py` |
| 13b | Add a new **map** slot | **done, boot-tested** - 29 pointers repointed, table grows; only the opening's map was exercised at run time | `mapfields.py`, `make_mod.py` |
| 13c | Make the game *reach* a new slot | **done, boot-tested** - the opening plays encounter 443 on map id 163 | `build.select_encounter`, `make_mod.py` |
| 14 | Change sprites and tiles | **partly** - read yes, write only if it re-compresses no larger | `build.set_tiles` |
| 15 | Anything to do with audio | **read side done** - 454 songs, 285 samples as WAV, and script ids are direct song-table indices | `audio.py`, `songmap.py` |

| 16 | Read and write jobs | **written from a spreadsheet**, round trip checked - race, stats, growth, resistances, equipment, ability range | `jobs.py`, `stats.py` |
| 17 | Read and write abilities / skills / magic | **written from a spreadsheet**, round trip checked - 347 abilities, 209 effects. A new spell from existing effect routines is data; a new effect needs code | `abilities.py`, `stats.py` |
| 18 | Read and write items and weapons | **written from a spreadsheet**, round trip checked - 376 items, 252 of them weapons | `items.py`, `stats.py` |
| 19 | Named opcodes in script dumps | **not started** - 89 opcodes still print as `op_XX` | `scriptasm.py` |
| 20 | Edit laws, the law calendar and which judge a battle gets | **done, boot-tested** (law calendar) | `laws.py dump/apply` |
| 21 | Edit world map tables: facilities, clans, towns, paths, treasure | **done**; facilities and clans boot-tested | `worldmap.py dump/apply` |
| 22 | Edit which battle happens: entries, offers, encounter records | **written**, round trip checked; in-game proof is weak | `battles.py dump/apply` |
| 23 | Edit world map, title, menu and ending pictures | **done, boot-tested** (title, world map) | `screens_export.py`, `screens_import.py` |
| 24 | Item icons as images | **read**, matched on screen | `icons.py` |
| 25 | Which story flags and variables are used | **read**; flag storage boot-tested | `flags.py` |

Rows 1-11 are what "a new campaign on the existing assets" actually requires,
and they are done. Rows 13-19 are what a new campaign would *like*.

Of rows 16-18, a job's move and a weapon's attack edited through `stats.py`
have been **seen in the game** (unit status screen; `docs/formats.md`, "Save
file"). Abilities and missions edits have not.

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
| `maptabwreck` | **control**: all 162 map records wiped in place | **dead** - runs off into unmapped memory by 3,720 |
| `maptab` | records moved, 29 pointers repointed, original wiped | identical at 3,720 / 9,000 |
| `maptabgrow` | the same, plus 4 appended records | identical at 3,720 / 9,000 |
| `slotref` | encounter 30, the opening's, sent to map id 6 where it sits | the snowball fight is held in a bedroom |
| `slotnew` | the same content as **encounter 443** on **map id 163**, both new | identical to `slotref` at 3,720 / 9,000 |
| `slotnoenc`, `slotnomap` | **controls**: wipe the new encounter / map record | **dead** by 3,720 |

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

python tools/stats.py <rom> dump  assets/stats
# edit jobs.tsv, abilities.tsv, items.tsv in a spreadsheet
python tools/stats.py <rom> apply assets/stats build/mod.gba
```

Both decide for themselves whether the edit fits where it sits or needs the
archive moved. Neither writes to your ROM. `selftest.py` section [7] checks
that this cycle lands on the exact bytes of `dlggrow` and `scriptgrow0`, which
is how the authoring path inherits their boot test rather than needing its
own.

## What is still missing before a campaign can be written

**You can rewrite the game, add an encounter and a map, and have a script
play them.**

The encounter table moves: all 31 pointers are found by confirming a
PC-relative load reaches them, the table is copied to free space with any
number of extra records appended, and the original is wiped so the test has
power. Nothing in the code bounds the index, and the `slot*` images show a
443rd record being named by the opening script and played.

The map table moves too. `tools/mapfields.py` puts all 22 words of the
0x58-byte record in exactly one class each: **13 offsets from the table base,
4 absolute object-VRAM addresses, 1 scalar word, 4 always zero, 0
ambiguous.** A move rewrites 16 words (`0x00 0x04 0x08 0x0C 0x10 0x14 0x18
0x20 0x24 0x28 0x2C 0x30 0x34 0x38 0x3C 0x50`); the data stays where it is and
the rewritten offsets reach back to it through the 32-bit wrap. Checked over
all 162 records: 1004 offsets resolve to the byte they named before, 0 wrong,
and no other word changed.

It was briefly written up here as "the relocation is ignored". That was wrong,
and the fault was in the test. The table was declared **163** records long; it
is 162, and the "163rd" is the first 88 bytes of tile graphics. The wipe
control started at record 1, so it destroyed those graphics and spared record
0, the one the opening loads. The control and the relocated image broke in the
same way for a reason unrelated to the records. **A control has to be checked
for what it actually destroys**, not only for failing.

Map ids are one-based and records are not: `func_0801A100` turns id 0 into
0xFF ("no map") and otherwise stores `id - 1` at 0x02007F10, so the first
appended record, 162, is **map id 163**, which `build.set_map` accepts once
the table has grown. (ffta-composer's notes pointed at the subtraction; verified in the
disassembly.)

In rough order of how much they block a campaign:

1. **A new mission has to borrow a name.** An entry's +1 is the event id (the
   cutscene script) and +2 the encounter; `op_53` searches from record 255 down,
   and the byte is the limit, so this table does not grow the way the others do.
   World-map missions pick an entry through `u16 +0xA4`, now traced
   (`docs/formats.md`, "Battle records"). Keep mission +0x45 == mission id on
   type 4/5 missions. Swapping the opening's encounter hangs the game, so a
   swap has not been shown to work there.
2. **A new map slot has no data of its own** (after row 13b). The table can
   grow, but an appended record is a clone until someone writes new tiles,
   arrangement, palette and terrain and points it at them, and something has
   to name its id.

3. **Insertion in the middle of a script is refused** (row 12). Jump operands
   are distances from their own instruction, and there is no label pass, so
   an insertion silently retargets every jump spanning it. Appending and
   prepending are free; this is the honest gap, not a bug.
4. **Bank 61** turned out to be a directory of 26 message banks
   (`battles.py check`). `messages.py` does not read or rebuild it that way yet.
5. **31 of 213 script extents desynchronise** under our instruction walk.
   They round-trip verbatim, so nothing is lost, but they cannot be edited
   instruction by instruction.
6. **Audio can be read but not rebuilt** (row 15). The song table, its voice
   groups and all 285 samples are decoded, and a cutscene's BGM and sound
   ids are plain indices into the 640 slots, so a scene can be pointed at a
   song that already exists. No track events are decoded, so no song can be
   written or lengthened.
7. **`encounters.py` sizes tile lists wrongly** in 46 records; take the counts
   from +0x0C..+0x0F, add +0x14 / +0x18, rename `coords_a`/`coords_b` to
   `deploy`/`judge_spot`. `encchain.py`'s comments predate the entry layout
   (+1 event id, +8 u8 flags 0,1,3,4,8,12).
8. Smaller holes are listed under "Still undecoded" in `docs/formats.md`.

## Data not read yet - the backlog

Listed 2026-12-13 from "Still undecoded" in `docs/formats.md`, from the save
layout notes in `other/` and from what no tool of ours touches. "Not located"
means nobody here has looked for it yet, not that it was looked for and missed.
Each is meant to be taken one at a time.

**A. Blocks writing a campaign.** Do these first.

| # | Data | What we have | Where to start |
|---|---|---|---|
| D1 | **Mission records** - **done**: `missions.py`, written through `stats.py` | 512 records at 0x0855AE4C; +0x45 links a mission to its encounter. No boot test of an edit yet | a few bytes unnamed (`docs/formats.md`, "Missions") |
| D2 | **Laws and judges** - **done**: `laws.py` read and write | `docs/formats.md`, "Laws" | card keeper price not seen on screen |
| D3 | **World map** - **done**: `worldmap.py` read and write | `docs/formats.md`, "World map" | some rules read from code only |
| D4 | **Battle records** - **done**: `battles.py` read and write | `docs/formats.md`, "Battle records" | +0x23, entry +7 option, offer +0x14/+0x1A; boot proof weak |
| D5 | **Story flags and variables** - **done**: `flags.py` cross-reference | `docs/formats.md`, "Story flags and variables" | story meaning of each number |

**B. Wanted for new content, not blocking.**

| # | Data | What we have |
|---|---|---|
| D6 | Special units (`0x085273D8`, indices 2..0x5E) - **read**: `specials.py` | every byte of the record; no write path, no boot test |
| D7 | Recruitment, clan skills and dispatch | recruit pools and the five coded characters (`specials.py`), dispatch grade and clan experience (`missions.py`). How the story characters join, and clan skill effects, are not traced |
| D8 | Status effects: duration and behaviour | effect routine ids only; behaviour is code |
| D9 | Enemy AI | two percentages (job +0x32, ability +0x1A); the decision code is unread |
| D10 | Spell and attack animations | the u16 animation id in an ability; what it indexes is unread |
| D11 | World map, menu, title and ending graphics - **done**: `screens_export.py`, `screens_import.py` | `docs/formats.md`, "World map, title, ... graphics"; palettes and tilemaps not written |
| D12 | Event scripts we mis-walk (31 of 213), bank 61, names for 89 opcodes | see items 4 and 5 above and row 19 |

**C. Small or cosmetic.** Terrain flag values (7 of them); map record +0x54 and
+0x55; clipping data at +0x08; 0.2% of BG entries; three words of a sprite frame
record; 127 sprite sets nobody names; job movement nibbles (+0x2B); audio track
events (row 15 - large, only needed for new music); the 964-byte table at
0x0814B768.

Side item, **item and icon images**: done (`icons.py`).

Side item, **reading the save file format**: done (`savefile.py`,
`docs/formats.md` "Save file"). It puts the party screens within reach of a
scripted boot test. What it does not yet give is a save further into the story,
or one just before a battle.

## The recurring lesson, in one line

Four times now, the thing that was wrong was **our reader, not the ROM**:
`_implied_count` demanding 4-byte alignment the hardware does not; the
"288 bytes of headroom" that was an artifact of reading bank 61 as a message
bank; three readers decoding `0xFFFF` sentinel slots into 11 phantom messages;
and `raw_scripts`/`dlgarc.banks` pinned to the shipped archive end so they
crashed or silently returned nothing on a relocated ROM. Each was exposed by
*moving* something, which is why the relocation work paid for itself twice.

Full accounts are in README.md, "What we got wrong, and how we found out".
