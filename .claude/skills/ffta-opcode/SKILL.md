---
name: ffta-opcode
description: Port cutscene script opcodes into the scene player (reviewer) from the game's own code - find the data a handler reads, export it to assets and workspaces, build it back into the ROM, then draw from the exported files. Use when asked to add, fix or finish an opcode of the scene player or quick view, or to replace one of its measured or guessed numbers.
---

# Porting a script opcode to the scene player

The reviewer is `ffta/scene/stage.py` (runs a script frame by frame) and
`ffta/ui/stage*.py` (draws it). An opcode is done when its behaviour comes from
reading the game's code, its data comes from exported files, and both are
checked against the game on mGBA. Give this whole file to a subagent that does
the work; one subagent at a time, it shares `stage.py`.

## What is left

```sh
python -m ffta.scene.stage --all      # skipped and estimated, over every scene (seconds)
python -m ffta.scene.stage EVENT      # one scene: every line with its frame, then the same
```

No shipped scene skips an opcode or a `clip` any more, except where a unit is
missing; `clip` 5, 10 and 11 run but are not drawn. An opcode that only `ffta/ui/stage*.py`
reads from `stage.seen` still needs an `_op_` in `stage.py`, or it counts as
skipped. One that changes nothing on screen gets a no-op there, after reading
its handler. Also replace numbers that were measured or guessed: the `player`
rows of `ffta/scene/numbers.py`. A new number goes there, not in a module
constant: `ROM` (instruction immediate, exported and built) or `PLAYER`.
`PROGRESS.md` beside this file and `docs/design/scene-player.md` list the gaps.

## 1. Read the handler

- Opcode table `0x083A7EE4`, 6 bytes an entry: u16 instruction length, u32
  handler. Interpreter `0x08122ABC`, task callback `0x08121FB8`:
  [scripts](../../../docs/formats/scripts.md#running-a-script). A handler gets
  (task, instruction) and returns `0x110` to go on in the same frame; many
  start a task of their own (`func_08121B8C`) and return something else.
- `docs/code-map.md` says which routine does what. Check it first.
- C: `vendor/fftadecomp/src/<ADDRESS>.c` (and `vendor/ffta-decomp-fftadecomp`).
  **Read for facts only, never copy code**: no licence.
  `vendor/ffta-composer/docs/scene-vm.md` has one line per opcode.
- Where neither covers it:
  `python research/disasm_range.py "rom/Final Fantasy Tactics Advance (USA).gba" 0812xxxx 0812yyyy`
  (prints what each literal load reads).

Write down: the operands, the task it starts, how many frames it takes and why,
what it draws, and every ROM address it reads.

When the C and mGBA disagree, read the instructions, do not fit a number: the
disassembly, or gba-recomp's C in `E:\BGA\target\emit\*.c` (search
`L_0812xxxx_t:`; facts only, never copy).

## 2. Find the data

The player reads through one interface: `ffta/scene/romdata.py` (ROM),
also of a workspace built in memory, `built.py`; `assetdata.py` (exported folder). Look for
the data in `ffta/export_assets.py` and `assetdata.py` before adding any: often
a column is already exported and written back, and only the reader drops it.
Never read the ROM from `stage*.py`.

Missing data:

1. A reader in the module of its topic, and a method on `RomData`.
2. Export it in `export_assets.export` (a step, or `assetdata.export`), in a
   form a person can edit: TSV, indexed PNG, JSON. A file that no folder in
   `PLACES` of `ffta/shipped.py` covers needs a row there (`STEPS` for
   `engine/`): that gives a workspace the ROM's copy.
3. The same method on `AssetData`. If a build moves the table, its address goes
   in `RomData.places` and `BuiltData` follows it.
4. **Build back**: a writer applied from `ffta/campaign.py` `STEPS`, the file
   in `WHOLE` (or `project`) of `workspace.py`. An unedited export must build
   the unchanged ROM; an edit must change only the bytes it names; refuse what
   cannot be stored. Only data that is truly reference goes to `engine/`,
   which `read_only` covers and no build takes.

## 3. Compute and draw

In `stage.py` add `_op_<name>` (state and waits), in `ffta/ui/` the drawing.
Take timings from the code's formula, not from a table of measurements. What a
task does over many frames goes in an object on `actor.motion` with `walk`,
`paced` and `place(actor, frame)` (`Entrance`, `Vanishing`); a sound no
instruction names goes in `stage.sounds` as (frame, song).

## 4. Check

```sh
python -m research.scene_shot EVENT F1,F2 out.png     # game | ours | difference
python -m research.scene_shot EVENT F1 out.png --poke 003C:0e00
python -m research.scene_trace EVENT --compare        # our waits against the game's
python -m research.scene_trace EVENT --tap 0          # root position, frame by frame
python tests/test.py stage effects shipped
python tests/test.py review                           # alone: it checks a time
python tests/stage_test.py --boot                     # STILLS against mGBA
```

- `scene_shot` uses the same frame number for both. Where the two have drifted
  apart (boxes, taps), find the game's frame of the instruction with
  `scene_trace` (a position shows as passed on the frame it ran), ours with
  `python -m ffta.scene.stage`, and compare game G+k with ours O+k through
  `scene_shot.game_frames` / `our_frames`.
- Some instructions never end without what their scene set up: `vanish` hangs
  without `clip_open`. A trace that stops moving after a poke means that.
- The folder check of `tests/stage_test.py` needs a full `assets/`
  (`python -m ffta.extract_all ROM`); `ffta.scene.assetdata` writes only
  `engine/`.
- `review` is needed when a reader of `romdata`/`built` changed, not for a
  change of `stage*.py` alone.
- Without the mGBA core (`thirdparty/mGBA/libretro/`), say so: not checked.
- Test an instruction alone with `--poke POS:HEX`: it overwrites bytes of the
  script, in the game and in ours. POS is what `python -m ffta.scene.stage`
  prints; keep the length (swap a `wait n` for another 2-byte instruction, or
  change operands).
- **Look at the picture**, not only the percentage: during a camera move or a
  banner the share is low for known reasons. Then compare variants: game with
  poke A against game with poke B should differ by what ours with A and B
  differ by.
- A scene where the opcode seems to show nothing proves little (something else
  may cover it); poke it into a plain one.
- A duration that is not read out of the code: fit it over every shipped use
  (`scene_trace.trace` gives the frames, `stage.seen` the instructions), and
  say in the comment what was measured and how close.
- The same pictures from ROM, folder and workspace (`tests/stage_test.py`,
  `tests/review_test.py`); add the opcode's case there.
- A new writer: unedited build byte-identical, one edit changes only its bytes.

## 5. Record

Reference facts and addresses in `docs/formats/scripts.md` (or the topic file),
a line in `docs/code-map.md` for each routine read, gaps in
`docs/design/scene-player.md`, every routine without decomp C, or with C that
disagrees with the game, in `docs/decomp-gaps.md`. Report: opcodes done, what was verified and how, what is left.
