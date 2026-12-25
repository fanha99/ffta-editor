---
name: ffta-test
description: Run the FFTA-MOD test suites (round trips, refusals, emulator boot tests) with one-line results. Use after changing anything under ffta/, research/ or tests/, or when asked to test or verify.
---

# Testing FFTA-MOD

```sh
python tests/test.py                    # list suites
python tests/test.py <name>... [--boot] # up to four at once
python tests/test.py all [--boot]
```

One line per suite; only FAIL lines are expanded. Do not read the logs or the
screenshots when a suite says `ok`. On FAIL, grep `build/test/<name>.log`.

## Suites

Seconds without `--boot` where it takes 25 or more. (b) = has a `--boot` part, 1
to 6 minutes: run it when the write path or the offsets changed.

| change in | suites |
|---|---|
| ROM building, dialogue, scripts, encounters | `core`, `text`, `scripts`, `labels` (b), `banks` (b: text outside the archives), `generic` (b: battle lines), `slots` (b) |
| game data sheets | `index`, `newjobs`, `newitems`, `newabilities` (b), `specials` (b), `clan` (b: recruits, clan levels, gifts), `combos` (b: 8 minutes; combos, thrown items), `story` (b), `battles` (b), `laws` (b), `ai`, `flags` (50, b), `smalls` |
| missions, saves | `newbattle` (b), `campaign` (b), `quest` (b), `progress` (b), `roster` (b: the clan) |
| battle numbers (stats/battle_numbers.tsv) | `battlenumbers` (the routine call needs the mGBA core), `ui-records` (its page) |
| ability animations, job sprites, learn lists | `poses` (the warning of a missing pose) |
| world map | `worldmap` (b), `ui-records` (its window), `cards` (stock, reward cards; needs the mGBA core), `missions` (rewards into the clan's hands, the mission list, areas, card trade; needs the mGBA core) |
| maps | `mapdata` (b), `tmx`, `picture` (b: from pictures, new sprite sets) |
| edits seen in game | `builds` (b: sprite sheet, Tiled map, start tiles, AI rule, dispatch pay, scene steps, a learnt added ability) |
| pictures | `pic` (80: the library), `sheets`, `bankimport`, `portraits` (b), `ownpal` (b), `icons` (b), `screens` (33, b), `view` (130: the viewer) |
| spells | `spells` (265, b), `playdata` (150: their files) |
| scenes | `stage` (200-300, b), `effects`, `preview` (b), `review` (30-40: played from an image built in memory) |
| sound | `sound` (100), `tracks`, `music` (b) |
| workspace | `files`, `shipped` (90: every file a workspace can hold, made from the ROM), `workspace` (100, b), `fftamod` (100, b), `modbase` (65), `modreport` (85) |
| the editor | `ui-main` (110-220), `ui-records` (60), `ui-quests` (30), `ui-maps` (60): name the one for the page edited; `ui` runs all four |

- `review` checks that a scene opens in under 3 s: run it alone.
- Suites write to fixed folders under `build/test/`: never the same one twice at
  once in one working tree. Agents working at the same time each need a worktree.
- `tests/boot_test.py` compares `make_mod.py` images; it is not a suite
  ([tools](../../../docs/tools.md#boot-tests)).

## Who runs what

| who | runs |
|---|---|
| agent coding one part | one quick check of that part: a suite under a minute, or the one test function that covers it. No `--boot`, no `all`. Its report names what it ran and what it did not |
| coordinator, or a session working alone | the suites that cover the change, once, after the last merge, in the background |

- A suite that passed is not run again unless files it covers changed since (a
  merge counts).
- `all`: at the end of a large step or when the user asks.
- A failing check is not edited to pass: the agent reports it, the coordinator
  decides whether the code or the check is wrong.
- Code moved or merged with no intended change: `python tests/golden.py save` on
  the old code, `check` on the new (units, portraits, maps, PNGs, frames of 16
  scenes). Only the coordinator saves. An intended change of output is a commit
  of its own.

## Emulator and ROM

The ROM is the copy in `rom/`; `FFTA_ROM` overrides it. Boot tests run on the
mGBA libretro core (`ffta/core/mgba.py`, the DLL in `thirdparty/mGBA/libretro/`),
else gba-recomp; `RECOMP` overrides the choice. Frames are compared by hash; PNGs
are under `build/test/`.

## Adding a suite

1. `tests/<x>_test.py`: import `testlib as t`; use `t.check(label, ok)`,
   `t.screens(...)` under `'--boot' in sys.argv`, end with `t.finish()`.
   `ffta/` and `research/` never import from `tests/`.
2. Add it to `SUITES` in `tests/test.py` and to the table above.

- A write test needs both controls: an unedited apply is byte-identical, and an
  edit changes only the named bytes. A boot test needs the edited frame to differ
  and the null frame to match; look at the PNGs once when first written.
- A run that should win a battle uses `newbattle_test.won`: the dice fall
  differently on each emulator and with each timing change.
- For several frames of one image use `worldmap_data_boot.Game.frames` (one run,
  `--dump-at`), not one run per frame.
