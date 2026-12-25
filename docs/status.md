# Status

Last updated 2026-12-25. **You can rewrite the game, add a map, and add a battle
mission on it that is accepted in a pub and won, all in one build.** On hardware
only a new title song has been run (a real NDS); nothing past about 30,000
frames; no campaign-length playthrough.

"Booted" = seen in the emulator; "read back" = only our own reader confirms it;
"off screen" = tested without a visible window.

## Done

### Content and data

| Area | State | Tools | Details |
|---|---|---|---|
| Maps, terrain | read; an encounter's map changed (booted) | `maps.py`, `terrain.py` | [maps](formats/maps.md) |
| New map slot | export a map, edit every part, import as a new slot (booted) | `mapdata.py`, `build.py` | [writing](formats/writing.md#a-new-map-slot-with-its-own-data) |
| Maps in Tiled | to `.tmx` and back, all 162 (one booted, unedited and edited) | `tmx.py` | [writing](formats/writing.md#a-map-in-tiled) |
| Picture to map | ground, heights, things that hide units (booted, also in a battle) | `picmap.py` | [writing](formats/writing.md#a-map-from-pictures) |
| Dialogue, other text | any length, story and 29 other banks (booted; the mission descriptions read back) | `dialogue.py`, `textbanks.py` | [text](formats/text.md) |
| Generic battle lines | read and write (booted) | `dialogue.py` | [text](formats/text.md#bank-61-lines-of-the-generic-battles) |
| Cutscene scripts | read, write, insert anywhere (booted); 112 of 114 opcodes understood | `scriptasm.py` | [scripts](formats/scripts.md) |
| New scenes | added to the archive, with a battle (booted) | `newscene.py` | [scripts](formats/scripts.md#adding-a-scene) |
| Encounter units | read and change, start tiles too (booted) | `encounters.py`, `unitsheet.py` | [battles](formats/battles.md) |
| Which battle happens | write (booted: the opening) | `battles.py` | [battles](formats/battles.md) |
| New battle mission | pub to victory, also on a new map (booted) | `newbattle.py` | [battles](formats/battles.md#adding-a-battle) |
| Other endings | survive, defeat one unit, protect (booted) | `endings.py` | [battles](formats/battles.md#other-endings) |
| Script against encounter | warns of a unit the encounter lacks, one that is invisible, a judge as the only enemy | `actors.py` | [battles](formats/battles.md#boot-tests) |
| Jobs, abilities, items, missions | written from sheets (job move, item attack and a dispatch's pay booted; abilities not) | `stats.py` | [game data](formats/game-data.md) |
| Combos, thrown items | power, range, accuracy of the 33 combos, all three a partner's (booted); what a unit the computer moves throws by level, not the player's Throw (routine run, an enemy throwing not seen) | `stats.py` | [game data](formats/game-data.md#combos) |
| Battle numbers | accuracy, facing, level cap, EXP, MP a turn, mission fee, HP after Life: 16 numbers of the code (sheet and editor page; one read back from the game's routine, the rest not booted) | `battlenumbers.py` | [battle engine](formats/battle-engine.md#numbers-held-in-instructions) |
| New jobs, items, abilities | jobs 116.. (enemies, special units), abilities 347.., 12 items (booted) | `stats.py`, `newitems.py` | [game data](formats/game-data.md#new-jobs-items-and-abilities) |
| Special units | written, ids 95..127 added (booted) | `stats.py` | [game data](formats/game-data.md#special-units-named-characters) |
| Recruits, clan levels, gifts | written (shop discount and a story recruit booted) | `stats.py` | [game data](formats/game-data.md#recruitment) |
| Laws, judges | read and write (calendar booted) | `laws.py` | [game data](formats/game-data.md#laws) |
| World map data | places, facilities, clans, names, pictures (booted) | `worldmap.py`, `worldpics.py` | [game data](formats/game-data.md#world-map) |
| Story flags | cross-reference (storage booted) | `flags.py` | [game data](formats/game-data.md#story-flags-and-variables) |
| AI rules per effect | write (booted: an attack rule set to never) | `ai.py` | [battle engine](formats/battle-engine.md#effect-rules-ours) |
| The clan | starting clan, its numbers and records in Python and written back (booted) | `clan.py`, `clanrules.py` | [save](formats/save.md#the-clan) |
| Save file | read, edit, create, jump to a story mission (booted) | `savefile.py` | [save](formats/save.md) |

### Pictures and sound

| Area | State | Tools | Details |
|---|---|---|---|
| Portraits | any size, as PNG (booted) | `portraits.py` | [graphics](formats/graphics.md#character-portraits) |
| Unit sprites | one sheet a set, written back (booted); new sets in 11 free slots (booted) | `sheets.py`, `spritewrite.py` | [graphics](formats/graphics.md#writing-unit-sprites) |
| Own colours | a new palette for a special unit's sprite or a portrait (PNGs booted) | `ownpal.py` | [graphics](formats/graphics.md#own-palettes) |
| Menu, title, world map pictures | tiles and tilemaps written (booted); put together as sheets (read back) | `screens_import.py`, `bankimport.py` | [graphics](formats/graphics.md#sheets-and-writing-them-back) |
| Spells: colours, tiles, data | files of `spells/`, written back (one edit of each kind booted) | `spells/assets.py`, `playfiles.py` | [battle engine](formats/battle-engine.md#editable-spell-data) |
| Songs | MIDI in and out, WAV instruments (heard on an NDS) | `midisong.py` | [audio](formats/audio.md#writing-a-song) |
| Sound data | samples, voices, tracks as files, written back (one silenced song booted) | `playfiles.py` | [audio](formats/audio.md#editable-files) |

### Players in Python

| Area | State | Tools | Details |
|---|---|---|---|
| Scene player | every shipped scene, step by step, with sound; frames compared with mGBA, sound not | `stage.py`, `ffta/ui/stage*.py` | [design](design/scene-player.md) |
| Scene preview | the same scene on the mGBA core, without sound | `preview.py` | [scripts](formats/scripts.md#playing-one-scene) |
| Spell player | 228 animations and the casting effect; frames equal mGBA's, sound not compared; the units (`units.py`), shown in the editor too with a job that can use the ability: the attacker's pose, the target's reaction for 52 of them | `spell.py`, `spells/` | [battle engine](formats/battle-engine.md#playing-spells-ours) |
| World map | screen, walk, windows, missions on offer (64 at most), dispatches, rewards, freed areas, markers, card keeper's stock and trade (rules on mGBA), its room, menu, stock list and trade screen (compared with mGBA), the pub (menu, rumours, missions, accepting, member list, mission items to bring, quitting; compared with mGBA except required items and refusals 70, 75); clan spawning and turf from the code only | `worldview.py`, `worldwalk.py`, `worldpub.py`, `worldcards.py`, `missionflow.py`, `cards.py` | [game data](formats/game-data.md#the-screen-at-run-time) |

### The editor and builds

| Area | State | Tools | Details |
|---|---|---|---|
| One build of every edit | refuses two steps changing a byte (booted: new map + new battle) | `campaign.py` | [writing](formats/writing.md#one-build-of-every-edit) |
| Workspace | holds only the edited files, the rest comes from the ROM; older ones converted (four kinds of edit booted) | `workspace.py`, `shipped.py` | [workspace](workspace.md) |
| `.fftamod`, reopening a build | the edits alone, as a file or inside the image | `modfile.py` | [workspace](workspace.md#fftamod) |
| Learn lists page | what the jobs of each race learn, added abilities too (an added ability booted) | `ffta/ui/learnpage.py` | [design](design/mod-app.md) |
| Modded ROMs | as a base (FFTA GG Beta 0.993), report of what a mod changes | `modreport.py`, `index.py` | [workspace](workspace.md#on-top-of-a-mod) |
| FFTA Editor | Windows program, English and Vietnamese, a page for every kind of edit (off screen; some results booted) | `ffta/ui/` | [design](design/mod-app.md) |
| The `.exe` | 0.2.0 released, 35 MB, sound heard; not tried on another PC | `release/` | [tools](tools.md#build-the-editor-as-an-exe) |
| Picture viewer | any picture, its tiles and ROM addresses (off screen; not in the `.exe`) | `ffta/view/` | [design](design/picture-viewer.md) |
| Test content | a scene, and a two-part quest with a new spell (booted) | `demo/` | [tools](tools.md#a-test-scene-of-your-own) |

## To do

Roughly by how much each blocks a campaign.

| What | Note | Details |
|---|---|---|
| Editor | fees shown at 200 a step whatever the battle number says; drawing tiles; scenes without a battle; names for gestures; merging two `.fftamod` later | [design](design/mod-app.md#chưa-có) |
| To boot | painted terrain; law penalties (no test route breaks a law); scenes with commands outside the usual steps, branches of several commands | |
| Editor warnings | an ability whose attack pose the unit's sprite lacks hangs the battle (booted): the check and the build warn, not for 21 animations nor for added ones. Read in code, not booted: five reactions cast an ability's record, said on the ability page | [battle engine](formats/battle-engine.md#playing-spells-ours) |
| Picture code | each kind of picture moved to `ffta/pic/`, with ROM, files and display apart | [design](design/picture-library.md) |
| Linux, macOS | every suite and a tar.gz built by `release/make_exe.py` run on Ubuntu 26.04 (WSL). Left: build it on an older system (it needs glibc 2.43 now) before a release, a try by hand and on a machine outside WSL, leaving out `libqgtk3.so`. macOS: never tried; find mGBA (the `.app`) and its core (`.dylib`): `workspace.py`, `core/mgba.py` | [tools](tools.md#on-linux) |
| Modded ROMs, the rest | Maeson is refused: moved tables and changed formats | [game data](formats/game-data.md#reading-a-modded-image) |
| Scene player, the rest | the mission banner of event 93 stays 191 frames where the game's stays 169 (the taps of A are counted from the scene's start there); numbers measured, not read; the jitter of `shake`; `clip` 10, 11 compared in events 197, 198 only | [design](design/scene-player.md#unknowns) |
| Spells, the rest | about 112 animations not played; the camera's move to the target; the units: in the editor the effect is drawn whole at the target, no facing towards each other, 17 animations keep the captured attacker's timing (Steal, 138, 142...); reactions of the other routines, damage numbers; no new motion or more tiles | [battle engine](formats/battle-engine.md#spell-animations-ours) |
| World map, the rest | the status screen behind the pub's R Info; its EQUIP window with required items is not compared; speeches with a timed pause wait for a key; the icon in message 77 (`boxtext.py`, code `g`); the card keeper's Gossip and the discard; the next-page arrow of a keeper's message is a few pixels off; turf battles (`080D1218`, `080D2FD8`), a marker's end after its battle (`080D0F74`) | [game data](formats/game-data.md#the-screen-at-run-time) |
| Screens and tiles | screens keep their size (VRAM); a sprite over 24 tiles needs code; no tool for interface animations | [graphics](formats/graphics.md) |

## Suggestions

Changes of ours to how the game works. First the tools follow the game's own
code exactly; these wait until the user picks one.

| What | Note | Details |
|---|---|---|
| Shops selling new items | A: a town's own list, data only. B: every shop by story progress, one word in the code. Both booted by hand | [game data](formats/game-data.md#what-a-shop-sells) |
| New weapons in a menu tab | the game knows a weapon by id 1..252; ask for type 1..19 instead, in the same 28 bytes (not built; a longer routine was booted) | [game data](formats/game-data.md#what-a-shop-sells) |
| New consumables | ids 362..375 have an inventory bank of their own; a new one goes to the wrong bank | [game data](formats/game-data.md#what-a-shop-sells) |
| More new records | jobs for the player's clan, longer learn lists, more than 12 items | [game data](formats/game-data.md#new-jobs-items-and-abilities) |
| Unit picker | mark ids drawn from the front only and the judges 20..23; warn of "destroy all targets" without a target id | [battles](formats/battles.md#unit-ids) |
| Win by reaching a tile | needs new code | [battles](formats/battles.md#other-endings) |
| Battle hacks, the rest | twice the EXP a level counts (a shift, `0x0812E658`); MP on entering a battle (`0x080C98F2`); combo damage limit (`0x0813049A`); Damage>MP passing its rest to HP; stealable shoes. Sites from the BCROBERT notes, none booted | [references](related-work/references.md#ffta-notes-v122-bcrobert) |
| Spear or bow for any ability | the check at `0x08026EC6` knows two abilities only (`0xDE`, `0x7C`); not booted | [references](related-work/references.md#ffta-notes-v122-bcrobert) |
| Parley, Oust without the KO penalty | a unit test at `0x0812D3D4`; not booted | [references](related-work/references.md#ffta-notes-v122-bcrobert) |
| New AI conditions | a rule's shape is code; HP, MP and CT thresholds are not written | [battle engine](formats/battle-engine.md#effect-rules-ours) |

Routines the decomp has no C for: [decomp gaps](decomp-gaps.md). Small
unknowns: [still undecoded](formats.md#still-undecoded).
