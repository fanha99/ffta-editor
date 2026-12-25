---
name: ffta-worldmap
description: Work on the world map of FFTA from the game's own code - find the data a routine reads, make it a workspace file a person can edit, build it back into the ROM, and draw the screen from a workspace's files, else the ROM's. Use when asked to study, edit or play the world map (places, paths, clans, days, the screen's pictures).
---

# The world map

Read `PROGRESS.md` beside this file, then
`docs/formats/game-data.md` ("World map"), `docs/formats/graphics.md`
("World map words") and the world map tables of `docs/code-map.md`.
`vendor/fftadecomp` has no licence: read it for facts, never copy code.
An agent with a brief does only the part it names; its own rules
(`.claude/agents/ffta-coder.md`) win over this file on what to test and which
shared docs to write: those are the coordinator's.

## 1. Read the code

The screen's task is `func_0803197C` (no C):

```sh
python research/disasm_range.py rom/*.gba 0803197C 08034C94
```

Its jump table is at `0x080319A4`. Elsewhere read `vendor/fftadecomp`
(`src/`, then `Parked/`); where there is none or it disagrees with the game,
the assembly or gba-recomp's C in `E:\BGA\target\emit\*.c` (read only).

## 2. Find the data

Look in what a workspace has first: `ffta/gamedata/worldmap.py` (tables, sprite
animations), `worldpics.py` (names as pictures), `ffta/gfx/screens_assets.py`
(tiles, tilemaps), `ffta/gfx/banks_low.json` (piece banks).

What is missing gets a workspace file and a write back: a table goes in
`worldmap.tables` (TSV column), tiles in `screens_assets.py`, pictures put
together by piece lists in `worldpics.py`. Write through `RomBuilder`; an
unedited file must build the ROM unchanged. A new file that no
folder in `PLACES` of `ffta/shipped.py` covers needs a row there: that gives a
workspace the ROM's copy.

## 3. Draw and compute

`ffta/gamedata/worldview.py` draws and `worldwalk.py` walks. They read files
through `ffta/core/files.py` (a workspace's own over the ROM's), never ROM
addresses or `assets/`; which files is in `PROGRESS.md`. Rules of movement and time are code: port them from
step 1, naming the routine.

## 4. Check

```sh
python research/worldmap_probe.py <rom> <newgame.sav> <outdir>   # mGBA: walks, days, clans
python research/worldmap_compare.py <rom> <newgame.sav> <workspace> <outdir>   # drawer vs mGBA
python tests/test.py worldmap screens shipped ui-records         # coordinator
```

`newgame.sav` is made by the boot tests (`build/test/`).

## 5. Record

Facts in `docs/formats/`, in `PROGRESS.md` what is still unknown. By the
coordinator: routines in `docs/code-map.md`, one line in `docs/status.md`, every
routine read without decomp C in `docs/decomp-gaps.md`.
