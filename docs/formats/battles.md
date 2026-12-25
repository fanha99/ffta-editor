# Battles

[All formats](../formats.md)

Code: `ffta/battle/encounters.py`, `ffta/battle/battles.py` (`check`, `dump`, `apply`,
`roundtrip`), `research/battles_consumers.py` (who reads and writes the tables).

## Encounters and unit placement

**442 records of 0x28 bytes at `0x0854CD54`**, indices **1-based** (first real
record at `0x0854CD7C`; current index from `func_0800A018()`). The record layout
is under "Encounter record" below. Coordinate lists are `(u8 x, u8 y)` pairs in
`0x0854BBxx`; their exact lengths are at +0x0C..+0x0F.

### Unit record, 0x30 bytes

Encounter 28 is the clan of a [new game](save.md#the-clan).

Unit lists are packed back to back (gap = `count * 0x30`). A unit holds no encounter id: the link is the encounter's pointer (+0x04) and count (+0x00). The start tiles are the same: pointer +0x10 (also +0x18 for a second side), length at +0x0C+k, in the encounter, not in the units.

| Offset | Field |
|---|---|
| +0x00 | 1 generic unit; otherwise a special-unit id, and the actor id scripts use |
| +0x01 | job, index into the job table `0x08521A14` (name = that record's u16 at +0) |
| +0x02 | second job (second command set), 0 none |
| +0x03 | level, 0..99; 0 follows the clan level |
| +0x04 | random extra levels: 0..n is added |
| +0x05, +0x06 | x, y |
| +0x07 | facing, 0..3 |
| +0x08 | u16[5] equipped item ids, 0 empty |
| +0x12 | u16 to unit+0x105; probably a hidden item (unconfirmed) |
| +0x14..+0x27 | mastered abilities: bit b = entry b+1 of the race learn list |
| +0x28, +0x29 | equipped reaction and support, learn-list indices |
| +0x2A | u16 ORed into the unit's flags: `0x8000` enemy, `0x0800` undead (also set by jobs 68, 69), `0x1000` probably judge (set by code for script units 0x14..0x17), `0x2000`, `0x4000` unknown; `0x2000` or `0x8000` keeps its equipment out of the inventory |
| +0x2C | name override, an id of `names/characters.tsv`; 0 none |
| +0x2D | job title override, an id of `names/units.tsv`; 0 none |

Mission names (512) do not map one-to-one to encounters: the link is mission
record byte +0x45 (see ["Missions"](game-data.md#missions---0x0855ae4c-512-records-of-0x46)).

## Groups

Runs of encounter indices by the missions that lead to them (the list of
shipped battles names them): 30..58 the story; 235..326 other missions (71..121
at 235..284, 28..69 at 285..326); 398..420 area help (missions 336..358).
Open: 421..429 (missions 365..373) and 430..442 are called link and secret by
outside notes, not confirmed from the mission records; 175..234 have no
mission (the entry block 225..255 reaches 174..234); 28..29 as a new clan's
battles.

## How a battle picks its map

The script opcode handler at `0x08122D20` does:

```c
if (instruction[1] == 0)
    state[7] = g_table_0854CD54[func_0800A018()][0x02];  /* record default */
else
    state[7] = instruction[1];                           /* script override */
battle_mode = 0x0A;
```

Battle setup (`src/080241B4.c`, mode 0xA) then calls
`func_0801A100(state[7])`; `state[7]` is the byte at `0x02002037`.
**Map ids in data are 1-based and 0 means no map.**

## Battle records: entries, offers, encounters

**checked** = a script run over the ROM backs it. **read** = taken from the
consuming routine, not run. **guess / unknown** as stated. What has been seen in
the game says "booted".

### The chain

    world map -> u16 at window+0xA4 -> 12-byte entry (0x08563A70)
      entry+1  event id  -> event directory 0x08A19970 -> cutscene script
      entry+2  encounter -> map, deployment tiles
      entry+4  encounter -> enemy units, if nonzero
      entry+6  offer     -> 27-byte record (0x08564670): the "do you want to" menu

### 12-byte entry, 0x08563A70, 256 records

| off | field | meaning | confidence |
| --- | --- | --- | --- |
| +0 | location | 1..30, 0 none. Place name is units string 717+n. Missions are listed and matched by it | read (08019758, 080CFCD0, 080D0590, 080D1218, 080D17C4) |
| +1 | event | **the event id**: row of the event directory, so it picks the cutscene script that runs the battle. Script op 0x53 also searches it, from record 255 down to 1, so the highest duplicate wins | read (08009C18 -> 08009AFC; 08123898); checked: 210 of 220 entries with a battle name a script containing a unit load (op 0x4A/0x4E), against 85 with event+1 |
| +2 | encounter | u16; map and positions come from this record | read (stored at 0x02002170, getter 0800A018) |
| +4 | roster | u16, nonzero in 49 records; replaces the units only (see below) | read (08009C18, 081237D0, 08124BB4) |
| +6 | offer | row of the 27-byte table. Rows used: 0..50, 115..122 | read |
| +7 | no_escape | 0/1. Battle menu option index 4 is disabled when set; 08122160 also reads it | read (08027B2C, 08028FF4). The NAME is a guess: the menu label was not identified |
| +8 | flags | u8, only bits 0..3 (values 0,1,3,4,8,12) | checked |
| +9 | | 0 in all records | checked |
| +10 | unk_0A | u16, 0 in all records | checked |

Flags:

- bit0: script op 0x69 (08123BC8) takes its branch if set. read
- bit1: script op 0x6A (08123C0C) jumps if NOT set. read
- bit2: at scene end 081253CC enables the special unit with index 2
  (080C83CC(2), 080CE380(unit,1)). Set on records 1..26, 51, 116, 216..220. read
- bit3: 08023AF4 builds its request from the entry's own index instead of the
  pending mission. Set on 216..255. read

**+4, the two-record battle.** When +4 is nonzero, 08009C18 replaces the id in
+2 by the one in entry `225 + L` (L = location in the current map slot) and
keeps +4 as an override (0x02002172; getter 0800A024 returns the override when
there is one). Script op 0x4E then takes the units from the +4 encounter and
the positions from the +2 encounter (enemy spawn spots +0x14, facing target =
first tile of +0x10). So one layout per location serves many enemy parties.
The BGM op 0x4B, the objective banner, op 0x6D, the objective text and the win
check ask 0800A024; the map and deployment lists ask 0800A018.

Records 225..255 are the block code reaches through the literal `0x085644FC`.
Their +2 and +4 hold 61 encounter ids, 174..234, each once. All 31 +2
encounters are the same placeholder (one level-1 Soldier); the 30 +4 ones are
the real rosters (26 of five units, 4 of six, all level 0).

The id at `0x02002170` is written by `func_08009C04`. 16 of the 19 callers of
getter `func_0800A018` index the encounter table with it.

Special records: **211** (index 0xD3) is the "no battle" entry used when a
mission arrives with no entry of its own. 174 and 211..215 are all zero.
**226..255** are wandering clans: location = offer = index-225, event 168
(checked).

### Which entry a world-map mission plays (the +0xA4 question)

`(*0x03002810)->+4 ->+0xA4` is a u16 entry index. It is set:

1. from the pub / pending-mission menu: `mission[id].+0x45` (`func_0803AE80`);
2. on arriving at a location (`func_080D17C4`), first match wins: a world-map
   marker's `resource` byte; a held type 4/5 mission's +0x45; if that is 0,
   entry `0xD3` with the mission id kept in window+0x20;
3. by the world-map state machine `0803197C`.

Path 3 treats a mission id as an entry index, so **modding rule: on type 4/5
missions keep +0x45 == mission id**. The entry is then run by
`func_08009C18(entry, location)`. Wandering clans get entry `225 + location`.

### Encounter record, 0x0854CD54, 442 records of 0x28

| off | field | meaning | confidence |
| --- | --- | --- | --- |
| +0x00 | unit_count | u16 | known before |
| +0x02 | map | | known before |
| +0x04 | units | pointer, 0x30 each | known before |
| +0x08..+0x0B | facing0..3 | 0..3, facing of units placed from lists 0..3 | 0 and 2 read (080B9826: unit+0xF8 = rec[8+k]); 1 and 3 by symmetry. Range checked |
| +0x0C..+0x0F | counts | lengths of the four lists | checked: 691 lists tile 0x0854BB30..0x0854CD7C with no gap |
| +0x10 | deploy | (x,y) tiles where the player may place units | read (080B8414) |
| +0x14 | enemy_spots | enemy spawn tiles, one picked at random per unit; 10 each in 34 records | read (08124BB4) |
| +0x18 | deploy_p2 | second deployment zone, used when story var 13 != 0 and bit 3 of 0x030028A0 is clear; 12 records | read; "link battle player 2" is a guess |
| +0x1C | judge_spot | one (x,y): where the judge stands, unless story flag 0x253 is set | read (080C84F4, 080C8530) |
| +0x20 | deploy_limit | most units the player may deploy | read (080B91DC, 0802BA40, 08075574) |
| +0x21 | judge | 0 none, else 1-based unit of encounter 29 | read (080BC7AC, 080BAB90, 0812BA08); range checked |
| +0x22 | objective | 0 "Defeat @!", 1 "Defeat all enemies!", 2 "Survive a few turns!", 3 "Destroy all targets!", other = as 1. Also picks the banner picture and the win test (08009E9C) | read |
| +0x23 | turns | nonzero only on record 54 (10), the one survive-objective record. Setting it does not limit a battle | name is a **guess**; no effect in a boot test |
| +0x24 | defeat_check_off | the defeat test 0809A7B8 runs only when 0; always 0 | read |
| +0x26 | bgm | | known before |
| +0x03, +0x25, +0x27 | | always 0 | checked |

Objective counts: 1 -> 196 records, 0 -> 239, 3 -> 5 (39, 47, 305, 318, 323),
2 -> 1 (54), 5 -> 1 (30, the opening).

### 27-byte offer record, 0x08564670, 128 records (ends 0x085653F0)

The world-map marker: its title, its menu and what it costs and pays.

| off | field | meaning | confidence |
| --- | --- | --- | --- |
| +0 | name_index | title, pointer table 0x08565F14 | checked readable |
| +1 bit0 | talk_first | there is a dialogue / choice menu | read (080338E4) |
| +1 bit1 | no_gil | if clear, the battle adds [0x0201F510] to money | read (08046A4C) |
| +1 bits2..4 | marker_type | 2 and 4 move along a route | read (080445DC) |
| bits 13..20 | marker_dest | destination location; bit 7 = it is a slot | read (08045424, 080CF7F4, 080D0B48) |
| bits 29..35 | choices | message in archive 0x084B64A4: two labels split at "@c" | checked (16 non-dummy talking offers) |
| +4.4 / +5.4 | speaker1 / line1 | bits 36..43 / 44..51. Speaker <= 0x7F = job id, above = special unit; line = message in bank `[12]` of table 0x0836D678 (0x084B5374) | read; line ids checked in range |
| +0x0E / +0x0F | speaker2 / line2 | bank `[13]` (0x084B5A10), shown on accept | read |
| +0x10 / +0x11 | speaker3 / line3 | bank `[14]` (0x084B6128) | read |
| +7 / +9 | cost_item / cost_count | see codes | read (0803E3B4) |
| +0x0A / +0x0C | reward / reward_qty | qty is signed | read |
| +0x0D | result_a..d | four 2-bit codes: a no reader seen; b == 2 applies the mission's lose effects (080330DE); c selects window mode 6 (2) or 4 (3), or takes the item (1); d selects mode 7 (2) or 5 (3) | read; meaning only partly known |
| +0x12 / +0x15 | set_flag / set_flag_value | story flag written when the marker ends with result 6 (0804834E) | read |
| +0x14 | unk_b14 | 3 where a flag is set; same place as an opcode in mission effects, not read here | unknown |
| +0x16..+0x19 | unk_b16 | 0 in all 128 rows | counted |
| +0x1A | unk_b1A | nonzero in 53 rows, equal to the row number in most of them; no reader found | unknown |

Item codes: 0 none; 0x8000 gil in units of 200; 0x4000|n law card n; >= 376
mission item, name = units string 0x1F2 + (code-375); otherwise item id. The
decompilation notes a game bug: paying with a mission item removes every copy
(rows 44, 46). Not verified here.

### Write path

`dump` to TSV, edit, `apply` to a copy of the ROM. No pointer moves: a tile list
can shrink but not grow, `unit_count` is read-only, and records cannot be added.
Columns starting with `_` are labels.

### Not known

- +0x23: what it is for. On a new battle with objective 2, values 0, 1 and 255
  gave identical frames over 12 player turns, and the battle did not end. The win
  test (08009E9C) takes objective 2 as won only when no enemy is left, so a
  "survive N turns" battle cannot be made with this byte. Record 54's own battle
  ends by a turn count in the [trigger VM](scripts.md#the-small-vm-triggers).
- The menu option that entry +7 disables.
- Which `result_*` code is which button; offer +0x14 and +0x1A.
- Offer name rows 121..124 and offers no entry names.

### Spare entries

Entries 171..200 are all zero in the ROM and no mission's +0x45 names them.
Booted (`tests/slots_test.py --boot`):

- a copy of entry 1 in 171 drives the opening through script op 0x53, as far as
  the battle menu;
- a held scripted-story mission whose +0x45 is 171 or 200 starts its battle
  when the party reaches the location, as far as deployment.

Changing +0x45 on such a mission breaks the "+0x45 == mission id" rule of path 3
above, which these tests do not reach. Slots 172..199 were not booted. +0x45 and
the index op 0x53 stores (`0x02003C2A`) are bytes, so an index past 255 needs
code changes.

### Adding a battle

`ffta/battle/newbattle.py` writes a mission record, a 12-byte entry and an encounter,
plus the name and description. No code is changed.

| Part | Where it goes |
|---|---|
| mission | records 407..486, all zero but their number; their done flags 0x496.. are otherwise unused (`ffta/scene/flags.py`) |
| entry | 171..200; +0 location, +1 the template's event, +2 the new encounter |
| encounter | 443 up, with the encounter table moved to free space |
| name | the mission's pointer in `0x0855A64C` |
| description | missions 201..512 use u16 offsets at `0x084AADFC`, one literal `0x08013CC0`; the table is moved and the new slot repointed |

A mission of type 2 with a rank and no conditions is listed by the pub, then
appears in the menu of its entry's location; choosing it there starts the battle.
The template's event 173 addresses no actor, so any units will do. A battle's
`event` key plays another event instead, such as a new
[scene](scripts.md#adding-a-scene).

The spec's `dispatches` list adds missions with no battle: a mission record, name
and description only. `cond1_flag` of a done flag lists one after another
mission, and `need_item1` makes it take an item.

Booted (`tests/newbattle_test.py --boot`): accept, deploy, win, done flag set,
gil paid. The town scales the fee (200 costs 300 in Cyril).

`map` may be a new slot: a battle on a re-encoded copy of its map looks as on
the shipped one and is won (`tests/campaign_test.py --boot`).

Limits: 30 battles (the spare entries). Tools that read mission names from a
built ROM stop at the last new one, because they expect rising pointers. The
objective and bgm keys are not booted, nor is playing a second new mission.

### Other endings

Three keys on a battle (`ffta/battle/endings.py`):

| Key | Effect |
|---|---|
| `"survive": {"turns": 9}` | won once 9 turns have been taken, both sides counted |
| `"survive": {"turns": 5, "unit": 2}` | won once unit 2 (Marche) has had 5 turns |
| `"defeat": 40` | won when unit 40 falls, other enemies standing or not |
| `"defeat": {"unit": 40, "hp": 50}` | won when unit 40's HP is below 50% (10..100) |
| `"protect": 8` or a list | mission lost (event 0xAA) when one of them falls |

A unit is named by its id, byte +0x00 of the encounter record; a unit of the
spec takes `"id"`. 1 is generic; any other is a special unit
([game data](game-data.md)), and the unit takes its look. Some ids are
invisible from behind, and a judge's id counts for no side ([unit ids](#unit-ids)).

- Defeating every enemy still wins, and Marche's fall still loses.
- Tests run when a turn starts (bank 3) and after what banks 5..7 cover; a fall
  to protect is tested before a win.
- The encounter's objective byte and text are not changed by `defeat` or
  `protect`; `survive` defaults it to 2.
- There is no round in the game: turns come by speed. The turns of a fallen unit
  are no longer counted in the total (from the handler), which delays the end.
- Survive by Marche, and `protect` of a unit the encounter lacks, place that
  unit on a deployment tile in the intro and set unit bit 47, which the deploy
  screen's B button tests (`080CDD04`, unit +0xED bit 7): it counts against
  `deploy_limit` and cannot be taken off. The bit is not saved.

Each distinct rule takes a cutscene group no battle uses (15 first), with copies
of scripts 61:0..61:4 and of group 61's end triggers. At most 8 distinct rules a
build. Booted (`newbattle_test.py --boot`): survive both forms, defeat, defeat
by HP at 100, protect of an enemy-side unit. A placed clan unit's fall has not
been seen.

### Unit ids

What byte +0x00 does to a unit of a new battle. `actors.py` warns, for a unit
the shipped encounter did not have, of an invisible one and of a judge that is
the only enemy.

**Drawn or not.** The sprite set is the special record's +0x04 (`080CB714`). A
set is a list of 12-byte action records; the standing one is record 0 facing 0
or 3 and record 1 facing 1 or 2 (`080975DC` -> `08021618` -> `08021004`). A
record with a null pointer makes no sprite: the unit is there, plays and counts,
unseen. Facing is byte +0x07 of the unit record (unit +0xF8); jobs with flag 2 at
+0x31 (99, 100, 109..111) read the copy the map object took of it (`0809716C`).
Id 0x52 is turned to facing 0 at battle setup (`08124BB4`, `081256D4`).

| Ids | Standing picture |
|---|---|
| 2..18, 20..29, 32..47, 56, 71..82, 85..94 | every facing |
| 19, 30, 31, 48..55, 57..70, 83, 84 | facing 0 and 3 only |
| 95 and up | no record; added ones follow their sprite set |

Booted (mGBA, facing as said): drawn 3, 5, 6, 9, 13, 14, 18, 27, 28, 33, 40, 77,
81, 85, 90, 93, 94 facing 1; 7, 20, 36, 93 facing 2; 82 facing 1 and 2; 19, 30,
48 facing 0 and 3; 50, 61, 83, 84 facing 0. Invisible: 31, 48, 55, 57, 66
facing 1; 19, 30, 48 facing 1 and 2; 50, 61, 83, 84 facing 1. Ids 95 and up are
not shipped; 100 reads another table, and a clan unit beside it was not drawn
either.

Other actions have their own records (walk 2, 3; animation 12, used when weak,
6, 7); the front-only sets lack most. Not booted.

**Won at the start.** `080C9644` flags ids 0x14..0x17 (20..23) as judges, unit
+0x28 bit 0x1000 (a record's +0x2A can set it too). `08092440` puts a judge's
map object, and that of a unit with +0xED bit 6, on neither the clan's nor the
enemy's list. The win test `08009E9C` walks those lists (`08098BB0`), so
"defeat all" (objective 1) with no other enemy is won before the first turn.

| Test | List | Does not count |
|---|---|---|
| clan wiped out (+0x24 = 0), `0809A7B8` | clan | fallen (HP 0 without +0xE8 bit 2), +0xE8 bit 6, +0xED bit 6, unit flag 0x2000 |
| objective 1, 2, `0809A77C` | enemy | the same, without the 0x2000 clause |
| objective 3, `0809A848` | enemy | those, and every id not in `080C84C0`: 30, 31, 57..70, 82..84 |
| objective 0, `0809A8C8` | enemy | those, and units without flag 0x4000 |

Booted: a lone enemy 20, 21, 22 or 23 wins at once; a lone 1, 19, 24 or 26 does
not. A Goblin with 20 or 23 beside it: not won at the start, won by knocking out
the Goblin alone (two Goblins are not). Objective 3: a lone Goblin wins at once,
a lone 83 does not. The other rows are read, not booted.

### Boot tests

`tests/battles_boot.py`. Seen in game: entry +2 picks the encounter. Edits to
the encounter objective and judge_spot produced no visible change.

**Editing the opening's units** (booted, mGBA, to the first turn). The scene
places all nine itself: moving each by a tile changed no frame looked at. A
tenth unit appended to the list stands where its record says. A new level
shows in the unit panel (seen as the value set or one more: not explained).

**What a scene decides** (read from the 217 battle scripts). All build their
units with `4E load_units`; a unit stands where its record says unless the script
puts it on a tile with `1F`, `20`, `21` or `2F` (20 entries; the opening places
all nine, most others one or two). `0C setmap` with operand 0 loads the record's
map; entries 7, 10, 13, 20, 22 and 220 load another first and end on 0, while 17
and 224 load only a map of their own (55, 66; not booted). `actors.py`
(`scene_overrides`) lists both.

**Swapping an encounter under a script.** A script addresses its actors by id,
which for these units is byte +0x00 of the unit record. The opening (event 1,
script 1:0) drives 15, 16, 17, 23, 24, 25, 26, 56 and 76: the nine units of
encounter 30. Pointing entry 1 at encounter 31 hangs on a black screen; the same
swap with encounter 30's unit list copied to 31 plays on 31's map as far as the
player's battle menu (booted, `entry1units`).

`ffta/battle/actors.py <rom> <built rom>` reports such entries, and `campaign.py` runs
it on every build. It compares with the original: an actor the script names that
the event's shipped encounters had, or that a script edit added, and that the
entry's encounter lacks. It reads the actor operand of the actor opcodes, not
the speaker of `message`. Only the `entry1enc` swap is known to hang.
It skips ids of 128 and up (no unit has one; the generic battles' scripts use
128) and a clan unit a script places and keeps itself (other endings).
