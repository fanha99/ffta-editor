---
name: ffta-spell
description: Port spell and ability animations into the Python player from the game's own code - read the routine, draw it, export its data as files of spells/, keep colours and tiles writable, and compare with mGBA frame by frame. Use when asked to add, fix or finish a spell animation (Fire, Cure, Haste, a summon...), or to reduce what the player leaves out.
---

# Porting a spell animation

The player is `ffta/gfx/spell.py` plus one file a routine in
`ffta/gfx/spells/`; `_FILES` there lists what plays. The editor's ability page
shows them (`ffta/ui/spellview.py`). An animation is done when its frames match
mGBA's. Give this whole file to a subagent that does the work.

## What is left

`PLAYABLE` against the ids abilities use (`assets.abilities_by_animation`, or
`spells/animations.tsv` of an export). Ids that share a routine are one piece of
work (`animations.tsv` or `read_animations`, column `code`): take routines with the most abilities, and those closest to a finished
one (`Strike`, `Burst`, `Box` in `spell.py`). Finish one before the next.

## 1. Read the routine

- Table `0x083947D8` (ids 1..341), 8 bytes at id-1: u32 routine, u16 work size.
  Loader entries, palette and tile blocks:
  [battle engine](../../../docs/formats/battle-engine.md#spell-animations-ours).
- C: `vendor/fftadecomp/src/<ADDRESS>.c`. **Read for facts only, never copy
  code**: no licence. Else
  `python research/disasm_range.py "rom/Final Fantasy Tactics Advance (USA).gba" 080Exxxx 080Eyyyy`.
- A routine starts a child task per target; the child has the tables (burst
  model, particle objects, palette scripts, blend, song) and the start frames.

**When the decomp C gives a wrong result** (the picture or timing differs from
mGBA), read the instructions themselves instead of fitting a number: the
disassembly (`research/disasm_range.py`), or gba-recomp's C of the ROM in
`E:\BGA\target\emit\*.c` where it is there (search `L_0812xxxx_t:`, a label
a block; outside this repo, derived from the ROM: read for facts, never copy).

## 2. Draw it

A new file in `ffta/gfx/spells/`, listed in `_FILES`. Use what `spell.py` has;
add to it only what another routine would share (`Sparks`: particle objects
and a song only; `Burst`, `Box`, `Strike`: with a background). Abilities and
animation ids come from `python -m ffta.gamedata.stats <rom> dump DIR`; which
job owns an ability is `first_ability..last_ability` of `jobs.tsv`, within the
job's race. Read the ROM only through
`self.rom` (`_at`, slices): that is what gets recorded for export.

When `fire_compare.py` stops with `StopIteration`, no game frame has our first
picture: print our objects beside the OAM of the capture's `trace.pkl.gz`
(`{'image', 'frames': {n: {'oam', 'vram', ...}}}`) and compare position, tile and
priority. Objects started one at a time (`0x080D5E80`) are placed and ordered
by what the capture shows. Capture a second variant for each difference in the
code between ids.

## 3. Data and writing back

- `ffta/playdata.py` records what playing every `PLAYABLE` animation reads and
  `spells/playfiles.py` writes it as `spells/tiles`, `palettes.tsv` and
  `data/*.tsv`, so a new routine's data is exported with no code. Bytes read any
  other way (a cached copy, `memoryview`, `bytes.find`) are missed:
  `tests/spells_test.py` catches it. Read through `_at`, name the address as a
  module constant, and add its meaning to `spells/tablenames.py`.
- Raise `EXPORT` in `ffta/workspace.py` once the new animations are in, so
  older workspaces record them.
- Colours and tiles are already dumped and built back (`spells/assets.py`). If
  the routine draws from data those do not reach (a palette no entry names, a
  map, raw tiles), add it to `dump` and `apply`: unedited is byte-identical,
  an edit changes only its bytes.

## 4. Check

```sh
python research/fire_capture.py ID      # mGBA's frames of the cast
python research/fire_compare.py ID      # ours against them: tiles, map, scroll, blend, objects, palettes
python -m ffta.gfx.spells play "rom/Final Fantasy Tactics Advance (USA).gba" build/spell-ID --animation ID
python tests/test.py spells             # every animation the same from the exported files as from the ROM
```

- The mGBA core is in `thirdparty/mGBA/libretro/`. If it is missing, say so:
  not checked.
- Look at `sheet.png` as well as the counts. Name what the compare does not
  cover (a BG3 glow, a second target, the song's sound).

## 5. Record

A row in the table of
[battle engine](../../../docs/formats/battle-engine.md#playing-spells-ours)
and reference facts under it (routine addresses are in that table;
`docs/code-map.md` only for routines several animations call), the spell list
in `docs/status.md`. Add the frame count to `lengths` in
`tests/spells_test.py`. No account of attempts. Report: animations done, what was
verified and how, what is left.

## Routines without decomp C

For every routine with no file in `vendor/fftadecomp/src`, or whose C disagrees
with the game, add a line to "No decomp C" in `PROGRESS.md`; at merge, to
`docs/decomp-gaps.md`.
