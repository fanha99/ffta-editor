# Developer and agent notes

Running from source, the command-line tools and the repository layout. For using
the editor, see the [README](../README.md); what is done and what is not,
[status](status.md).

## Requirements

- Python 3.8+ and `pip install -r requirements-ui.txt` (PySide6, NumPy). The
  command-line tools and the extraction need only NumPy.
- A Final Fantasy Tactics Advance (USA) ROM you dumped yourself, SHA-1
  `4ac05441f4de70a4ec3dd932116346c61b8783d9` (16 MiB, `AFXE`, version 0), copied
  to `rom/Final Fantasy Tactics Advance (USA).gba`. The workspace, the campaign
  builder, the demos and the tests read it there (`FFTA_ROM` or `--rom PATH` name
  another); the other tools take its path as an argument. Every address in this
  repo is for that image; `extract_all.py` refuses another.
- `capstone` only for `research/disasm.py`; the mGBA core for boot tests and the
  scene preview ([third-party programs](../thirdparty/README.md)).

### On Linux

Tried on Ubuntu 26.04 in WSL only, with Python 3.14.

```sh
sudo apt install python3-venv libegl1 libgl1 libdbus-1-3 libfontconfig1 \
    libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 \
    libxcb-keysyms1 libxcb-shape0 libpulse0
python3 -m venv ~/ffta-venv && source ~/ffta-venv/bin/activate
pip install -r requirements-ui.txt
```

These are what Qt's libraries link to. Also, as wanted: `mgba-qt` (play test),
`python3-tk` and `pulseaudio-utils` (window and sound of
`python -m ffta.gfx.spells play`). The boot tests and the scene preview need
the [libretro core](https://buildbot.libretro.com/nightly/linux/x86_64/latest/mgba_libretro.so.zip)
unpacked to `thirdparty/mGBA/libretro/mgba_libretro.so`.

## Open FFTA Editor (the window)

In a terminal in the repository folder:

```sh
python -m ffta.ui                      # then New workspace or Open workspace
python -m ffta.ui projects/MyMod       # a folder directly
```

**New workspace** (*Tạo workspace*) wants an empty folder; **New from modded
ROM** edits on top of someone's mod ([limits](workspace.md#on-top-of-a-mod)); a
ROM built by a workspace [opens again](workspace.md#opening-a-built-rom).

Each page has a search box, **New…** (*Mới…*), **Duplicate** (*Nhân đôi*) and
three lists: the game's records, yours, and the game's you changed. The window
writes to the workspace's files; drawing is done in your own programs, after
**Export to edit…** (*Xuất để sửa…*) puts the game's file there
([layout](workspace.md#layout)). The pages, the files they write and their
limits: [mod-app](design/mod-app.md).

## Look at pictures (the viewer)

```sh
python -m ffta.view                    # the ROM in rom/; or a ROM, or a workspace folder
```

Portraits, unit sprites, screen pictures, tile sheets and icons put together as
on screen, with the tile, ROM address and other users of every dot. Nothing is
written ([design and limits](design/picture-viewer.md)). Not in the `.exe`.

## Build the editor as one program

```sh
pip install -r requirements-ui.txt pyinstaller
python release/make_exe.py             # build/exe/FFTA Editor.exe and FFTA-Editor.zip
```

PyInstaller builds for the system it runs on. On Windows: one program that
needs no Python; the zip adds
[a note for its user](../release/README.txt). It holds no game data: the user picks
their own ROM, and puts mGBA in `thirdparty/mGBA/` beside the exe for play test.
With a ROM in `rom/`, the build runs the new exe once: workspace, every page, a
scene and a spell with sound, export. What is left out to keep it small is in
`release/editor.spec`: a new import of one of those needs its line removed.

On Linux the same command writes `build/exe/FFTA Editor` and
`FFTA-Editor-linux-x86_64.tar.gz`; PyInstaller also needs `objdump`
(`binutils`). The program takes system libraries from the build machine, so it
asks for that machine's glibc or newer: 2.43 when built on Ubuntu 26.04. For
older systems, build on the oldest one to support (same steps; on 22.04 the
floor would be 2.35, not tried). PySide6 itself asks for 2.34.

## Layout

Run everything from the repository root; a module runs as
`python -m ffta.<folder>.<name>`, and its docstring gives its arguments.

| Folder | Holds |
|---|---|
| `ffta/` | `workspace.py`, `campaign.py` (every tool's edits in one build), `savefile.py`, `extract_all.py`, `modfile.py`, `modreport.py`, `shipped.py` (a file of an export from the ROM) |
| `ffta/core/` | ROM building, patches (IPS, BPS), containers, compression, `literals.py` (every pointer into a region), `find_callers.py` |
| `ffta/strings/` | game text, dialogue, font |
| `ffta/field/` | maps and terrain, Tiled, maps from pictures |
| `ffta/battle/` | encounters, new missions, endings, laws, AI |
| `ffta/scene/` | cutscene scripts, the scene player, the clan, story flags |
| `ffta/gamedata/` | jobs, abilities, items, missions, names, the world map |
| `ffta/gfx/` | portraits, sprites, screens, icons, spells |
| `ffta/pic/` | the picture library: tiles, pieces, frames, PNG |
| `ffta/sound/` | songs, samples, the mixer |
| `ffta/ui/`, `ffta/view/` | the editor, the picture viewer |
| `research/` | probes, disassembly, comparisons with mGBA |
| `release/`, `demo/`, `tests/`, `docs/` | the `.exe` build, test content, test suites, notes |

## Tests

```sh
python tests/test.py                   # list the suites
python tests/test.py all [--boot]      # --boot also runs images in mGBA
```

`ffta/` never imports from `tests/`. No tool or test writes to your ROM.

### Boot tests

```sh
python -m research.make_mod  "path/to/rom.gba" OUTDIR
python tests/boot_test.py "path/to/rom.gba" OUTDIR --demo --sav "path/to/rom.sav" --recomp ffta/core/mgba.py
```

`make_mod.py` writes one `.gba` per mechanism, including deliberately broken
controls ([results](boot-tests.md)). `RECOMP` names another emulator.

## Dump, change, apply

`ROM` stands for the path of the ROM. The sheet tools (`stats`, `ai`, `laws`...)
also write a `.bps` or `.ips`, by the name of the output.

```sh
python -m ffta.strings.dialogue  dump  ROM assets/text/dialogue.txt
python -m ffta.strings.dialogue  apply ROM assets/text/dialogue.txt build/mod.gba
python -m ffta.scene.scriptasm   ROM dump  -o assets/scripts/cutscenes.txt
python -m ffta.scene.scriptasm   ROM apply -i assets/scripts/cutscenes.txt --rom-out build/mod.gba
python -m ffta.gamedata.stats    ROM dump  assets/stats
python -m ffta.gamedata.stats    ROM apply assets/stats build/mod.gba
python -m ffta.battle.ai         dump  ROM assets/ai              # and apply ROM assets/ai OUT
python -m ffta.gfx.spells        dump  ROM assets/spells          # and apply ROM assets/spells OUT
```

- Text and scripts may be any length: each tool decides whether the edit fits in
  place or the archive must move. Jumps are written as `@labels`; one typed as a
  number makes `scriptasm` refuse an insertion in the middle of that extent.
- `stats.py` covers jobs, abilities, items, missions, recruit pools, the story
  recruits' jobs, clan level rewards and gifts. A row past the last one with a
  `copy` column adds a job, ability or item. Which animation an ability plays is
  its `animation` column.
- The dialogue dump also has the lines of generic battles (`[battle entry:line]`;
  a new battle's entry has none until you add them) and shop, pub, law, item and
  ability text (`[table N:M]`, `[fixed N:M]`).

### A mod as one folder

```sh
python -m ffta.workspace create projects/MyMod
python -m ffta.workspace export projects/MyMod stats       # files to edit with any program
python -m ffta.workspace build projects/MyMod              # build/mod.gba, .bps, .ips
python -m ffta.modreport their.gba -o report.txt           # what a mod changes (--full, --asm)
```

Layout and rules: [workspace.md](workspace.md).

### Portraits

```sh
python -m ffta.gfx.portraits export ROM mypics             # indexed PNGs
python -m ffta.gfx.portraits import ROM mypics out.gba
```

Keep the exported palette to edit colour numbers, or use any colours and get a
new palette ([graphics](formats/graphics.md#own-palettes)). The same goes for
unit sprites.

### Sprite sheets

```sh
python -m ffta.gfx.sheets assets/sprites                   # or: ... assets/sprites 2 88
python -m ffta.gfx.sheetimport assets/sprites/002 out.gba
```

Edit `sheet.png`, keeping its size. Import writes the tiles in place and names
what else shares them; it refuses a pixel outside the original OAM objects and
two colours for one tile pixel. Extracting again overwrites edited sheets.

### New unit sprites

```sh
python -m ffta.gfx.spritewrite ROM export 88 goblin        # PNGs and frames.tsv
python -m ffta.gfx.spritewrite ROM build 248 88 goblin out.gba
```

Redraw the pictures at any size up to 24 tiles, move them with `x y`, add or
drop frames in `frames.tsv`; then give a job or special unit the new set
(`stats.py`). In a campaign: `"sprites": [{"set": 248, "donor": 88,
"dir": "goblin", "build": true}]`
([graphics](formats/graphics.md#writing-unit-sprites)).

### Adding a battle mission

```sh
python -m ffta.battle.newbattle "rom.gba" battles.json out.gba     # or .bps, .ips
```

```json
{"battles": [{
  "name": "Night Raid",
  "description": "A lone Goblin is loose@nin the streets of Cyril.",
  "location": 2,
  "mission": {"gil": 2000, "fee": 200},
  "encounter": {"template": 298, "deploy": [[11, 6]],
                "units": [{"copy": [32, 1], "level": 1, "x": 10, "y": 6}]}
}]}
```

Only `name` is required. `template` (default 41) is the battle mission to copy;
`mission` takes the columns of `missions.tsv`; `encounter` takes `template`,
`map`, `objective` 0..3, `bgm`, `deploy`, `deploy_limit` and `units`
(`copy` [encounter, index], `job`, `level`, `x`, `y`, `facing`, `id`). `location` is
1..30. Other endings: `"survive": {"turns": 9}` wins after 9 turns (with `"unit": 2`,
Marche's turns only); `"defeat": 40` wins when unit 40 falls, or with
`{"unit": 40, "hp": 50}` drops below half HP; `"protect": 8` loses the mission
when unit 8 falls. A unit becomes special unit n with the `id` key of its entry
in `units` ([other endings](formats/battles.md#other-endings)).
[guide.md](guide.md) has the recipes and traps. To combine with other edits, name the spec as `new_battles` in a
campaign (below) ([battles](formats/battles.md#adding-a-battle)).

### Building a campaign

```sh
python -m ffta.campaign campaign.json out.gba               # or .bps, .ips
```

```json
{"stats": "stats", "laws": "laws", "worldmap": "world", "battles": "battles",
 "ai": "ai", "spells": "spells",
 "dialogue": "dialogue.txt", "scripts": "cutscenes.txt",
 "portraits": "portraits", "screens": "screens", "redrawn_screens": "title",
 "maps": ["mymap"], "encounter_maps": {"30": 163},
 "new_battles": "battles.json"}
```

Each value is what that tool's `apply` or `import` reads, relative to the JSON
file; every key is optional. `maps` are `mapdata.py` directories and become ids
163 onwards. The build stops if two steps change the same byte, and lists
battles whose script names a unit their encounter lacks
(`python -m ffta.battle.actors rom.gba out.gba` does that for any built ROM).

### Music

```sh
python -m ffta.sound.midisong "rom.gba" voices 24               # instruments of a song
python -m ffta.sound.midisong "rom.gba" import tune.mid 24 out.gba
```

Slots 0..49 are music; script `bgm` takes the slot number.

### A save further into the story

```sh
python -m ffta.savefile set new.sav later.sav --place 2=18 --here 18 --date 1/1 --done 3 --data mymod
python -m ffta.savefile set new.sav story.sav --story 4 --place 12=21 --data mymod
python -m ffta.savefile set new.sav unit.sav --data mymod --item 163=1 --unit 5.item1=163 --unit 5.level=12 --ability 5.9=mastered --unit 5.reaction=9
```

### A test scene of your own

```sh
python demo/make.py build/demo/demo.gba               # or .bps
python demo/make_mod.py                               # the same scene as a .fftamod
python demo/quest.py build/quest/quest.ips            # a two-part quest, see its docstring
python demo/quest_mod.py                              # the same quest as a .fftamod
```

New Game goes straight to a new garden map, where two new characters (Bip and
Na) talk. The pictures are written to `build/demo/art` on the first run; edit or
replace them (same sizes) and run again.

## What you get

```sh
python -m ffta.extract_all ROM
```

Each stage prints what it produced beside the figures of our known-good run.

| Path | Contents |
|---|---|
| `assets/maps/NNN/` | each map (1..162): tiles, layers, palette, terrain (as pictures: `ffta.field.render_maps`) |
| `assets/sprites/NNN/` | each unit sprite set as one `sheet.png`: a row an action, its pictures in order, the unit at the same point of every cell; `sprite.json`, `frames.tsv` |
| `assets/portraits/`, `icons/`, `screens/`, `font/` | portraits, item icons, menu and title pictures, the font |
| `assets/screens/banks/` | screen pictures put together (piece banks, piece lists, menu tilemaps): a `sheet.png` and `bank.json` each |
| `assets/spells/`, `scene/` | spell and scene data ([spells](formats/battle-engine.md#editable-spell-data), [scenes](design/scene-player.md#data)) |
| `assets/engine/` | scene data that nothing else exports |
| `assets/stats/`, `names/`, `laws/`, `world/`, `battles/`, `units/`, `ai/`, `clan/`, `learn.tsv` | the tables, as in a [workspace](workspace.md) |
| `assets/dialogue.txt`, `scripts.txt`, `music/` | dialogue, cutscene scripts, songs as MIDI |
| `assets/audio/` | the sound as [editable files](formats/audio.md#editable-files), and an index of all 454 songs |
| `assets/terrain/`, `palettes/`, `blobs/`, `text/`, `encounters/`, ... | what `extract_all` reads to check the formats, as JSON |

It is for looking at and for checking the formats: the editor and the players draw
from the ROM or a workspace, never from here.

Every PNG is indexed (palette) with its clear colour marked.

## Provenance

Formats come from reading [`shubshub/fftadecomp`](https://github.com/shubshub/fftadecomp)
and other projects for *facts* (addresses, struct layouts, stream grammars) and
from disassembling the ROM. **That repository carries no licence**: none of its
code is copied, every codec and parser in `ffta/` is ours. Before redistributing
work derived from it, ask its author. Other projects and their licences:
[related work](related-work.md).
