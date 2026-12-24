# Developer and agent notes

Running from source, the command-line tools and the repository layout. For using
the editor, see the [README](../README.md).

[`status.md`](status.md) lists what is done and what is not.

## Requirements

- Python 3.8+ - **standard library only** for extraction (the PNG writer is
  ours; Pillow is not needed)
- A Final Fantasy Tactics Advance (USA) ROM you dumped yourself, SHA-1
  `4ac05441f4de70a4ec3dd932116346c61b8783d9` (16 MiB, `AFXE`, version 0),
  copied to `rom/Final Fantasy Tactics Advance (USA).gba`. The workspace, the
  campaign builder, the demos and the tests read it there (`FFTA_ROM` or
  `--rom PATH` name another); the other tools take its path as an argument

Every address in this repo was derived against that exact image. Against any
other revision the offsets point at the wrong bytes, so `extract_all.py` checks
the hash first and refuses to continue.

`capstone` is needed only for `research/disasm.py`, which is for further
reverse-engineering, not for extraction.

## Open FFTA Editor (the window)

In a terminal in the repository folder (here `E:\FFTA-MOD`):

```sh
pip install -r requirements-ui.txt     # once
python -m ffta.ui                      # then New workspace or Open workspace
```

The first time, press **New workspace** (*Tạo workspace*) and choose an empty
folder; the ROM is read from `rom/`. `python -m ffta.ui projects/MyMod` opens a
folder directly. To edit on top of someone's mod, press **New from modded ROM**
([limits](workspace.md#on-top-of-a-mod)). A ROM built by a workspace
[opens again](workspace.md#opening-a-built-rom).

It edits jobs, abilities, items, special units, missions, dialogue and portraits,
in English or Vietnamese: edit, check, play test, export a patch, save a
`.fftamod`. Each page has a search box, **New…** (*Mới…*), **Duplicate**
(*Nhân đôi*) and three lists: the game’s records, the ones you added and the
game’s records you changed. **Missions** (*Nhiệm vụ*) → **New…** adds a pub battle or a dispatch:
each starts as a copy of a shipped one; place enemies and start tiles by
clicking the map, and choose how the battle ends. **Laws**, **Law calendar** and **Penalties** (*Luật*, *Lịch luật*, *Án phạt*) edit what
each law forbids and its penalty, the seven 20-day calendars and the four
penalty tiers. **Scenes** (*Cảnh*) writes what is played before a new battle:
lines of dialogue and characters placed and moved, as a list of steps; a battle
takes one under “Opening scene”. The first list of **Scenes** edits the
shipped scenes: each line has an Edit button opening its own form (the command
from a list, a box per operand, characters by name, dialogue chosen by number
and written on the Dialogue page); lines are added, moved and removed. **Preview this scene** (*Xem cảnh này*), there and on
**Scenes in the game**, plays it in a window ([limits](formats/scripts.md#playing-one-scene);
it needs the mGBA core, `thirdparty/README.md`). **AI** edits the rule each effect is judged by. **World map**
(*Bản đồ thế giới*) edits places, towns and clans. **Maps** (*Bản đồ*) copies a shipped map
or makes one from a picture, and paints heights and terrain flags. **Map tiles** (*Bộ tile bản đồ*)
shows the game's tile sets, adds a picture as one, and starts an empty map with a set. **Screens**, **World map pictures**,
**Unit sprites**, **Spell tiles** and **Songs** each show their files and replace one with a file
of yours. The window writes to the workspace's files; drawing is done in your own
editor, and what has no page is edited in the files: **Export to edit…** (*Xuất
để sửa…*) puts the game's there ([layout](workspace.md#layout)).

## Look at pictures (the viewer)

```sh
python -m ffta.view                    # the ROM in rom/; or a ROM, or a workspace folder
```

Shows portraits, unit sprites, screen pictures, tile sheets and icons put
together as on screen, in any palette the game uses them with. Under the
pointer: the tile, its ROM address and every other picture that shows it. The
**Tile** tab greys the tiles no picture shows. A workspace is built to memory
and its changed pictures are marked, with before and after; **Reload**
(*Nạp lại*) after saving a file. Nothing is written
([design and limits](design/picture-viewer.md)). Not in the `.exe`.

## Build the editor as an .exe

```sh
pip install -r requirements-ui.txt pyinstaller
python release/make_exe.py             # build/exe/FFTA Editor.exe and FFTA-Editor.zip
```

One Windows program that needs no Python; the zip adds
[a note for its user](../release/README.txt). It holds no game data: the user picks
their own ROM, and puts mGBA in `thirdparty/mGBA/` beside the exe for play test.
With a ROM in `rom/`, the build runs the new exe once: workspace, every page, a
scene and a spell with sound, export. What is left out to keep it small is in
`release/editor.spec`: a new import of one of those needs its line removed.

## Layout

Run everything from the repository root; a module runs as
`python -m ffta.<folder>.<name>`.

| Folder | Holds |
|---|---|
| `ffta/core/` | ROM building, patches, containers, compression |
| `ffta/strings/` | game text, dialogue, font |
| `ffta/field/` | maps and terrain |
| `ffta/battle/` | encounters, new missions, laws, AI |
| `ffta/scene/` | cutscene scripts, story flags |
| `ffta/gamedata/` | jobs, abilities, items, missions, world map tables |
| `ffta/gfx/` | pictures, portraits, sprites, spell graphics |
| `ffta/sound/` | music and samples |
| `ffta/` | `campaign.py`, `savefile.py`, `extract_all.py` |
| `research/` | probes and reverse-engineering scripts |
| `release/` | the build of the editor's `.exe` |
| `demo/`, `tests/`, `docs/` | test content, test suites, notes |

## Run it

```sh
python -m ffta.extract_all "path/to/Final Fantasy Tactics Advance (USA).gba"
```

Each stage prints what it produced and compares against the figures from our
known-good run, so you can tell immediately whether you got the same thing.

Tests live in `tests/`; `ffta/` never imports from them. One line per suite:

```sh
python tests/test.py all           # round trips and checks
python tests/test.py all --boot    # also boots images in mGBA
```

For the write side:

```sh
python tests/selftest.py "path/to/Final Fantasy Tactics Advance (USA).gba"
```

That makes real edits, emits both patch formats, and re-reads the modified ROM
with the same readers. It never writes to your ROM, and it does not run the
game.

To edit dialogue, scripts and data, dump, change, apply:

```sh
python -m ffta.strings.dialogue  dump "path/to/rom.gba" assets/text/dialogue.txt
python -m ffta.scene.scriptasm "path/to/rom.gba" dump
python -m ffta.scene.scriptasm "path/to/rom.gba" apply --rom-out build/script.gba
python -m ffta.sound.tracks    "path/to/rom.gba"
python -m ffta.gamedata.stats     "path/to/rom.gba" dump  assets/stats
python -m ffta.gamedata.stats     "path/to/rom.gba" apply assets/stats build/mod.gba
python -m ffta.battle.ai        "path/to/rom.gba" dump  assets/ai
python -m ffta.battle.ai        "path/to/rom.gba" apply assets/ai build/mod.gba
python -m ffta.gfx.spells    dump  "path/to/rom.gba" assets/spells
python -m ffta.gfx.spells    apply "path/to/rom.gba" assets/spells build/mod.gba
python -m ffta.sound.midisong  "path/to/rom.gba" export 24 build/song.mid
python -m ffta.sound.midisong  "path/to/rom.gba" import build/song.mid 24 build/mod.gba --sample 0=voice.wav
python -m ffta.savefile  info "path/to/rom.sav" --data mymod
```

`stats.py` covers jobs, abilities, items, missions, recruit pools, the story recruits' jobs, clan level
rewards and clan skill gifts. A row past the last one with a `copy` column adds a job,
ability or item. `ai.py` changes when the computer picks an ability
for one of its effects; `spells/assets.py` recolours spell animations and redraws their tiles (which animation
an ability plays is `stats.py`'s `animation` column). The dialogue dump includes the lines of the
generic battles as `[battle entry:line]`; a new battle's entry has none until
you add them (lines 1..6 are one remark in six wordings, by the speaker's race).
Shop, pub, law, item and ability text is under `[table N:M]` and `[fixed N:M]`.

`tests/text_roundtrip.py` and `tests/script_roundtrip.py` prove the text and
script codecs rebuild the ROM byte for byte. `code-map.md` lists which game
routine handles what.

### A mod as one folder

```sh
python -m ffta.workspace create projects/MyMod
python -m ffta.workspace export projects/MyMod stats       # files to edit with any program
python -m ffta.workspace status projects/MyMod
python -m ffta.modreport their.gba -o report.txt      # what a mod changes (--full, --asm)
python -m ffta.workspace build projects/MyMod      # build/mod.gba, .bps, .ips
```

Layout and rules: [workspace.md](workspace.md).

### Editing portraits

```sh
python -m ffta.gfx.portraits export "rom.gba" mypics      # indexed PNGs
python -m ffta.gfx.portraits import "rom.gba" mypics out.gba
```

Keep the exported palette to edit colour numbers, or use any colours and get a
new palette ([graphics](formats/graphics.md#own-palettes)). The same goes
for unit sprite PNGs.

### New unit sprites

```sh
python -m ffta.gfx.spritewrite "rom.gba" export 88 goblin            # PNGs and frames.tsv
python -m ffta.gfx.spritewrite "rom.gba" build 248 88 goblin out.gba
```

Redraw the pictures at any size up to 24 tiles, move them with `x y`, add or
drop frames in `frames.tsv`; then give a job or special unit the new set
(`stats.py`). In a campaign: `"sprites": [{"set": 248, "donor": 88,
"dir": "goblin", "build": true}]`
([graphics](formats/graphics.md#writing-unit-sprites)).

### Sprite sheets

```sh
python -m ffta.gfx.sheets assets/sprites            # or: ... assets/sprites 2 88
python -m ffta.gfx.sheetimport assets/sprites/002 out.gba
```

Edit `sheet.png`, keeping its size. The quick view shows an edited sheet at
once, without a build. Import writes the tiles in place and names what else
shares them. It refuses a pixel outside the original OAM objects and two colours
for one tile pixel. A sheet saved in other colours (changed palette, RGB, RGBA)
gives the set [a palette of its own](formats/graphics.md#own-palettes).
Extracting again overwrites edited sheets.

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

### Writing content that is longer than the original

```sh
python -m ffta.strings.dialogue  dump  "path/to/rom.gba" assets/text/dialogue.txt
#   edit any line to any length
python -m ffta.strings.dialogue  apply "path/to/rom.gba" assets/text/dialogue.txt \
       build/mod.gba

python -m ffta.scene.scriptasm "path/to/rom.gba" dump  -o assets/scripts/cutscenes.txt
#   add instructions anywhere; jumps are written as @labels
python -m ffta.scene.scriptasm "path/to/rom.gba" apply -i assets/scripts/cutscenes.txt \
       --rom-out build/mod.gba
```

Each tool decides whether the edit fits in place or the archive must move. A
jump typed as a number makes `scriptasm` refuse an insertion in the middle of
that extent.

To boot test, you need the mGBA libretro core in `thirdparty/mGBA/libretro/`
(`thirdparty/README.md`); set `RECOMP` to use gba-recomp instead:

```sh
python -m research.make_mod  "path/to/rom.gba" OUTDIR
python tests/boot_test.py "path/to/rom.gba" OUTDIR --demo --sav "path/to/rom.sav" --recomp ffta/core/mgba.py
```

`make_mod.py` writes one `.gba` per mechanism, including deliberately broken
controls. Read the note in `boot_test.py` on what a matching hash means.

## What you get

| Path | Contents |
|---|---|
| `assets/maps/NNN/` | each map (1..162): tiles, layers, palette, terrain (as pictures: `ffta.field.render_maps`) |
| `assets/sprites/NNN/` | each unit sprite set: `sheet.png`, `sprite.json`, `frames.tsv` |
| `assets/portraits/`, `icons/`, `screens/`, `font/` | portraits, item icons, menu and title pictures, the font |
| `assets/spells/` | spell palettes and tiles |
| `assets/scene/` | the scene player's [numbers](design/scene-player.md#numbers) |
| `assets/sprites/NNN/sheet.png`, `sprite.json` | the same set as one sheet: a row an action, its pictures in order, every cell the same size with the unit at the same point ([editing](#sprite-sheets)) |
| `assets/screens/banks/` | screen pictures whole (piece banks, piece lists, menu tilemaps): a `sheet.png` and `bank.json` each; an edited sheet is written back by `screens_import.py` and the build |
| `assets/clan/rules.tsv` | the [clan's numbers](formats/save.md#the-clans-numbers): seed, generic names, flags |
| `assets/engine/` | what the scene player reads that nothing else exports ([data](design/scene-player.md#data)) |
| `assets/stats/`, `names/`, `laws/`, `world/`, `battles/`, `units/`, `ai/`, `learn.tsv` | the tables, as in a [workspace](workspace.md) |
| `assets/dialogue.txt`, `scripts.txt`, `music/` | dialogue, cutscene scripts, songs as MIDI |
| `assets/audio/` | the sound as [editable files](formats/audio.md#editable-files), and an index of all 454 songs |
| `assets/terrain/`, `palettes/`, `blobs/`, `text/`, `encounters/`, ... | what `extract_all` reads to check the formats, as JSON |

Every PNG is indexed (palette) with its clear colour marked.

`related-work.md` covers the other projects in this space - the matching
decompilation we read for facts, the recompiler we test with, the PC port that
already exists, and the public wiki - with what each one does and does not
cover, and the licence position on each, in topic files under
`related-work/`.

`formats.md` indexes the notes in `formats/`, which document every format, with the address and the function in
the ROM each fact came from.

## The individual tools

| Script | Purpose |
|---|---|
| `ffta/core/ffta_lzss.py` | FFTA's own LZSS codec (tile graphics, compressed messages) |
| `ffta/core/lz77.py` | BIOS LZ77 (palettes, map streams, 783 blobs) |
| `ffta/field/terrain.py` | the 16x16 gameplay grid |
| `ffta/field/mapdata.py` | **write side** - a map's tiles, layers, clipping, palette and terrain: export, import as a new slot |
| `ffta/field/picmap.py` | **write side** - 512x512 pictures of ground and things, with heights, to a map directory |
| `ffta/field/tmx.py` | **write side** - a map directory's layers to a Tiled map and back; `export MAPDIR OUT`, `import OUT/map.tmx MAPDIR`; [how to edit](tiled.md) |
| `ffta/field/bglayer.py` | rebuilds the 64x64 BG tilemap from its dictionary compositor |
| `ffta/field/render_maps.py` | tilemap + tileset + palette + animation tiles -> PNG |
| `ffta/strings/text.py` | character encoding and the string-pointer tables |
| `ffta/strings/messages.py` | the dialogue archives |
| `ffta/strings/textbanks.py` | the message banks outside the archives: read and relocate |
| `ffta/battle/encounters.py` | encounter records and unit placement |
| `ffta/scene/script_vm.py` | both script opcode tables and a script disassembler |
| `ffta/scene/cutscenes.py` | the cutscene script archive, event directory and dialogue opcode |
| `ffta/core/find_callers.py` | every call site of a ROM function, and the index it passes |
| `research/find_text.py` | scans the whole ROM for string tables |
| `research/disasm.py` | Thumb disassembly, for the parts no decompilation covers |
| `ffta/core/build.py` | **write side** - edit the data, relocate, repoint, emit a patch |
| `ffta/campaign.py` | **write side** - every tool's edits in one build |
| `ffta/battle/actors.py` | battles whose script names a unit the encounter lacks |
| `ffta/core/patch.py` | **write side** - IPS and BPS writers, each with an applier |
| `tests/selftest.py` | **write side** - edits a ROM, patches it, reads the result back |
| `research/make_mod.py` | **write side** - emits `.gba` variants, one per mechanism, plus controls |
| `tests/boot_test.py` | **write side** - boots them all headlessly and diffs against the original |
| `ffta/core/ppm2png.py` | converts a `recomp frames` capture to PNG |
| `ffta/strings/font.py` | renders the 3,175 glyph bitmaps, which is how the glyphs got names |
| `ffta/core/arcfmt.py` | the two archive containers, their self-checks, and the 'A7' codec |
| `ffta/gfx/portraits.py` | the 103 character portraits: tiles at `0x083E105C`, OAM frames at `0x08417F88` |
| `ffta/gfx/sprites.py` | the 248 unit battle sprite sets: tiles at `0x0869B89C`, OAM at `0x08852E7C` |
| `ffta/gamedata/specials.py` | the special-unit table (read; `stats.py` writes it) |
| `ffta/sound/midisong.py` | **write side** - a MIDI file into a song slot, with the game's instruments |
| `ffta/gfx/spritewrite.py` | **write side** - unit sprite pixels as PNG; a new set in one of 11 empty slots (`clone` keeps every pose) |
| `ffta/sound/audio.py` | MP2K: the song table at `0x0814BB48`, its voice groups, and the PCM samples |
| `ffta/sound/tracks.py` | MP2K track events of any song (read only) |
| `ffta/strings/textcodec.py` | **write side** - text to bytes and back, the inverse of the reader |
| `ffta/strings/dialogue.py` | **write side** - exports every message to one editable file |
| `tests/text_roundtrip.py` | **write side** - proves the codec over the whole corpus |
| `ffta/scene/scriptasm.py` | **write side** - cutscene scripts to text and back; `dump`, `check`, `apply` |
| `tests/script_roundtrip.py` | **write side** - proves the assembler over every extent |
| `ffta/strings/dlgarc.py` | **write side** - takes the dialogue archive apart so messages can change length |
| `ffta/core/literals.py` | finds every pointer into a region, by confirming a PC-relative load reads it |
| `ffta/battle/ai.py` | the AI's rule, dice rolls and status tests per effect; `dump` / `apply` |
| `ffta/gfx/spells/assets.py` | spell animations, their palettes and tiles; `python -m ffta.gfx.spells dump` / `apply` |
| `ffta/gfx/spell.py`, `ffta/gfx/spells/*.py` | plays the spell animations written so far: `python -m ffta.gfx.spells play` (PNG sheet, WAV, window) |
| `ffta/battle/laws.py` | laws, calendar, law cards, judges; `dump` / `apply` |
| `ffta/gamedata/worldmap.py` | world map tables; `dump` / `apply` |
| `ffta/gamedata/worldview.py`, `worldwalk.py` | the world map screen and walk from exported files; `python -m ffta.gamedata.worldview ASSETS OUT.png` |
| `ffta/battle/battles.py` | which battle happens: entries, offers, encounter records (`assets/battles/`) |
| `ffta/scene/flags.py` | where every story flag and variable is used |
| `ffta/gfx/icons.py` | item and UI icons as PNG |
| `ffta/gfx/screens_export.py`, `ffta/gfx/screens_import.py` | world map, title, menu and ending pictures as PNG, and back; `--remap` redraws a picture anew |
| `ffta/gfx/banks.py`, `ffta/gfx/bankimport.py` | the bank sheets: draw, and write edits back into the tiles |
| `research/probe_*.py`, `research/diag_bg.py` | diagnostic probes |

## Provenance

Formats were established by reading [`shubshub/fftadecomp`](https://github.com/shubshub/fftadecomp)
and its toolkit for *facts* - addresses, struct layouts, stream grammars - and by
disassembling the ROM directly where that project has no coverage (notably
`func_0801F1A8`, `func_0801F2EC`, `func_0801F438`, which fall in an `.incbin`
gap). **That repository carries no licence**, so none of its code is copied
here; every codec and parser in `ffta/` is our own implementation. If you plan
to redistribute work derived from it, ask its author for a licence first.
