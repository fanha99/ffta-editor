# Status

Last updated 2026-12-18. **You can rewrite the game, add a map, and add a battle
mission on it that is accepted in a pub and won, all in one build.** "Booted" = checked in the emulator. Nothing is
tested on hardware or past about 30,000 frames; no campaign-length playthrough.

## Done

| Area | State | Tools | Details |
|---|---|---|---|
| Maps, terrain | read; change an encounter's map (booted) | `maps.py`, `terrain.py`, `render_maps.py` | [maps](formats/maps.md) |
| New map / encounter slot | add and have the game reach it (booted) | `build.py`, `mapfields.py` | [writing](formats/writing.md) |
| Map data | export a map, edit, import as a new slot: tiles, layers, clipping, palette, terrain (booted) | `mapdata.py` | [writing](formats/writing.md#a-new-map-slot-with-its-own-data) |
| Dialogue | read and write, any length (booted) | `dialogue.py`, `dlgarc.py` | [text](formats/text.md) |
| Cutscene scripts | read and write, insert anywhere (booted); 111 of 114 opcodes understood | `scriptasm.py` | [scripts](formats/scripts.md) |
| Encounter units | read and change (booted) | `encounters.py`, `build.py` | [battles](formats/battles.md) |
| New battle mission | pub to victory, also on a new map slot (booted) | `newbattle.py` | [battles](formats/battles.md#adding-a-battle) |
| One build of every edit | all write tools on one image; refuses two steps changing a byte (combined image booted only as new map + new battle) | `campaign.py` | [writing](formats/writing.md#one-build-of-every-edit) |
| Script against encounter | warns when a battle's script names a unit its encounter lacks | `actors.py` | [battles](formats/battles.md#boot-tests) |
| Which battle happens | write; redirecting the opening to another encounter booted | `battles.py` | [battles](formats/battles.md) |
| Jobs, abilities, items, missions | write from a spreadsheet; job move and item attack seen in game, abilities and missions not | `stats.py` | [game data](formats/game-data.md), [save](formats/save.md) |
| Recruit pools, clan levels and gifts | write from a spreadsheet; shop discount booted, pools and gifts not | `stats.py` | [game data](formats/game-data.md) |
| Generic battle lines | read and write (a new battle's line booted) | `dialogue.py`, `dlgarc.py` | [text](formats/text.md#bank-61-lines-of-the-generic-battles) |
| Laws, judges | read and write (law calendar booted) | `laws.py` | [game data](formats/game-data.md) |
| World map | read and write (facilities, clans booted) | `worldmap.py` | [game data](formats/game-data.md) |
| Story flags, variables | cross-reference (flag storage booted) | `flags.py` | [game data](formats/game-data.md) |
| Menu, title, world map pictures | export and write back tile pixels (booted) | `screens_export.py`, `screens_import.py` | [graphics](formats/graphics.md) |
| Portraits, unit sprites, icons | portraits edited as PNG, any size (booted); icons read only | `portraits.py`, `sprites.py`, `icons.py`, `build.py` | [graphics](formats/graphics.md) |
| Unit sprite writing | edit a set's pixels as PNG; new set in one of 3 empty slots (booted in a scene) | `spritewrite.py` | [graphics](formats/graphics.md#writing-unit-sprites) |
| Picture to map | flat ground from a 512x512 PNG (booted in a scene) | `picmap.py` | [writing](formats/writing.md#a-map-from-a-picture) |
| Test scene | New Game opens a new map with two new characters talking (booted) | `demo/make.py` | [writing](formats/writing.md#a-test-image-that-opens-on-new-content) |
| Audio | read only: 454 songs and their track events, script ids are song-table slots | `audio.py`, `songmap.py`, `tracks.py` | [audio](formats/audio.md) |
| Save file | read, edit, create | `savefile.py` | [save](formats/save.md) |

## To do

Roughly by how much each blocks a campaign.

| What | Note | Details |
|---|---|---|
| Draw a new map | pictures give flat ground only: no heights, nothing hides a unit; animation tiles not editable | [maps](formats/maps.md) |
| Write sprites and tiles | 3 new sets at most, 16x32, not seen in battle; screens only if no larger | [graphics](formats/graphics.md) |
| Write path for special units | only `demo/make.py` writes records (sprite and portrait booted); table does not grow | [game data](formats/game-data.md) |
| Spell animations; AI rules per effect | status bits, turn order and AI chance are known; the 92-case evaluator is code | [battle engine](formats/battle-engine.md) |
| Title menu entry | not decoded; the test scene takes over New Game instead |
| New music | tracks decode; no encoder or MIDI import | [audio](formats/audio.md) |
| Saves further into the story | only a new-game save can be made | [save](formats/save.md) |

Small unknowns: [still undecoded](formats.md#still-undecoded); also encounter
+0x23, mission bit fields, and the unit of the second mission reward
([battles](formats/battles.md), [game data](formats/game-data.md)).
