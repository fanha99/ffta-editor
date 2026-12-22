# Status

Last updated 2026-12-21. **You can rewrite the game, add a map, and add a battle
mission on it that is accepted in a pub and won, all in one build.** "Booted" = checked in the emulator. On hardware only a
new title song has been run (a real NDS); nothing past about 30,000 frames; no campaign-length playthrough.

## Done

| Area | State | Tools | Details |
|---|---|---|---|
| Maps, terrain | read; change an encounter's map (booted) | `maps.py`, `terrain.py`, `render_maps.py` | [maps](formats/maps.md) |
| New map / encounter slot | add and have the game reach it (booted) | `build.py`, `mapfields.py` | [writing](formats/writing.md) |
| Map data | export a map, edit, import as a new slot: tiles, layers, clipping, palette, terrain, animation tiles (booted) | `mapdata.py` | [writing](formats/writing.md#a-new-map-slot-with-its-own-data) |
| Maps in Tiled | a map folder to `.tmx` and back, tiles pasted from other maps, what hides units as rectangles, heights and flags as diamonds (round trip of all 162; opened and saved by Tiled; not booted) | `tmx.py` | [writing](formats/writing.md#a-map-in-tiled) |
| Dialogue | read and write, any length (booted); also shop, pub, law and item text in 27 banks outside the archives (shop greeting booted) | `dialogue.py`, `dlgarc.py`, `textbanks.py` | [text](formats/text.md) |
| Cutscene scripts | read and write, insert anywhere (booted); 111 of 114 opcodes understood | `scriptasm.py` | [scripts](formats/scripts.md) |
| Scene movement and dialogue boxes | walk, face, gestures, two actors at once, box corner (booted); `lookat`, `change_height` and paths not confirmed | `scriptasm.py` | [scripts](formats/scripts.md#movement-and-dialogue-boxes) |
| Scene preview in the editor | a button plays a shipped or new scene in a window, no export or emulator to open; off screen: a new scene with a walk and a line, the school yard; no sound, mid-story scenes approximated; not tried in the `.exe` | `preview.py`, `player.py` | [scripts](formats/scripts.md#playing-one-scene) |
| Quick view in the editor | a second button beside the mGBA preview plays a scene with our player, from the workspace files with no build: pause, frame step, command list, back to a command, sound (not heard against mGBA; edited songs heard), weather, shake, shadows; off screen only, `.exe` not rebuilt | `stageplayer.py` | [design](design/scene-player.md) |
| Scene interpreter | a scene run in Python frame by frame, not drawn: map, actors and their walks, camera, fades, box pages (also boxes that turn themselves), marching units, units put on deploy tiles, the judge dropping in, units flickering out, the sky flattened by `leave_scene`, flags; timing checked against mGBA; `stage --all` lists what is skipped | `stage.py`, `scene_trace.py` | [scripts](formats/scripts.md#running-a-script) |
| Scene player on files | the player reads an exported folder, or a workspace with its edits and no build (the editor's quick view; compared with the built image); same pictures as from the ROM over all events; sound from `engine/play.bin` | `assetdata.py`, `wsdata.py`, `romdata.py` | [design](design/scene-player.md#data) |
| Scene pictures | any frame of a scene drawn in Python: map, sky, water, units standing and walking, camera, fades, dialogue box, gestures, mission banner, unit tints, hidden map; 97..100% of mGBA's pixels where nothing moves or is boxed | `stageview.py`, `stagebox.py`, `stagefx.py`, `scene_shot.py` | [maps](formats/maps.md#on-screen-in-a-scene) |
| Assets folder | `extract_all` writes every known asset; pictures are indexed PNG with the clear colour marked | `extract_all.py`, `export_assets.py` | [tools](tools.md#what-you-get) |
| Sprite sheets | every unit sprite set as one aligned sheet; edits shown by the quick view and written back into the tiles (compared with the Python renderer; not booted) | `sheets.py`, `sheetimport.py` | [tools](tools.md#sprite-sheets) |
| Screen pictures put together | 32 piece banks of the menu, world map, title and opening as one sheet each. Export only; one bank replaced by hand (seen in mGBA) | `banks.py` | [graphics](formats/graphics.md#screen-piece-lists) |
| Encounter units | read and change (booted) | `encounters.py`, `build.py` | [battles](formats/battles.md) |
| Unit form in the editor | add, edit and delete units of shipped and new battles: every known field of the record, with the unit's standing picture; also from a list of every unit of every shipped battle (hidden from the menu for now; edits go to the battle's own state; built and read back; not booted) | `ui/unitform.py`, `unitsheet.py` | [battles](formats/battles.md#unit-record-0x30-bytes) |
| New battle mission | pub to victory, also on a new map slot (booted) | `newbattle.py` | [battles](formats/battles.md#adding-a-battle) |
| Other battle endings | survive N turns, defeat one unit (or bring its HP down), protect a unit (booted) | `endings.py`, `newbattle.py` | [battles](formats/battles.md#other-endings) |
| One build of every edit | all write tools on one image; refuses two steps changing a byte (combined image booted only as new map + new battle) | `campaign.py` | [writing](formats/writing.md#one-build-of-every-edit) |
| Workspace | extract every editable asset to one folder, edit with any program, build it back; a replaced shipped map booted | `workspace.py`, `unitsheet.py` | [workspace](workspace.md) |
| Reopen a built ROM | a build keeps its edits in the image; `open` makes the same workspace and the same bytes (also over a modded base; not tried in the window); images built earlier cannot be opened | `modfile.py`, `workspace.py` | [workspace](workspace.md#opening-a-built-rom) |
| Workspace on a mod | a modded image as the base of a workspace and the editor, if it has not moved what the tools find by address (FFTA GG Beta 0.993: sheets apply back unchanged, edited build boots; new content not seen; GG moved the job requirement table to `0x08A39940` zeroed the law calendar and rewrote the law-list routine `0x0802DA00`, neither followed) | `workspace.py`, `ui/` | [workspace](workspace.md#on-top-of-a-mod) |
| Mod report | what a modded image changes: records, moved addresses, code by routine, new blocks (run on FFTA GG Beta 0.993; not on Maeson) | `modreport.py` | [workspace](workspace.md#what-a-mod-changes) |
| `.fftamod` | a workspace's edits only, saved and opened elsewhere; the test quest made this way matches `quest.py` record by record | `modfile.py`, `demo/quest_mod.py` | [workspace](workspace.md#fftamod) |
| FFTA Editor | Qt window on a workspace, English and Vietnamese, every page with search, New…, Duplicate and lists of the game's, the added and the changed records; dialogue lines and unit sprite sets added from the window (built and packed, not booted): jobs (player and enemy portrait and sprite, menu picture, grouped by race), abilities, items, special units (also added), names of clan members (not seen in game), missions (marked by type, with a button to their battle), dialogue, portraits, new battles (one booted and won) and dispatches (not booted), laws and calendar (booted), penalties (not booted), opening scenes of new battles (booted and won), AI rules, world map places, maps (with the battles and scenes on each; copy or from a picture, paint terrain, its layers, tiles and sky colours, export to and import from Tiled), the game's 50 tile sets listed, pictures added as sets, an empty new map from either (the game's set booted in a scene, painted by copy; a picture's not booted), shipped battles edited on the map (opening battle booted: level and an added unit seen, moving a unit its scene places changes nothing; start tiles not; [battles](formats/battles.md#boot-tests)), units drawn on the maps as their sprites, facing their way and moving in place, water and lava moving (seen off screen; facing rule read from a scene in mGBA, not compared in a battle), dialogue listed by group, the game's own scenes edited step by step on their map, a form per line with lists for command, character and message (lines changed, added, moved, removed; two new dialogue lines in the opening booted in mGBA), viewing and replacing pictures and songs; check, export, `.fftamod` pages read the workspace's files, not the ROM (compared with the ROM readers on the shipped ROM and GG Beta); (tested off screen; play test not tried with the real emulator) | `ui/` | [design](design/mod-app.md) |
| Editor as one `.exe` | `release/make_exe.py`: a Windows program and zip, no Python or game data; the build runs it once (workspace, every page, export). Not tried on another PC | `release/` | [tools](tools.md#build-the-editor-as-an-exe) |
| Test quest | two new pub missions: scene and battle, then hand in the item for a knife with a new spell; every write tool in one patch (both booted, spell cast by hand; other edits read back) | `demo/quest.py`, `newscene.py` | [scripts](formats/scripts.md#adding-a-scene) |
| Script against encounter | warns when a battle's script names a unit its encounter lacks | `actors.py` | [battles](formats/battles.md#boot-tests) |
| Which battle happens | write; redirecting the opening to another encounter booted | `battles.py` | [battles](formats/battles.md) |
| Jobs, abilities, items, missions | write from a spreadsheet; job move and item attack seen in game, abilities and missions not | `stats.py` | [game data](formats/game-data.md), [save](formats/save.md) |
| New jobs, items, abilities | rows past the end of the sheets or buttons in the window: jobs 116.. (enemies and special units; booted, defeated in battle), abilities 347.. (booted: cast from a learn-list entry), 12 items (booted: received as a reward, equipped and attacked with) | `stats.py`, `newitems.py` | [game data](formats/game-data.md#new-jobs-items-and-abilities) |
| Reading a modded ROM | the `stats.py` tables follow the image's own pointers; a BPS of our build rebuilds record for record; on FFTA Maeson 1.2.1 the values its readme states are read | `index.py`, `stats.py` | [game data](formats/game-data.md#reading-a-modded-image) |
| Special units | write from a spreadsheet, add ids 95..127 (a new one drawn in a scene and defeated in a battle) | `stats.py` | [game data](formats/game-data.md) |
| Recruit pools, clan levels and gifts | write from a spreadsheet; shop discount booted, pools and gifts not | `stats.py` | [game data](formats/game-data.md) |
| Generic battle lines | read and write (a new battle's line booted) | `dialogue.py`, `dlgarc.py` | [text](formats/text.md#bank-61-lines-of-the-generic-battles) |
| Laws, judges | read and write (law calendar booted) | `laws.py` | [game data](formats/game-data.md) |
| World map | read and write (facilities, clans booted) | `worldmap.py` | [game data](formats/game-data.md) |
| Story flags, variables | cross-reference (flag storage booted) | `flags.py` | [game data](formats/game-data.md) |
| Menu, title, world map pictures | export and write back tile pixels; redraw a tilemapped picture anew (`--remap`) (booted) | `screens_export.py`, `screens_import.py` | [graphics](formats/graphics.md) |
| Portraits, unit sprites, icons | portraits edited as PNG, any size (booted); icons read only | `portraits.py`, `sprites.py`, `icons.py`, `build.py` | [graphics](formats/graphics.md) |
| Own colours | any PNG as a special unit's sprite or as a portrait; a new palette is made (booted in a scene) | `ownpal.py` | [graphics](formats/graphics.md#own-palettes) |
| AI rules per effect | give an effect another's rule, change the 85 dice rolls and the status 67 tests read (read back; not seen in a battle) | `ai.py` | [battle engine](formats/battle-engine.md#effect-rules-ours) |
| Spell colours, tiles | recolour palettes, redraw tiles as PNG at the same size (booted: Fire in a battle) | `spells/assets.py` | [battle engine](formats/battle-engine.md#spell-animations-ours) |
| Spell playback | Cure, Fire, Thunder, Blizzard families, Aero, White Wind, Barrier, Blind, Sleep, Astra, Poison, Life, Holy, Water, Esuna, Raise, Bio, Shell, Protect, Reflect, Auto-Life, Aura, Stop, Stillness, Silence, Flare (36 animations) redrawn in Python with sound (frames match mGBA; sound not compared). Played on the editor's ability page from the workspace's files, not the ROM, frames kept in the workspace (seen off screen, sound not heard there, `.exe` not rebuilt) | `spell.py`, `spells/`, `ui/spellview.py` | [battle engine](formats/battle-engine.md#playing-spells-ours) |
| Unit sprite writing | edit a set's pixels as PNG; new set in one of 11 free slots (248..255 past the shipped table, 248 booted), from 4 pictures, a clone with every pose, or a frame sheet with any picture size up to 24 tiles (booted in a battle) | `spritewrite.py` | [graphics](formats/graphics.md#writing-unit-sprites) |
| Picture to map | ground, heights and things that hide units, from PNGs (booted in a scene; cursor, movement and victory in a battle) | `picmap.py` | [writing](formats/writing.md#a-map-from-pictures) |
| Test scene | New Game opens a new map with two new characters talking (booted); also as a `.fftamod` (seen in the preview) | `demo/make.py`, `demo/make_mod.py` | [writing](formats/writing.md#a-test-image-that-opens-on-new-content) |
| Audio | MIDI into a song slot and out again; new instruments from WAV (the mixer plays one); a new title song and WAV instrument heard on a real NDS; 454 songs and their events read | `midisong.py`, `audio.py`, `songmap.py`, `tracks.py` | [audio](formats/audio.md) |
| Save file | read, edit, create; set places, flags, finished missions, jump to a story mission (pub offer booted) | `savefile.py` | [save](formats/save.md) |

## To do

Roughly by how much each blocks a campaign.

| What | Note | Details |
|---|---|---|
| Quest boot check | `quest --boot` and `fftamod --boot` fail at "the first half ends where the game can save", also with the direct build; cause not looked into | [scripts](formats/scripts.md#adding-a-scene) |
| New records, further | new jobs for the player's clan (need new code, out of scope for now), longer learn lists, more than 12 items and shops selling new items (read in the code, not written); a learn-list page in the window | [game data](formats/game-data.md#new-jobs-items-and-abilities) |
| Modded ROM, the rest | Maeson is built on [Engine Hacks](related-work/modding-tools.md): on it `dialogue` fails (help bank `0x13` is now pointers), `scripts` fails (one script moved past the archive), `units` refuses by SHA-1, and names are read from the old `ui` table (silently); 4 other moved tables not followed; a workspace on it is refused; the mod report does not say which changed bytes no sheet explains | [game data](formats/game-data.md#reading-a-modded-image) |
| Own scene player | opcodes and timings ported from the game's code instead of measured tables; battle animations (`clip*` but 45, 46), `picture`; path timing; shadow of actor 78; the mGBA preview stays beside the quick view | [design](design/scene-player.md) |
| Modding app | drawing tiles, scenes without a battle; the Scenes page has no facing-only, gesture, parallel or box-corner step; AI and painted terrain from the window not booted; merging two `.fftamod` later | [design](design/mod-app.md) |
| Screens and tiles | screens keep their size and tile count (VRAM); a sprite over 24 tiles needs code; no tool for interface piece lists and animations | [graphics](formats/graphics.md) |
| Spell motion | code, one routine per family; no new animations or more tiles | [battle engine](formats/battle-engine.md#spell-animations-ours) |
| New AI conditions | a rule's shape is code; HP, MP and CT thresholds are not written | [battle engine](formats/battle-engine.md#effect-rules-ours) |
| Other battle triggers | reaching a tile has no trigger opcode (code); why some unit ids draw nothing and 20 wins at once; a placed clan unit falling is not seen | [battles](formats/battles.md#other-endings) |

Small unknowns: [still undecoded](formats.md#still-undecoded); also the 6% of the ROM nothing
accounts for, encounter
+0x23 and mission bit fields
([battles](formats/battles.md), [game data](formats/game-data.md)).
