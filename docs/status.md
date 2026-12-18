# Status

Last updated 2026-12-18. **You can rewrite the game, add an encounter and a map,
and have a script play them.** "Booted" = checked in the emulator. Nothing is
tested on hardware or past about 9,000 frames; no campaign-length playthrough.

## Done

| Area | State | Tools | Details |
|---|---|---|---|
| Maps, terrain | read; change an encounter's map (booted) | `maps.py`, `terrain.py`, `render_maps.py` | [maps](formats/maps.md) |
| New map / encounter slot | add and have the game reach it (booted) | `build.py`, `mapfields.py` | [writing](formats/writing.md) |
| Map data | export a map, edit, import as a new slot: tiles, layers, clipping, palette, terrain (booted) | `mapdata.py` | [writing](formats/writing.md#a-new-map-slot-with-its-own-data) |
| Dialogue | read and write, any length (booted) | `dialogue.py`, `dlgarc.py` | [text](formats/text.md) |
| Cutscene scripts | read and write, insert anywhere (booted) | `scriptasm.py` | [scripts](formats/scripts.md) |
| Encounter units | read and change (booted) | `encounters.py`, `build.py` | [battles](formats/battles.md) |
| Which battle happens | write; redirecting the opening to another encounter booted | `battles.py` | [battles](formats/battles.md) |
| Jobs, abilities, items, missions | write from a spreadsheet; job move and item attack seen in game, abilities and missions not | `stats.py` | [game data](formats/game-data.md), [save](formats/save.md) |
| Laws, judges | read and write (law calendar booted) | `laws.py` | [game data](formats/game-data.md) |
| World map | read and write (facilities, clans booted) | `worldmap.py` | [game data](formats/game-data.md) |
| Story flags, variables | cross-reference (flag storage booted) | `flags.py` | [game data](formats/game-data.md) |
| Menu, title, world map pictures | export and write back tile pixels (booted) | `screens_export.py`, `screens_import.py` | [graphics](formats/graphics.md) |
| Portraits, unit sprites, icons | read only | `portraits.py`, `sprites.py`, `icons.py` | [graphics](formats/graphics.md) |
| Audio | read only: 454 songs and their track events, script ids are song-table slots | `audio.py`, `songmap.py`, `tracks.py` | [audio](formats/audio.md) |
| Save file | read, edit, create | `savefile.py` | [save](formats/save.md) |

## To do

Roughly by how much each blocks a campaign.

| What | Note | Details |
|---|---|---|
| New mission has to borrow a name | the entry table cannot grow | [battles](formats/battles.md) |
| Battle on a new map slot | only a cutscene on one is booted | [writing](formats/writing.md#a-new-map-slot-with-its-own-data) |
| Draw a new map | layers and clipping are hex grids; no picture-to-map converter, animation tiles not editable | [maps](formats/maps.md) |
| Check a script against its encounter | a swap that loses an actor the script names hangs; nothing warns | [battles](formats/battles.md) |
| Write sprites and tiles | only if the re-compressed data is no larger; portraits and unit sprites have no write path | [graphics](formats/graphics.md) |
| Purpose of 29 opcodes | mostly screen tasks (`0x5C`..`0x62`), clips, actor tasks; test in the emulator | [scripts](formats/scripts.md) |
| Bank 61 | a directory of 26 message banks; `messages.py` does not read it that way | [text](formats/text.md) |
| Write path for special units | read only, no boot test | [game data](formats/game-data.md) |
| Recruitment, clan skills | story-character joins and skill effects not traced | [game data](formats/game-data.md) |
| Spell animations; AI rules per effect | status bits, turn order and AI chance are known; the 92-case evaluator is code | [battle engine](formats/battle-engine.md) |
| New music | tracks decode; no encoder or MIDI import | [audio](formats/audio.md) |
| Saves further into the story | only a new-game save can be made | [save](formats/save.md) |

Small unknowns: [still undecoded](formats.md#still-undecoded); also encounter
+0x23, mission bit fields, and the unit of the second mission reward
([battles](formats/battles.md), [game data](formats/game-data.md)).
