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

5. `clip` 48 and 49 (a unit comes out of or goes into light; 49 is the most
   used battle effect, 48 goes with it). `ffta/scene/clipfx.py`, facts in
   docs/formats/scripts.md. The earlier note was off by one: clip n is effect
   `0x16B + n - 1` in the table at `0x08395320`, so 49 is `0x0811EA08` ->
   `0x080E3388`, not `0x0811EA68`. Data: colours and tiles are in `spells/`
   already (writable), the rest recorded by `playdata._scenes` (no `EXPORT`
   raise here; an older `play.bin` draws the unit appearing with no light).
   Verified on mGBA, event 80, whole screen: clip 48 game frames 176..233 =
   ours 176..233 (58 frames) and clip 49 game 566..632 = ours 403..469 (67),
   no pixel differs by more than 8. Suites `stage --boot`, `review`, `spells`.
   Still measured: `clipfx.LEAD` (14, 13: the loader `0x080D791C` and copy
   `0x080DB00C` tasks), `CLIP[48]`, `CLIP[49]`.

6. `select_unit`: a no-op (read in assembly; nothing on screen, event 111
   frame 100 100%). `bind_selected` and `camera_on nobody` were read and left
   as they are on purpose: the game on a preview has no clan and leaves the
   map there (112, 122, 139), ours keeps a readable picture. The user may want
   it the other way; it is one line in `_op_camera_on`.

7. `picture` (staff roll cards, `ffta/scene/cards.py`, `stagefx.card`) and
   `reset_view`. Data is what `screens/ending/` already exports and builds
   back. Verified on event 105 against mGBA at our frame = game frame + 52:
   11 frames over two cards, no pixel differs by more than 8; BLDALPHA steps
   match by frame. Also poked into event 112 (lit scene). Page 16's wait for A
   is not done. `stage`, `review` and `stage_test.py --boot` passed after it.
   A workspace's edited page is read in `WsData._load` (the base export is what
   `AssetData` reads there).

8. `clip` 12 and 13 (a round window onto the map in other colours; events 25,
   33, 40, 56, 65, 199). `ffta/scene/portalfx.py`, facts in
   docs/formats/scripts.md. Data through `engine/play` (no `EXPORT` raise; an
   older `play.bin` draws nothing). Verified on event 25 against mGBA: clip 12
   game frame 1270 = ours 892 100%; clip 13 (game = ours + 437, water phase
   matched by hand) 1508..1530 99.7..100%, earlier frames differ only by the
   water's frame and by the unit after `slide_by` (there before this item,
   in the design's unknowns). Suites `stage --boot`, `review`, `spells`.
   Still measured: `portalfx.LEAD` (7).

9. Fixed: a unit slid short of its tile's middle was taken to be on the tile
   behind, so clipped by the props (`Actor.tile`). Event 25 after its
   `slide_by`: clip 13's frames 100% where the water's frame agrees.

10. `clip` 14, 15 and 18 (a unit flies from a point of the map to its place;
    12 uses, events 25, 40, 68 and others). One routine, `0x0811C2E8`, has C.
    `ffta/scene/flyfx.py`, facts in docs/formats/scripts.md, data through
    `engine/play` (no `EXPORT` raise). Verified against mGBA: event 25 clip 18
    (game 3884+k = ours 2614+k) 100% at k 30, 60, 100, 150, 179; event 40
    clip 15 (3125+k / 2764+k) 99.8% and event 68 clip 14 (800+k / 734+k) 97%,
    the rest flames and crystal in another phase (seen). Suites `stage --boot`,
    `spells`. Still measured: `flyfx.LEAD` (8). Job `0x51`'s 4 px not ported.
    Found on the way: `place5` with a last byte of 0 hides the unit
    (`0x08124480`); ours showed it.

11. `clip` 35..39 and 42..44 (the map leaves or comes back line by line; 22 uses,
    events 5, 222..226). One routine, `0x0811E1F8`, has C (read right; no
    disagreement). `ffta/scene/swipefx.py`, facts in docs/formats/scripts.md,
    data through `engine/play` (no `EXPORT` raise; an older `play.bin` draws
    nothing). Verified on mGBA: event 222 100% at 10 frames of clip 37 and
    at 10 of clip 42 (game = ours + 1 there, our drift; clip 42 poked at 0x002F
    100% with no shift); event 5 98..100% for 37, 38, 39, 42, 43, 44 once
    the drift of up to 8 frames is taken out. Suite `stage --boot` 72 ok.
    Not ported: clip 38's erase of a piece of layer 0 (black by then; `clip 40`
    follows). Sound by number only. Still measured: `swipefx.LEAD` (4), `CLIP`.

12. `clip` 40 and 41 (units take other sprite sets under a burst or a white
    flash; events 5, 225, 226; the chain "the children turn into their other
    forms"). `ffta/scene/changefx.py`, facts in docs/formats/scripts.md, data
    through `engine/play` (no `EXPORT` raise; an older `play.bin` changes
    nothing). Verified on mGBA, whole screen: event 225 clip 40 (game = ours +
    4) 90 frames and event 5 (+3) 90 frames, event 226 clip 41 (+4) 56 frames,
    no pixel differs by more than 8. Suite `stage --boot` 78 ok. Sound by
    number only. Still measured: `changefx.LEAD` (10, 0), `SHOWN` (1, 2).
    Found on the way: after `clip 35..39` the props no longer cover units
    (fixed, `stage.slid`); the game's action numbers are 4 an animation (16 is
    animation 4).

13. `clip` 22 (a light turns over a unit's head; events 65, 93, 216, 220,
    221). `ffta/scene/gleamfx.py`, facts in docs/formats/scripts.md, data
    through `engine/play` (no `EXPORT` raise; an older `play.bin` draws
    nothing). Verified on mGBA, event 93 (game = ours + 1238): k 33..58
    99.1..99.2% (flames and one unit, there before); events 65 and 216 98.5%.
    Not ported: the frame before the matrix is set (two stripes). Still
    measured: `gleamfx.LEAD` (12). Found on the way, not done: in events 65 and
    93 actor 22 holds a card from its `animate 22 7 0` on, which ours does not
    draw. Suite `stage --boot`.

14. The -82 frame drift of event 5: `volume` (`0x08123714`, task
    `0x08127D0C`) ramps only the channels that play, so a fade of the music
    with none playing takes 3 frames, and a ramp to 0 stops it
    (`Stage.bgm_on`). Verified: `scene_trace 5 --compare` 74/74 stops, 97/97
    waits (was 97 less the fade); 13, 111, 199 agree. In a whole story the
    music of the scene before may still play; a preview starts silent. The
    other channels (mask 2) are timed as before: not looked into what plays
    there (event 170, mask 15, takes 3 frames; ours 62).

15. `set_facing` (`0x08123080`) writes only the unit's +0x1F; `facing`
    (`0x08126BFC`) counts its turn from the scene record's way, so after a
    `set_facing` the 9 or 16 frames follow the older one. Verified: every
    `facing` of events 1, 5, 9, 25, 33, 40, 65, 93, 101, 216 takes the game's
    frames (6 of event 1 were 7 long).

16. `clip` 47 (events 227..232): `ffta/scene/castfx.py` plays work/spell's
    `casting.py` and Stop (merged up to 91d7099), facts in
    docs/formats/scripts.md. Stop needs animation 313's loader entries here
    (three rings, fixed at the screen's middle). Verified on event 227 (game =
    ours + 44): 16 frames over the effect 96.4..96.7%, the rest being the
    sprites of units 129..131, which differ before the instruction too (not
    looked into). Not ported: `0x080DBB14` on each target. Still measured:
    `castfx.CAST` (14), `STOP` (124).

17. The preview has a clan (work/clan's `ffta/scene/clan.py`, merged from
    master): `Stage.clan` is New Game's, `find(255)` the flagged unit (Marche
    when none was), `select_unit` and `bind_selected` ported, `preview.CLAN`
    includes 8. Over all events `bind_selected` is no longer skipped and
    `camera_on nobody` is 7. Item 6's `select_unit` no-op is replaced.

18. `clip` 24..28 (one routine, `0x0811CDCC`, no C; events 25, 40, 65, 96,
    98): `ffta/scene/greyfx.py`, facts in docs/formats/scripts.md, data through
    `engine/play` (no `EXPORT` raise; an older `play.bin` draws nothing). The
    length is computed (casting, gaps), not in `CLIP`. Verified on mGBA: event
    25 100% of pixels except the water's phase and the frames a unit stands up;
    events 40 and 98 95.6..99.9%. Suite `stage`. Still measured: `greyfx.CAST`
    (14), `GAP` (7).

19. From work/clan: `place`'s last operand is the job; 128+n is the n-th unit
    flagged `0x8000`; `maptype 1` calls `clan.unselect()` (guarded until
    work/clan lands). A turned page of a box no longer lets its script go on.

20. Boxes show the player's name for `@%0` (New Game's clan, `boxtext`); it
    was left out. Seen on event 93.
21. From work/clan: `maptype 1` calls `clan.unselect()`; `recruit n` (taken as
    accepted) adds the unit with `clan.story_job` and sets its story flag
    (event 129).

22. `clip` 29, 33, 34: `ffta/scene/unitfx.py` wires work/spell's
    `spells/scene.py`. mGBA, events 65 and 93: 97..99% of pixels at every frame
    looked at, the rest flames in another phase and, for 29, the sword (weapons
    are not drawn). Measured: `unitfx.LEAD`. 29's strike animation (21) is that
    of the sword of the one unit that uses it; the choice by weapon is not
    ported.
- Since the box fix, scenes with boxes of several pages run longer and nearer
  the game (event 25 by 80..200 frames): `stage_test.py --boot` frame numbers
  moved. `--boot` 95 ok, `stage` 65, `review` 35 after item 22.
23. `clip` 19: `ffta/scene/beamfx.py` (rays, then the unit dissolves). mGBA,
    event 69: the frames looked at differ only in idle units and torches.
    Measured: `RAYS`, `WHITEN`, `HIDE`, `LENGTH`.

24. `clip` 50: `ffta/scene/usefx.py`, files through `effectfiles.py`
    (`scene/effects/use_item/`). mGBA, event 10 (poked at 0x1A9): every sampled
    frame equal around the unit. Measured: `item.lead`, `item.seen`,
    `item.gap`.
25. `clip` 51 timed (2688 frames, event 2), not drawn. Its own item: seven
    routines (scripts.md), resource scripts at `0x083A7394`..`0x083A7A20`,
    `0x0894CF90`..`0x0894DF44`, pictures at `0x088F3A38`, `0x088F3D90`,
    `0x0850903C`; `0811ED40`, `0811EE48`, `0811F5E0`, `0811FFD8`: their C not read.
26. `clip` 23 (events 30, 209) and 32 (101, 219), each played
    from its own files. `ffta/scene/effectparts.py`: the parts that are not one
    row each (object cells and steps, palette script, blend, map) and `Played`,
    a `Spell` on those values; `ffta/scene/shows.py`: the registry. A new
    effect of this kind is one module with `CLIPS`, `PARTS`, `of`, listed in
    `shows.py` and `effectfiles.MODULES`; `stage.py` and `stageview.py` need
    no line. Verified on mGBA: event 209 (game 1283+k = ours 1170+k) 99.4..100%
    over the 278 frames; event 101 (11025+k = 11033+k) 97.6..99.9% over the
    140. Both lengths are the game's (278, 140) from the parts' own data.
    Measured: `swallow.lead`, `arrival.lead`.

27. `clip` 20 (event 207) and 21 (event 208), `raysfx.py`, on
    mGBA with what differs being the water and torches (20: 97.4..100%; 21:
    95.9..97.2%). Both lengths are the game's (388, 231). Found on the way:
    a palette script's addition (operation 12) stays for a command of another
    kind after it, which `Spell.scripts` (work/spell's) starts from the colours
    before: `Played.palette_frames` runs such a script in pieces. An event of a
    pose holds it: 2 is the first event, 3 the second (`080DE4B0`).

26. `clip` 30 (`ritualfx.py`) and 31 (`departfx.py`), events 98, 215, 217:
    mGBA frame by frame, 97..100% over the whole clip (what differs is water,
    torches and the units' idle phase). Notes: a task's palette script shows a
    frame before its map does; loading a unit drops a frame (`clip` 30's
    swap); 1-bit loader blocks take the record's colour
    (`effectparts.load_valued`); Holy's second part and `clip 21`'s dissolve
    records are reused. Event 100's preview stalls in the game before the clip.

28. `clip` 1..4 (`shatterfx.py`), 6 and 7 (`recolourfx.py`), 8
    (`whiteoutfx.py`), 9 (`ripplefx.py`). Previews of events 188..193 reach
    them, no poke needed. mGBA (game frame = ours): 188 373=332, 189 341=285,
    190 691=638 (clip 3) 848=795 (9), 191 197=196, 193 1002=960 (6),
    1372=1330 (7), 1543=1501 (8); every frame 95.6% and up, what differs being
    torches and the crystals of events that have not lost them yet. The crystal
    stays gone on the stage (`cleared`), the other colours until `clip` 7 or
    another map (`recoloured`). Lengths are the measured `_CLIPS`, which the
    game's match. Measured: the `*.lead` numbers, `recolour.sweep`.

## Next

- Weapons are never drawn (the sword of `clip` 29, and probably the card of
  actor 22 in events 65, 93): the object the game adds to an attack's pose.
- `clip_open` drift in event 5: not there (checked). Its three `clip_open` take
  11 frames in the game too; the 21 is the `wait 20` before it. `scene_trace
  --compare` on events 5, 222, 225: every wait agrees. Small drifts that add
  up in event 5: seven single frames by event frame 2044, at and after its
  `setmap`s and `place`s (not looked into).
- Still measured: `FIXED` (setmap, leave_scene's wait, clip_open/close,
  fade_default, mission_banner, recruit), `CLIP`, `_SHAPE`, `weather`.
- The other common `clip*`. How: `0x08395320 + 8 * (n - 1)` is the routine;
  capture the game (BLDCNT, OAM, BG maps by frame) and find which tasks run by
  looking for their callback addresses in WRAM before reading them.

## No decomp C

Routines the player ports, or takes timing from, with no file in
`vendor/fftadecomp/src` (address | what it does | read instead | verified).
Checked over the addresses `stage*.py`, `clipfx.py`, the scene-player design
and "Running a script" name, and those of item 5.

- `080DB00C` | copies a unit's picture to a background (`clip` 48, 49) |
  assembly (`research/disasm_range.py`), in part: the copy of the tiles and the
  tile loop, the map layout only skimmed | event 80, 125 frames as mGBA's
- `080D791C` | loader task: a list of tile and colour entries, over several
  frames | assembly, its start only; the entries are played by our own loader,
  the frames it takes are measured (`clipfx.LEAD`) | the same
- `0801174C`, `08011CD0` | dialogue box text, two lines at a time (`stagebox`) |
  earlier work, what was read is not recorded | `scene_shot` on boxes (design)
- `080D4A28` | sets up the BG layer of `clip` 22's picture | not read in full:
  what it gives was read from the game's registers and maps on mGBA | event 93
- `080DBB14` | effect of `clip` 47's Stop child on a target (not ported) | not
  read | -
- `0812260C` | `select_unit` | assembly | event 111 against mGBA
- `0811CDCC` | `clip` 24..28 | assembly; its helpers have C | events 25, 40,
  98 against mGBA
- `081242A0` | `place` | assembly | event 98 against mGBA
- `081227F8` | `camera_on` (its unit lookup and the four ways) | assembly, the
  branches not needed here only skimmed | events 112, 122, 139 against mGBA
- `0801B630` | the two 32x32 maps of the `clip` 12, 13 window | assembly (its
  callee `0801AF08` has C): a window of the two map layers, as had been
  inferred | by reading; event 25's window pixels
- `080D9528` | the per-line scroll tables of `clip` 35..44 | not read: taken as
  each layer's scroll, as its caller (which has C) uses them | events 5, 222
- `0811E618` | `clip` 40 | assembly | events 5, 225 against mGBA
- `0809B88C` | path movement; not read, not ported (path waits are 16 frames
  longer in the game) | - | -

Wrong (vendor C that gives another result than the game): none found. (The old
note that `clip 49` ran `0x0811EA68` was our own indexing error.)

## Notes

- `EXPORT` in `ffta/workspace.py` not raised (raise once at merge if a later
  item adds exported data).
- `python tests/test.py review` takes 3..6 min; `stage` 10 s. `review` last ran
  after item 7. Do not cut it off with `timeout`: the test itself stays alive
  and keeps `build/test/review` busy.
- The `ffta-opcode` skill has new notes on frame drift and `assets/`.
- If `review` fails at once with "ws is not empty", an earlier `review_test.py`
  is still alive and holds `build/test/review`; point `testlib.WORK` elsewhere.
- Fixed in passing: `export_assets.export(rom, 'assets')` (what `extract_all`
  calls) could not write `engine/` with a relative folder.
- `stage --boot` 48 ok with the event 23 check of item 4 in.
- Player numbers are in `scene/numbers.tsv` (`ffta/scene/numbers.py`). Not
  booted: every `rom` row but `swipe.speed`. To boot one, poke its `clip` into
  event 25 at position 0x46 (before the first box; later the box timing drifts)
  and compare `scene_shot` frames at offsets of a few frames.

## clip 51 (work/clip51)

- [x] the book (k 0..445): `grimoirebook.py`, show `grimoirefx.py`, layers put
  together in `ppu.py`; files `scene/effects/grimoire_book/`. mGBA, every frame
  0..445 within 0.3% of pixels (event 2 with `19800c` poked at 0x001A).
- [x] window shapes (k 445..683): `grimoireshapes.py`, `grimoirewindow.py`; every
  frame 0..611 within 0.3%. 612..682 the paper flickers 1..2 frames early or
  late (the game drops frames there while the pages unpack).
- [ ] pages (k 683..2699; ours shows the paper only). Then: edit test for
  Model, ModelSteps, Grid8 in `tests/effects_test.py`; `stage --boot` case;
  scripts.md / code-map / status.md. New module `grimoirepages.py` with `Part`,
  `NAME`, `PARTS`, added to `grimoirefx._PARTS` and `effectfiles.MODULES`.
  Read so far (`081204A8`, `0811F95C`, `0811FFD8`, `0811FD74`, `08120398`, all
  have C):
  - loader `083A7498`: entries 1..7 tiles (7 is 1-bit, value 1), 8 the BG1 map
    (`083A7490`: base 285, row 6), colours `083A7450`. OBJ window on, its bits
    0x2F (no objects).
  - 5 pages, start k 683, 1083, 1483, 1883, 2284 (about 400 each). Page task F
    (`0811F95C`): BG1 (additive, BLDCNT 3F42 16 16) with scripts `0894D17C`,
    then BG2 = map sprite `088F3D90` frame i-1 (tile 0x19C, row 8; 6 cells),
    4bpp tiles `083A7798[i]` (size u16 `083A77AC`) to VRAM 0, map
    `083A77B8[i]` of `083A77CC+4*i` (cols, rows) u8, 0x3FF = 0, BG0; scripts
    `0894D18C`, `083A7770[i]`, `083A7784[i]`, `0894D3B0`; blend `083A775C[i]`;
    affine object `0850903C` seq i at 120,80 tile 0x37F row 7, scale
    `083A77E0` (84 s16); ends 20 frames after blend and scripts.
  - colours at F's pending: line 0 of block `083A7A20[i]` to obj row 6; bg row 6
    cleared and obj row 7 white at F's start.
  - then G (`0811FFD8`, seen F+131..134): BG0 size `083A7950[i]` (table 0,
    0x4000, 0x8000), scroll `083A7928[i]` to `083A793C[i]` over 260 (hofs =
    -value), BLDCNT 3E41 eva 0, evb 16..6 (60), 6..12 (20) , 12..16 (20 from
    timer 240). Wipe `0811FD74` (window 0 hides BG0, 80 frames, ragged
    `083A7888` u8 160, slant s16 `083A7960`, direction `083A7955`) at G's
    start revealing, again hiding at timer 260 - `083A795A[i]`.
  - 4 x `08120398`: after `083A7A0C[i][k]` + 80 frames, object `08509094` seq
    a at (x+64, y) tile 397 and obj-window object `0850939C` seq b+1 tile 310,
    row 6, priority 1; records `083A796C[i][k]` {u8 a, u8 b, s16 x, s16 y,
    u16}. The first stays until the next page's pending.
  - after page 5: blend `0894DF44` (to white), `088F3D90` frame 5 on BG2.
- Capture: poke `001A:19800c` (straight to `clip_open`; `19810c` is the `clip`
  alone, sky kept).
- Compare: capture rgb, IO, PRAM, OAM, VRAM of every frame (the offsets are
  in `research/fire_capture.py`); `grimoirefx.of(data, 51).player()[0]
  .compose(k, sky)`, sky the game's frame k=20. Ours k = game frame - 116.
- ROM areas the clip reads so far: `083A7374..083A73F8`, `083A7504..083A7760`,
  `088F3A38..088F3D90`, `085087D8`, `085088B4`, `088F66E0`, `088F68CC`,
  `0894CF90`, `0894CFBC`, `0894D018`, `0894DED0..0894DEE8` (colours and tiles
  are in `spells/`). No new no-C routine beyond `080DAAC4` (turned square),
  `0811F5E0`, `080D4A28` (read in assembly).
