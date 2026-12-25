# Scene opcodes: what is left

What each opcode does: `docs/formats/scripts.md`; known gaps of the player:
`docs/design/scene-player.md`. Routines without decomp C:
`docs/decomp-gaps.md`.

## Not ported

- `clip` 16 and 17 are in no shipped script.
- `clip` 47: `0x080DBB14` on each target. `clip` 38: the erase of a piece of
  layer 0 (black by then). `clip` 14, 15, 18: 4 px for job `0x51`. `clip` 22: the
  frame before its matrix is set. `vanish`: its sparks.
- `clip` 29: the strike animation (21) and sword (`strike.set`) are those of the
  one unit that uses it; the choice by weapon is not ported.
- `picture`: page 16's wait for A.

## Measured, not read

`FIXED` (`setmap`, `leave_scene`'s wait, `clip_open`, `clip_close`,
`fade_default`, `recruit`), `CLIP`, `_SHAPE`, `weather`, every `*.lead`, the
`player` rows of `ffta/scene/numbers.py`.

Of the `rom` rows only `swipe.speed` is booted. To boot another, poke its `clip`
into event 25 at position 0x46 (before the first box; later the box timing
drifts) and compare `scene_shot` frames a few frames apart.

## Not looked into

- Event 5: seven single frames of drift by frame 2044, at and after its `setmap`s
  and `place`s.
- `volume` with other channels than the music (event 170, mask 15: 3 frames in
  the game, 62 in ours).
- Event 227: the sprites of units 129..131 differ before `clip` 47.
- Event 100's preview stalls in the game before its `clip`.

## Notes

- A frame pair that differs: measure the drift first (match the game's frames
  against ours at several shifts) before reading the effect's code.
- A new effect is one module with `CLIPS`, `PARTS`, `of`, listed in `shows.py` and
  `effectfiles.MODULES`; `stage.py` and `stageview.py` need no line.
- `clip n` is effect `0x16B + n - 1` in the table at `0x08395320`.
- To find which tasks an effect runs, capture the game (BLDCNT, OAM, BG maps by
  frame) and look for their callback addresses in WRAM before reading them.
- Previews of events 188..193 reach `clip` 1..4 and 6..9 with no poke.
- If `review` fails at once with "ws is not empty", an earlier `review_test.py` is
  still alive and holds `build/test/review`.
