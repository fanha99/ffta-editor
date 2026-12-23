# Own scene player (all tasks done but 7, in part)

Play a cutscene in the editor, drawn in Python, without the mGBA core, beside
the preview that runs the game on mGBA ([playing one
scene](../formats/scripts.md#playing-one-scene)).

What it adds over mGBA: no core to install, step and jump to a script line, show
an edit without building a ROM. What it costs: an approximation; mGBA stays the
reference during development and the final check.

Shipped scenes (211 non-empty slots) use 109 opcodes and nearly every one mixes
movement, camera and effects: the player skips what it lacks and lists it.

## Data

The player takes its data through one interface, with three sources:
`ffta/scene/romdata.py` (a ROM image), `ffta/scene/assetdata.py` (an exported
folder; `--assets FOLDER` on `ffta.ui.stageview` and `ffta.ui.stageplayer`) and
`ffta/scene/wsdata.py` (a workspace's edits over its `.ffta/original`, no
build; what the editor's quick view uses, compared with the built image by
`tests/review_test.py`). On unedited data ROM and folder give the same pictures
over events 1..233. `assets/engine/` holds what no other exporter wrote (opcode
lengths, event directory, OAM objects, palettes, box and banner tiles, paths,
sines, skies, names).

Sound and spells: `engine/play.bin` and `play.tsv` (`ffta/playdata.py`) hold the
bytes the spell and scene routines and the spell writer use, each block at its
ROM address, and `audio/` holds the sound
([editable files](../formats/audio.md#editable-files)); put into an otherwise
empty image, all 454 songs and the animations come out as from the ROM. A
workspace applies its edited songs and spell colours and tiles on that image.

Open:

- Quick view: edited songs, `[battle N:M]` lines and the events of
  `survive`/`defeat`/`protect` endings are not shown; the build's refusals are
  not repeated.
- The `player` numbers above are measured or guessed, not read from the game.

### What play.bin holds

482,973 bytes, recorded by reader; 2,824 of them only by the scene effects.

| Kind | Bytes | Editable export before the conversion |
|---|---|---|
| tile data, LZ77 (`spell:load_sequence`, `assets`) | 326,619 | `spells/tiles/*.png` |
| tile data, stored | 4,992 | the same |
| palette colours | 4,742 | `spells/palettes.tsv` |
| tile block and palette heads | 1,178 | none |
| object cells and their offsets (`spell:object_cell`) | 51,832 | none |
| loader records (`spell:load_sequence`, `assets`) | 48,178 | none |
| BG map runs and heads (`spell:_runs`, `map_cell`, `screen_map`) | 14,878 | none |
| particle object records (`spell:object_entry`) | 7,916 | none |
| palette scripts (`spell:scripts`, `_commands`) | 7,356 | none |
| animation steps (`spell:steps`) | 6,444 | none |
| animation table (`assets:read_animations`) | 2,728 | none |
| blend sequences, sound records, unit pose events | 1,855 | none |
| other colour blocks, per-routine and scene tables, numbers | 4,255 | `numbers.tsv` for the numbers |

The packed tile data comes back byte for byte from the PNG pixels: the game's
packer takes the nearest longest match at least 2 back (359 of 359 blocks).

## Numbers

`scene/numbers.tsv` of an export or workspace (`ffta/scene/numbers.py`): `name`,
`value`, `where`, `what`. `rom` rows are instruction immediates (the waits and
moves of `clip` 14..28, 35..44, `vanish`, `judge_entrance`, `leave_scene`); the
build writes a changed one over its instruction and refuses a value that does
not fit. `player` rows were measured on mGBA or are ours (frames of `clip` and
waiting actions, loader leads, banner, weather, shadows); a build ignores them.
An edited `swipe.speed` was compared in mGBA: 92..97% of the pixels, ours 3
frames off in the poked scene. The other `rom` rows are read back only.

Still in the code: ids the routines name (animations, poses, the casting of
`clip 24..28`, whose other colours `engine/play.bin` would lack), camera
speeds, `NOBODY_AT`.

## Effect files

`scene/effects/<name>/` (`ffta/scene/effectfiles.py`): what one `clip` effect
reads that `spells/` does not hold, a TSV a table or palette and a PNG a run of
tiles. An effect module declares its parts; export, build (changed values only,
refused when they do not fit) and reading (ROM or files) follow from that.
`ffta/scene/effectparts.py` has the parts whose records are not one row each
(object cells and steps, palette scripts, blend weights, maps) and a spell
player that draws from their values; `ffta/scene/shows.py` lists the effects
played that way (`clip` 20, 21, 23, 32), which need no line in `stage.py` or
`stageview.py` of their own.

## Tasks

Each ends in something to see or test, compared with mGBA frames.

| # | Task | Opcodes, content | Done when |
|---|---|---|---|
| 1 | **Done** (`ffta/scene/stage.py`): interpreter, no drawing | jumps, `spawn`, waits, branches, flags; state of actors, camera, map, box; time in frames | every shipped script runs to its end; trace of a scene |
| 2 | **Done** (`ffta/ui/stageview.py`): still frame | `setmap`, `load_units`, `place*`, facing, show/hide; map layers over units | the opening's first frame matches |
| 3 | **Done** (`ffta/ui/stagebox.py`): dialogue box | `message*`, font, box corner, portrait, name, key waits | a line matches |
| 4 | **Done** (`path_move`, `path_walk_range` with task 5): movement | `walk_*`, `slide_*`, `move_by`, `teleport`, `path_*`, walk animation | positions match frame by frame |
| 5 | **Done** (`ffta/scene/stage.py`): gestures | `animate`, `set_animation` | poses match |
| 6 | **Done** (`shake` in `stagefx.py`, without its jitter): camera and fades | `camera*`, `brightness`, blends, `shake` | frames match through a pan and a fade |
| 7 | **In part** (`ffta/ui/stagefx.py`: mission banner, actor palettes, `weather`, `actor_blend`; `stageclip.py`: `clip` 45 and 46; `ffta/scene/portalfx.py`: 12 and 13; `clipfx.py`: 48 and 49; `flyfx.py`: 14, 15 and 18; `swipefx.py`: 35..39 and 42..44; `changefx.py`: 40 and 41; `gleamfx.py`: 22; `greyfx.py`: 24..28; `unitfx.py`: 29, 33, 34; `beamfx.py`: 19; `castfx.py`: 47; `usefx.py`: 50; `picture`, `reset_view`) | the other `clip*`, `notice` | per effect |
| 8 | **Done** (`ffta/ui/stageplayer.py`, "Quick view" button): in the editor | play, pause, step, run from a line, current line marked | plays in the editor, beside the mGBA preview |
| 9 | **Done** (`ffta/sound/mixer.py`, "Sound" box): sound | `bgm`, `sfx`, `volume` | heard |

## Compared with the game

`python -m research.scene_shot EVENT FRAME out.png` puts mGBA's screen, ours
and the differences side by side. Measured when each task was written (`animate` waits 2,956 of 2,971; path waits 90 of 134 (`path_walk`), 28 of 49 (`path_move`)):

| what | match |
|---|---|
| frames with nothing moving, fading or boxed | 97..100% of the pixels |
| fade level | 95% of frames exact, 99.2% within 1/16 |
| `camera` | 96.2% of frames within 2 px, 69% exact; 277 of 285 waits within 2 frames |
| `camera_on` | 91.7% within 2 px, 88% exact; 182 of 199 waits |
| walks and slides (7 followed frame by frame) | every frame within 2 px |
| dialogue box (81 frames, paired by script position) | 57 exact, 12 within 60 pixels |

## Unknowns

- Not drawn: `clip` other than 12..15, 18..29, 32..50 (battle animations; many also darken
  or cover the map, so frames around them differ). Where `weather` drops fall is ours; only their look is the game's.
- The colours of the `clip` 12, 13 window (`0x088EB4A4`) are read from
  `engine/play`: no edit of them is offered.
- Staff roll page 16 waits for A in the game; a preview goes on.
- A preview's clan is New Game's (`clan.py`), not what a story has by then.
  Where `camera_on` names a unit that is not there the game moves off the map
  (events 112, 122, 139); ours stays, on purpose, so the scene can still be
  read; only actors 20..23 are followed off.
- Sound is compared by number only, not with mGBA's audio; a battle scene's
  music from before it is not started.
- Many path waits are 16 frames longer in the game (`0809B88C`, not
  decompiled).
- The step rhythm of walks and jumps follows the game's code, not compared
  frame by frame.
- Shadows: actor 78 (events 3, 4) has none in the game, we draw one; some
  standing units cast a separate one where we have animation 0; which units take
  the wide one is from watching.
- In events 115, 117 and 168, id 128 is not the encounter's first unit in the
  game.
- `spawn_actor` and the prop of actors 20..23 are not checked on screen.
- Mission banner: kind 2 (events 56, 77) shows nothing; whether kind 1 waits
  longer than 197 frames; its icon and name with a mission taken.
- About 100 camera moves start one frame later in the game.
- Box: letters appearing one by one, its opening, the arrow's bobbing, `@g`
  icons are not drawn. 6 of the shipped 1,426 messages lead to no text in the
  scene's bank (events 116, 118, 122, 175, 177) and show nothing.
- Some standing units still move (event 9).
- `select_unit` walks our actors in the order they were first named, the game
  its units in the order they were put on the map.
- `vanish`: the sparks are not drawn (up to 250 pixels differ).
- `judge_entrance`: the shadow under the blended judge stays ours to see, the
  game's is covered; up to 90 pixels differ while it fades in.
- `@%0` (the player's name) is not written in the box; its time is counted.
- A box that turns itself: its opening and closing frames are measured (within
  2 frames on 48 of 49 boxes of events 101..105, 4 on the other).
- One marching unit of event 47 (Marche) is out of step with the game.
- `lookat` and `change_height` are not confirmed
  ([scripts](../formats/scripts.md#movement-and-dialogue-boxes)).
- A mid-story scene's starting state is approximated, as today.
