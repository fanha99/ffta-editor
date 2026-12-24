---
name: ffta-test
description: Run the FFTA-MOD test suites (round trips, refusals, emulator boot tests) with one-line results. Use after changing anything under ffta/, research/ or tests/, or when asked to test or verify.
---

# Testing FFTA-MOD

All test code is in `tests/`; `ffta/` and `research/` never import from
`tests/`.

```sh
python tests/test.py                    # list suites
python tests/test.py <name>... [--boot]
python tests/test.py all [--boot]
```

| suite | covers |
|---|---|
| `laws`, `worldmap`, `battles`, `flags`, `icons`, `screens` | the tool of that name |
| `smalls` | terrain flags, clipping, movement, sprite sets, key tables |
| `core` | `selftest.py`: the write side (build, dialogue, scripts, encounters) |
| `text`, `scripts` | text codec and script assembler round trips |
| `labels` | a mid-script insertion, booted with `--boot` |
| `preview` | the image that plays one scene; with `--boot`, three scenes on screen (1 min) |
| `stage` | the Python scene player: interpreter, drawing, sound; with `--boot`, frames against mGBA |
| `review` | a workspace's scenes, spells and sound played from an image built in memory |
| `sheets` | sprite sheets and piece banks, sheet edits written back |
| `shipped` | every export file served from the ROM, a workspace's own files over it (1 min) |
| `tracks` | music track events |
| `mapdata` | map data written as a new slot |
| `workspace` | create, export, edit, status, build, an older workspace converted, bad input; with `--boot`, a replaced map (1 min) |
| `modbase` | a workspace from a modded image: free space kept, refusals, `.fftamod` (1 min) |
| `modreport` | the report of what a mod changes: record, code, moved table, new block (1 min) |
| `ui` | FFTA Editor off screen: edit, undo, check, export, problem to record; runs `ui-main`, `ui-records`, `ui-quests`, `ui-maps` at once, or name the one for the page edited (skipped without PySide6) |
| `story` | recruitment, clan skills, bank 61, `auto_advance` |
| `slots` | spare battle entry, reached by a script and by a mission |
| `portraits` | portrait PNG export and import, archive moved and grown |
| `ownpal` | sprites and portraits in colours of their own, refusals; with `--boot`, seen in a scene |
| `newbattle` | a new mission; with `--boot`, played from the pub to victory (3 min) |
| `campaign` | every tool in one build, the missing-actor warning; with `--boot`, a battle won on a new map slot (3 min) |
| `generic` | bank 61 lines written, kept across a rebuild; with `--boot`, a new battle speaks its line (3 min) |
| `clan` | recruit, clan level and gift tables; with `--boot`, the shop discount on screen (2 min) |
| `picture` | sprite writing, picture to map, the demo image; with `--boot`, its scene on screen and a battle on a picture map (5 min) |
| `specials` | the special-unit sheet, a unit past the last record; with `--boot`, it is drawn and fights (4 min) |
| `newjobs`, `newitems`, `newabilities` | records past the end of the job, item and ability tables; with `--boot`, used in a battle (items also received as a reward) (4-6 min each) |
| `index` | stats tables read from a modded image and rebuilt on the shipped ROM (under 1 min) |
| `music` | MIDI into a song slot; with `--boot`, the game's player is at it (1 min) |
| `fftamod` | the test quest saved as a `.fftamod`, opened and built; with `--boot`, both missions played (5 min) |
| `progress` | places, flags and finished missions written into a save; with `--boot`, loaded (1 min) |

One line per suite; only FAIL lines are expanded. Do not read the logs or the
screenshots when a suite says `ok`. On FAIL, grep `build/test/<name>.log`.

- Who runs what:

  | who | runs |
  |---|---|
  | agent coding one part | one quick check of that part: a suite under a minute, or the one test function that covers it. No `--boot`, no `all`, no slow suite |
  | coordinator, or a session working alone | the suites that cover the change, once, after the last merge, in the background |

  The agent's report names what it ran and what it did not. A suite that passed
  is not run again unless files it covers changed since (a merge counts).
- Slow suites (4 to 8 minutes when run together): `ui-*`, `workspace`,
  `stage`, `review`; `spells` takes 15. Name the one `ui-` part for the page edited.
- `all`: at the end of a large step or when the user asks, in the background.
- Suites write to fixed folders under `build/test/`: never run the same one
  twice at once in one working tree. Agents working at the same time each need
  a worktree.
- Code moved or merged with no intended change: compare its output before and
  after instead of writing new tests. For pictures: `python tests/golden.py save`
  on the old code, `check` on the new (under a minute; units, portraits, maps,
  PNGs, frames of 16 scenes). Only the coordinator saves. An intended change of output is a commit
  of its own.
- A failing check is not edited to pass: the agent reports it, the coordinator
  decides whether the code or the check is wrong.
- `--boot` (about 1 to 3 minutes per suite): when the write path or the offsets
  changed. Frames are compared by hash; PNGs are under `build/test/`.
- The ROM is the copy in `rom/`; `FFTA_ROM` overrides it.
- Boot tests run on the mGBA libretro core (`ffta/core/mgba.py`, the DLL in
  `thirdparty/mGBA/libretro/`), else gba-recomp. `RECOMP` overrides the choice.
- `tests/boot_test.py` compares `make_mod.py` images against the original; it is
  not a suite (see docs/tools.md).

## Adding a suite

1. `tests/<x>_test.py`: import `testlib as t`; use `t.check(label, ok)`,
   `t.screens(...)` under `'--boot' in sys.argv`, end with `t.finish()`.
2. Add it to `SUITES` in `tests/test.py`.

A key script that fights depends on the game's dice, which fall differently on
each emulator and with each timing change: use `newbattle_test.won` for a run
that should win.

For several frames of one image use `worldmap_data_boot.Game.frames` (one run,
`--dump-at`), not one run per frame.

A write test needs both controls: an unedited apply is byte-identical, and an
edit changes only the named bytes. A boot test needs the edited frame to
differ and the null frame to match; look at the PNGs once when first written.
