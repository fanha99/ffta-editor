# Script engine

[All formats](../formats.md)

Code: `ffta/scene/cutscenes.py` (dump), `ffta/scene/scriptasm.py` (assemble),
`ffta/strings/dialogue.py`; check: `tests/script_roundtrip.py`.

## The script engine

Two engines, both with `{u16 length, u32 handler}` opcode tables. Lengths include
the opcode byte; handlers get `(r0 = context, r1 = instruction)`.

| | small VM | cutscene engine |
|---|---|---|
| opcode table | `0x0836D5A4`, 17 entries | `0x083A7EE4`, 114 entries |
| interpreter | `func_0800A154` | `func_08122ABC` |
| loader | `func_0800A10C` | `func_0812237C` |
| archive | `0x08A1A908`, ~3.6 KB | `0x089A5D54`, 62 groups |
| terminator | opcode `0x00` | opcodes `0x02`, `0x17` |

### The small VM (triggers)

The archive at `0x08A1A908` starts with 8 u16 bank offsets; bank = moment, index
= event group. A bank starts with 63 u16 script offsets (bank 2: only 1). They
are not in order, so the table size is the **smallest** offset, not the first.

Opcode 0 stops. `0x01` jumps, and `0x04` and up (except `0x05`) branch, by the
u16 in the last two bytes, forward from the end of the instruction. `0x02` writes
a flag, `0x03` a variable, `0x04` branches on a flag; `0x05` names an event
(u16). Decoded by `flags.py`.

The interpreter advances by the table length, with **no bounds check** on the
opcode byte, and loops while the handler returns `0x110`.

Bank 2..4 scripts of a battle run during it; index = the cutscene group of the
battle's event. Read from the handlers:

| op | branches when |
|---|---|
| `06` unit | the unit passes a set of state checks |
| `07` unit n | the unit is the acting one and its byte +0x101 is n |
| `08` u16 | the u16 at `0x02000000` equals it (a bank 2 script uses it) |
| `09` unit n | the unit's HP is at least n: up to 9 absolute, from 10 percent of the maximum (booted at 100) |
| `0A` unit | the unit passes two state checks |
| `0B` n | +0x101 summed over the units is n |
| `0E` | the selected unit is fallen or absent |
| `0F` | unit 13 exists and a u16 of battle state is 0x140 (purpose unknown) |
| `10` | no enemy is left |

`06` falls through when the unit has fallen, and stops the script when there is
no such unit. A unit operand below 0x80 is a special-unit id, 0xFF the marked
unit. Lengths are in the table at `0x0836D5A4`. Banks 5 and 6 (and 3) run the
engine's own win test afterwards; bank 7 runs when it says won. No opcode tests
where a unit stands.

+0x101 behaves as the unit's turn count (inferred).

**Example, the Llednar battle** (entry 218, event 77, group 26, encounter 54).
Index 26 of bank 3 plays event 78 on unit 2's first turn (the opening lines)
and event 80 when the turn counts sum to 10: the judgemaster arrives and the
script ends the battle (`finish 5`). Booted on a new mission given a copy of
entry 218: with the shipped 10 it ends this way, and with 4 it ends after fewer
turns. Bank 4 plays event 79 (not seen).

`ffta/battle/endings.py` writes such triggers for new battles and moves the archive
(one literal, `0x0800A148`); see [other endings](battles.md#other-endings).

### The cutscene archive

u32 offsets at both levels, **group numbers 1-based**:

```c
group  = base + u32[base + (group_no - 1) * 4];
script = group + u32[group + script_no * 4];
```

A group's script count is its first offset / 4. 62 groups, 233 slots (213
distinct addresses), ending at the dialogue archive `0x089C1484`.

The **event directory** at `0x08A19970` holds `{u8 group; u8 script; u8 bank;
u8 zero}` per entry (index 0 is a dummy) and lists every slot in archive order.

### Where a script ends

A script's **extent runs to the next pointer** (next script or group table), not
to a terminator. `0x02` (returns `0x11E`) and `0x17` (`0x11D`) end one execution
path; code after them is usually a sub-script started by `0x00`/`0x01`. The task
callback at `0x08121FB8` treats both statuses as finished. Up to
three `0xFF` bytes at the end are padding. Six addresses are empty slots.

Walked by extent, all 207 non-empty extents decode: 34,395 instructions.

### Dialogue

`[0x0F, message, speaker, offsets]`. The opcode spawns a task
(`func_0812638C` -> `func_08125A5C`), which calls the text system
(`func_0801174C` with kind 3, the story-archive case of `func_08018028`).

| Operand | Meaning |
|---|---|
| `message` | message id, see the bank rule |
| `speaker` | actor id; ids 2..0x80 with no live actor use `g_table_085273D8[speaker]` |
| `offsets` | box corner, see [movement and dialogue boxes](#movement-and-dialogue-boxes) |

Bank rule (`func_08009A24`, `func_08009A90`):

```c
if (id < 0xF0) { bank = field_02 of this group's event; index = id; }
else           { bank = field_02 of event 0xAA;         index = id - 0xF0; }
```

So the event directory's third byte is the dialogue bank; bank 60 holds shared
generic lines. All 2,432 uses resolve in range. For a live speaker the engine
also adds `func_08125994(object)` to the id; `cutscenes.py` reports the static
mapping.

### Authoring scripts: ffta/scene/scriptasm.py

`assemble(disassemble(x)) == x` for all 213 extents. Operand widths are checked
against the ROM's dispatch table at startup. `apply` rebuilds and relocates the
archive when an extent changes size (repointing `0x081223C0`); `--relocate never`
disables that. An unedited document rebuilds the ROM byte for byte.

```
000B: setmap scene          operand 0: the encounter record's own map
000D: maptype 1
0010: place5 15 3/5 0 1
005B: wait 60
005D: spawn @L006E
@L006E:
006E: camera 152 102 1 130
007C: end
@L007D:                     code continues after end
007D: wait 28
```

### Adding a scene

`ffta/scene/newscene.py` appends an event (234) to the event directory, its script to
the cutscene archive and its lines to dialogue bank slot 40, which no event uses.
No shipped scene changes. All new scenes go in one call (`add_all`), 239 lines at most.

For a scene that starts a battle (booted):

- The script goes in group 61, the generic battles'. From a new group the battle
  hangs at the first attack, even with the shipped bytes.
- It ends with `newscene.BATTLE`, script 61:0 without its two lines. A shorter
  ending hangs at the same place.
- Actors still on the map at `event 3` count as units sent in: `remove_actor`
  them first (the workspace build does this for a `scenes/*.json` scene).
- No opcode gives an item. A mission's reward does.

### Running a script

A script is a task (callback `0x08121FB8`, interpreter `0x08122ABC`): in one
frame it runs instructions until one returns something other than `0x110`. The
opcode table at `0x083A7EE4` has 6 bytes an entry: u16 instruction length, u32
handler.

- A child (`spawn`, `spawn_as`) first runs on the next frame. There are 16
  child slots; two children of one kind below 128 are not both counted.
- `wait n` and `wait_long n` take n + 1 frames. `wait_all`, `wait_kind` go on
  the frame after the last child ends.
- Its position is the u16 at task +0x18, its kind at +0x1A, the next one to run.

Frames a waiting command takes, measured on mGBA over the 233 events
(`python -m research.scene_trace EVENT`):

| command | frames |
|---|---|
| `brightness` | its frames + 4 |
| `volume`, `fade_alpha`, `change_height` | its frames + 2 |
| `volume` of the music alone, none playing | 3 (`func_08127D0C`; a ramp to 0 stops it) |
| `walk_to`, `walk_by` | route 1: last operand + 1; route 0: way / speed + 1 |
| `slide_to`, `slide_by` | mode 1: last operand + 2; mode 0: way / speed + 2 |
| `facing`, `lookat` | 9; a half turn 16, counted from the way the scene record holds: `set_facing` (unit +0x1F) does not change it |
| `camera` | mode 1: amount; 2: way / amount; 0: way / {2,4,6,8}[amount-1]; 3: eased (`func_08128708`) |
| `picture` | delay + fade in + hold + fade out + 5 |
| `clip n`, `animate` | by n: tables in `ffta/scene/stage.py` |

`ffta/scene/stage.py` runs a scene by these rules without drawing it
(`python -m ffta.scene.stage EVENT`). Against the game: 228 of 233 events pass
every place the root script stops (3 of the other 5 are empty slots), and
20,262 of 21,031 waits are within 2 frames. `set_battle`'s operand is an
event.

Poses and paths:

- Animation `n` is action `2n`, or `2n + 1` facing 1 or 2 (2 and 3 mirrored).
  `animate a n 0` plays once, holds the last picture and waits the other
  pictures' durations + 3; another mode loops and waits 3.
  `set_animation a n m` holds picture `m`. `refresh`, a turn, a walk or a path
  put the actor back to standing.
- ROM paths: u32 offsets at `0x08A19D18`, each a u16 count and (x, y) bytes.
  `path_walk a b c`: slot `b & 15`, speed `b >> 4 & 7`, `c` backwards.
  `path_walk_range a b c`: slots `b & 15` to `b >> 4` in turn, speed `c`.
  `path_move a p 0 m`: ROM path `p`, speed `m & 15`, `m >> 4` backwards.
- A path (`0x0809B88C`) sets off from where the unit stands, along the axis of
  each step, to the next tile's middle: about 31 frames a tile at speed 1, wait
  ceil((distance - tiles) / speed) + 3 (distance in 1/32 tiles). A step between
  heights follows the natural spline through (0, z0), (half a tile, the higher
  end), (a tile, z1 + 8) and lands on z1. A climb of two levels or more waits 8
  frames before and after, such a drop 8 before (`path.crouch`).
- `actor_palette a from to frames` (`0x0812682C`): percent, 0 black, 200 white;
  no wait. `actor_palette_set a 1 n` (`0x08126910`, `0x08126764`): each colour
  goes in n frames to the one of its number in palette 15, stone; `a 0 n` back
  to its own (read, no scene uses it). Mission banner: tiles `0x083C11BC`, palettes `0x0841A280` (kind 0)
  and `0x0841A260` (kind 1).
- `weather n` (+0x1CA of `*0x020101F0`; task `0x080BCDF8`, from `0x080BD06C`):
  1 rain (`0x080BCB2C`), 2 snow (`0x080BCC70`), 16 drops at most, x y dx dy in
  1/256 pixel; 0 lets the live ones finish.  Rain: one each 4 frames, down and
  left, faster downward.  Snow: one each 9 frames, swinging from side to side.
  Each is the 8x8 object of tile 129 or 130 of the block `0x083BBC7C`
  (`menu/obj_a`), unit palette 0.
- `setmap` (`0x08122D20`) asks the loader and waits for it: 13..16 frames in
  mGBA, by the map (14 for 18 of 24 maps tried) and by what was on screen (map
  152: 14 in event 2, 16 in event 199). No number of the game holds it; the
  player waits `wait.setmap` (15).
- `mission_banner` (task `0x0812803C`): a count of 128 (`0x081283CE`) starts
  60 frames in; A, newly pressed, ends it once it is 95 or less (`0x081284A8`);
  71 frames follow. 259 frames without A, 164 at the least (mGBA: 170, 179,
  239 and 259 for four rhythms of presses).

- `auto_advance n` (u16 at `0x02002174`) acts on the next box when story flag
  594 is set: it shows 2 frames a letter (a command takes a letter's time, the
  page ends do not) and each page stays `n` frames after `@a` or `@p`, with no
  button taken. Opening and closing add about 51 frames. The box then clears the
  value and the flag.
- `units_pose group update`: groups by the unit's flags (record +0x2A): 0
  none of `0x8000`, `0x2000`, `0x1000`; 1 `0x8000` (enemy); 2 `0x2000`; past 2
  all. With `update` the units march in place (`func_081247B4`, action 10);
  without, those neither lively, badly hurt nor under a status stop looping
  (`func_08124850`). A turn, place or walk also stops it.
- `call_51` (`0x08123848`): sets flag bit 0 at +0x24 of the object at
  `*0x0200F4B0` and sends the panel at `0x0200FFC8` off the screen
  (`func_080A9548`); action 8 of `func_08121A48` clears the bit again. The
  first line of most mid-battle scenes. A scene started from New Game has no
  panel: its screen is the same with `nop` in its place (event 10).
- `judge_entrance` (`0x081239F8`, task `0x0812BA08`): the judge is the unit on
  the map with flag `0x1000`, else unit number `judge` (encounter +0x21, from 1)
  of encounter 29, put on the encounter's `judge_spot`, or with story flag 595
  on the tile of the last `entrance_tile` (stored at `0x020020D0`). It starts
  0x50 height units up and each frame comes down an eighth of the way, at least
  1; every second frame first EVA rises from 0 to 16 (EVB 16: it is added to
  the picture), then EVB falls to 0. It plays animation 18, then 17 once on the
  ground, turns through facings 1, 2, 3, 0 (8 frames each) and takes animation
  14. Sound 200. 102 frames.
- `vanish a` (task `0x0812B7F0`): loads effect `0x15B`, plays sound 221, then
  flips the actor's hidden bit on each of 32 frames, spawning sparks at 0, 10
  and 20, leaves it set and waits for the sparks. Measured: the first flip 25
  frames after the instruction, 73 in all. Needs `clip_open`.
- `leave_scene` (`0x08122D64`, action 12 of `func_08121A48`): sound 162, and
  the sky's gradient ends 3 frames later: the whole sky takes its first
  colour (event 80). `setmap` brings it back.
- `clip_actor a` (`0x08123968`): stores the actor's sprite for the next
  `clip`; no wait, nothing drawn by itself.
- `clip n` (`0x0812397C`, `0x08124FD0`): effect `0x16B + n - 1`, its target by
  the 4 bytes at `0x083A8194 + 4 * (n - 1)` (first byte 5: the `clip_actor`
  one). Routine and work size of effect `0x16B + i` at `0x08395320 + 8 * i`.
- `clip` 48 (unit comes) and 49 (goes): both run `0x0811EA08`, which plays
  effect 357 or 356 (`0x080E3388`). It puts the unit in animation 1, loads its
  tiles (entries at `0x083960A8`), copies the unit's tiles to BG3
  (`0x080DB00C`) and adds BG3 to the screen (BLDCNT `0x3348`, evb 16): eva 0 to
  16 over 20 frames (script `0x083960F8`), the unit shown or hidden, eva back
  to 0 (`0x08396102`). Sparks: particle objects from the lists at `0x083960F0`
  (going, coming; the first from the swap, the second from the start). Song 144
  (`0x0839610C`). The ramp starts 14 (48) or 13 (49) frames after the
  instruction (seen on event 80: the loader and the copy take that long).
- `clip` 5 (`0x0811B1C8`, effect 367; events 59, 192, 193): a light of the map
  goes out. Read in the code: sound record `0x083A69E8` (one, song 486);
  palette script `0x0894C758` over BG colours 81..95 (a mix of each colour with
  `0x194E` over 20 frames, then to black over 90); when its task is gone, tile
  `0x27F` of charblock 0 is filled with pixel 15, colour 159 is made black and
  the entry `0x927F` (literal `0x0811B298`) goes into two rectangles of the
  ground layer's buffer (`0x020091A0 + 0x2000`), records of 12 bytes at
  `0x083A69F0` (u8 left, u8 top, s16 right, s16 bottom): x 21..25 y 34..37, x
  26..27 y 33..35. No map of the screen is copied: the cells show once one is
  made from the buffer again, as the camera moves (`0x08019E84`,
  `0x0801E0DC`) or a window of the map is built (`clip 6`, `0x080D8384`). The
  routine also copies BG colours 80..95 to byte `0x9E` of the effect system's
  state + 12 when its flag `0x20` is set (not followed). Compared with mGBA:
  the palette is the game's on every frame; the script starts 3 frames after
  the instruction (measured); the filled cells show as above; after `clip 6`
  the map's colours have no row 9, so they stay black.
- `clip` 10 and 11 (`0x0811BB08`, effects 372 and 373; events 197, 198 and,
  behind a jump, 26, 41): a round window opens on a picture, the unit of the
  `0x083A8194` record (2) comes down in it, then stands on the map. Loader
  entries `0x083A6B64` / `0x083A6B94` (4 each: colours, the unit's 8 tiles
  `0x0893926C` to tile `0x3F7`, the picture's `0x08937970` / `0x08938624`, its
  map); colour records `0x083A6B24` (BG rows 6 and 7); layouts `0x083A6B54` /
  `0x083A6B5C`, maps `0x088F65D4` / `0x088F6620` (12x12, anchor 48,48).
  - BG2, priority 1: the picture, inside WIN0 only, a circle at the map point
    s16 x, y `0x08149F94 + 4 way` (336,288; 240,224) less the camera. Its
    VOFS is waved by `0x083A6BC4` (2, 12, 2, 128; `0x080D979C`).
  - BG3, priority 0: the unit, model `0x088F1B34` (one cell 2x5, anchor 8,32;
    row 7), mirrored for effect 372. Its position is (x, y + 12), then goes
    by dx `0x08149F9C` (0, -16) and dy `0x08149FA0` (44, 44).
  - Radius 0 to 94 over 40 frames; the unit moves 60 frames after the radius
    starts, over 80; radius back over 40; then when the blend `0x0894DD98`
    (180 frames: 0/16 to 14/16, held, to 16/0) has ended, BG2 and the window go
    off, the map's unit is shown and BG3 fades off it (`0x083A6BC8`, 30).
  - Palette script `0x0894C850` on row 7 (operation 8: each channel `n`
    sixteenths towards white), from the frame before the first blend step;
    the wave moves from the frame after it. Song 487 (`0x083A6BD4`).
  - Compared with mGBA: the first blend step shows 13 frames after the
    instruction (measured); 260 frames of events 197 and 198, no pixel differs
    but the map's animated ones.
- `clip` 14, 15 and 18: `0x0811C2E8` (effects 376, 377, 380), a unit flies to
  its place. The unit is the second byte of its `0x083A8194` record (28, 29,
  32). Its picture is copied to BG3 (`0x080DB00C`), which scrolls so that the
  unit's position goes in a straight line of the screen from a point of the map
  picture (s16 x, y at `0x083A6C18 + 4 * (effect - 0x178)`), 8 px higher, to
  the unit's own, in 90 frames. BLDCNT `0x3748`, steps at `0x0894DD84`: eva 0
  to 14 with evb 16 over 40 frames, held 90, to 16 and 0 over 40; the glide
  starts after the first 40. Then BG3 goes off and the unit is shown. Sound
  events `0x083A6C10` (song 489). The first step is 8 frames after the
  instruction (measured). The routine takes 4 off the height of a unit with
  job `0x51`; not ported.
- `place5 a x/y facing shown` (`0x08122F8C`, `0x08124480`): a low nibble of
  the last byte of 0 leaves the unit hidden, until `show` or an effect.
- `clip` 12 and 13: `0x0811C018` (effects 374, 375), a round window (WIN0,
  circle at 120, 80 by `0x080D9F60`) that hides the map's layers inside it and
  shows BG2 and BG3: the map at the camera (`0x080D8384`) with every entry in
  palette bank 6 (colours `0x088EB4A4`). The rows of BG2 and BG3 wave
  (`0x080D979C`, four records at `0x083A6BF0`: frame step, line step,
  amplitude, phase; only the two vertical ones move). 12: radius 0 to 32 over
  30 frames, 60 held, 30 back, each edge of each line offset by the 20 steps at
  `0x083A6BDC`; sound events `0x083A6C08`. 13: radius to 145 over 60 frames,
  edges still, BLDY by the sequence `0x0894DD64` to black, which stays; sound
  events `0x083A6C00`. The first radius shows 7 frames after the instruction
  (measured: the loaders). The two maps (`0x0801B630`, `0x0801AF08`) are 32x32
  tiles of the map's two 64-wide layer buffers from tile
  `((camera_x & ~7) - 8) / 8`, `((camera_y & ~7) - 48) / 8`; past the
  picture's edge the game shows the map's fill tile (ours wraps; not reached
  by a camera inside the map).
- `restore_screen n` (`0x081235E4`): n not 0 reloads the battle's graphics, 0
  makes the object at `*0x020159CC` + 0x54 if it is missing. No wait.
- `picture delay fade_in n hold fade_out notify` (`0x08123A60`, task
  `0x0812BD4C`): page `n` of `{offset, size, tilemap}` records at `0x083A832C`
  (19; tiles at `0x08A1BEDC`, colours bank 8 from `0x0841A480`) on BG3 over
  everything, BLDALPHA from 0 to 16 and back in linear steps, the screen's
  darkening off meanwhile. `delay` and `hold` are at least 2; it takes them
  and both fades + 5 frames. Page 16 then waits for A.
- `reset_view` (`0x08125938`): fills a background of the map with a black
  tile; units stay. Event 105, before the staff roll.
- `select_unit id n` (`0x0812260C`), no wait, nothing on screen (event 111):
  - `id` 254 or 255 (`n` ignored) flags a clan record `0x400`. With unit 2
    (Marche) on the map: clan slot 0. Else the first unit on the map, in the
    order they were put there, that is not flagged `0x1000`, `0x2000` or
    `0x8000` (254 also passes over special units 4, 9, 10, 12 and 94); if
    that one is not of the clan, nothing is flagged (seen in mGBA,
    `tests/roster_test.py --boot`).
  - any other `id` (the scripts use 128..130) saves which of the battle's 12
    units (`0x02002FC4`) actor `id` is into selection `n` (bytes
    `0x02002178..A`, saved). Not about the clan.
- `bind_selected n a` (`0x08123234`): actor id `a` (128..) now names the battle
  unit saved in selection `n`. `camera_on` (`0x081227F8`) and other lookups resolve ids by
  `0x081255C8`: 255 the flagged clan unit, 128.. the binding, else a unit id.
  A unit that is not there still has the camera sent somewhere: a preview,
  which has no clan, leaves the map (events 112, 122, 139).
- `actor_to_spot a n` (`func_08124560`): a unit not on the map appears on
  deploy tile `n` of the encounter (from 1), facing the first enemy.

What the commands do to the picture:

- The script goes no further after `event` 3 (into the battle), 6 or 14.
- `brightness mode frames level`: level 100 is normal; modes 19 and 49 go
  through black, 35 and 50 through white. `setmap` leaves the screen black until
  a fade; `fade_default` comes back one level a frame.
- `camera` modes 0..2 go straight in (frames - 1) steps; by speed the frames are
  ceil(distance / speed). Mode 3 follows the game's sine table and stops within
  1 px. `camera_on` goes by the actor's tile and that tile's height; for ids
  20..23 not on the map it reads a unit that is not there and leaves the map.
- Slides take floor(distance / speed) frames and keep their height.
- The tile under a position is that of position + 16 (the game's x is the
  tile's middle): a unit slid a few subunits stays on its tile.
- `shake axes size period jitter` (`func_0801DE88`): the camera goes to -size and
  +size by turns every `period` frames.
- `clip` 45 takes map and sky to half brightness over 20 frames, 46 back. 12,
  13, 14, 15, 18, 48 and 49: above.
- `clip` 35..39 and 42..44: `0x0811E1F8` (effects 397..406). Each screen line of
  the two map layers has its own HOFS: odd lines gain 6 pixels a frame, even
  lines lose 6, a line waiting 40 frames at the top and bottom down to 0 in the
  middle (the integer ramp over 80 lines, mirrored). WIN0, a span a line, hides
  what has passed the 512 pixels of the map buffer. 150 frames. 35..39 start in
  place, 42..44 start 660 pixels away, their lines hidden until they move, and
  stop in place. BLDY darkens the map layers, sky and backdrop (not the units,
  BLDCNT `0xEF`) by the sequence `0x083A7314 + 10 * way` (0 to 16 out, 16 to 0
  in, 110 frames) after `0x083A7328 + way` frames (40, 10), and stays. Song
  638 (`0x083A732C`), 0 or 16 frames (`0x08149FB4`) after the lines are set up;
  they are set up 3 frames after the instruction and move on the next. 38 then
  fills tiles x 41..45, y 42..43 of layer 0 with the fill tile (`0x08149FB8`,
  black by then; not ported).
- `clip` 40 and 41: units take other sprite sets (unit record +0x34). 40
  (`0x0811E618`, effect 402; no C in the decomp) takes the three units of its
  `0x083A8194` record (47, 45, 46): a burst of objects over unit i at tick
  `0x08149FC4 + i` (0, 20, 40; object resource `0x084FAAA4`, tile `0x3B1`, OBJ
  palette 6, loader entries `0x083A734C`), song 253 with it (`0x083A7364`), and
  at tick `0x08149FC7 + i` (20, 40, 60) the set u16 `0x08149FCA + 2i` (69, 67,
  65). 41 (`0x0811E7E0`, effect 403), the unit of its record (15): the palette
  script `0x0894C898` over OBJ colours 1..15 adds up to 30 to each channel and
  takes it back (47 ticks), song 496; at tick 10 set 43 and action 16 (+
  facing), which is animation 4 (the game's action numbers are 4 an animation,
  0..3 the facings). Both start 4 (40) and 0 (41) frames after the instruction
  (seen; 40 loads its objects first). The new pictures show 1 (40) or 2 (41) frames
  after the tick.
- `clip` 22 (`0x0811CA70`, effect 384), the unit of its record (22). Loader
  `0x083A6D04`: colours (BG row 6) and 69 tiles of 8bpp. About 12 frames on
  (seen) the unit takes action 24, animation 6, with song 142; 20 frames later
  BG2 (mode 1, affine) shows the model `0x088F104C` (`u16 flags, u16 steps
  at`, cells of 8x12 tiles, byte values in the usual runs; steps `(cell,
  frames)` 4, 4, 20), its point (32, 48) at the unit's position, x plus
  `0x08149FA4[facing]` and y - 38, with song 415. For 28 frames the angle goes
  0 to -128 (256ths of a circle) and the scale follows `u16[28]` at
  `0x083A6D1C` (`0x55` to `0x100`). The blend sequence `0x0894DB48` (BLDCNT
  `0x3B44`, eva 10, evb 16, then evb to 0) adds it over everything; the
  palette script `0x08949F18` adds up to 6 to BG colours 1..95, on what `clip`
  45 left there. 62 frames in all. The layer's matrix is the BG2 shadow
  at IWRAM `0x0300095A`..`0x03000969` (`func_080032F8`); ours are the game's
  frame for frame. Animation 6 adds a card over the head (pictures of 1, 1 and
  20 frames); the first lasts 1 frame counted from the frame it is set. Not
  ported: the frame the layer is on before its matrix is set (two stripes).
- `clip` 47 (`0x0811E934`, effect 409; events 227..232), record kind 2: actor
  9 on every unit of the other side. It runs the casting effect (`0x080E2398`,
  option `0x503`, child `0x080E0E98`) on the caster, then Stop (`0x080E9920`)
  with the loader entries of its second kind, animation 313's (three rings at
  the screen's middle). The child (`0x080E97F4`) goes to one target after 150
  frames and to each next one 50 frames later; BG2 goes off after the last has
  begun. 424 frames: the casting's first frame 14 frames on, Stop's 124
  (seen). Not ported: the child's effect on the target (`0x080DBB14`).
- `clip` 24..28 (`0x0811CDCC`, effects 386..390; events 25, 40, 65, 96, 98),
  record kind 2: the actor of the record on every unit of the other side, hidden
  ones too. Casting effect `0x402` on the caster (`0x080E2398`); 7 frames after
  its last (seen) a window task starts: the map recoloured as by `clip` 12 on
  BG2 and BG3, the units greyed ((30r + 59g + 11b) / 100) in pose action `0xC`
  and under the map layers. A circle at (120, 56) grows 0 to 159 over 90 frames,
  recoloured inside; after 50 more it grows again over 40 with the map as it was
  inside, and the units, one every `u8[8]` at `0x08149FAC` frames from then,
  stand up and take their colours over 12. Sound events `0x083A6D64`. The
  casting starts 14 frames after the instruction.
- `clip` 29, 33, 34 (effects 391, 395, 396, variants of the Ultima, Break and
  Expert Guard routines, [battle engine](battle-engine.md#spell-animations-ours)):
  on the unit of the record (kind 3: the first of the two there is). Their
  pictures begin 16 (33) and 14 (34) frames on (seen on events 65, 93). 29:
  from 14 frames on the unit strikes (game action 7, a sword: animation 21) and
  the particles start at the second event of those pictures; it stands at the
  picture before the first until the end (seen). The weapon (set 124 for this
  unit, animation 1) goes under it and stays up after the clip.
- `clip` 19 (effect 381, `0x0811C860`; 20, 21 share it, test events only), on
  the unit of the record: rays on BG2 added onto the screen (loader
  `0x083A6C7C`, palette scripts `0x0894C7E4`, `0x0894C818`, `0x0894AC90`, blend
  `0x0894D69C`), then the dissolve task `0x080DF31C`: a copy of the unit
  brightened 8/16 towards white is added onto it (weights `0x0839565C`), the
  unit is hidden, a window object cuts the copy from below and sparks rise
  (objects `0x0839562C`, tiles `0x3ED`, `0x3E6`, palette 7). Sounds 373, 343.
  Seen (event 69): the scripts begin 26 frames on, the copy 86, the unit is
  hidden at 104, the clip ends at 183.
- `clip` 20 (effect 382, `clip 19`'s routine; events 41, 207), the unit of its
  record (29). After the loader (`0x083A6C7C`, 26 frames) it runs animation 22
  up to its first event; then rays on BG2 (map `0x088F58EC`, scripts
  `0x0894C7E4`, `0x0894C818`, `0x0894AC90` which adds to the map's colours).
  When the scripts end, BG2 goes off and task `0x0811C50C` lets the pose go on
  to its second event, where it stands; a light on BG3 (map `0x088F469C`,
  script `0x0894C7A4`), and 26 frames on the unit takes sprite set 116 and
  action `0x24`, whose pictures play out. 388 frames, all of it from the
  pictures and the scripts but the loader.
- `clip` 21 (effect 383 of the same routine; events 26, 193, 208), unit 32: no
  pose; rays in the scripts `0x0894A07C`, `0x0894A0B0` from 25 frames on. When
  they end the unit dissolves as under `clip 19` (window and sparks tiles and
  palette from the loader, `0x080DF3C8`), and task `0x0811C6B0` runs: 26 frames
  on, eight objects (`0x08507EE8`) go out from (120, 64) over 44 frames to
  radius 64, turning 2/256 a frame, while the camera moves to (56, 208) over 40;
  then they close over 44. 231 frames.
- `clip` 23 (`0x0811DDF0`, effect 383; events 30, 209), kind 1: both units of
  the record (10, 2). After the loader (`0x083A7248`, 22 frames) the first
  takes action `0x58` (animation 22, song `0x083A72B0`); 20 frames later two
  spark objects (`0x083A7278`, pictures `0x084F29F8` sequences 0, 1) at 11
  right and 31 above the unit; 12 later a light on BG2 there (map `0x088F4E9C`,
  script `0x0894C93C`, blend `0x0894D69C`); 130 later both units are gone. The
  task ends with the script: 278 frames.
- `clip` 30 (`0x0811D4A0`; events 98, 215), kind 1: the second unit of the
  record (14, 81) replaces the first. After the loader (`0x083A6DC4`, 42
  frames) the first takes action 60 and stands at its pose's event; 20 frames
  later (`0x0811D218`) two window discs (radius 24 and 16, closing over 28) cut
  a white ring out of BG3 32 above the unit, with a burst (`0x083A6E24`, blend
  `0x0894D690`); 10 after it ends, the second part of Holy's pillar
  (`0x080E5310`), screen fixed; 20 into it the units are swapped (the game
  drops a frame there). 280 frames.
- `clip` 31 (`0x0811DA64`; events 100, 217, 218), kind 1: the record's unit
  (81) goes. After the loader (`0x083A6EB4`, 36 frames) rays turn on BG3 (model
  `0x088F1B54`, 60 frames, script `0x0894C9B0`) with the map flashing and the
  unit's flash (`0x080DBB14`); the dissolve (`0x080DFA70`, `clip 21`'s window
  and sparks at tiles `0x372`, `0x36B`) puts the unit on BG3; 25 frames on it
  rises 16 and whitens 8/16 over 150 among sparks (`0x083A6F2C`), its shadow
  shrinking; then a light (map `0x088F53DC`, blend `0x0894DDBC`) 24 above it
  and bursts (`0x083A6FD4`, `0x083A6FEC`, `0x083A7004`), the second of which
  cuts the unit away. 495 frames.
- `clip` 1..4 (`0x0811AF98`; events 26, 34, 41, 69, 188..191, 193..196): a
  crystal of the map goes (points `0x083A69A4`, cells of the props layer
  `0x083A69B8`). After the loader (17 frames) a white layer on BG2 shows
  inside its picture's pieces, window objects (`0x08507828`, sequence from
  `0x083A69B4`), its weight rising over 60 frames; then the cells are cleared,
  the map flashes (`0x08949F18`) and the weight falls over 28 among sparks
  (`0x083A68C8`). 126 frames.
- `clip` 6 (`0x0811B2A0`; events 26, 34, 41, 59, 69, 193): the map in the
  colours of `clip` 12 inside a circle at (120, 80) growing to 145 over 60
  frames, after 6 frames of loading; the map keeps them. 70 frames.
- `clip` 7 (`0x0811B3B0`; same events): the map's own colours back. After 15
  frames five window objects (`0x083A6A24`) wipe upwards while window 0 rises
  to lines 128, 96, 64, 32, 0 at its frames 39..87 (tables `0x08149F88`,
  `0x08149F8D`). 106 frames.
- `clip` 8 (`0x0811B764`; events 26, 34, 59, 69, 193): a light (map
  `0x088F4D34`, 30 by 5 tiles) on BG2, each of its lines on four of the screen
  (`0x083A6ACC`), added over everything while its colours rise and turn white
  (script `0x0894C770`); then BLDY 16: the screen stays white until a script
  sets the brightness. 257 frames.
- `clip` 9 (`0x0811B888`; events 41, 190, 194..196): a ring of colour
  `0x396D` about the map point (208, 264), twice as wide as high, between two
  windows (outer to 120 over 40 frames, the hole 8 frames later to 120 over
  32, rising 5); after 20 frames it and the units fade over 20 (blend
  `0x0894DDAC`), and the units are hidden. 55 frames.
- `clip` 32 (`0x0811DBCC`, effect 392; events 101, 219), kind 1: both units of
  the record (74, 78) appear. After the loader (`0x083A711C`, 15 frames) a
  light on BG3 (map `0x088F668C`, blend `0x0894DDD0`) comes down from 16 above
  the place over 60 frames with six sparks (`0x083A7170`); when both are done,
  a burst on BG2 10 above it (map `0x088F46F0`, blend `0x0894D690`, script
  `0x0894CB14`, one object `0x083A7200`), and 60 frames on the units show. 140
  frames.
- `clip` 50 (`0x0811EA68`; event 10), on the unit of the record: it uses a
  Potion. Casting effect 12 (`0x080E2398`), whose child `0x080E174C` puts the
  unit in the casting pose; at the pose's event the icon of item 362 stands
  over it (32 px up, 16 for a small unit), 30 frames on particles burst
  (object `0x083959D4`, loader `0x083957E0`, sounds `0x08395B8C`,
  `0x08395B3C`) and the icon blinks for 6; then animation 247 (`0x08105D40`).
  193 frames on event 10. Tables: `scene/effects/use_item/`.
- `clip` 51 (`0x08120724`; event 2): the Grimoire cinematic (a book in the
  sky, seals, five pages of drawings), 2688 frames, drawn from
  `scene/effects/grimoire_*/`. Tasks: `0x0811EF58` (the book; children
  `0x0811ED40`, `0x0811EE48`), then `0x0811F5E0` (window shapes,
  `0x0811F28C`), then `0x081204A8`: a title (`0x0811F95C`), a drawing as a
  shadow wiped in and out (`0x0811FFD8`, `0x0811FD74`) and four small drawings
  on it (`0x08120398`) a page. The title's words stay in BG2 to the next one.
- `show_bg01 0` hides the map's two layers (display bits `0x300`); the sky and
  the units stay.
- Shadow (`func_08097F04`): the pictures of animations 0, 3, 4 and 32 hold it;
  under any other it is its own object (tile 296) on the tile's ground. None for
  ids 31 and 64..70, or after `actor_flags id 0 0`. `place` and `spawn_actor`
  give ids 77..80 the same flag (`func_081242A0`, `0x081243DA`); `place5` does
  not.
- A walk uses the standing action + 2 and has a shadow (tile 296, 16 px wide,
  rows -4..3, colour 1 of the unit's palette); a timed `slide_by` also walks.
- Actors 128 and up: id - 128 is the place among the loaded encounter's units
  flagged `0x8000` (`func_08124CE8`), or a unit `place` made under that id.
- `place a x/y facing nibbles job` (`func_081242A0`): the job (above 1) goes to
  a unit it makes; one already there under that id keeps its own. `python -m ffta.ui.stageview EVENT FRAME out.png` draws a
frame ([drawing](maps.md#on-screen-in-a-scene)).

### Playing one scene

`ffta/scene/preview.py` makes an image whose New Game plays one scene; the
editor's **Preview this scene** button (Scenes, Scenes in the game) runs it in a
window of its own (`ffta/ui/player.py`, mGBA core, no sound).

```sh
python -m ffta.scene.preview EVENT out.gba
```

- Event 1's directory entry is pointed at the scene.
- A script that does not start with `setmap` gets a battle (its own
  `set_battle`, else its group's nearest), that map and units, and the clan
  members it names on the deployment tiles.
- Not reproduced: story flags, where units stood mid-battle. Some shipped
  scenes therefore stand still after a few lines.
- All 233 shipped events boot with something drawn (130 is empty, 135 only a
  spawn); not compared with the game played up to them.

### Movement and dialogue boxes

Booted in a replaced opening with Marche (actor 2).

**Position.** `walk_to`, `slide_to` and `teleport` take tiles; `walk_by`,
`slide_by` and `move_by` take subunits, 32 a tile (`walk_by 2 64 0 ..` is two
tiles). One tile of x goes down-right on screen, one of y down-left.

**Facing** 0 is +y (front, down-left), 1 is -x (back, up-left), 2 is -y (back,
up-right), 3 is +x (front, down-right).

**Speed** is subunits a frame: 1, the shipped scripts' usual value, is a tile in
32 frames; 64 crosses a tile in half a frame. Measured on `walk_to`, which
holds the script until the actor arrives. Its `route` operand: 0 and 1 both
walk, difference not seen.

**Gestures.** `animate a n mode` and `set_animation a n mode` draw sprite action
`2 * n`, plus 1 when the actor faces 1 or 2 (seen: 8 raises an arm, from either
side). `n` is the `action` of `spritewrite export` halved, so what a number
shows depends on the sprite set; set 112 and 117 clones have only their donor's.
`animate` waits for the animation, `set_animation` does not;
`set_animation a 0 0` stands again. `mode` 0 plays once, 1 repeats until the
actor is changed (booted with `refresh`). Marche's 8 is the raised arm in
picture 0 and looks like standing from picture 1 on.

**At the same time.** `spawn @label` runs the code there beside the script, up
to its `end`; `wait_all` waits for it. Booted: a turn runs during a walk
started this way, and `wait_all` goes on as the walk ends.

**Box corner** (third operand of `message`):

| value | box |
|---|---|
| 128 (also 0, 64) | top left |
| 130 | top right |
| 144 | bottom left |
| 146 | bottom right |
| 164 | top right; not told apart from 130 |

These and 0, 64 drew correctly; 7, 56, 63, 132 and 160 tear the box apart. The
shipped scripts use only 128, 130, 144, 146 and 164. The corner does not follow
the speaker. `message_centered` draws text without a box, `notice` a titled box.

### Jumps and labels

`0x19` (jump), `0x00`/`0x01` (spawn) and `0x64`..`0x6A`, `0x6C`..`0x71`
(branches) end in an i16 distance from the end of the instruction. `scriptasm`
writes it as `@name` and recomputes it. A line added before `@name:` is skipped
by jumps to it; one added after it runs.

**Group bases must be 4-byte aligned** (the offset table is read with a 32-bit
load) or the game freezes. The rebuild pads with `0xFF`.

### The 114 opcodes

The names `scriptasm` writes.
Evidence: **screen** (35) seen in the emulator; **handler** (77) read from the
handler; **unclear** (2) handler read, purpose unknown. Operand types: `nib` is
two 4-bit values written `x/y`; `keep` is a byte where 0xFF means unchanged;
label operands are `i16`.

| op | name | operands | what it does | evidence |
|---|---|---|---|---|
| `00` | `spawn_as` | `u8 i16` | start a child script of this kind at the label | handler |
| `01` | `spawn` | `i16` | start a child script (kind 128) at the label | screen |
| `02` | `end` |  | end this script | handler |
| `03` | `wait_kind` | `u8` | wait for child scripts of one kind (255 any) | handler |
| `04` | `wait_all` |  | wait for every child script | screen |
| `05` | `stop_children` |  | release all 16 child script slots | handler |
| `06` | `brightness` | `u8 u8 u8` | brightness task: mode, frames, level; waits | handler |
| `07` | `fade_default` |  | run screen transition 15 and wait | handler |
| `08` | `blend_on` |  | write 0, 3, 16, 0 to the blend registers | handler |
| `09` | `blend_off` |  | clear the blend registers | handler |
| `0A` | `actor_blend` | `u8 u8` | actor semi-transparent on or off (needs `blend_on`) | screen |
| `0B` | `fade_alpha` | `u8 u8 u8` | interpolate the two BLDALPHA weights over frames; waits | handler |
| `0C` | `setmap` | `map` | load a map | screen |
| `0D` | `leave_scene` |  | sound 162, drop the scene's raster effects (sky gradient) and wait | screen |
| `0E` | `show_bg01` | `u8` | set or clear display bits for BG0 and BG1 | handler |
| `0F` | `message` | `u8 u8 u8` | dialogue: text, speaker, flags | screen |
| `10` | `auto_advance` | `u16` | frames after which the next message turns itself; needs story flag 594 | screen |
| `11` | `message_centered` | `u8` | centred message | screen |
| `12` | `notice` | `u8` | notice box | screen |
| `13` | `to_title` |  | return to the title screen (end of game) | screen |
| `14` | `await_signal` | `u8` | wait for a completion nothing here starts; unused | handler |
| `15` | `wait` | `u8` | wait frames | screen |
| `16` | `wait_long` | `u16` | wait frames, 16-bit | handler |
| `17` | `finish` | `u8` | set the scene control mode and end the script | handler |
| `18` | `event` | `u8` | named event or transition | handler |
| `19` | `goto` | `i16` | jump to the label | screen |
| `1A` | `set_flag` | `u16 u8` | set or clear a story flag | handler |
| `1B` | `set_var` | `u16 u8` | write a story variable; unused | handler |
| `1C` | `queue_scene` | `u16` | append a scene to the queue (4 entries, unchecked) | handler |
| `1D` | `set_byte_2190` | `u8` | write the same byte to 0x02002190 and 0x02002191 (a world-map flow state) | unclear |
| `1E` | `set_location` | `u8` | make a world map location the current one | handler |
| `1F` | `place` | `u8 nib u8 nib u8` | create an actor on the map | screen |
| `20` | `place5` | `u8 nib u8 u8` | create an actor, shorter form | screen |
| `21` | `actor_to_spot` | `u8 u8` | put an actor on encounter position n | handler |
| `22` | `remove_actor` | `u8` | destroy an actor (0: all, 255: the marked unit), then wait | handler |
| `23` | `show` | `u8` | clear the actor's hidden bit | screen |
| `24` | `hide` | `u8` | set the actor's hidden bit | screen |
| `25` | `facing` | `u8 u8 u8` | turn with animation; waits | screen |
| `26` | `lookat` | `u8 u8` | turn the first actor towards the second; waits | handler |
| `27` | `animate` | `u8 u16 u8` | actor, animation, mode; waits | screen |
| `28` | `refresh` | `u8` | redraw the actor from its unit's facing | handler |
| `29` | `set_facing` | `u8 u8` | write the facing byte, no redraw | handler |
| `2A` | `restore` | `u8` | current HP and MP back to maximum | handler |
| `2B` | `actor_palette` | `u8 u8 u8 u8` | tint an actor for a number of frames | screen |
| `2C` | `actor_palette_set` | `u8 u8 u8` | fade an actor to stone: actor, 1 (0: back), frames | screen |
| `2D` | `set_unit_bit` | `u8 u8 u8` | set or clear bit n at unit +0xE8; n 0 also zeroes HP, MP; n 47 keeps it on the deploy screen | handler |
| `2E` | `move_by` | `u8 i16 i16 i16` | add to the actor's position: x, y, height | screen |
| `2F` | `teleport` | `u8 keep keep` | put on a tile; keep leaves a coordinate | screen |
| `30` | `actor_flags` | `u8 u8 u8` | actor, group, value: bits of actor +0x30; nothing visible on a standing actor | unclear |
| `31` | `set_animation` | `u8 u16 u8` | change animation without waiting | screen |
| `32` | `reset_palette` | `u8` | restore the actor's own palette | handler |
| `33` | `spawn_actor` | `u8 u8 u8 u8 u8 u8 u8 u8` | type, unit, three tiles: first free one | handler |
| `34` | `select_unit` | `u8 u8` | save a unit into selection slot 0..2; 254, 255 pick a clan unit and mark it | handler |
| `35` | `bind_selected` | `u8 u8` | bind saved selection n to an actor binding | handler |
| `36` | `recruit` | `u8` | offer a story character a place in the clan | handler |
| `37` | `mark_unit` | `u8` | set bit 0x100 of unit +0x28 | handler |
| `38` | `change_height` | `u8 u16 u8 u16` | raise or lower an actor over time; waits | handler |
| `39` | `slide_by` | `u8 i16 i16 u8 u16` | actor, dx, dy, mode, speed; waits | screen |
| `3A` | `slide_to` | `u8 i8 i8 u8 u16` | the same towards a tile; waits | handler |
| `3B` | `nop8` | `u8 u8 u8 u8 u8 u8 u8` | does nothing; unused | handler |
| `3C` | `nop6` | `u8 u8 u8 u8 u8` | does nothing; unused | handler |
| `3D` | `walk_by` | `u8 i16 i16 u8 u8 u16` | actor, dx, dy, facing, route, speed; waits | screen |
| `3E` | `walk_to` | `u8 u8 u8 u8 u8 u16` | actor, x, y, facing, route, speed; waits | screen |
| `3F` | `path_line` | `nib nib u8` | straight path x/y to x/y into a path slot | handler |
| `40` | `path_line_from` | `u8 nib u8` | the same from the actor's tile | handler |
| `41` | `path_walk` | `u8 u8 u8` | actor walks a cached path; waits | handler |
| `42` | `path_walk_range` | `u8 u8 u8` | the same, repetitions from a nibble range; waits | handler |
| `43` | `path_join` | `nib u8` | join two cached paths into a third | handler |
| `44` | `path_move` | `u8 u8 u8 nib` | move an actor along a path; waits | handler |
| `45` | `path_load` | `u16 u8` | load a path from the ROM into a slot | handler |
| `46` | `camera_on` | `u8 u8 u8` | camera to an actor: mode, amount | handler |
| `47` | `camera` | `u16 u16 u8 u8` | camera to x, y: mode, amount | handler |
| `48` | `maptype` | `u8` | map scene type | handler |
| `49` | `restore_screen` | `u8` | nonzero: rebuild the scene graphics and compact the roster if pending | handler |
| `4A` | `spawn_encounter_units` |  | build the encounter's units and put them on the map | handler |
| `4B` | `bgm` | `ff` | music | screen |
| `4C` | `sfx` | `u16 u8` | sound effect | handler |
| `4D` | `volume` | `u8 u16 u8` | fade volume: level, frames, channels; waits | handler |
| `4E` | `load_units` |  | build the units of the scene | handler |
| `4F` | `units_pose` | `u8 u8` | set a pose or state on a group of units: selector, mode | handler |
| `50` | `mission_banner` | `u8` | the "Mission:" banner; waits | screen |
| `51` | `call_51` |  | hide the battle's view object and panel for a scene; no wait | handler |
| `52` | `clear_law_marks` |  | clear per-battle law flags on units | handler |
| `53` | `set_battle` | `u16` | select a battle entry by id | handler |
| `54` | `weather` | `u8` | weather | handler |
| `55` | `shake` | `u8 u8 u8 u8` | shake the map: axis (1 x, 2 y, 3 both), distance, period, jitter | screen |
| `56` | `shake_off` |  | stop shaking | handler |
| `57` | `clip_open` |  | load the battle effect system; waits | handler |
| `58` | `clip_close` |  | unload it; waits | handler |
| `59` | `clip_actor` | `u8` | actor the next effect is about | handler |
| `5A` | `clip` | `u8` | play effect n (1-based) | screen |
| `5B` | `clip_wait` |  | wait for the effect, then free it | handler |
| `5C` | `gate` | `u16` | an animated gate, repeated n times | screen |
| `5D` | `entrance_tile` | `u8 u8` | tile for the next `judge_entrance` with flag 595 | screen |
| `5E` | `judge_entrance` |  | the judge drops in, fading; waits | screen |
| `5F` | `vanish` | `u8` | an actor flickers out; inside `clip_open`; waits | screen |
| `60` | `wait_key` |  | wait for a button; waits | handler |
| `61` | `var13_done` |  | if variable 13 is 1: clear it and signal the deploy screen | handler |
| `62` | `picture` | `u8 u8 u8 u8 u8 u8 u8 u8` | full-screen card: delay u16, fade in, picture, hold u16, fade out, wait (staff roll) | screen |
| `63` | `reset_view` |  | clear the scene's video buffers, wait the countdown | handler |
| `64` | `if_unit_ok` | `u8 i16` | branch if the unit passes two state checks | handler |
| `65` | `if_flag` | `u16 i16` | branch if the story flag is set | handler |
| `66` | `if_unit_bit` | `u8 u8 i16` | branch if bit n of unit +0x28 is set | handler |
| `67` | `if_above_21b4` | `u8 i16` | branch if the byte at 0x020021B4 is greater | handler |
| `68` | `if_location` | `u8 i16` | branch on the location in the current slot (0: any of 1..6) | handler |
| `69` | `if_battle_bit0` | `i16` | branch if bit 0 of the battle entry's +8 is set | handler |
| `6A` | `unless_battle_bit1` | `i16` | branch if bit 1 of it is clear | handler |
| `6B` | `nop` |  | does nothing; unused | handler |
| `6C` | `if_unit_free` | `u8 i16` | branch if the unit passes five state checks | handler |
| `6D` | `if_no_enc22` | `i16` | branch if the encounter's byte +0x22 is 0 | handler |
| `6E` | `if_var13` | `i16` | branch if story variable 13 is 1 | handler |
| `6F` | `if_hp_above` | `u8 u8 i16` | branch if HP is above n (10 and up: percent) | handler |
| `70` | `if_none_left` | `i16` | branch if no eligible unit remains | handler |
| `71` | `if_first_choice` | `i16` | branch if the first menu choice was taken | handler |

Seen booting: `place5` hung a scene for a special unit that `load_units` had not
built, `place` builds it; `to_title` shows "Link broken" before the title.

Operand notes:

| Opcode | Note |
|---|---|
| `0x06` | no-op when the scene mode is 3 |
| `0x36` | 4 Ritz, 9 Babus, 10 Ezel, 12 Shara, 94 Cid; see [recruitment](game-data.md#recruitment) |
| `0x5F` | without `clip_open` before it, or with an actor it cannot take, the game hung |
| `0x12` | bit 7 of the operand picks the category; index is then operand - `0x80` |
| `0x18` | `0x0A` set Marche's name, `0x0B` clan name, `0x0E` save; 3, 6, 7, 9 also exist |
| `0x2F` | 1 tile = 32 subunits |
| `0x48` | the handler switches on 0..6; scripts also use 7 and 8, effect unknown |
| `0x4B` | song-table index (see "Script audio ids are song-table indices" in [audio](audio.md#script-audio-ids-are-song-table-indices)); `0xFF` = scene default, encounter record `+0x26` |
| `0x4C` | u16 song-table index; third byte picks the player (`0xFF` -> 1, `2` -> 1, `4` -> 2) |
| `0x54` | only 0, 1, 2 are used |

The unit of `0x15` is read as frames (60 = 1 s); not proven.

Data Crystal's `:Scripting` page is a second source for operand meanings. Treat
it as unverified: 5 of its 72 lengths are wrong.
