# Own scene player

Plays a cutscene in the editor, drawn in Python without the mGBA core, beside the
preview that runs the game on mGBA ([playing one
scene](../formats/scripts.md#playing-one-scene)): nothing to install, pause, step
and jump to a script line, edits shown without building a ROM. It is an
approximation; mGBA stays the reference and the final check.

All shipped scenes play; what is not drawn is under [Unknowns](#unknowns).

| part | does |
|---|---|
| `ffta/scene/stage.py` | the interpreter: script, waits, flags, actors, camera, fades, boxes; no drawing |
| `ffta/scene/*fx.py`, `shows.py`, `effectparts.py` | the `clip` effects ([list](../formats/scripts.md#running-a-script)) |
| `ffta/ui/stageview.py`, `stagebox.py`, `stagefx.py`, `stageclip.py` | the picture: map, units, box, banner, weather, tints |
| `ffta/sound/mixer.py` | songs and sounds |
| `ffta/ui/stageplayer.py` | the "Quick view" window |

## Data

The player takes its data through one interface, with two sources:
a ROM image and a workspace (`--workspace DIR` on `ffta.ui.stageview` and
`ffta.ui.stageplayer`), both read by `ffta/scene/romdata.py`; nothing is drawn
from `assets/`. For a workspace `ffta/scene/built.py` builds its edits into an image in
memory (`Workspace.image`, kept until a file changes; without the laws, world
map and AI steps) and reads that, following the tables a build moves. The
editor's quick view uses it; `tests/review_test.py` sets it against the whole
build. The pub of the world map is drawn from the same data. An export's `engine/` holds what no other exporter wrote (opcode
lengths, event directory, OAM objects, palettes, box and banner tiles, paths,
sines, skies, names). A unit's
picture is cut out of `sprites/NNN/sheet.png` object by object (`sprite.json`
and `frames.tsv` say where); there are no PNGs of single pictures.

Sound and spells: `spells/` (tiles, palettes, numbers, `data/`), `scene/data/`
and `audio/` are put into an otherwise empty image of the ROM's size
(`ffta/playdata.py`; [spell data](../formats/battle-engine.md#editable-spell-data),
[sound](../formats/audio.md#editable-files)); all 454 songs and the animations
come out as from the ROM. That checks the exported files; the players take sound
and spells from the ROM or the built image.

An edit the build refuses stops the quick view, with the build's message.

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
`clip 24..28`, whose other colours the exported data would lack), camera
speeds, `NOBODY_AT`.

## Effect files

`scene/effects/<name>/` (`ffta/scene/effectfiles.py`): what one `clip` effect
reads that `spells/` does not hold, a TSV a table or palette and a PNG a run of
tiles. An effect module declares its parts; export, build (changed values only,
refused when they do not fit) and reading (ROM or files) follow from that.
`ffta/scene/effectparts.py` has the parts whose records are not one row each
(object cells and steps, palette scripts, blend weights, maps) and a spell
player that draws from their values; `ffta/scene/shows.py` lists the effects
played that way, which need no line in `stage.py` or `stageview.py` of their own.

## Compared with the game

The frame drift between the game and ours is that of the run: message boxes and
the mission banner count the taps of A from their own start, the game from the
frame the scene began. A change that moves them moves the drift a test uses.

`python -m research.scene_shot EVENT FRAME out.png` puts mGBA's screen, ours
and the differences side by side. Measured when each part was written:

| what | match |
|---|---|
| frames with nothing moving, fading or boxed | 97..100% of the pixels |
| fade level | 95% of frames exact, 99.2% within 1/16 |
| `camera` | 96.2% of frames within 2 px, 69% exact; 277 of 285 waits within 2 frames |
| `camera_on` | 91.7% within 2 px, 88% exact; 182 of 199 waits |
| walks and slides (7 followed frame by frame) | every frame within 2 px |
| waits of `animate`, `path_walk`, `path_move` | 2,956 of 2,971, 90 of 134, 28 of 49 |
| dialogue box (81 frames, paired by script position) | 57 exact, 12 within 60 pixels |

## Unknowns

- Not drawn: the jitter of `shake`.
- Map tile animations run 2 frames off the game's in one frame pair of every
  animation step (seen in events 59, 192, 193 before any `clip`).
- The places of rain and snow come from another random generator than the game's.
- The `player` [numbers](#numbers) are measured or guessed, not read from the game.
- The colours of the `clip` 12, 13 window (`0x088EB4A4`) are read from
  `scene/data/`: no edit of them is offered.
- Staff roll page 16 waits for A in the game; a preview goes on.
- A preview's clan is New Game's (`clan.py`), not what a story has by then.
  Where `camera_on` names a unit that is not there the game moves off the map
  (events 112, 122, 139); ours stays, on purpose, so the scene can still be
  read; only actors 20..23 are followed off.
- Sound is compared by number only, not with mGBA's audio; a battle scene's
  music from before it is not started.
- Path waits are within 4 frames of the game's (`path_walk` speed 1 down a
  level runs 1..2 frames long there, speed 2 a little short); the crouch
  pictures of a high jump are not drawn, nor jumps over a tile (none shipped).
- The step rhythm of walks and jumps follows the game's code, not compared
  frame by frame.
- Shadows: some standing units cast a separate one where we have animation 0;
  which units take the wide one is from watching.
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
- A box that turns itself: its opening and closing frames are measured (within
  2 frames on 48 of 49 boxes of events 101..105, 4 on the other).
- One marching unit of event 47 (Marche) is out of step with the game.
- `lookat` and `change_height` are not confirmed
  ([scripts](../formats/scripts.md#movement-and-dialogue-boxes)).
- A mid-story scene's starting state is approximated.
