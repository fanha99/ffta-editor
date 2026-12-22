# Progress on work/opcode (scene player opcodes)

## Done

1. `call_51`, `restore_screen`: handlers read (`0x08123848`, `0x081235E4`);
   both draw nothing in a scene and do not wait, so no-ops in `stage.py`.
   Verified: event 10 on mGBA with `nop` (0x6B) poked over `call_51`, frames
   30..600 identical; `scene_trace 33 --compare` 72/72 stops, 66/66 waits;
   suites `stage`, `review` ok.

2. `judge_entrance`, `entrance_tile` (handlers `0x081239DC`, `0x081239F8`,
   task `0x0812BA08`; facts in docs/formats/scripts.md). The judge is drawn,
   comes down blended, sound 200, 102 frames read from the code (out of
   `FIXED`). Readers now give `judge`, `judge_spot` from `encounters.tsv`
   (already exported and written back: no `EXPORT` change).
   Verified on mGBA: event 9 game frame 4226+k against ours 3227+k, k 6..93:
   0..88 pixels differ (none after it lands); the judge_spot path (flag 595
   poked off at 0x0495) 99.8..100%; event 23 poked 100% (spot off screen).
   Folder = ROM for events 9, 25. Suites `stage`, `review` ok.

3. `vanish` (task `0x0812B7F0`): flicker drawn, sound 221, 73 frames (25
   load + 32 flips from the code + 16 drain). Out of `FIXED`. Verified: event
   80 with `5f0d` poked at 0x004C, game frames 566+k against ours 403+k for k
   20..61: no difference before the flicker, then only spark pixels. Sparks
   not drawn. Suite `stage` ok.

4. `leave_scene`: sound 162 and the sky's gradient ends after 3 frames
   (verified: event 80 with `0d6b` at 0x004C, 100% of pixels for k 1..60;
   boot check added on event 23). `clip_actor`: no-op, handler read
   (`0x08123968`). Sound 162's timing not checked by ear. Suite
   `stage --boot` ok.

## Next

- `bind_selected`, `select_unit`, `camera_on nobody`: clan units the player
  chose; `reset_view` (1 use); `picture`.
- Still measured: `FIXED` (setmap, leave_scene's wait, clip_open/close,
  fade_default, mission_banner, recruit), `CLIP`, `_SHAPE`, `weather`.
- `clip 49` (279 lines, the most used battle animation; actor 9, 10, 4, 12, 94
  then `mark_unit`): looked at, not ported. It whitens the actor, breaks it
  into sparkles and hides it (event 80: game frame 566+k = ours 403+k, k
  0..66). `clip n` -> effect id 362 + n, so animation 411, routine
  `0x0811EA68`: two children, `0x080E2398` (kind 0x159, flag 12) then
  `0x08105D40` (kind 0x19C; data tables `0x0839FEBC`..). Porting it needs the
  effect system's particles and its data in `ffta/playdata.py` (the spell
  agent's area; do after the merge).

## Notes

- `EXPORT` in `ffta/workspace.py` not raised (raise once at merge if a later
  item adds exported data).
- `python tests/test.py review` takes 4..6 min; `stage` 10 s. `review` last ran
  after item 2 (the only change to the data readers).
- The `ffta-opcode` skill has new notes on frame drift and `assets/`.
- Fixed in passing: `export_assets.export(rom, 'assets')` (what `extract_all`
  calls) could not write `engine/` with a relative folder.
- `stage --boot` 48 ok with the event 23 check of item 4 in.
