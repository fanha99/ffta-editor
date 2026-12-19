# Workspace: one folder per mod

```sh
python -m ffta.workspace create <rom> projects/MyMod   # about a minute, 73 MB
python -m ffta.workspace status projects/MyMod
python -m ffta.workspace build  projects/MyMod         # build/mod.gba .bps .ips
```

Also `diff`, `restore`, `check`, `play`; `python -m ffta.workspace` lists them.
The folder holds game data: do not commit or share it (share `build/mod.bps`).

## Layout

| Path | Edit | Format |
|---|---|---|
| `mod.json` | name, author; `"campaign"` takes `sprites`, `encounter_maps`, `redrawn_screens` as in `ffta/campaign.py` | |
| `stats/`, `laws/`, `world/`, `battles/`, `ai/` | cells | [game data](formats/game-data.md), [battles](formats/battles.md) |
| `units/units.tsv` | units of shipped encounters; a unit number one past the end adds one | `ffta/battle/unitsheet.py` |
| `spells/` | `palettes.tsv`, `tiles/*.png` | [battle engine](formats/battle-engine.md) |
| `dialogue.txt`, `scripts.txt` | text lines, script blocks | [text](formats/text.md), [scripts](formats/scripts.md) |
| `portraits/`, `screens/` | indexed PNGs | [graphics](formats/graphics.md) |
| `maps/NNN/` | replaces shipped map NNN | [maps](formats/maps.md) |
| `maps/newX/` | added as map 163, 164... in name order; copy a map folder | [writing](formats/writing.md) |
| `sprites/NNN/` | the PNGs of set NNN (`frames.tsv` only for a `"sprites"` entry with `"build"`) | [graphics](formats/graphics.md#writing-unit-sprites) |
| `music/NN.mid` | song slot NN; an imported song loops from its start | [audio](formats/audio.md) |
| `new_battles.json` | new missions | `README.md` |
| `.ffta/`, `build/` | the program's own | |

`spells/animations.tsv`, `screens/preview/` and `screens/index.json` are for
reference only.

## What counts as a change

Each file is compared with `.ffta/original/` (extracted again if deleted).

| State | Meaning | Build |
|---|---|---|
| modified | differs | only values that differ from the ROM are written |
| added | `maps/newX/`, a new `music/NN.mid`, `new_battles.json` | included |
| missing | deleted or renamed | the ROM's version is used |
| unknown | a name the program does not know | ignored, with a warning |
| readonly | a reference file was changed | ignored, with a warning |

A deleted row in a TSV also means no change. The build reports each kind of
file that fails, and writes nothing if any does.

## Not covered

- Removing a unit, adding dialogue or table rows by hand, removing an asset
  from the game.
- Item icons (read only).
- `.fftamod` save and load ([design](design/mod-app.md)).
