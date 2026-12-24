---
name: ffta-clan
description: Work on the player's clan of FFTA from the game's own code - members, the starting clan, the save's records, what scripts and battles take from it - find the data a routine reads, export it to assets and workspaces, build it back into the ROM, then use it in Python from the exported files. Use when asked to study, export, edit or show the player's clan or its units (roster, recruits, select_unit, clan menu, clan level).
---

# The player's clan

Read `PROGRESS.md` beside this file (what is unknown, and read without decomp
C), then `docs/formats/save.md` ("The clan"), `docs/formats/scripts.md`
(`select_unit`, `bind_selected`) and the clan rows of `docs/code-map.md`.
`vendor/fftadecomp` has no licence: read it for facts, never copy code.

The wandering clans of the world map are not this: `ffta-worldmap`.

## What is left

"Unknown" and "Not ported" in `PROGRESS.md`. Take first what changes what a
preview shows or what a mod can edit; finish one before the next.

## 1. Read the code

`docs/code-map.md` first. C: `vendor/fftadecomp/src/<ADDRESS>.c`, then
`Parked/`. Where there is none, or it disagrees with the game:

```sh
python research/disasm_range.py "rom/Final Fantasy Tactics Advance (USA).gba" 0800xxxx 0800yyyy
```

or gba-recomp's C in `E:\BGA\target\emit\*.c` (read only). Write down every ROM address and
save field the routine reads.

## 2. Find the data

The player reads through `ffta/scene/romdata.py` (the ROM, or a workspace built
in memory: `built.py`) or `assetdata.py` (an exported folder). Often it is exported already: `units/units.tsv` (encounter 28 is New
Game's clan), `engine/editor/job_looks.tsv`, `names/`.

Missing data gets a reader in the module of its topic, an export a person can
edit (TSV, indexed PNG, JSON), the same method on `RomData` / `AssetData`, and a
writer applied from `ffta/campaign.py` `STEPS` (file in `WHOLE` of
`workspace.py`). A new exported file that no folder in `PLACES` of
`ffta/shipped.py` covers needs a row there (`STEPS` for `engine/`): that gives a
workspace the ROM's copy. Unedited export
builds the unchanged ROM; an edit changes only the bytes it names; refuse what
cannot be stored.

## 3. Compute

`ffta/scene/clan.py` holds the clan; save records are read and written by
`ffta/savefile.py`. Rules are code: port them from step 1, naming the routine.
`ffta/scene/stage*.py` belongs to `ffta-opcode`: when both run, give it a note
of the change in `PROGRESS.md` or ask for it, do not edit it.

## 4. Check

```sh
python -m ffta.scene.clan ASSETS [--sav SAV [--slot N]]
python tests/test.py roster            # --boot: a new game's save and select_unit against mGBA
python tests/test.py clan              # recruits, clan levels, gifts, experience
python tests/test.py shipped workspace # after a new or changed exported file
```

A rule not compared with mGBA is reported as read only. A new writer: unedited
build byte-identical, one edit changes only its bytes, then boot it.

## 5. Record

Facts in `docs/formats/`, routines in `docs/code-map.md`, one line in
`docs/status.md`, in `PROGRESS.md` what is still unknown, and every routine
read without decomp C in `docs/decomp-gaps.md`. Report: items done, what was
verified and how, what is left.
