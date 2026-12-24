# Workspace: one folder per mod

```sh
python -m ffta.workspace create projects/MyMod         # empty: under a second
python -m ffta.workspace export projects/MyMod stats   # the game's files, to edit them
python -m ffta.workspace status projects/MyMod
python -m ffta.workspace build  projects/MyMod         # build/mod.gba .bps .ips
```

The ROM is `rom/Final Fantasy Tactics Advance (USA).gba`; `--rom PATH` or
`FFTA_ROM` name another, such as a [mod](#on-top-of-a-mod).

Also `diff`, `restore`, `check`, `play`; `python -m ffta.workspace` lists them.
The folder holds game data: do not commit or share it (share `build/mod.bps`,
or the `.fftamod`).

## Layout

A workspace holds only what is edited; every other file is the ROM's. The files
are those `extract_all` writes to `assets/`, by the same functions
(`ffta/export_assets.py`, `ffta/shipped.py`). Whatever reads a workspace takes a
file from the folder, else from the ROM, sheets row by row
(`ffta/core/files.py`; an assets folder reads itself).

To edit a file in another program, put it there first: `export DIR FILE`, a
folder (`maps/005`, `stats`) or nothing for everything (about a minute), or
**Export to edit…** (*Xuất để sửa…*) in the window, on the toolbar and on the
pages of pictures, songs and maps. A file already there is not touched, and one
exported but not edited is no change.

A workspace made before 2026-12-24 has every file of the game and
`.ffta/original/`. When next opened, the files that were not edited are taken out
of it, and that folder; edits, added files and files the program does not know
stay. Needs the ROM.

| Path | Edit | Format |
|---|---|---|
| `mod.json` | name, author; `"campaign"` takes `sprites`, `encounter_maps`, `redrawn_screens`, `music_voices` as in `ffta/campaign.py` | |
| `stats/`, `laws/`, `world/`, `battles/`, `ai/` | cells; in `world/` also the [name pictures](formats/graphics.md#world-map-words) | [game data](formats/game-data.md), [battles](formats/battles.md) |
| `names/` | `ui.tsv` (abilities, menus; rows past the end add names), `units.tsv` (jobs, items), `characters.tsv` (story characters), `people.tsv` (the 725 random names of units who join: ids 0..309 Hume, Bangaa, Nu Mou, Moogle; 310..499 Viera; 500..724 monsters) | `ffta/gamedata/names.py` |
| `stats/jobs.tsv`, `items.tsv`, `abilities.tsv` | a row past the end with a `copy` column adds a record | [game data](formats/game-data.md#new-jobs-items-and-abilities) |
| `learn.tsv` | entries of the race learn lists | [game data](formats/game-data.md) |
| `scenes/X.json` | new scenes: `name`, `script`, `text`, `battle`; a mission says `"event": "<name>"` | [scripts](formats/scripts.md#adding-a-scene) |
| `units/units.tsv` | units of shipped encounters; a unit number one past the end adds one, kind `-` deletes one (not in encounter 29, the judges) | `ffta/battle/unitsheet.py` |
| `scene/` | `numbers.tsv`: the scene player's numbers; only `rom` rows are built. `effects/`: the [data of battle effects](design/scene-player.md#effect-files) | [design](design/scene-player.md#numbers) |
| `spells/` | `palettes.tsv`, `tiles/*.png`, `numbers.tsv`, `player.tsv` (the player's only) | [battle engine](formats/battle-engine.md) |
| `dialogue.txt`, `scripts.txt` | text lines, script blocks | [text](formats/text.md), [scripts](formats/scripts.md) |
| `portraits/`, `screens/` | indexed PNGs; `screens/banks/<name>/sheet.png` is a screen picture put together: edit it rather than loose tiles | [graphics](formats/graphics.md) |
| `sprites/NNN/sheet.png` | the whole set as one picture; keep its size; other colours make [a palette of its own](formats/graphics.md#own-palettes) | [tools](tools.md#sprite-sheets) |
| `tilesets/tNN.png` | pictures added as tile sets; only the maps made from them are built | [writing](formats/writing.md#an-empty-map-from-a-tile-set) |
| `maps/NNN/` | replaces shipped map NNN | [maps](formats/maps.md) |
| `maps/newX/` | added as map 163, 164... in name order; copy a map folder | [writing](formats/writing.md) |
| `sprites/NNN/` | a shipped set is edited in `sheet.png`; a single picture put here under its `spritewrite export` name is written too. A folder named by a `"sprites"` entry is a new set, not an edit of NNN | [graphics](formats/graphics.md#writing-unit-sprites) |
| `audio/` | samples (WAV), voices, key tables, song table and tracks | [audio](formats/audio.md#editable-files) |
| `music/NN.mid` | song slot NN; an imported song loops from its start | [audio](formats/audio.md) |
| `new_battles.json` | new missions | [tools](tools.md#adding-a-battle-mission) |
| `.ffta/`, `build/` | the program's own | |

For reference only: `spells/animations.tsv`, `screens/index.json`, `screens/**/*.json`, `icons/`, `font/`, `engine/`,
`sprites/NNN/sprite.json`. Whole maps as pictures: `python -m
ffta.field.render_maps ROM FOLDER`.

## What reads it

The window reads a file from the folder if it is there, else from the ROM, as the
game's own values (`Workspace.find`, `was`, `files`), so a workspace cannot be
opened without it. Scenes, spells and sound are played from the ROM with the workspace's
edits built into it in memory, and the world map window reads the workspace's
files over the ROM's.

## What counts as a change

Each file in the folder is compared with the ROM's. `.ffta/files.jsonl` keeps the
size and SHA-1 of the ROM's and what the last look found, so only a file whose
size or time changed is read again; it is made again when missing or damaged. A
program that writes other bytes of the same size and keeps the old time is not
noticed. The first file of `spells/data/` or `scene/data/` takes 20 to 40 s to
compare; the result is kept in the temporary folder (`ffta-parts/`).

| State | Meaning | Build |
|---|---|---|
| modified | differs | only values that differ from the ROM are written |
| added | `maps/newX/`, `tilesets/tNN.png`, a new `music/NN.mid`, `scenes/X.json`, `new_battles.json`, files of a `"sprites"` folder | included |
| unknown | a name the program does not know | ignored, with a warning |
| readonly | a reference file was changed | ignored, with a warning |

A file that is not there, or a row a TSV lacks, means no change; `restore DIR
FILE` takes an edited file or folder out. The build reports each kind of
file that fails, and writes nothing if any does.

## Opening a built ROM

```sh
python -m ffta.workspace open projects/MyMod/build/mod.gba projects/Again
```

In the window: **Open .fftamod or built ROM**. A build with edits carries them
in the image as a `.fftamod`, in free space the game never reads (block
`FFTAMOD1`, `ffta/modfile.py`), so the image opens like one: the same files, and
building them gives the same bytes. The original ROM, or the modded image the
workspace was made on, is still needed.

- Refused: an image changed after it was built (another patch, a hex edit), and
  one built before images kept the edits. `unknown` and `readonly` files are not
  in it.
- Whoever gets `mod.gba` or `mod.bps` can open and edit the mod. `"embed": false`
  in `mod.json` leaves the edits out.

## On top of a mod

```sh
python -m ffta.workspace create projects/OnMod --rom path/to/mod.gba
```

In the window: **New from modded ROM** (*Tạo từ ROM đã mod*). The modded image
is then what the workspace is compared with and built on; `mod.json` keeps its
SHA-1 as `base_sha1`, and another image is refused.

- Making one takes about 10 s: the tables, texts, maps and pictures are read once,
  and an image they cannot be read from is refused.
- Accepted: a USA image whose code still holds the shipped addresses of the
  tables and archives the tools use (`FOUND_BY` in `core/build.py`), with free
  space left before `0x08E00000`. New data goes after what the mod keeps there.
- `build/mod.bps` applies to the modded image, not to the original ROM. No
  `.ips` above 16 MiB. A `.fftamod` opens only on the same image.
- Checked with FFTA GG Beta 0.993: every extracted sheet applies back without
  changing a byte; edited and test-quest builds boot to the first scene (their
  new content not seen in the game). Not followed there: it moved the job
  requirement table to `0x08A39940`, zeroed the law calendar and rewrote the
  law-list routine `0x0802DA00`.
- Maeson does not fit ([reading a modded image](formats/game-data.md#reading-a-modded-image)).

## What a mod changes

`python -m ffta.modreport MOD.gba [-o FILE] [--full] [--asm]` compares an image
with the shipped ROM (about a minute): records by sheet, pictures, maps and music
that differ, addresses in the code that changed, changed code by routine (named
from [code-map](code-map.md)), blocks written over free space, and shipped data
by block. It warns when the code reads a table the tools still look for at its
old place. It says where code changed, not what the change does.

## Not covered

- Removing a unit, removing an asset from the game.
- Item icons (read only).

## Git

A workspace can be a git repository. `create` writes `.gitignore` (`.ffta/`,
`build/`) and `.gitattributes` (no line-end rewriting); names starting with a
dot are not part of the mod. The assets come from the ROM: do not push them to a
public repository, share the `.fftamod` instead.

## `.fftamod`

```sh
python -m ffta.workspace save projects/MyMod [mine.fftamod]   # default: build/MyMod.fftamod
python -m ffta.workspace open mine.fftamod projects/Theirs    # a new workspace
```

A zip of the changes only: `mod.json` (with the ROM's SHA-1; `removed` is always
empty now and not read), the changed and added rows of each TSV (matched by its leading columns),
the changed blocks of `dialogue.txt` and `scripts.txt`, and every other changed
or added file whole. `unknown` and `readonly` files are not saved. A sprite or
portrait PNG may use any colours: the build gives it
[a palette of its own](formats/graphics.md#own-palettes). With the exported
palette, a portrait keeps the shipped one even when a unit is given another.
