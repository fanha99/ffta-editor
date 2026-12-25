# Save file

[All formats](../formats.md)

## Save file

`ffta/savefile.py` checks, shows, edits and (with the emulator) creates them.

64 KiB flash, 16 sectors of 0x1000. One save = 4 sectors in any order.
Header, at the start of its first sector:

| off | size | meaning |
|---|---|---|
| 0x00 | 10 | "FFTEX0000\0" (8 bytes are compared) |
| 0x08 | u32 | save counter; highest per slot wins |
| 0x0C | u32 | CRC-32 (= zlib.crc32) |
| 0x10 | u8 | slot 0, 1, 2 (2 = battle save) |
| 0x12 | u8x4 | sector of each quarter, in order |
| 0x17 | u8 | 1 for slot 2, else 0 |
| 0x18, 0x19 | u8 | 1, 1 |
| 0x1A | 20 | hero name (load menu copy) |
| 0x2E | u8 | hero level |
| 0x30..0x31 | bits | play time shown in the menu |
| 0x52 | 20 | clan name |
| 0x74 | u16 | clan level |
| 0x76 | u16 | missions cleared |

The quarters concatenated are a copy of EWRAM from 0x02000000. CRC covers
0x2FC4 bytes (slots 0, 1) or 0x3CA8 (slot 2) with 0x0C..0x0F and 0x12..0x16
zeroed. A bad newest copy is not replaced by an older one: the loader retries
the same sectors three times.

Unit names are stored as table indices, not pointers: the game converts on the
way out (080CA0F8) and back (080CA1BC). Byte +0x106 of a unit says which table
(0: 085680DC, 1: 085516D0, other: the hero's name buffer at 0x1F1C).

### Contents (offsets in the concatenated data)

"Checked" = seen in a file the game wrote and consistent with what the game
then showed, or read from a routine. "Note" = third-party EWRAM note in other/
only.

| off | contents | status |
|---|---|---|
| 0x0080 | 24 units x 0x108 | checked (6 occupied; level, HP, job, items) |
| 0x1940 | inventory, 361 x {u16 id, u8 owned, u8 equipped} (ids 1..361) | checked |
| 0x1EE4 | second item bank, 14 records as at 0x1940 (ids 362..375) | read (080CB210) |
| 0x1F1C | hero name | checked |
| 0x1F3C | law cards, 20 x u16 | read, mGBA |
| 0x1F64 | u32 gil | checked in game (edited value displayed) |
| 0x1F70 | story flags, LSB first (080C9540) | read |
| 0x1FD0 | mission-done = flags 0x2FF + id | read (0813B9F8 counts them) |
| 0x2030 | story variables, bytes (080C95A8/C0) | read |
| 0x2182 | u8, which kind of place the save is from | partly |
| 0x21A0 | clan name | checked |
| 0x21B4 | clan level, +1 points; then a level and points pair for each of the eight skills | checked (level) |
| 0x21C8 | mission list, 64 x 16 bytes: u32 id bits 0..9, days 10..17, status 18..20; +4, +5 held mission items; +8..+0xE rolled rewards | read, mGBA |
| 0x25C8 | list order, 64 x {record, previous, next} pointers | read, mGBA |
| 0x28C8 | pointer to the first node | read, mGBA |
| 0x2CC0 | 30 locations x 12 bytes (ffta/gamedata/worldmap.py) | not checked here |
| 0x2B08 | mission items, 64 x {u8 item, u8 held, u16 mission} | read, mGBA |
| 0x2E34 | [map markers](game-data.md#rewards-the-list-areas-and-markers), 5 x 6 bytes | read, mGBA |
| 0x2E5E | card market: up, down, next up, next down, a byte each | read, mGBA |
| 0x2E64 | [card keeper stock](game-data.md#card-keeper-stock-and-reward-cards), 20 x u8 card ids | checked (RAM) |
| 0x2E78 | 20 x 16-byte compact unit records (name ref converted like units) | read, contents unknown |
| 0x2FBA | u8 read by the mission list builder (month?) | guessed |
| 0x2FBC | u16 hours, u8 minutes, u8 seconds (0813BBB8) | read |
| 0x2FC4 | slot 2 only: 12 more unit records, then battle state | read, contents unknown |

`savefile.py set` writes a later point of the story: `--place LOC=SLOT`,
`--here SLOT`, `--date M/D`, `--flag`, `--var`, and `--done MISSION` (done flag;
with `--data DIR`, a workspace, the mission's two winning effects). Booted: places and flags load
and survive a save (`tests/progress_test.py --boot`).

`--story MISSION --data DIR` moves to the point where that mission is offered:
story missions ask for the done flag of the one before (conditions at mission
+0x05), so it finishes the whole chain with its winning effects (`--story 26`,
Royal Valley, finishes 35). The mission is listed only once its location (+0 of
its battle entry) is on the map; the tool names it for `--place`. Booted: the
pub offers Herb Picking (3) and Thesis Hunt (4). Held missions, roster growth,
rewards and the places the player would have chosen are not filled in.

Held missions: 16-byte records from 0x21C8 (u16 id in bits 0..9, status in byte
2 bits 2..4, byte 3 days left, 0xFF = no limit), 12-byte list nodes `{record,
previous, next}` (EWRAM pointers) from 0x25C8, list head at 0x28C8. Poking one
record, node and head makes a mission held (`tests/slots_test.py`, booted).

Unit record (from 0x0080 + i*0x108): +0 name ref, +4 special unit index
(0 empty, 1 generic), +5 own job, +6 race, +7 job, +8 second job, +9 level, +0xA exp, +0x18/+0x1A HP/max,
+0x1C/+0x1E MP/max, +0x20 attack, +0x22 defence, +0x24 power, +0x26
resistance, +0x2A..+0x33 five item ids. The status screen's W.Atk is +0x20
plus the weapon's attack from the ROM item table (96 + 19 = 115).

+0x35 is the command set of the current job. A job changed by poking +7 and
+0x35 left an equipment-taught command greyed; change job and equipment through
the party menu instead.

### The clan

The 24 records at save `0x0080` (RAM `0x02000080`); 12 more for the battle's
other units at RAM `0x02002FC4`. What a scene needs of one:

| off | contents |
|---|---|
| +0x00, +0x106 | name (see above) |
| +0x04 | special unit index: its sprite and palette come from the special record |
| +0x07 | job: a generic unit (+4 = 1) is drawn from it, in the low half of job +0x0B (the enemy's colours are the high half) |
| +0x28 | u16 flags, below |

The rest of the record (`func_080C9644` makes it; `ffta/scene/clan.py`
`read_record`; each written by `savefile.py set --unit`):

| off | contents |
|---|---|
| +0x05 | own job: the base stats' job unless job +0x05 redirects (`0xFF`: the current job) |
| +0x06 | race 1..5, picks the learn list |
| +0x08 | second job |
| +0x09, +0x0A | level 1..50, experience 0..99 |
| +0x0B..+0x14 | element and resistances, copied from the job |
| +0x18..+0x26 | HP, max, MP, max, attack, defence, magic power, resistance (u16, 0..999) |
| +0x2A | u16[5] items |
| +0x34..+0x37 | list length, command of the job and of the second job, item command |
| +0x3A, +0x3B, +0x3C | equipped reaction, support, combo: learn-list entries (types 2, 3, 5) |
| +0x3D | movement change (boots; [game data](game-data.md#movement)) |
| +0x40 + i | entry i of the race's learn list: bits 0..6 AP/10 earned, bit 7 usable now |
| +0xD2 | u16 speed |
| +0xD6 | u16 JP |
| +0x102, +0x103 | red and yellow cards the judge handed it |
| +0xF6..+0xF8 | x, y, facing of the encounter record |
| +0xFC..+0xFF | movement type, terrain mode, jump, its complement |
| +0x107 | weapon |

**The Party menu** (`0x08075620` draws a unit): the name (+0), the job's name,
level, experience, HP, MP, JP and the two card counts as stored; the number "No.
n" is the record's place + 1 (not for guests or enemies). Reckoned
(`clan.panel`): move = job +0x28 (+1 with +0x3D = 1) + items +0x16
(`0x080CA394`); jump = job +0x29 (+1, +2 with +0x3D = 2, 3) + items +0x17 (stored
at +0xFE, `0x080CA2E8`); evade = job +0x2A + items +0x15, 0..100
(`0x080CA5C4`); weapon attack, defence, magic power, resistance and speed = the
record's + items +0x10..+0x14 (`0x080CA520`..`0x080CA580`, at most 999). The
arrows beside them are battle statuses. Booted: Caroline's screen.

There are no job levels. An ability is **mastered** when its AP/10 reaches the
entry's; a job unlocks by counts of mastered action abilities
([game data](game-data.md#jobs)). Equipment sets bit 7 of the entries its grant
record names for the unit's job (`0x080CCF44`); taking it off clears the bit
again, and the equipped reaction, support or combo, unless mastered or taught by
something else carried (`0x080CAF78`). Viera entries 0x1A and 0x21 are one
ability. The bag counts what is equipped (not for enemies, guests or with story
flag 62). Move, jump, evade and the weapon's attack on the status screen are not
stored there.

New Game: job, level (3, 4, 3, 3, 2, 2), items, abilities (equipment, then the
encounter's mask as `0xE4`) and the reaction and support are the unit record's;
Marche alone gets combo entry 11. The numbers are rolled, but New Game seeds the
generator with 1 first (`0x08009798`), so **every new game gives the same clan**:
`state = state * 0x41C64E6D + 0x3039`, a roll is bits 16..30. Per unit
(`func_080C9644`): for HP, MP, attack, defence, power, resistance, speed,
`base + base/20 - r`, `r` in -2\*(base/20)..+2\*(base/20), four rolls
(`(a + b - c - d) / 2`, `0x08002838`); one roll each for a level of 0 (the
clan's average) and for random extra levels; then per level, for HP, MP, speed
and the rest, growth/10 and, when growth%10 is not 0, one roll for one more;
last the name of a generic unit (1..4 rolls, `clan.draw_name`).
(The numbers of this paragraph are the shipped ones; see below.)
`clan.new_game` rolls them. Booted: a new game's six records
and names are as rolled; an item taken off and another put on in the Party menu leaves the
record and the bag as `savefile.py` does; level, experience, HP, MP, speed, JP,
a set item, reaction, support and combo written into a save are what the Party
screen shows.

Flags of +0x28:

| bit | meaning |
|---|---|
| `0x0001` | has a map object: set when one is made (`0x0809716C`), cleared for all 36 units when the map is reset (`0x08096C30`) |
| `0x0400` | picked by `select_unit` 254/255; stays across scenes until a `maptype 1` (`0x08123F60`, which also clears `0x0080`; booted) |
| `0x1000` | judge (`place` side 3) |
| `0x2000` | guest: fights beside the clan (the story characters of encounters 31, 34, 37 ...; `place` side 2); `select_unit` passes it over and its equipment is not taken |
| `0x8000` | enemy (`place` side 1) |

The 12 records at `0x02002FC4` are emptied by every `maptype` 0..6; an
encounter fills them in list order, and actor 128 + n is bound to the n-th of
them flagged `0x8000` (`0x08124CE8`).

#### The clan's numbers

`clan/rules.tsv` (`clanrules.py`, id, value, what) holds the numbers of the
code that the clan's Python uses: the seed (`0x08009798`), the generator's
multiplier and increment (`08002804`, `08002838`; the copy at `0x08137A94` is
another routine's), the three generic name pools and the tries (`080C9E00`),
Marche's combo (`080CA066`), the race and two entries that are one ability
(`080CD620`, `080CD1FC`), the units `select_unit` 254 passes over
(`0x0812268E`), the in-clan flags (`080802E4`, `08086EBC`), the flag of clan
experience (`0x08049436`) and of no bag counts (`0x080CB086`). The build writes
only changed rows, into those instructions, and refuses a number an instruction
cannot make. Booted: a new game with an edited seed, increment, names, combo and
twin entry is the clan Python makes from the file; the flags and `select_unit`
rows are read back only. A learn list's length is its rows in `learn.tsv`.

Still in code: ROM addresses and layouts, the encounter New Game uses (28), and
limits the game checks in many places (level 50, stats 999, clan and skill
level 99, AP 100 of a given ability).

New Game (`0x0800977C`) makes the clan from **encounter 28**'s unit list
([unit records](battles.md#unit-record-0x30-bytes)), record i to slot i with
`func_080C9644`: Marche, Montblanc and four generic units, whose names are
random. It reaches the list through its own pointer to encounter record 1
(literal `0x08009858`), which a moved encounter table repoints. So the starting
clan is edited in `units/units.tsv`, encounter 28 (booted).

Also set there, in code and not exported: 5000 gil, clan level and the eight
skills 1, items 362 x10, 367 x4, 373 x4, 375 x2; the names offered are
characters name 2 (Marche) and clan name 0 (`0x08565F14`).

`ffta/scene/clan.py` gives a preview this clan or a save's
(`python -m ffta.scene.clan WORKSPACE [--sav SAV]`).

gba-recomp never writes a save back, so `savefile.py newgame` patches a hook
(`ffta/savehook.s`) into a temporary ROM: the game's own save routine runs and
the flash is drawn on screen, then decoded. The result is the state at boot
(Marche + 5 members, 5000 gil, day 0), not a playthrough. Only slot 0 has been
written and loaded.
The hook sits at `0x08FFF800`, called from `0x08000460`; `savefile.py` embeds its
bytes, assembled with devkitARM: `arm-none-eabi-as savehook.s -o h.o`,
`arm-none-eabi-ld -Ttext=0x08FFF800 h.o -o h.elf`,
`arm-none-eabi-objcopy -O binary h.elf h.bin`.

### Seeing a `stats.py` edit in the game

Seen on the unit status screen (frame 8600): edited job move and item attack
show up. Keys: Start at title, Load, slot 1, dismiss the world-map notices,
Start, Party, pick the unit.

```
python -m ffta.savefile newgame <rom> build/new.sav --recomp ffta/core/mgba.py
cp build/new.sav build/run.sav
python -m ffta.core.mgba frames <rom or mod> --frames 8600 --input status.keys \
             --sav build/run.sav --out build/status.ppm
```
