# Code map - which routine does what

Routines met while decoding data, so the next person does not have to find them
again. Addresses are for the pinned US ROM. The descriptions are ours; the
routines were read in `vendor/fftadecomp` (unlicensed: facts only, no code
copied) or disassembled with `research/disasm.py`.

**Read** = what the routine does was followed in decompiled C or disassembly.
**Partly** = one use is understood, not the whole routine.

A change in behaviour (a new law, a new effect, a new mission rule) means
changing one of these; a change in content usually does not.

## Code that runs from RAM

Compared byte for byte with IWRAM on mGBA. A pointer or `bl` into these RAM
addresses is code at the ROM address beside it.

| ROM | Runs at | Bytes | Copied by | What |
|---|---|---|---|---|
| `080000FC` | `03000F10` | `0x140` | `0800058C` | interrupt handler; the vector at `03007FFC` points at it |
| `08144594` | `030034DC` | `0x380` | `0814513C` | the sound library's `SoundMainRAM` |
| `08A38A2C` | `03005E78` | `0xB0` | `08002768` | code |
| `08A38ADC` | `03005F28` | `0x248` | `0808F74C` | data the game changes |
| `08A38D24` | `03006170` | `0xBF8` | `0808F74C` | code, loaded later than the first part |
| `08005088`, `080050C8` | `03002B70`, `03002A00` | `0x40`, `0x140` | `08004AC0` | link code |

The `08A38A2C..08A3991C` block is one image (RAM = ROM - `08A38A2C` +
`03005E78`) and ends where the free space starts. 18 entry points are in the
pointer tables at `0836D4B8` (3) and `0839401C` (15).

The save chip library is Nintendo's `FLASH512_V130` (string at `0836CE28`).

## Missions

| Routine | Does | Data | |
|---|---|---|---|
| `080CE4DC` | field getter `(mission, selector 0..64)`; the best index of the record layout | `0855AE4C` | read |
| `080CFCD0` | builds the list of missions that appear: rank, month, story flags, encounter entry, rolls random rewards | mission records, `08529494` | read |
| `080D0590` | picks and orders what a pub shows (`worldmission.pub_board`) | mission records, save `0x1F69` through `08036350` | mGBA |
| `080D1218` | missions a place's Info and town menu list: held, running, at the location, without flag `0x400`; an attacked area's turf battle | `08563A70`, `085653F0` | read |
| `080D29D4` | adds every mission whose icon value is 3 | mission records | partly |
| `080D0B48` | accepting a mission: binds a unit, places a marker (type 1) or rolls the dispatch result (type 0) | `08564670`, `08527E4A` | mGBA (dispatch, marker) |
| `080CF310` | dispatch score of one unit against a mission, gives grade 0..5 | `08527E2A` (nine weight pairs) | mGBA |
| `080D1C94` | counts a running dispatch down | mission +0x0E bits 19..29 | read; mGBA |
| `080D1E70`, `080D0F74` | apply the win or lose effects, set the done flag `0x2FF + id` | mission +0x12 | read |
| `080CF118`, `0812C030` | return or consume mission items, free the unit, send the marker away | save `0x2B08`, `0x2E34` | mGBA (items, marker) |
| `080CF51C` | once a day: expiry and the wait before a mission returns | | mGBA |
| `080D0ED4` | drops a mission, keeping the wait time | | read |
| `080CEECC` | has the clan the items and skill level a mission needs? (as the list asks, an item never counts) | mission +0x36..+0x39 | mGBA |
| `080CEDC8`, `080CEF78` | which entry of a full mission list gives way | save `0x21C8` | mGBA |
| `08045DF4` | mission report: queues the reward items and cards | | read |
| `0803890C`, `080CA900` | puts the queued rewards into the clan's hands; one item into its bank | save `0x1940`, `0x1EE4`, `0x1F3C`, `0x2B08` | mGBA |
| `0805EF44`.., `080D2D54`, `080D0ED4` | accepting in the pub; mission `0x17F` ends others | | read; mGBA (the ending) |
| `0805DF94` | the accept screen: fee, items, clan skill, job checks | | read |
| `080CEC78` | fee after the location discount | `08528984` | partly |
| `08046200`, `08049500`, `08046854` | show and apply clan experience: level and points byte pairs at save `0x21B4`, the clan's then the eight skills'; 100 points a level, at most 99; a new clan level adds its row's skill levels; only with story flag 0x203 (`clan.reward`; `savefile.py set --done` applies it) | mission +0x2A..0x32, `08527E62` | booted; read |
| `08047870` | gil and AP reward with their percentage bonus | mission +0x33, +0x34 | partly |
| `08018EB4`, `080192C0`, `080194E4`, `08019574` | fill item, reward and card names into mission text | | read |
| `08013C20` | picks the message for a mission text code | `084A002C`, `084AADFC` (mission descriptions, split at 200) | partly |

## Flags and variables (used by missions and scripts)

| Routine | Does |
|---|---|
| `080C9540` / `080C9574` | read / set story flag n: bit n from save `0x1F70` |
| `080C95D8` / `080C960C` | the same two on a save buffer |
| `080C95A8` / `080C95C0` | read / write story variable n |
| `080C9400` / `080C93F0` | job key to job and back (`085231F4`, 43 pairs) |
| `080CB4A4`, `080CB524` | mission item code to item id (+375) and to its name |
| `080CB4E0` | law card name (cards above 85 are a second block of names) |

## Jobs, units, abilities, items

| Routine | Does |
|---|---|
| `080C8570` | job field getter `(job, other job, selector)` |
| `080C8A24` | which jobs a unit has unlocked |
| `080C9644` | creates a unit |
| `080C9B8C` | level up |
| `080C9078` | list of jobs for a race |
| `080CA7A4` | item field getter |
| `080CB5A8` | may this unit equip this item (hard-coded exceptions) |
| `080CBC14`, `080CBDC0` | price; shop stock by progress rank |
| `080CBD34`, `080CB1F4`, `080CC7F8` | item category (0..5, 255 none); is it a weapon (id 1..252); inventory of one category |

## Scripts, maps, text

| Routine | Does |
|---|---|
| `08122ABC` | cutscene script dispatcher (table `083A7EE4`, 114 opcodes) |
| `0812237C` | loads a script from the archive |
| `081247B4`, `08124850` | `units_pose`: start a group marching in place / stop it looping |
| `08124560` | `actor_to_spot`: put a unit on a deploy tile |
| `081235E4`, `08121BF4` | `restore_screen`: reload the battle's graphics |
| `08123848`, `080A9548` | `call_51`: hide the battle's view object and panel |
| `081239DC`, `081239F8`, `0812BA08` | `entrance_tile`, `judge_entrance`: the judge comes down on his spot |
| `08123A08`, `0812B7F0` | `vanish`: the actor flickers out |
| `08123968`, `08121DD0` | `clip_actor`: keep the sprite for the next effect |
| `0812397C`, `08124FD0`, `080D3818` | `clip`: the target by `083A8194`, the effect's routine by `08395320` |
| `08123A60`, `0812C4E4`, `0812BD4C` | `picture`: a staff roll card blended over the screen |
| `08125938` | `reset_view`: a background of the map filled black |
| `0811B1C8` | `clip` 5: a light of the map goes out, two ground rectangles are filled |
| `0811BB08` | `clip` 10, 11: a round window onto a picture, the unit comes down |
| `080EFD50`, `080EFCC0`; `080E76A4`, `080E75B8` | Meteor and its child; Giga Flare, Explode and their child |
| `08019E84`, `0801E0DC`, `0801B878`, `0801AC78` | the screen's maps are made from the layer buffers as the camera moves |
| `0811C018`, `0811BEC0`, `080D9F60` | `clip` 12, 13: a round window onto the map in other colours |
| `080D8A58`, `080D8384`, `080D979C`, `080D8E00` | the window's two backgrounds: the map at the camera, its rows waved |
| `0811C2E8`, `080DC224`, `080E0608`, `080E064C` | `clip` 14, 15, 18: a unit's picture flies on BG3 to its place |
| `08122F8C`, `08124480` | `place5`: put a unit on a tile, shown or not |
| `0811E1F8`, `080D993C`, `080DAB84`, `080D3EC0`, `080D3CB4`, `080DFD8C` | `clip` 35..39, 42..44: the map leaves or comes back line by line (scroll and window by line, BLDY steps, sound events) |
| `0811EA08`, `080D3508`, `080E3388` | `clip` 48, 49: a unit comes out of or goes into light |
| `0809B88C`, `0809B470`, `0809B6D0`, `0809B218` | a unit along a path: step kinds, the axis of a step, the arc |
| `0811EA68`, `080E174C` | `clip` 50: a unit uses a Potion (item icon, particles, then animation 247) |
| `08120724`, `0811EF58`, `0811F5E0`, `081204A8`, `0811F95C`, `0811FFD8`, `0811FD74`, `08120398` | `clip` 51: the Grimoire cinematic |
| `0811E934`, `080E9920`, `080E97F4` | `clip` 47: a unit casts, then Stop on every unit of the other side |
| `0811CA70`, `080D4A28`, `080D4B64`, `080E0608`, `080E064C` | `clip` 22: an affine picture on BG2 turns and shrinks over a unit's head |
| `0811C860`, `080DF31C` | `clip` 19..21: rays out of a unit; the dissolve of a unit into sparks (`080DF31C`, no C) |
| `0811C50C`, `080DE4B0`, `080DDA94`, `08097478` | `clip` 20: a light over a unit that takes another sprite set; a task waiting for an event of a pose, and holding it there |
| `080DDF68`, `080DE1F0`, `080DE3BC` | an attacker's pose: start, over or held at an event, go on; the skills of one pose and a child a target are in [battle engine](formats/battle-engine.md#playing-spells-ours) |
| `080DCFE4`, `080DC55C`, `080DAE7C`, `080DF7F8`, `080DEC84` | a unit's reaction to an animation: its script; flash; shake | `08395574`, `0839554C` | mGBA |
| `0811C6B0`, `0811C644`, `0801BB0C` | `clip` 21: eight objects circle out and in; `0801BB0C` moves the camera |
| `0811DDF0`, `080D6098`, `080D4DEC`, `080DBEB4` | `clip` 23: sparks and a light by a unit, two units go; `080DBEB4` hides or shows a unit |
| `0811D4A0`, `0811D218`, `080DAB84`, `080DAC40`, `080E5694`, `080E5310` | `clip` 30: white rings (two window discs), then Holy's pillar, one unit for another |
| `0811B2A0`, `0811EB28`, `0811B3B0` | `clip` 6, 7: the map in other colours through a growing circle, and back behind a rising window and window objects |
| `0811B764`, `080D98D4`, `080D9350` | `clip` 8: a 30x5 tile light shown four lines a line, added over the screen, then white |
| `0811B888`, `080DAB84`, `080DA074`, `080DBED4` | `clip` 9: a ring between two oval windows; `080DBED4` hides or shows all units |
| `0811AF98`, `0801B798`, `0801B878` | `clip` 1..4: a crystal of the map whitens and shatters; `0801B798` fills a rectangle of a map layer |
| `0811DA64`, `0811D5FC`, `0811D73C`, `0811D8A4`, `080DAE7C`, `080DFA70`, `08147EC8` | `clip` 31: rays (BG3 model), a unit rises and dissolves, a light and bursts |
| `0811DBCC`, `080D7220`, `080D7468`, `080E0608` | `clip` 32: a light comes down on BG3, bursts, two units show |
| `0811CDCC`, `0811CD4C`, `0811EB28`, `0811EC30`, `0811CC9C`, `081477DC`, `080D9F60` | `clip` 24..28: a casting, a circle onto the recoloured map, the other side greyed |
| `0811E618`, `0811E7E0`, `080D449C`, `0809A2D8`, `080975DC` | `clip` 40, 41: units take other sprite sets under a burst or a white flash (palette script) |
| `080DC1E8`, `080DB00C` | copy a unit's picture to a background |
| `08122D64`, `08121A48` | `leave_scene`: sound 162, the sky gradient ends |
| `0809836C`, `08098130` | start an action of a unit sprite; its looks from the unit's state (display flags: 2 loop, 0x100 held) |
| `08125A5C`, `08125DE8` | the dialogue box task; text speed and flag 594 |
| `08012950`, `080120F0` | step the letters of a message; its `@` commands, auto wait at `02002174` |
| `08123898` | opcode `op_53`: start the encounter named by an identifier |
| `0801A100` | loads a map (id is one-based) |
| `0801F1A8`, `0801ED24` | builds the two background layers |
| `0800543C` | FFTA's own LZSS decompressor |
| `08013E9C` | reads a message from an archive |
| `08009A24`, `08009A90` | dialogue id to bank and index |
| `080142DC` | prints a number |
| `08015110` | draws a string into a window |

## Movement, terrain, map drawing

| Routine | Does | Data | |
|---|---|---|---|
| `080CA2E8` | movement type, terrain mode, jump of a unit | job +0x2B, unit +0x3D | read |
| `08097504`, `08097814`, `0812E3E8` | may a unit cross or stand on a cell | terrain flags | read |
| `0801CC18` / `0801CD08` | height / flags of a cell | `02007CB0` | read |
| `0801F2EC` | loads clipping data | `0200D1A0` | read |
| `0801D7A8`, `0801E742` areas | hide sprites behind map pieces | clipping plane 0 | partly |
| `0801D980` / `0801DB3C` | load / show the sky gradient | `08425104` | read |
| `080975DC` | sets a map object's action from a base and its facing | unit +0x1F | partly |
| `080210E4` | step a sprite animation frame | frame record | partly |

## Special units and recruitment

Decoded with `ffta/gamedata/specials.py`.

### Table readers and getters

| Routine | Does | Data | |
|---|---|---|---|
| `080C817C` | is this a special unit (index above 1); no upper bound | unit +0x04 | read |
| `080CB65C` | loads the unit's own battle palette if it has one, returns the bank; falls back to the job's nibble | record +8..+A, `0841A560` | read |
| `08071704` | same as `080CB65C`, into a different palette buffer | same | read |
| `080CBB7C` | address of own palette n, from one of three sets by a config byte | `0841A560`, `0841BB40`, `0841B060` | read |
| `080CB714` / `080CB750` | sprite set / in-water sprite set, special record or job | record +4 / +6 | read |
| `08022238` / `08022268` | sprite set plus palette bank for the unit's side | unit flag 0x8000 | read |
| `0809801C` | chooses between the two sprite sets for a map object | unit +0xFD, tile tests | partly |
| `0809A36C` | sets the in-water sprite on a map object | | partly |
| `080CB78C` | portrait index of a unit | record +0xB | read |
| `080CB7C0` | portrait palette index, by side | record +0xC / +0xD | read |
| `080CB808`, `080CB868`, `080CB928` | portrait size, pixels, sprite layout | record +0xB, `083E105C`, `08417F88` | read |
| `080CA0BC` | points a unit at its name; index 2 is the typed name | `085516D0`, save `02001F1C` | read |
| `080CA0F8` | name pointer back to an index; scans 107 named and 725 random entries | `085516D0`, `085680DC` | read |
| `080C9E00` | gives a random unused name of the unit's race (`clan.draw_name`; booted: pools) | `085680DC` | booted; read |
| `080CEA80` | at a state reset, rerolls names of units whose record has name 0 | record +0 | partly |
| `080C92F0` | unit's job field, own job redirecting to current job | unit +5, +7 | read |
| `080C9F88` | sets up the unit's ability record, including the second command set | unit +5..+8 | partly |
| `08087C5C` | job-screen previews: own sprite for the record's starting job, generic otherwise | record +2 | partly |
| `08087B30` | loads small per-unit graphics chosen by sprite set | `08393F0C`, `083B5A5C` | partly |

### Selecting and placing units

| Routine | Does | Data | |
|---|---|---|---|
| `080C83CC` | finds the live or clan unit with a special index | unit +4 | read |
| `080C83A4` | first free temporary unit slot (12) | `02002FC4` | read |
| `0800977C` | New Game: clears the save RAM, makes the clan from encounter 28, money, items | literal `08009858`, save `0x0080` | booted |
| `0812260C` | `select_unit`: flags a clan unit (254, 255) or saves a battle unit into a selection | unit +0x28 `0x400`, `02002178` | booted (254, 255); read |
| `08123234` | `bind_selected`: actor id to the saved battle unit | `02002FC4`, `*020159CC` + 0x8D8 | read |
| `08124560` | `actor_to_spot`: a unit with no map object goes on deploy tile n of the encounter (`0800A018`); with a null list (279) the tile is read from address 0 | encounter +0x10 | read |
| `081255C8` | actor id to map object: 255 the flagged clan unit, 128.. bound, else special index | | read |
| `08124CE8` | binds actor ids 128.. to the battle units flagged `0x8000`, in slot order | `02002FC4` | read |
| `080C8194` | is this unit special index n | unit +4 | read |
| `08125578` | resolves a script actor byte: index, scene binding or flagged unit | | read |
| `08121CB4`, `08121C70` | scene binding for selectors 0x80 and up | | partly |
| `08122F58` | script opcode 0x1F: unpacks operands for the placement routine | | read |
| `081242A0` | `place`: the unit with a given index, else a temporary one from the template (judges from encounter 29); last operand its job, side 1..3 sets `0x8000`, `0x2000`, `0x1000` | `0852324C`, `0854D1DC` | read |
| `0809716C` | makes a unit's map object: appends it to the object list (the order `select_unit` walks), sets unit +0x28 bit 0 | | read |
| `08123E00` | `maptype n`: empties the 12 battle records; 1 also clears the clan's `0x400`, `0x80` flags | | booted (1); read |
| `08125444` | picks a free tile of three and places a unit there | script operands | partly |
| `08125A5C` | dialogue handler; speaker with no live unit uses the table's portrait | record +0xB, +0xC | partly |
| `08124BB4`, `081256D4` | build a battle's units from encounter records | `0854CD54` | partly |
| `080CA744` | builds units from an encounter's list into an array | `0854CD54` | read |
| `08096E18` | the same, then puts them on the map | | partly |
| `0812BA08`, `080BAB90` | add the encounter's judge | encounter +0x21, encounter 29 | partly |

### Recruitment and behaviour tied to an index

| Routine | Does | Data | |
|---|---|---|---|
| `080D241C` | builds a recruit for a mission: pool, weighted pick, coded characters | `08529764` | booted (Ritz); read |
| `080D2380` | recruit pool from the mission's two items | `08521214` +0x0E | read |
| `080D2300` | recruit chance bonus from the same items | `08521214` +0x0D | read |
| `08122160` | scripted re-offer: maps a character index to a mission id and builds the recruit | flags, mission ids 0x179..0x190 | booted (Ritz); read |
| `080802E4` | accepting a new member: copies the unit into the first empty clan record (`0803600C`), sets flag 0x258..0x25C | flags | booted (story recruit); read |
| `080868D4` | clan menu; dismissing clears the same flag and wipes the unit | flags | read |
| `08075620`, `080CA394`, `080CA5C4`, `080CA520`..`080CA580` | the Party menu's unit panel and the numbers it reckons | unit record, job, items | booted; read |
| `0800977C`, `08002824`, `08002838` | New Game seeds the generator with 1 before it makes the clan | `030034B0` | booted |
| `080D2F2C` | sets flag 0x5A7 while the clan has 5 units or fewer | unit +4 | read |
| `080C8EBC` | second command-set choices; differs for enemies and indices 9, 10, 0x5E | unit +4 | partly |
| `0812C97C` | an effect check with exceptions for indices 4 and 12 by recruit flag | flags 0x25A, 0x25B | partly |
| `08009CE0` | battle: flag 0x256 when the clan's first unit is down (returns 1), 0x257 when index 8 is | unit state | read |

## Status, turns, AI

Details: [battle engine](formats/battle-engine.md).

| Routine | Does | |
|---|---|---|
| `0809DF7C` | charges CT for every unit | read |
| `080A433C`, `0812EA44`, `0812E6E0` | reactions: queues what one casts (five have a fixed ability id), whether it triggers, its condition ([reactions](formats/game-data.md#reactions-that-cast-an-ability-record)) | read in part |
| `0812E368` | effective speed (Haste, Slow, Speed down) | read |
| `0812F1DC` | AI percent roll | read |
| `08131C58` | clears duration counters whose status bit is off | read |
| `080CDD1C`..`080CE380` | status bit setters | read |
| `080C32C0` | AI ability evaluator; jump table `080C3624` by effect routine | rolls read, bodies partly |
| `080D3508` | starts a spell animation (table `083947D8`) | read |
| `080D791C` | loads an animation's graphics, one 12-byte entry at a time | partly |

## Laws, judges, law cards

Decoded with `ffta/battle/laws.py`.

| Routine | Does | Data | |
|---|---|---|---|
| `081343C8` | does this action break this law record? | `08528F34`, `0813442C`, `083A8C3C` | read |
| `08135750`, `0813569C` | first active law broken by an action (index+1) | `02003C34` | read |
| `0813522C` | same for the paired (recommended) laws | `02003C34`, +0x01 | read |
| `081352CC` | walks an action's targets looking for a recommended-law match | | partly |
| `08135624` | HP-law test for one unit | type 5 | read |
| `08135550`, `081357E8` | yellow or red from record +0x0C | +0x0C | partly |
| `080B3150`..`080B336C`, `080A95EC`, `0812E1A8`, `08130454` | combo: gathers the partners, tests one, its eligibility, the damage | `0852736C` | partly |
| `080C045C`, `080C47FC`, `080C286C`, `080C26EC`, `080D2F78` | the computer's move search down to the thrown item by level | `085295D4` | partly |
| `08134BD0` area | combo-attack law test, then severity | | partly |
| `08134A10` | hand out a card: counters, flags, prison term, judge points reset, log | unit +0x28, +0x102, +0x103 | read |
| `08134AFC`, `08134B38` | wrappers for the above (B38: plain yellow) | | read |
| `080D2F0C` | prison term in battles | +0x102, +0x103 | read |
| `0802DC60` / `0802DF50` | add an entry to the offence log / find a free one | `02003C3C` | read |
| `0802DF90` | penalty tier 0..3 | +0x102, +0x103 | read |
| `0802DD58`, `0802FF84`, `0802DE10`, `0802DE58` | count / fetch logged offenders | `02003C3C` | read |
| `08128FC4` | apply a penalty and write its message | `08129008`, `083A8260..827E` | read (kind 5 partly) |
| `08128C3C` | the stat cut of kind 1 | `083A8260` | read |
| `08128E40` | remove n random law cards | `02001F3C` | read |
| `08128EE0` | remove a monster from the bank | `02002E78` | read |
| `08128968`, `081295C8`, `0812949C`, `08128B4C` | post-battle judge panel and its text | | partly |
| `08133758` | forgive one yellow card | log, +0x103 | read (caller unknown) |
| `0802DA00` | build today's law list | `08528E1C`, `02001F6A`, `02002190`, mission id | read |
| `0802DBA0` | battle setup: clears the log, builds the list | | read |
| `0802D764`, `0802D7A0` | count / compact the active list | `02003C34` | read |
| `0802D824`, `0802D934` | clear per-battle law flags on units | unit +0x28 | partly |
| `08035E04` | choose the law set from story flags; a change refills the card stock | `02001F6A/6B` | mGBA |
| `080360F8` | advance the day and month; re-roll card market every 4th day | `02002FBA/BB` | read |
| `08122EF8` | cutscene `op_1D`: set the law-mode / stage byte | `02002190` | read |
| `08039424` | screen listing the 20-day set with both laws | `08528E1C` | partly |
| `0802E160`, `0802FC74`, `0802F560`, `0802F100` | in-battle Laws screen and card menu | | partly |
| `0802E338` | may a card be used now (flag 0x207, no law 83) | | read |
| `0802755C`, `0802ECEC` | which cards are usable / which laws a card hits | +0x00 | read |
| `0802F040` | play a card | active list | read |
| `080CCA80`, `080CCAAC`, `080CC2B4`, `080CB27C` | count, add, compact, sort held cards | `02001F3C` | read |
| `080CCA20` | rank of a card | +0x00, `0839475C` | read |
| `080CC218` | market value of a card | +0x00, +0x0E | mGBA |
| `080CC0DC`, `080CC198` | roll the market's up / down categories | `02002E5E` | mGBA |
| `080CBF34` | refill the card stock at `02002E64` | `08528C86` | mGBA |
| `08124F24` | after a battle: refills the card stock (scene `finish 4`) | `0200F424` | read |
| `080D2114` | random item | | read |
| `080D21A8` | random reward card | `08528E1C`, `08528F34` | mGBA |
| `080BB5C4` | who earns judge points from an action | | partly |
| `08092784`, `080BAB90`, `080BC7AC`, `0812BA08` | pick the battle's judge from encounter +0x21 | `0854CD54` | read |
| `08099544` | "is there a judge", asked before every law effect | | read |
| `08052870` | card keeper trade screen (`worldcards.py`); `080530A0` marks a card, `080531AC` is the price gate | stock `02002E64` | partly |
| `0805CF5C`; `0805D534`, `0805D784`, `0805EAA8`, `0805DAA8` | the pub: its mode; menu, rumour list, missions, page keys | `08393890` | mGBA |
| `080D1B80` | which rumours a pub tells | `085573F4` | mGBA (the list) |
| `0805FB9C` | place and size of the pub's list windows | `08393890`, `08393910` | mGBA |
| `08015DAC` | icon of an item, a mission item too | `0851FAA4` | read |

## World map

Decoded with `ffta/gamedata/worldmap.py`.

### The screen and the walk

| Routine | Does | Data | |
|---|---|---|---|
| `08030088` | sets up the world-map block; on a new game clears the 30 place records and puts two places down | `08391E40`, `083931B0`, save `0x2C10` | read |
| `08030044` | put location in a slot: flags, slot (+1), progress cleared | save `0x2CC0` | read |
| `08030200` | game mode 1: loads the world map and runs its task `0803197C`; on return from a mission, copies the awarded symbol into the placement window | mission +0x12, variable 0x80 | partly |
| `0803197C` | main state machine (jump table `080319A0`); states 12/13 (`08033364`, `080333E4`) place Bervenia Palace and Ambervale and unlock their slots | save `0x2E58` | partly |
| `08036330` | slot of a location | save `0x2CC0` | read |
| `08036350`, `080363C0` | location sitting in a slot, 0 if none or locked | save `0x2CC0`, `0x2E58` | read |
| `08043F64` | new game: current slot = 18 | save `0x2E54`, `0x1F69` | read |
| `08043F90` | puts the party marker on the current slot | save `0x2E54` | partly |
| `0804BB10` | neighbour of a slot along a given path | `08391E40` | read |
| `0804BB5C`, `0804BBC0` | route between two slots: fewest paths, then shortest | `08391E40`, `083931B0`, save `0x2E58` | read |
| `0804BD4C` | n-th point of a path, optionally from the far end | `083931B0` | read |
| `08037428` | cursor movement; while walking, puts the cursor at the followed figure + (6, 4) | | read (disassembly) |
| `080445DC` | makes the figure of a marker record | save `0x2E34` | read |
| `08044E44` | one clan's next step by behaviour; stays on odd days | 6-byte records | read |
| `080447B4` (with `08044B8C` inside it) | walking task: routes, clan collisions, the day, then what waits at the slot | | read (fftadecomp Parked) |
| `08045260`, `08044D90` | one frame of a figure's walk; its facing | `083931B0` | read |
| `080D17C4` | what waits at a slot: clan, story mission, mission of the place | `08563A70`, mission +0x45 | read |
| `080D1C94` | dispatch count-downs | missions | read |
| `08031348`, `08038324`, `080314C8` | world map tiles, maps, palettes | `08951588`, `089542A0`, `08954B4C`, `08391960` | read |
| `08035174`, `0804C044` | per frame: scroll, banner, icons; draws the 64 animated sprite entries | eight scripts | read |
| `0804C524`, `0804C4D4`, `0804C598` | set a sprite entry (script, animation, place) | | read |
| `080376AC` | next place to announce (flags 0x11): clears 0x10 | save `0x2CC0` | read |
| `0803172C`, `08035174` | loads and runs the map view another screen shows | | partly |
| `0803701C`, `08036D44` | location icons and their effects; the party's and clans' figures | `08391CA4`, `08391878`, place records | read |
| `0803687C`, `080366BC` | name banner under the cursor / over the party | `083AB42C`, `08391A48` | read |
| `08035D00`, `08035CAC`, `08035BD4` | month picture, day number, funds digits | `083ACD68`, `0839195A` | read |
| `08036B18`, `08036CA8` | Engage! popup; dust of a place put down | `083AD154`, `083AEC28` | read |
| `0803616C` | cursor over a slot; cursor movement | `08391E40` | read |
| `080360F8`, `08035E04` | next day, month; story stage | save `0x2FBA`, `0x2FBB` | read |
| `080D2E60` | the daily step (clan ageing and spawning), after a path is walked | | partly |
| `0803D290` | prints the selected place's name | units strings 717+n | read |
| `0803D320` | menu list of placed locations | `0839191C`, save `0x2CC0` | read |
| `0803283E` (inside a task) | shows a place's description message (SELECT) | `0839191C` | mGBA |
| `08019A50`, `08019A8C`, `08019AE4` | global message id to bank and index; show it in a HELP box (`0801174C`) | `0836DA1C` | mGBA |
| `08034E88` | per frame: runs the handler of each open window (kind per slot, `W+0x4B8`) | | read |
| `080359E4` | opens window kind k in slot n | | read |
| `08043468`, `0804393C` | foot menu (kind 1), System menu (kind 2) | `081499AC`, `081499B6` | read |
| `08043DF4`, `08043ECC` | their item lists | `085567F0`, `0852A13E` | read |
| `0803BAE8`, `0803CDAC`, `0803CEF8` | a place's Info window (kind 4), its facility rows, the treasure line | `08391D1C`, `085668B0` | read |
| `08039424`, `08038ECC`, `0803920C` | the Law window (kind 5), its day rows | `08528E1C`, `08391D44`.. | read |
| `080CFCD0` (arg 1) | the day step: clans, then the missions on offer (items `0x020021C8`, list head `0x020028C8`) | `0855AE4C`, `08563A70` | mGBA |
| `080D17C4` | what starts where the party stands | | read |
| `0803D550`, `0803D3DC` | Area List window (kind 9) | `0x2CC0` | read |
| `08016344`, `08016560` | window frame; window inside | frame tiles | read |
| `08018524` | a window title's tiles | `0836D6E4`, `083D5070` | read |
| `0803CDAC` | builds a town's menu | `08391D1C`, `08391B20`/`A6C`/`B48`/`B50`/`B58` | read |
| `0803CEF8` | list of items shown for a place, plus the Treasure Hunt line | save flags +1, `085668B0` | partly |

### Treasure, areas, clans, money

| Routine | Does | Data | |
|---|---|---|---|
| `0803AD08` | collects a slot's occupied neighbours and their area types | `08391E40`, `08391CA4` | read |
| `0803A958` | after a placement, decides treasure codes, recursing two steps | above, save record +8..+B | read (from fftadecomp Parked) |
| `0803A7EC`, `0803A838`, `0803A8C0`, `0803A920` | match neighbour types against the treasure patterns | `08391BBC`, `BD0`, `BE8`, `C08` | read |
| `0803A07C` | treasure hunt screen: turns codes into rewards, hands them over | those tables, `08391C78` | partly |
| `080CECF4` | number of placed and freed areas | save `0x2CC0` | read |
| `080CFAD4` | daily turf step for locations 7..30: countdown, attack roll, loss | `085653F0`, variables 20+n | read |
| `080CFA48` | mark area n freed, restart its countdown, set flag `0x59F` when all are | `085653F0` | mGBA |
| `080D2FD8` | take the freed state off an area, set flag `0x580`+n | save `0x2CB4` | read |
| `080CF7F4` | maybe spawn a wandering clan, weighted by place | `08563A4C`, `08563A50`, `085644FC`, `08564670` | partly |
| `080CF690` | ages the five clan records and picks one to remove | save `0x2E34` | read |
| `080CC958`, `080CC9A0`, `080CC9F0`, `080CCCF0` | town row lookups: item type in the discount mask, item in the list, n-th item | `08528984` | read |
| `080CC8D0` | has a town gained items since last visit | variables 14..18 | read |
| `080CBC14` | shop price with clan and town discount | `0851D180`, `08527E62` | partly |

`08019758` (mission text: place name) reads mission +0x45, then byte +0 of that
12-byte record. `080D1E70` (already listed) is also what awards location
symbols: success effect on id `0x680`.

## Battle records

Decoded with `ffta/battle/battles.py`; `research/battles_consumers.py` lists readers.

| Routine | Does | Data | |
|---|---|---|---|
| `08009C18` (`08009AFC`) | start a battle from a 12-byte entry: event, encounter, roster override | `08563A70`, `08A19970`, EWRAM `02002170/72` | read |
| `0800A040` | passes the chosen entry to `08009C18` | save `0x3C2A`, `0x1F69` | read |
| `0800A018` / `0800A024` | encounter for map and deployment / for units, objective, BGM | | read |
| `080D17C4` | which entry a location plays: marker, then held missions | save `0x2E34` | read |
| `080D1A18`, `0803197C` (`08032628`, `080326B6`) | world-map state machine setting +0xA4 | mission +0x45 | read |
| `0803AE80` (`0803B616`, `0803B7DE`) | pub / pending mission menu: sets +0xA4 | mission +0x45 | read |
| `08123898`, `08123BC8`, `08123C0C` | script ops 0x53, 0x69, 0x6A: search entries, test flag bits | `08563A70` | read |
| `081253CC`, `08023AF4` | entry flag bits 2 and 3 | | read |
| `080B8414` | deployment tiles | encounter +0x10/+0x18 | read |
| `080B9B74`, `080CDD04` | B on the deploy screen takes a unit off unless unit +0xED bit 7 | unit +0xED | booted |
| `08124BB4` | place enemy units on spawn spots | encounter +0x14 | read |
| `080C84F4`, `080C8530` | where the judge stands | encounter +0x1C | read |
| `080B91DC`, `0802BA40`, `08075574` | deploy limit | encounter +0x20 | read |
| `08009E9C` | win and loss test by objective | encounter +0x22, +0x24 | mGBA (objectives 1, 3) |
| `0809A7B8`, `0809A77C`, `0809A848`, `0809A8C8`, `08098BB0` | count the units of a side still standing; objective 3 only the ids of `080C84C0` | | mGBA (`0809A77C`, `0809A848`), else read |
| `08092440`, `080C9644` | a battle unit's map object goes on the clan list, the enemy list or, a judge (ids 20..23), neither | unit +0x28 bit 0x1000 | mGBA |
| `080975DC`, `08021618`, `08021004` | action record of a sprite set by animation and facing; null: no sprite (handle -1); `08099C34` the event a unit's sprite is at | `08390E44` | mGBA (standing) |
| `080338E4`, `0803E3B4` | marker dialogue menu; its cost | `08564670` | read |
| `08046A4C`, `080330DE`, `0804834E` | the result screen: what happened is world-map state +0xA9; money, lose effects, story flag, the clan's experience (not for a wandering clan) | `08564670` | partly |
| `080354AC` | window kind and message index for an offer | | partly |

## Card stock, icons, screen graphics

| Routine | Does | Data | |
|---|---|---|---|
| `08005318` | extract entries of an 'A7' archive | | read |
| `080CB980` / `080CB99C` | item icon / its palette | `083C83FC`, `083C7FE8` | read |
| `080CB9B0`, `080CB9CC` | UI icon set / its palette | `083D3D64`, `083D3D18` | read |
| `08137EC4` area | menu graphics | | partly |
| `08135D6C` | title screen | `083A8C54` | partly |
| `08136084` | title screen state machine: a switch on a state byte that runs the New Game / Saved Game / Color Mode menu | | partly |
| `0813BEEC` | Square Enix logo | `089569F8` | partly |
| `0813F604..0813FCF0` | opening pictures | | partly |
| `08140310` | the book of the opening | | partly |
| `0812BD4C` | staff roll pages | `083A832C`, `08A1BEDC` | read |

## Named in our code

The code carries no comments; `git log` of 2026-12-25 has the earlier ones.

| Routine | Does | Name in our code |
|---|---|---|
| `0812FEC4` | damage reads what the ability needs in hand (+0x05) | `abilities.WEAPON_USE` |
| `080C841C` | job keys whose dispatch score takes the `listed_job` weight | `missionflow.LISTED_JOBS` |
| `080482B2` | the most clan funds, 99999999 | `missionflow.TOP_FUNDS` |
| `0808A268` | makes a menu window: place, size and title are its arguments | `worldmap.WINDOW_RULES` |
| `080D2FB8` | mission ids `080D1218` leaves out | `worldmission.DUMMIES` |
| `0804BDDC` | last step of the fade that brings the world map up; copied for BG only, OBJ stay one step short | `worldview.OBJ_LEVEL` |
| `080372FC` | the place's icon in the place windows | `worldview` |
| `080D4444` | palette script: a command between two untimed holds drops the saved colours | `spell.py` |
| `080DBC88` | breath: sound and side by element, facing 1 or 2 | `breath.SIDE` |
| `080D620C` | Judge: the sword's burst goes in front of the others | `judge.py` |
| `08011484`, `080DE10C` | an object plays once and goes; the animation set as the first picture starts | `skills.py` |
| `08126D34`, `0809836C` | `animate 9` of actors 20..23 is another pose, action 13 | `stage.PROP_ACTORS` |
| `08124710` | actors and jobs that go through their standing pictures | `stage.LIVELY_ACTORS`, `LIVELY_JOBS` |
| `080C8240`, `080C8260`, `080C8298` | unit flags of the groups of `units_pose`; group 0 has neither, past 2 is everyone | `stage.SIDES`, `OTHER_SIDE` |
| `08126BFC` | `set_facing` turns the picture only (unit +0x1F), later turns start from the way before | `stage._op_set_facing` |
| `080C7A74` | the map's objects are listed in the order they were made | `stage.py` |
| `080DE278` | the unit stands in animation 1, whose pictures hold no shadow, and that one is copied | `stage.py` |
| `080132B8` | the portrait's side widens the box: 2 tiles on the right, 6 more with a portrait | `stagebox.py` |
| `08000468` | where `savehook.s` returns unless L+R+Select is held | `savefile.py` |
| `03007FF0` | word that holds the address of the sound mixer's state | `music_test.py` |

## Our scripts

| Script | Works on |
|---|---|
| `ffta/battle/battles.py`, `research/battles_consumers.py`, `research/disasm_range.py` | battle records |
| `ffta/battle/laws.py` | laws, calendar, cards, fines, judges |
| `ffta/gamedata/worldmap.py` | slots, paths, locations, towns, clans, treasure |
| `ffta/scene/flags.py`, `flags_thumb.py`, `flags_rules.py` | story flag and variable cross-reference |
| `ffta/gfx/icons.py` | item and UI icons |
| `ffta/gfx/screens_assets.py`, `screens_codec.py`, `screens_gba.py`, `screens_export.py`, `screens_import.py`, `research/screens_probe/` | screen graphics |
| `tests/test.py`, `testlib.py` | runner and shared helpers |
| `tests/laws_test.py`, `worldmap_test.py`, `battles_test.py`, `flags_test.py`, `icons_test.py`, `screens_test.py` | one suite per area |
| `tests/worldmap_data_check.py`, `worldmap_data_boot.py`, `worldmap_data_cases.py`, `battles_boot.py`, `screens_save.py` | parts of those suites |
| `tests/selftest.py`, `boot_test.py`, `text_roundtrip.py`, `script_roundtrip.py` | write side, boot comparison, text and script round trips |

## Save file

Decoded with `ffta/savefile.py`.

| Address | What it does | Data | |
|---|---|---|---|
| `0813B0D4` | save slot entry: fills header fields, converts name pointers to indices, calls the writer, converts back | EWRAM buffer, slot | read |
| `0813B2A8` | writer: header, counter + 1, CRC, chooses four sectors, writes last quarter first | `03000860`, `030027B0` | read |
| `0813B480` | load entry: runs the loader, converts name indices back to pointers | EWRAM buffer | read |
| `0813B57C` | loader: reads four sectors, checks magic and CRC, up to three tries | `030027B0`, `030009CC` | read |
| `0813AE30` | scans the 16 sectors, keeps the highest counter per slot, builds the sector table | `FFTEX000` at `08149FF8` | read |
| `0813ADF0` | CRC-32 | table `08393318` | read |
| `0813AF98` | list of sectors to write: free ones from a timer-based start, then the slot's own | `030027B0`, `03000EB4` | read |
| `0813B060` | the four sectors of one slot, in order | `030027B0` | read |
| `0813BB04` | copies the load-menu summary into the header | save `0x1F1C`, `0x21A0`, `0x21B4`, `0x2FBC`, unit 0 level | read |
| `0813B9F8` | counts cleared missions for that summary | ids at `08529EE4`, flags `0x2FF + id` | read |
| `0813BA5C` | two more summary values, chosen by save `0x2182` | `08563A70`, `08564670`, save `0x3C28` | partly |
| `0813BBB8` | play-time clock (seconds, minutes, hours) | save `0x2FBC..0x2FBF` | read |
| `0813BC7C` | erases a slot's sectors (save with no buffer) | `030027B0` | partly |
| `0813BC30` | erases all 16 sectors | flash | read |
| `08141B14` | reads bytes from a flash sector | flash | partly |
| `0814224C` | writes one 4 KiB sector | flash | guessed |
| `08141BE0` | verifies a written sector | flash | guessed |
| `08142248` | erases a sector | flash | guessed |
| `080CA0F8` / `080CA1BC` | unit name pointer to index and back | `085680DC`, `085516D0`, `02001F1C` | read |
| `080CA150` / `080CA1F0` | the same for the 16-byte compact records | same tables | partly |
| `08000460` | per-frame routine of the main loop (keys are read here) | `04000130` | partly |

The status screen's own drawing routine was not looked for.
