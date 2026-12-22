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

## In progress

(nothing)

## Next

3. `clip 49`: the most used battle animation (279 of the `clip` lines, with
   304 `clip_actor`). Find out what it is.
4. `vanish`: flicker from code (task `0x0812B7F0`: sound 221, hidden bit
   toggles for 32 frames, particles at frames 0, 10, 20 from effect 0x15B;
   only 3 uses). Wait now measured (73).

## Notes

- `EXPORT` in `ffta/workspace.py` not raised (raise once at merge if a later
  item adds exported data).
- `python tests/test.py review` takes 6 min; `stage` 10 s.
