# Game data

[All formats](../formats.md)

## Jobs and abilities

### Abilities

`ffta/gamedata/abilities.py` extracts all of this and re-runs the checks.

| table | ROM | records | stride |
|---|---|---|---|
| action abilities | `0x0855187C` | 347 (id 0 empty) | 0x1C |
| effects | `0x08553E70` | 209 | 4 |
| effect routines | `0x083A87B0` | 93 | 12 |
| target / hit / power functions | `0x083A8604` / `0x083A8678` / `0x083A86F8` | 29 / 32 / 46 | 4 |
| race learn lists (pointers) | `0x0851BA84` | 24 | 4, entries 8 |
| equipment grants | `0x08520080` | 225 | 0x14 |
| items (for reference) | `0x0851D180` | 376 | 0x20 |
| combos ([below](#combos)) | `0x0852736C` | 34 (0 none) | 4 |
| thrown items ([below](#thrown-items-throw-hurl)) | `0x085295D4` | 10 rows x 20 | u16 |

Ability record (getter `func_080CCD50(id, selector)`):

| off | field |
|---|---|
| +0x00 | u16 name, index into the string table `0x085567F0` |
| +0x02 | element: 0 none, 1 fire, 2 wind, 3 earth, 4 water, 5 ice, 6 lightning, 7 holy, 8 dark |
| +0x03 | AP cost / 10 |
| +0x04 | MP cost |
| +0x05 | 0 own power; 1 uses the weapon; 2 item type 0x0F; 3 item type 0x0D/0x0E |
| +0x06, +0x07 | range, vertical tolerance (+0x06 bit 7: use the weapon's) |
| +0x08 | cursor/area shape, 1..7 (not individually named) |
| +0x09, +0x0A | area size (low 6 bits), vertical tolerance (0x40/0x80 are special shapes) |
| +0x0B | power: final damage is scaled by power/100 when +0x05 = 0 |
| +0x0C..+0x0E | three effect ids (0/1 = none); every loop over them stops at three |
| +0x0F | u8, 1 on 340; 10 on Hunting (184), 0 on 0 and the totemas 312..316. No reader found |
| +0x10 | u32 flags |
| +0x14 | u16 animation id |
| +0x16 | u16 description: message n of the bank `0x08497418` (`0x080B5CF2` -> `0x08029528` -> `0x080273DC`); 0 = none |
| +0x18 | special result class (steal, summon, judge cards...), inferred from membership |
| +0x19, +0x1A | AI class (2 = status) and AI use chance in percent |

Flags, tested through `func_080CCD50(id, 11 + bit)` (count of abilities with the bit):

| bit | n | set means | readers |
|---|---|---|---|
| 0 | 104 | may target self | `0x080A0014` |
| 1..4 | 0 | law tests with parameter 1..4; no ability sets them | `0x08134550` area |
| 5 | 236 | offensive: the other side is listed first among targets; the AI pass needs it | `0x080B4DE8`, `0x080C1C6C`, law test `0x08134936` |
| 6 | 7 | the target's reaction does not trigger (Lightspeed, Greased Bolt) | `0x080C32C0`, `0x080A433C` |
| 7 | 27 | reflectable | `0x080C32C0` |
| 8 | 92 | usable with Doublecast (ability 33) | `0x08026AB8`, `0x08027918`, `0x080C045C`, `0x080C32C0` |
| 9 | 212 | usable while silenced | menus, `0x08133E18` |
| 10 | 55 | usable by a unit that a Controlled unit is linked to (`func_080970E8`): the other abilities are not offered. Public name "Beastmaster" | `0x08025FDC`, `0x08026F9C` |
| 11 | 20 | blue magic: the Learning support (id 12) learns it; not stealable | `0x080A7A80`, `0x08133CC8` |
| 12 | 145 | a covering unit takes the hit (Fight always) | `0x080A4274` |
| 13 | 308 | usable while confused | `0x08133E18` |
| 14 | 246 | stealable: may be picked from a unit's learned abilities | `0x08133CC8`, `0x08132E2C` |
| 15 | 42 | Return Magic (reaction 11) answers it | `0x080C32C0`, `0x080A433C` |
| 16 | 2 | thrown item (Throw, Hurl); Catch (reaction 4) stops it | `0x080C32C0`, `0x080A433C` |
| 17 | 71 | Absorb MP (reaction 15) triggers | `0x080A433C` |
| 18 | 94 | physical: weapon attack/defence stats; Counter (8), Bonecrusher (10) and Dragonheart (12) need it | `0x0812F48C`, `0x080A433C` |
| 19 | 55 | usable while Morphed (+0xEA bit 2) | `0x080270CC` |
| 20 | 327 | usable while story variable 13 is 1 (link battle, inferred); clear on Item, Capture and the monsters it takes, Parley, Draw Weapon among others | `0x08026B90`, `0x08026D44` |

Open: which routine uses the lists of bit 14; who tests `+0x0F`; the direction of the
link in bit 10 (which of the two units gets the short menu).

Effect record: `{target condition, routine, hit formula, power formula}`, each an index into a
function table above. A routine record is `{u32 code, u8 stat (0 none/status, 1 HP, 2 MP, ...),
s8 sign (+1 harmful, -1 beneficial)}`. Cure is two effects: heal HP for the living, damage HP for
the undead. Fire is one.

The editor names the indices (`EFFECT_*` in `ffta/gamedata/abilities.py`, `effect_label`); 200 of
the 209 records are fully named. Shown as numbers: target 1, routines 4 and 54 (empty functions),
hit 3 (`0812DAB8`), powers 13, 23, 24, 28. Notable values: power 3 and 14 return 999; 4 and 5 are
half and a quarter of current HP, 20 all of max HP (`08131760`, unit +0x1A), 41 half of max HP.

Damage (`0x0812FE38`): base from attack and defence, times power/100 (or a weapon term), then the
target's resistance to the element: 0 weak x1.5, 1 normal, 2 immune, 3 absorb, 4 half; then variance.

Race learn list entry: `u16 name, u16 description, u16 ref, u8 type, u8 AP/10`. Type 1 and 4: `ref` is
an ability id. Type 2 reaction, 3 support, 5 combo: `ref` is that family's own id ([combos](#combos); what the others do is
code, not decoded here). The description is a message id: 105..477 text bank `table 17`, 478 on
`table 19` (from the data, no reader traced). List 0 is the item commands, 1..5 the playable races (Human 142, Bangaa 77,
Nu Mou 95, Viera 85, Moogle 88 entries), 6..23 monsters. Lengths are a switch in `func_080C9ED8`.
Other readers: `func_080CD480` (learn list), `func_080C8D14` (equipment),
`func_0812F230` / `func_0812F328` (effect lookup).
Job record `+0x2E`/`+0x2F` = first and last list index the job owns; `+0x04` = race.

Encounter unit mask (+0x14, `func_080C9F88`): bit b set = list entry b+1 starts mastered.

Equipment teaches through item `+0x1D`, a grant record: `u8 count, u8 0, {u8 job, u8 list index}[9]`.

Authoring: a new spell that recombines existing target/routine/hit/power functions, with its own cost,
power, range, area, element, flags, animation and name, is data only. A new status, formula or
targeting rule needs code.

### Reactions that cast an ability record

The reaction dispatcher `0x080A433C` queues a fixed ability id for five reactions (id from the
learn-list `ref` of type 2). Read in code, not run on an emulator.

| reaction | ability | immediate |
|---|---|---|
| 1 Last Quicken | 34 Quicken | `0x080A5094` |
| 2 Last Haste | 42 Haste | `0x080A5098` |
| 3 Last Berserk | 234 Catnip | `0x080A50A0` |
| 12 Dragonheart | 7 Auto-Life | `0x080A50A8` |
| 14 Auto-Regen | 72 Kirin | `0x080A50B0` |

- Queued as an action of mode 11 on the reacting unit's own tile. The normal execution path reads that
  record: the three effects, shape and area (`0x080B4A1C`, called at `0x080A3EC4`), flags (reflectable
  is read at `0x080A2DF2`). So an edit of the record changes the reaction too.
- Not applied in mode 11: MP cost (`0x080A433C`) and the hit roll (`0x080A2F22`: always hits). AP
  cost and range play no part.
- Reactions 1..3 need HP <= a quarter of max (`0x080A4F30`) and are dropped if the unit already has
  Quicken (+0xE8 bit 1) / Haste / Berserk, whatever the record now does.
- Open: animation, name shown and power in this path (not traced); whether an area record reaches
  other units in play (Kirin, Cure).

### Jobs

`0x08521A14`, **116** records of 0x34 (0..115), ending at the unlock table
`0x085231A4`. `python -m ffta.gamedata.jobs <rom>`. The field getter is
`func_080C8570(job, other_job, selector)`.

| Off | Field | Read by |
|---|---|---|
| 0x00 u16 | name, 'units' string id | sel 0 |
| 0x02 u16 | 1..4 on jobs 112..115, else 0 | no reader found |
| 0x04 u8 | race; picks learn list `0x0851BA84` | sel 1 |
| 0x05 u8 | redirect: 0 none, 0xFF use the unit's other job, else that job | sel 2 |
| 0x06 u8 | 1 or 2 (2 on monsters, totemas, objects) | sel 3 |
| 0x07 u16 | sprite set | sel 4 |
| 0x09 u16 | second sprite set, 0xFFFF none | sel 5 |
| 0x0B u8 | palette nibbles, player / enemy | sel 6, 7 |
| 0x0C u8 | always 0 | sel 8 |
| 0x0D..0F | portrait, two portrait palettes | sel 9..11 |
| 0x10 u8 | command set: 4-byte records at `0x08527244`, u16 'ui' string | sel 12 |
| 0x11 u8 | innate element 1..8, 0 none | sel 13 |
| 0x12 u32 | 8 x 3 bits from bit 3: resistances fire, wind, earth, water, ice, lightning, holy, dark; 0 weak, 1 normal, 2 and 3 stronger | sel 14..21 |
| 0x16 u8 | low 7: status resistance %; bit 7: blocks a list of effects (`0x0812C97C`) | sel 22 |
| 0x17..19 | base HP, MP, speed | sel 23..25 |
| 0x1A..1F | 4 x 12 bits: base attack, defence, magic power, resistance | sel 26..29 |
| 0x20..26 | growth in tenths: HP, MP, speed, attack, defence, power, resistance | sel 41..47 |
| 0x27 u8 | equals +0x26 on all live records | no reader found |
| 0x28..2A | move, jump, evade | sel 30..32 |
| 0x2B u8 | [movement](#movement): low nibble type, high terrain mode | sel 34, 35 |
| 0x2C u8 | learn-list index a new unit has mastered (monsters) | sel 33 |
| 0x2D u8 | equipment set: u32 item-type mask at `0x0851D0F4` (bit = type - 1) | sel 36 |
| 0x2E..2F | first, last learn-list index of the job | sel 37, 38 |
| 0x30 u8 | index into `0x085231A4`, 20 x {job, count, job, count} | sel 39 |
| 0x31 u8 | flags: 1 monster, 2 immobile object, 4 schoolchild | sel 40 |
| 0x32 u8 | AI percent of the plain attack (job side of ability +0x1A) | `0x0813413C` |
| 0x33 u8 | unarmed attack power | `0x0812FE38`, `0x08130820` |

Unlocking (`func_080C8A24`): a job of the unit's race unlocks when, for each
{job, count}, the unit has mastered at least count action abilities (type 1)
in that job's range. No entries: always unlocked.

Levelling (`func_080C9B8C`): each stat gains growth/10, plus 1 with
probability (growth%10)/10; capped at 999; level capped at 50.

Job behaviour hardcoded in code (not from the table):
- jobs 68, 69 (Zombie, Vampire) get unit flag 0x800 (`0x080CA22C`).
- job 24 (Alchemist) gets the Item command (`0x080C8228`, `0x080C8C24`).
- jobs 44..67 map by family to ids 0xE5..0xED (`0x0812EDF0`).
- jobs above 82 are treated differently by `0x0812E5B4`.
- death/hit sound is chosen by race and a few job ids (`0x080DF640`).
- `0x080CABA8` tests jobs 2, 3, 13, 27, 28, 37, 83, 112..115 (purpose unknown).
- `0x080C9078` skips 80..82 and 85 and adds 77 for humans.
- hair ornaments (type 22) and items 0x11F/0x137/0x13C are race-4 only,
  whatever the mask says (`0x080CB5A8`).
- character kind 12 sets story flag 38, which unlocks job 35 (Sniper); kinds 9, 10, 94
  get no job list (`0x080C8A24`).
Not an exhaustive list.

### Movement

`func_080CA2E8` copies job +0x2B to unit +0xFC (type) and +0xFD (terrain mode).
[Terrain flags](maps.md#terrain-grid) are tested against them.

| Type | Jobs | Behaviour |
|---|---|---|
| 0 | objects, Judgemaster | none |
| 1 | most | walks |
| 2 | Floateye, Ahriman | crosses flag-1 tiles and units; flies a straight route |
| 3 | Vampire | crosses flag-1 tiles, units and missing cells |

| Mode | Jobs | Water (flag 2) and other effects |
|---|---|---|
| 1 | totema, judges, props | cannot enter |
| 2 | most | wades: one level lower, in-water sprite |
| 3 | flans, Malboros | stays on the surface |
| 4 | Vampire, bombs, sprites | surface, and flag-4 tiles |
| 5 | Tonberries, field judges | cannot enter; `0x081302F8` returns 0 (probably no fall damage) |

Unit +0x3D: 1 move +1, 2 jump +1, 3 jump +2 (no item gives these), 4 mode
becomes 5, 5 mode 1 or 2 becomes 3, 6 type becomes 3. Bit 0 of unit +0xE9
forces type 1.

### Items - `0x0851D180`, 376 records of 0x20 (record 0 empty)

| off | type | field |
|---|---|---|
| +0x00 | u16 | name, 'units' strings (item id + 123) |
| +0x02 | u16 | description message id (item id + 706) |
| +0x04 / +0x06 | u16 | buy / sell price; sell is also the discount floor |
| +0x08 | u8 | type 1..29, 30 consumable |
| +0x09 | u8 | element 0..8 |
| +0x0A | u8 | range |
| +0x0B | u8 | slot: 1 one hand, 2 two hands, 3 head, 4 body, 5 feet, 6 arms, 7 accessory |
| +0x0C | u8 | flags: 1 Doublehand takes both hands, 3 discountable, 4/5/6 in shop at rank 0/1/2, 7 in the random pool at any rank; 0 and 2 have no reader found |
| +0x0D | u8 | battle weapon palette |
| +0x0E | u16 | battle weapon graphic (0 on non-weapons) |
| +0x10..+0x13 | s8 | attack, defence, magic power, resistance |
| +0x14..+0x17 | s8 | speed, evade, move, jump |
| +0x18 | u8 | "unidentified" class 1..30; ui string 686+n; price u16[`0x08528968`+4n+2]*200 |
| +0x1A..+0x1C | u8 | properties while equipped |
| +0x1D | u8 | ability-grant record (`0x08520080`) |
| +0x0F, +0x19, +0x1E, +0x1F | | zero in all records |

Property codes: 1..40 = `1 + 5*(element-1) + k`, k = absorb, null, half, weak,
enhance. 41..55 immunity to frog, stop, slow, charm, immobilize, disable,
berserk, blind, confuse, doom, sleep, petrify, KO, silence, poison. 56 all.
57 KO/petrify/confuse/berserk/stop/charm/sleep. 58 zombie/blind/silence/frog/
poison/slow/immobilize/disable/doom. 59 petrify/frog/confuse/poison/blind/
silence. 60 better steal, 61 drain HP, 62 removes doom, 63 heals target,
64 auto-raise, 65 auto-reflect.

A grant entry with job 0xFF sets unit +0x3D to its second byte
(`func_080CCF44`), a [movement](#movement) change: Feather Boots 5, Galmia
Shoes 4, Fairy Shoes 6.

Descriptions: 376-message bank at `0x084D276C` (literal `0x0836D6CC`), message
= item id - 1. Ids are split into (bank, index) by `func_08019A50` through the
8-byte records at `0x0836DA1C`; items are bank 21, ids 707..1081. These text
banks are not among those `messages.py` reads.

Readers: `func_080CA7A4` (getter, sign-extends +0x10..+0x17), `func_080CBC14`
(price), `func_080CBDC0` (shop stock; rank from `func_080CC8B4`: u16
`0x02001F6C` <= 9, <= 19, more), `func_080D2114` (random pick: this rank's bit
or bit 7), `func_080CABA8` (equip rules), `func_0812EED0` (range byte, 1
bare-handed), `func_0812F8A4` (element), `func_0812F914` (affinity),
`func_0812CB64` (immunity).

+0x10..+0x13 are loaded signed, then clamped as unsigned to 255, so 128 or more
reads as 255. Bare hands count as type 17 (knuckles); a unit with bit 2 of field
0x28 counts as holding a gun, range 4 (`func_0812EE98`).

Data versus code:

- Data: stats, price, element, properties, shop rank, grants, graphic.
- Code, by type: plain-attack reach (`func_0812E1A8`). Spear: 1 tile, or 2 in a
  straight line - **the range byte is not read**. Bows/guns (13, 14, 19):
  Manhattan distance <= range, no height test. Others: adjacent; range byte not
  read. Height limits: spear dh -4..3 (tighter at 2 tiles), others -3..2; which
  end dh is measured from was not traced.
- Code, by item id: Sequence 51 (attack), Sapere Aude 148 (magic), Acacia Hat
  286 (resistance), Peytral 302 (defence) add a save counter at 0x02002030+n
  (`func_080CA7A4`); items 287, 311, 316 and all hair ornaments are viera-only
  (`func_080CB5A8`).
- Outside the record: icon, indexed by item id (`0x083C83FC`, palette nibble
  from `0x083C7FE8 + 2*id`, `func_080CB980` / `func_080CB99C`).
- There is no per-weapon hit rate and no on-hit status.

Support ids used by equip and damage code (= ref of the learn-list entry):
6 Monkey Grip, 7 Doublehand (x307/256 on a plain one-hand attack), 8 Double
Sword, 15 Shieldbearer.

### Missions - `0x0855AE4C`, 512 records of 0x46

`python -m ffta.gamedata.missions <rom>` reads them; `stats.py` writes them
(`missions.tsv`). Record n holds n in its first u16 and is named by string n of
the mission-name table `0x0855A64C`. The table ends at `0x08563A4C`, where the
next one starts. Field boundaries come from the getter `func_080CE4DC`
(selectors 0..64); meanings from its callers and the direct readers.

| Where | Field | Read by |
|---|---|---|
| +0x02 bits 0..2 | **type**: 0 dispatch, 1 takes a place on the world map, 2 battle, 3 story-line battle, 4 only dummies, 5 scripted story | `080D0B48`, `080D1C94` |
| +0x02 bits 3..5 | icon / category | `080CEBF8` |
| +0x02 bits 12..14 (from 16) | rank; 0 = never listed. **inferred** | `080CFCD0` |
| +0x02 bits 15..17 | which pub lists it. **inferred** | `080D0590` |
| +0x05, +0x08, +0x0B | three conditions `{u16 flag, u8 value}`: flag < 0x600 is a story bit that must equal value; else variable `flag - 0x600` must be >= value | `080CFCD0` |
| +0x0E bits 0..2 | month restriction, compared with save byte 0x2FBA. **inferred** | `080CFCD0` |
| +0x0E bits 3..10 | days it stays listed, 0 = for ever | `080CFCD0` |
| +0x0E bits 11..18 | days to finish once accepted, 0 = no limit (getter selector 16, printed at `0x0801922E`). **inferred**: matches the listings quoted by charlie-troy ([related work](../related-work/decompilations.md)); not seen in game | `0x080CE690` |
| +0x0E bits 19..21, 22..29 | how a dispatch completes (1, 2, 3) and the amount | `080D1C94` |
| +0x12 4 x 4 | effects, two on success then two on failure: `{u16 target, u8 op, s8 amount}`; op 1 add, 2 subtract, 3 set | `080D1E70`, `080D0F74` |
| +0x22, +0x24 | reward items; 0xFFF1.. pick at random from `0x08529494[n][20]`, 0xFFFF from row 7 | `080CFCD0` |
| +0x26, +0x28 | reward law cards, 0xFF at random | `080CFCD0` |
| +0x2A, +0x2B..0x32 | experience for the clan level, then Combat, Magic, Smithing, Craft, Appraise, Gather, Negotiate, Track | `0x08046204` |
| +0x33 | gil reward / 200 | `0x08047890` |
| +0x34 | AP reward / 10, with its percentage bonus; added to each ability the unit is learning from its equipment | `0x080478F8`, `0x08049064` |
| +0x35 | recruit pool: who may join on completion (150 Ezel, 152 Babus, 154 Ritz, 158 Cid); 0 none | `080D241C` |
| +0x36, +0x37 | required mission items: item id is 375 + value | `080CEECC` |
| +0x38 bits 0..10 | required clan skill (1..8) and level | `080CEECC`, `0805DF94` |
| +0x38 bits 11..16 | job that must be sent (key into `0x085231F4`) | `080611F0` |
| +0x38 bits 17..27 | clan skill and level that give score x1.05 | `080CF310` |
| +0x38 bits 28..33, 34..39 | job with score x1.2; job that fails | `080CF310` |
| +0x3D | mission item that makes it fail | `080CF310` |
| +0x3E | fee / 200 | `080CEC78` |
| +0x3F, +0x40 | wait before it returns, after success / failure | `080D1E70` |
| +0x41 u16 | flags: 1 listed first, 4 may be cancelled (charlie-troy), 8 repeatable, 0x10 / 0x20 item 1 / 2 is consumed, 0x40 / 0x80 item reward 1 / 2 shown as `????`, 0x100 / 0x200 the same for law card 1 / 2, 0x400 not listed | `080CFCD0`, `080CF118`, `080D0590` |
| +0x43 u16 | score a dispatched unit has to beat | `080CF310` |
| +0x45 | **record of the 12-byte table `0x08563A70`**, whose +2 is the encounter | `080D0B48`, `08019758` |

All type 1, 2 and 3 missions have a non-zero +0x45; no dispatch does.

Flag `0x2FF + id` marks mission `id` as done.

The nine experience bytes go to the clan's level and skills
([save](save.md#the-clan)); booted for battles and a dispatch.

Not established: +0x02 bits 6..11 (1..30 on 53 missions, no reader found).

The dispatch result is a grade, not a yes or no: 0 is failure, and 1..5 are
successes of falling likelihood (`0x08527E4A`, four bytes per grade, the first
the chance in 256). A held mission is 16 bytes: id (10 bits), days left to
count (8), status (3), then at +6 the grade; the unit sent has the mission id at
+0x16 and bit 2 of +0x28.

**The result screen** (`0x08046A4C`) takes what happened from byte +0xA9 of the
world map's state (`[0x03002810]+4`) and keeps a kind in `0x0201F4F3`:

| +0xA9 | from | kind |
|---|---|---|
| 0, with +0xAC missions counted down | dispatches (`0x080D1C94`) | 0 |
| 2 | a story mission's place (`0x080D17C4`, `0x080D1A18`; also `0x0803B5C4`) | 1 |
| 3 | a wandering clan at the party's slot (`0x080D17C4`) | 2 |

With kind 2 it skips the clan's level and skills (`0x0804946C`). So a dispatch
trains the clan (booted: Montblanc's dispatch, the clan's 18 bytes and the AP
he masters, as `savefile.py` computes them); the wandering-clan case is read,
not booted.

### Rewards, the list, areas and markers

`missionflow.py`, `worldmission.board`, `savefile.py`. **Compared with mGBA**
(`tests/missions_test.py`) except where marked **read**.

**Queue of rewards** (**read**, `08045DF4`): item 1, item 2 (an id over 375 is
mission item id - 375), then card 1, card 2 only while flag 0x207 is set. The
work block at [0x03002810] holds 16 entries of 8 bytes at +0x914
{u16 id, u16 kind 0 item / 1 mission item / 2 card, u16 quantity}, count at
+0x913.

**Handing over** (`0803890C`, the first 8 entries in order):

* Item 0x33, 0x94, 0x12E, 0x11E already in the first bank: story variable
  1, 2, 3, 4 goes up by 1 (to 255) and no item is given.
* Other items (`080CA900`): bank 1 (ids 1..361, save 0x1940) or bank 2 (ids
  362..375, 0x1EE4), {u16 id, u8 owned, u8 equipped}, one record an id. Over 99
  is lost.
* Mission item: flag 0x5AA set, first record with item 0 of the 64 at 0x2B08.
  None free: it waits.
* Card: first empty of the 20, then the hand is closed up and sorted by id
  (`080CB27C`) after each. Hand full: it waits.

What waits goes to the discard screen (**read** `0804B1xx..0804B7xx`; the
swaps `08038524`, `0803865C` compared): the player exchanges it for a held one,
which waits instead; leaving drops the rest and sorts the hand. Mission items
held by a mission are greyed there.

**Mission item records**: {u8 item, u8 held, u16 mission}. Accepting reserves a
free record of each needed item (**read**, `0805DF94`). When the mission ends
(`080CF118`) its records are freed; a win empties the one of need item 1 with
mission flag 0x10 and of need item 2 with 0x20.

**What a listing asks of the clan** (`080CEECC`): the clan skill level. A
mission with a needed item is always refused here: the routine compares item id
375 + code with the records' codes, which never match. This only matters when
the list is full.

**The list holds 64** (`080CFCD0`). Rewards are rolled before the room test.
When full: a mission with flags bit 1 removes the last entry that is not
running, the head excepted (`080CEDC8`). Another one needs `080CEECC` true and
evicts (`080CEF78`) from the end, head excepted, a status 2 entry with unmet
needs, else such a status 1 one, else from the head a status 3 one, tail
excepted; else it is skipped. An evicted id can be listed again in the same
pass. (`080CEF78` mode 2, any status 2 entry, is used by the pub's turf "Help"
insert, **read**, not ported.)

**Freeing an area**: a mission effect of kind "clear flag" on flag
0x587 + n (missions 0xFF..0x116 have it) that leaves the flag clear calls
`080CFA48(7 + n)` (**read**, `080D1E70`; the routine compared): place flags
lose 8 (attacked) and gain 2, place byte +2 = 0, the turf countdown and story
variable 20 + location become `attack_interval + rand % (interval / 2)` (u8, 0
is 1), and flag 0x59F is set when all 30 places have flags & 3 = 3.

**Marker of a type 1 mission** (`080D0B48`): the first of the 5 records at
0x02002E34 with figure 0, else the last (figure then 6). Record, 6 bytes, low
bit first: figure 0..2, set 3, looks 4..5, behaviour 6..9, goal 10..14, hidden
15, slot 16..20, announce 21, leaving 22, entry 23..30, mission 32..40, days
41..47 (120). Looks and behaviour are offer `talk_first` and `marker_type`; the
goal is the low 5 bits of `marker_dest` (the routine first turns a location
into its slot and then overwrites it with the number). Slot is that of the
entry's location. Hidden when a figure on the screen or a shown record stands
there. At the mission's end (`080CF118`) the record with that mission, else the
last, gets leaving and mission 0, and is emptied if still to be announced.

**Mission 0x17F** "Memories": its effects are empty. Accepting it (**read**,
`0805EF7C`) clears story flag 0x36 and ends, as `080D2D54` finds them and
`080D0ED4` does (compared), every listed mission of id 0x184..0x18C or flags bit
0x1000 that is not waiting: held items and marker released, then
`wait_after_loss` days or removed. No lose effects. The pub omits 0x17F in its
icon 1/0 turns while a flag 0x258..0x25C is set (`080D0590`).

## New jobs, items and abilities

A row numbered past the last record in `stats/jobs.tsv`, `items.tsv` or
`abilities.tsv`, with a `copy` column (`ffta/gamedata/stats.py`).

| | ids | what moves | limits |
|---|---|---|---|
| job | 116.. (byte) | table; 8 literals, the bound at `0x080C952A` | enemies and special units only ([the player](#new-jobs-for-the-player) needs code) |
| item | written 1000..1011, stored as 376..379, 381..383, 385, 388..391 | table (67 literals), item icon archive, the mission-item boundary 375 -> 391 (`newitems.py`) | 12; not sold in shops |
| ability | 347.. | table; 17 literals | learned through a `learn.tsv` entry's `ref`; lists keep their length |

The 12 ids are the blank icons among 376..391, the room the build makes; mission
items (stored as 375 + value elsewhere) move up 16. Cells holding a mission
item as an item id (rewards, gifts, offers, treasure, unit equipment) are
rewritten by the build.

Booted (`tests/builds_test.py`): an added ability in a learn list is listed in
the battle menu under the entry's `name`, cast at its own MP, and its banner
shows the ability record's name. What equipment teaches is stored in the unit
(bit 7, [save](save.md#the-clan)) when the item is given: a grant changed by a
mod does not reach an item already worn in a save until it is put on again.

Empty learn-list entries (type 0) in the playable races: Human 103 and 104,
Nu Mou 52, Moogle 51; Bangaa and Viera have none. An entry belongs to the job
whose +0x2E..+0x2F range holds it.

### New jobs for the player

Not supported: the tools change data, pointers and bounds, and this needs new
code. Read in the shipped routines:

- the job-change list (`func_080C8A24`) offers each race's own id range, 12
  places, up to job 43; the unlock story flag of a job is job + 3;
- jobs above 82 get no EXP, story kinds with flags 0x258..0x25C aside
  (`0x0812E5B4`);
- equipment teaches by job id: item +0x1D indexes 20-byte records at
  `0x08520080`, `u8 count, u8 0, {u8 job, u8 learn-list index}[9]`. A new job
  gains no AP from equipment; some records already hold 9.

### Room for more than 12

Read in the code; none of it written or booted.

- **Icons** are what limits: entry = item id, 522 entries. 376..385 and 388..391
  are blank (384 unused by `newitems.py`); 380, 386, 387 and 392..521 hold art,
  and code names some by number: `0x182` (386), `0x188`, `0x189`, and `0x18A` +
  byte +2 of a mission item record (`0x08521214` + 16 x number). More ids need
  the mission boundary moved further, these pictures moved up in the archive and
  each number changed. The shop count compare allows a last id of 509; the
  numbers built as `movs` + `lsls #1` end at 510. Open: the full list of numbers.
- **Inventory** (`0x02001940`) is searched, not indexed: 14 slots for ids
  362..375, 361 for every other id, new ones too. It is full only for a clan
  holding more than 361 different non-consumables (`func_080CA950` then
  returns -1).
- **Shop** stock: see [below](#what-a-shop-sells).
- **Random pick** (`func_080D2114` area) already ends at the moved boundary.
- Name and description are string ids in the record, not looked up by item id.

Literals `0x80735D4`, `0x80736FC`, `0x8075560`, `0x811C094`, `0x811F0AC` hold 375
or a near value but are not items (tile numbers, screen positions).

### What a shop sells

Read in the code; booted in one town with a temporary image, not in our tools.

`func_080CBDC0(out, category, progress, town)` fills the list for one tab:

- Ids 1..361 (count at `0x080CBE0C`) whose item flags +0x0C have the bit of the
  story progress `0x02001F6C`: 0x10 up to 9, 0x20 up to 19, 0x40 above.
- Then the town's list, entry k once k places are freed (`func_080CECF4`), with
  no test of the flags.

The tab is `func_080CBD34(id)`: slot 3, slot 4, weapon, type 20, type 28/29 or
slot 5, ids 362..375; else 255, no tab. "Weapon" is id 1..252 (`func_080CB1F4`,
and the same test inline at `0x080CAD04` in the equip rules), so an **added weapon**
is in no tab of the shop, and by the code in none of the inventory. An added
consumable gets 255 too and goes to the wrong inventory bank. In the shipped
table ids 1..252 are exactly the items of type 1..19, so a test of the type
(`func_080CA7A4(id, 3)`) gives the same answer for them and fits in the 28 bytes
of `func_080CB1F4` (not built).

The list is 380 x `{u16 id, u8 owned, u8 equipped}` at `*(0x0200F428) + 0x4504`;
a walk up to id 391 cannot fill it. Selling lists the inventory by the same
tabs (`func_080CC7F8`), at item +6.

## Reading a modded image

The game keeps no directory of its data: a table's address is written into the
code at each place that reads it (1 to 67 places for the tables of `stats.py`).
`ffta/gamedata/index.py` follows one of them per table, so `stats.py dump` reads
a moved table where the game does; `check` compares all of them with the
shipped ROM. The job count is read from the code and so is whether items were
added; a build that adds records also writes `FFTAIDX1` and the counts (jobs,
abilities, new items, special units) in free space, which the game never reads.
A BPS of our build with new records, dumped and applied to the shipped ROM,
gives the same records (`index` suite).

FFTA Maeson 1.2.1, built on [Engine Hacks](../related-work/modding-tools.md):
the `stats.py` tables read as its readme states. Not readable: `dialogue` (help
bank `0x13` is now pointers), `scripts` (one script moved past the archive),
`units` (refuses by SHA-1). `names` are read from the old `ui` table without a
warning, and 4 more moved tables are not followed. A workspace on it is refused.

Open: the ability and special unit counts of another tool's mod (not in the
code that we know of); only the `stats.py` tables are read this way; the other
readers need the shipped addresses, as does a
[workspace on a mod](../workspace.md#on-top-of-a-mod); a reader the mod's own
code adds is not seen.

## Status, turns, AI

See [battle engine](battle-engine.md).

## Clan level and clan skills

Save `0x21B4`: nine `{u8 level, u8 experience}`: the clan, then Combat, Magic,
Smithing, Craft, Appraise, Gather, Negotiate, Track. A mission adds record
+0x2A..+0x32 to them; 100 experience is a level (one a mission), 99 the cap. A
pair at 99 has its experience zeroed. Nothing is added until story flag `0x203`
is set (event 18; `0x08049436`). The rule is `clan.reward` (booted: five won
battles).

**Clan level** (`0x08527E62`, 100 x 10 bytes, indexed by level):

| Off | Contents |
|---|---|
| 0x00..0x07 | levels added to each of the eight skills when the clan reaches this level (`0x0804957A`, `func_08046854`) |
| 0x08 u8 | shop discount in percent, 0..50, on items with the `discountable` flag; `func_080CC958` can add 10 (`0x080CBC14`) |
| 0x09 | zero |

Reaching clan level 10, 20 ... 90 or 96 (tests at `0x080CBBCC`) sets story flag
0x3C.

**Clan skills** have three uses: a mission's required skill (+0x38), its x1.05
dispatch score, and one-time gifts. The gifts are 64 rows of 12 bytes at
`0x08528256` (`func_08046910`): `u8` row number, `u16` item (above 375: mission
item id - 375), `u8` count, `u8[8]` skill levels that must all be reached. The
first row not yet taken whose levels are met is given; taken rows are a 64-bit
mask in the save.

No other literal reference to the skill levels exists in the code.

`stats.py` writes the recruit records, the clan level table and the gift rows
(`recruits.tsv`, `clan_levels.tsv`, `clan_gifts.tsv`). Booted: the discount of
clan levels changes the shop screen. Recruit pools, skill gains and gifts have
not been seen in the game.

## Combos

`0x0852736C`, 34 x 4 bytes, `stats/combos.tsv`; row 0 is no combo, the index is `ref` of
a learn-list entry of type 5. The table ends at `0x085273F4`; the special units table is
addressed from `0x085273D8`, inside it (its ids start at 2).

| bits | column | read by |
|---|---|---|
| byte 0 | not exported, 0 in every row | |
| byte 1 bits 0-4 | `power` 0..4: 5, 8, 10, 12, 15 (immediates in the code; other values give 0) | `081304E0`, summed over the joined partners by `080B330C` (the leader's is not added) |
| byte 1 bits 5-7, byte 2 bits 0-1 | `range` 0..31, Manhattan distance from a partner to the target (shipped 1..6); the leader's reach does not use it | `0812E3B0` |
| byte 2 bits 2-7 | `byte2_high`: 0, 7, 8, 15; **no reader found** | |
| byte 3 | `accuracy` 0..100: a partner joins with accuracy+10 percent; the leader's hit does not use it | `0812E130` |

The address is held at `0x0812E19C`, `0x0812E3E4` and `0x08130514`.

- Damage (`08130454`): `value x (leader JP x 4 + 10) x (100 + partner powers) / 1000`,
  within 999; with no partner it is `value`. Measured: value 12, leader JP 3, one
  partner of power 0 / 2 / 4: 27 / 29 / 30.
- Gather (`080A95EC`): `0812E1A8` with flags 8 first needs `0812E130` (options 4: adds
  `rand % 15`) nonzero and the partner in range; then, when byte +0x0D of the second
  argument is 1, `0812F1DC(accuracy + 10)` rolls (100 or more always).
- Booted (`tests/combos_test.py --boot`): the above; alone, accuracy 0 and range 0 hit
  like the shipped row. At accuracy 0 the partner did not join (one roll, not a proof
  of never).
- Unknown: the partner's JP stayed at 10 after the combo in these runs; what byte +0x0D
  is.

## Thrown items (Throw, Hurl)

`0x085295D4`, ten rows of 20 u16 item ids, `stats/thrown_items.tsv`. `080D2F78(level)`
takes row `min(level/5, 9)` (levels 1-4, 5-9, ..., 45-50) and a random column. Caller
`080C26EC` (abilities 148 and 211), with the thrower's level (unit +0x09). Its one literal
is `0x080D2FB4`.

- Only the computer's move search uses it (`080C286C` <- `080C47FC` <- `080C045C`). The
  player's Throw lists the party's stock and throws the picked item. Booted: every row
  set to 49 leaves the damage and the item used unchanged.
- In that search a unit on the player's side (flags +0x28 bit 0x8000 clear) skips an item
  the bag holds with quantity - equipped <= 0; an item with no bag record is not skipped;
  the enemy side has no check.
- Unverified in play: an enemy throwing the listed item (routine run only: `080D2F78`
  returns the edited row).

## Special units (named characters)

`0x085273D8`, 14-byte records. The index is unit field +0x04 and byte +0x00 of an
encounter unit record. 0 = no unit, 1 = generic unit, **2..0x5E = 93 records**.
`python -m ffta.gamedata.specials <rom>`.

| Off | Field | Read by |
|---|---|---|
| 0x00 u8 | name: index into 107 string pointers at `0x085516D0`; 0 = random name, 2 = the player's typed name (`0x02001F1C`) | `func_080C9644` -> `func_080CA0BC`; `func_080CEA80` |
| 0x01 u8 | the character's own job record -> unit +0x05 | `func_080C9644` |
| 0x02 u8 | current job -> unit +0x07, only when the creator names none | `func_080C9644`; job-screen preview `0x08087C5C` |
| 0x03 u8 | job of the second command set -> unit +0x08, same condition | `func_080C9644` |
| 0x04 u16 | sprite set | `func_080CB714` |
| 0x06 u16 | sprite set in water | `func_080CB750` <- `0x0809801C` |
| 0x08 u16 | bits 0-3 palette bank (player), 4-11 own palette (1-based, 0 none), 12-15 palette bank (enemy) | `func_080CB65C`, `func_08071704` |
| 0x0A u8 | own palette, enemy side | same |
| 0x0B u8 | portrait | `func_080CB78C`, `808`, `868`, `928`; speaker fallback `func_08125A5C` |
| 0x0C u8 | portrait palette, player | `func_080CB7C0`; `func_08125A5C` |
| 0x0D u8 | portrait palette, enemy | `func_080CB7C0` |

"Enemy" means unit flags +0x28 bit 0x8000. Own palettes are 32-byte entries at
`0x0841A560` (or `0x0841BB40`/`0x0841B060`, chosen by `0x02002FC2 & 3`), loaded into
the named bank. All records use one only in banks 3 and 4.

**Encounter ids that behave differently.** 20..23 are judges to the code and on
neither side of a battle; several records' sprite sets have no picture from
behind ([unit ids](battles.md#unit-ids)).

**Jobs.** Job data come from unit +0x05. Jobs 80, 81, 82 and 85 have redirect 0xFF,
so for Marche, Ritz, Montblanc and Shara the data follow unit +0x07, the job they
are changed to. The sprite, portrait and name come from this table whatever the job.

**Creation.** An encounter unit record with +0x01 != 0 puts that job in unit +0x07
and its +0x02 in unit +0x08; unit +0x05 is still the special record's +0x01. All 249
special placements in encounters name a job, so +0x02/+0x03 matter only for script
placements and similar. Other encounter-unit bytes `func_080C9644` reads:
+0x05..07 -> unit +0xF6..F8 (x, y, facing), +0x2A flags (ORed), +0x2C name override
(index into `0x085516D0`), +0x2D job-title override (unit +0x100, a 'units' string id).

**Selection from scripts.** Actor selectors are one byte: 0..0x7F = the live unit with
that special index (`func_080C83CC`), 0x80..0xFE = a scene binding, 0xFF = the unit
flagged 0x400 (`func_08125578`). Opcode `0x1F` (`0x08122F58` -> `0x081242A0`) is
`[index, x|y, facing, team|mode, job]`; it reuses the unit with that index or builds
one from the 48-byte default at `0x0852324C` (job > 1 overrides +0x02). Indices
0x14..0x17 are instead copied from encounter 29's four units. A dialogue speaker
2..0x80 with no live unit takes +0x0B/+0x0C from this table.

Encounter 29 is that template list (indices 0x14..0x17, the judges). Encounter
record +0x21 (values 0..4) picks one of them, 1-based (`0x0812BA08`, `0x080BAB90`).

**Indices the code knows by number** (none of this follows to a new record):
2 (Marche), 4, 9, 10, 12, 0x5E (recruit flags; 9, 10, 0x5E get no job list; 12
unlocks job 35), 6, 8, 0xD, 0x35 (tests not all traced), 0x14..0x17 (fixed stats,
unit flag 0x1000), 0x4D..0x50 (script placement sets object flag 4), 0x52 (battle
setup clears unit +0xF8). `func_080C8194(unit, index)` has 66 callers, 47 of them
with a constant (2, 4, 6, 8, 9, 0xA, 0xC, 0x5E) and 19 not read.

**Growing the table.** Fourteen code literals hold `0x085273D8` (listed in
`ffta/gamedata/specials.py`), all the base, none interior. The table is followed directly by
a zero record, 2 bytes of padding and other data, so it has to move. Copy from
index 0: records 0 and 1 are the tail of the preceding data, and their byte 0 must
stay zero because unit creation and `func_080CEA80` read it for empty and generic
units. No count is checked (`func_080C817C` only tests index > 1). The ceiling found
is 0x7F, from script selectors: 33 new records. Names are a separate limit: 107
pointers ending where the ability table starts, and `func_080CA0F8` scans exactly
107.

**Writing.** `stats.py`'s `specials.tsv` edits ids 2..94; rows 95..127 move the
table. Booted: unit 95 placed by a script and drawn with its record's sprite
(`tests/specials_test.py --boot`), and unit 95, a copy of record 40, as the enemy
whose defeat wins a new battle. A copy of record 15 (Marche) defeated that way,
like record 15 itself, leaves a black screen (why is unknown). Not booted: a new
unit in the clan or in a save.

## Recruitment

`func_080D241C(mission, unit)` builds a recruit. Called from `0x080488E8` and, with
fixed mission ids, from `0x08122328`.

* Pool = mission record +0x35 (`func_080CE4DC` selector 0x1D). If that is 0 or 1, the
  two items sent with the mission supply it instead (`func_080D2380`: row +0x0E of
  the 16-byte table at `0x08521214`; `func_080D2300` adds row +0x0D as a bonus).
  A field of 1 with no better item pool gives pool 0x5E (94, a generic pool).
* Records at `0x08529764`, 12 bytes, 160 of them: +0 weight, +1 level offset + 3,
  +2 type (0 ends a pool), +3 job, +4/+6 u16 learned-ability numbers, +8 the
  weight left before this record (no reader seen). The record that ends a pool
  holds in +0 and +8 what is left of 100: nobody joins (all 22 pools).
* Selection walks from the pool's first record: roll mod the remaining total (starts
  at 100) against weight + bonus. Weight is doubled for missions 0x7B..0x7F and
  0x168..0x16D.
* Level = clan average + (+1) - 3, clamped to 1..99.

**Story characters** join through script opcode `0x36` (`recruit`). The handler
chain (`0x08122160`) turns the unit index into a fixed mission and calls the same
builder:

| Unit | Mission | Pool | Script group |
|---|---|---|---|
| 10 Ezel | 377 | 150 | 55 |
| 9 Babus | 379 | 152 | 44 |
| 4 Ritz | 380 | 154 | 45 |
| 94 Cid | 382 | 158 | 47 |
| 12 Shara | 400 | 156 | 46 |

After `recruit` the script tests the in-clan flag and, if it is clear, sets the
"declined" flag 0x26A (Ezel), 0x26B (Babus), 0x26C (Ritz), 0x26D (Shara) or
0x26E (Cid).

Five special units are written into the code, not the table:

| Pool | Index | Who | Job | Blocked by flag | Also blocked by | except mission |
|---|---|---|---|---|---|---|
| 150 | 0x0A | Ezel | 0x54 | 0x258 | 0x26A | 0x180 |
| 152 | 0x09 | Babus | 0x53 | 0x259 | 0x26B | 0x181 |
| 154 | 0x04 | Ritz | 0x1C Fencer | 0x25A | 0x26C | 0x182 |
| 156 | 0x0C | Shara | 0x23 Sniper | 0x25B | 0x26D | none |
| 158 | 0x5E | Cid | 0x73 Judgemaster | 0x25C | 0x26E | 0x183 |

Their abilities and equipment are immediates too; their level and weight are
the table's (rows 150..158), their job is the code's. `stats.py` writes the job
(`story_recruits.tsv`, booted: Ritz joins as an Archer) and the names of the
named generics (`named_recruits.tsv`, read back). An accepted joiner takes the
first empty of the clan's 24 records. Recruitment also fails if the party already
holds that index. Flags 0x258..0x25C are set when the unit is added
(`0x08080824`) and cleared when it is dismissed (`0x08086EFC`), so they read as
"in the clan". Mission 0x17F is hidden once any of the five is set (`0x080CFEF8`).
0x26A..0x26E are set by the join scripts above.

Pools 138, 140, ... 148 give generic units with fixed names (index into
`0x085516D0`, from code): Eldena, Littlevili, Cheney, Pallanza, Quin, Lini. They are
not special units.

Not established about special units: that "enemy" is what flag 0x8000 means (an
analogy with the job palette nibbles); what unit +0xFD is; whether a save keeps the whole index byte. `+6` being
the in-water sprite is inferred from how sets 231..238 look. Checked by
`python -m ffta.gamedata.specials <rom>`.

## Laws

Law records: `0x08528F34`, 86 x 0x10, indexed by law id (0 empty). The name is
'units' string 625 + id.

| Off | Contents |
|---|---|
| 0x00 | rank 1..7 (an "Rn Antilaw" removes laws of rank n) |
| 0x01 | paired "recommended" law |
| 0x02 | u16: 0x80 has a law card, 0x40 has an antilaw card; rest unread |
| 0x04 | test type (switch in func_081343C8, jump table 0x0813442C) |
| 0x05 | seven parameter bytes: command sets, elements, item types, status bits or races |
| 0x0C | 0 yellow only, 1 red if the target is downed, 3 extra test |
| 0x0D | yellow-card penalty 1..8 ('ui' string 716 + n), 9 none |
| 0x0E | card-market category |

Calendar: `0x08528E1C`, 7 sets x 20 u16 law ids. Set = story progress
(`0x02001F6A`), column = (day - 1) % 20; one, two or three consecutive columns as
the story advances. Byte `0x02002190` (cutscene op_1D) = 1 means no laws, 2 means
only 'Items'; four tourney missions force their own.

Law cards (save `0x02001F3C`, 20 x u16): 1..85 law card, 86..170 antilaw of
id - 85, 171..176 R1..R6 Antilaw, 177 Allmighty.

Routines: `func_081343C8` (the test), `func_0802DA00` (today's laws),
`func_08134A10` (handing out cards), `func_08128FC4` (penalties),
`func_0802F040` (using a card), `func_08092784` / `func_080BAB90` (judge),
`func_080CC218` and the screen at `0x08052870` (card trading).

Penalty tier is from yellow + 2*red (under 3, 7, 12, more). Prison term is half
that, plus one, in battles.

### Card keeper stock and reward cards

`ffta/gamedata/cards.py`, from a workspace's files, else the ROM's. All rolls use the game's
generator (`func_08002804`, state 0x030034B0; `rand` below). **Compared with
mGBA** (`tests/cards_test.py`, the routines called directly): cards, their
order and the generator's state afterwards.

The **law set** (0x02001F6A, `08035E04`) is the first of these flags that is
set: 0x36 -> 6, 0x215 -> 5, 0x211 -> 4, 0x20C -> 3, 0x209 -> 2, 0x206 -> 1,
else 0.

**Stock** (`080CBF34`): 20 bytes at 0x02002E64 (save 0x2E64). It holds
`10 + rand % 11` cards, the rest 0. Each card: `rand % 100` picks columns of
row [law set] of `0x08528C86` - 0..64: column `rand % 20`; 65..89:
`20 + rand % 20`; 90..94: `40 + rand % 5`; 95..99: column 45 (R1..R6 Antilaw;
rows 5 and 6 both hold R6). An empty cell of the three ranges is drawn again,
column 45 is not; no shipped cell of 0..45 is empty. Then, for a card 1..85,
by the law's flags: both cards, `rand % 2 == 1` makes it the antilaw card
(+85); otherwise it is the antilaw card unless the law has a law card, so a law
with neither (77..81, columns 40..44) is stocked as antilaw 162..166. Doubles
stay. Columns 46..57 are 0 in all 7 rows and the routine does not read them.

It is refilled (**read**): when `08035E04` finds another law set than the
stored one (calls at `08030146`, `08031FDA` in the world map's task, and
`0803612A` in the day step), and by `08124F24`, which cutscene opcode `17`
`finish 4` calls, unless u16 0x0200F424 has bit 0x80. A new game's stock is
empty until one of the two.

**Random reward card** (`080D21A8`): the last set of flags 0x206, 0x209, 0x20C,
0x211, 0x215, 0x21D (sets 1..6; here 0x21D, not 0x36) gives the sets reached,
0..n. The list, per set: its group card `171 + set` (R1..R6 Antilaw,
Allmighty), then for days 1..20 the law's card if it has one and its antilaw
card (+85) if it has one. The card is entry `rand % length`; laws of several
days or sets count each time.

**Listing** (`080CFCD0`): for each mission it adds, in id order: `rand % 310`
(entry +6, use unknown), reward item 1 and 2 (`rand % 20` of the pool when
0xFFF1..0xFFF7, or 0xFFFF for pool 7), reward card 1 and 2 (`080D21A8` when
0xFF). The results stay in the list entry at +8, +0xA, +0xC, +0xE, and the
report shows those (**read**, `08045DF4`).

`08045DF4` also rolls a card for a 0xFF when it has no list entry, and
`08047B4C` (state 8 of the result screen's table at `0x08046AB0`; what leads
there is not traced) rolls one beside a random item of `080D2114`.

**Judges and jagds.** A law binds only while a judge is on the map. Encounter
record +0x21 says which judge the battle gets (1..4, a unit of encounter 29);
0 means none, and every law test, card, judge-point award, card menu and Laws
menu first asks for the judge (08099544). All jagd encounters have 0 (**checked**,
30/30). The day's law list is still built there; nothing enforces it.

`python -m ffta.battle.laws <rom>` checks the tables; `dump DIR` / `apply DIR OUT`
edit them as spreadsheets. **Boot-tested:** setting every day of every calendar
set to law 1 turns the world-map Law list into that law on every row.

### Card keeper trade

`cards.price`, `trade`, `new_market`, `next_market`. **Compared with mGBA**
(`tests/missions_test.py`): market bytes and generator, price, the hand and
stock after a yes. The screen is `08052870` (graphics.md, "The card keeper").

**Market**: four bytes at save 0x2E5E, categories 1..9 {up, down, next up,
next down}. 3 and 5 are not rolled (`rand % 9 + 1` again). A new game
(`080CC0DC`) rolls all four; its test for `down` only asks that it differ from
`up` and reads the old fourth byte for 3 and 5, so `down` may be 3 or 5 (a
fourth byte already 3 or 5 would never end). `080CC198` (from the day step,
`08036146`) moves next to current and rolls two new ones.

**Price** of a stock card (`080CC218`, u8): 2 x its rank; 4 x when its law's
category is `up`, 1 x when `down`. An antilaw card 86..170 has its law's rank
and category. Cards 171..177: 4 x, 8 x when `up` is 9, else 2 x when `down`
is 9.

**Exchange** (**read**): the screen needs a hand that is not empty. A marks or
unmarks a hand card; after either, when the u8 sum of the marked cards' ranks
is at least the price it asks to confirm (`080531AC`). Yes: marked cards are
emptied (`08051048`), the hand closed up in order, not sorted (`080CC2B4`), the
stock card put in the first empty place (`080CCAAC`), the stock entry zeroed
and the stock closed up (`080CC300`). No change is given. A no clears the
marks.

## World map

Decoded by `ffta/gamedata/worldmap.py`, which carries the checks; `dump DIR` /
`apply DIR OUT` edit them as spreadsheets, with the
[name pictures](graphics.md#world-map-words), writing only changed values.

A **slot** (1..30) is a fixed place on the picture; a **location** (1..30,
Bervenia Palace..Ambervale, units string 717+n) is what the player puts in one.
The pairing is save data: 12-byte records at 0x02002CC0, one per location,
+1 flags (1 placed, 2 freed, 4 treasure, 8 attacked), +3 slot, +8..+0xB
treasure codes.

| address | stride x count | indexed by | contents |
|---|---|---|---|
| `0x08391E40` | 20 x 30 | slot | x/8, y/8, 4 x {path, neighbour slot-1, 0, 0} |
| `0x083931B0` | 8 x 45 | path | {u8 points, u32 ptr to s8 dx,dy} from the lower slot |
| `0x08391CA4` | 4 x 30 | location | area type 1..8 (7 town, 8 jagd) |
| `0x0839191C` | 2 x 31 | location | description message id (1586..1615) |
| `0x08391DE4`, `0x08391E02` | 1, 2 x 30 | location | name banner width-5, tile offset |
| `0x08563A70` rec 225+n | 12 | location | +2/+4 the two clan-battle encounters |
| `0x085653F0` | 38 x 31 | location | turf: interval, days, "Help" mission, odds |
| `0x08391D1C` | 8 x 5 | location-2 | pub, shop, prison, card keeper, monster bank |
| `0x08528984` | 96 x 6 | location 1..6 | [town](#what-a-shop-sells): +0 u32 item types 10% cheaper, +4 u16[30] items, +0x40 u16, +0x42 u8[30]; row 1 is empty, row 0 is other data |
| `0x08391BBC` / `BD0` / `BE8` / `C08` / `C78` | | | treasure rewards |
| `0x08563A50` | 1 x 30 | location | wandering-clan weight |
| `0x0895527C`, `0x08955250` | 2 x 30, 2 x 22 | cell | funds and date panels, BG map entries; code adds 132, 149 |
| `0x08391878` | s8 x 48 | frame | y added to the icon of a place just put down |
| eight [scripts](graphics.md#world-map-words) | {u16 picture, u16 frames} | animation, step | the map sprites' animations |

Routines: `func_0803616C` (cursor -> slot), `func_0803AD08` / `func_0803A958`
(neighbours, treasure), `func_0804BD4C` and `0x0804BC20` (paths),
`func_0803D290` (names), `func_0803CDAC` (town menu), `func_080CFAD4` (turf),
`func_080CF7F4`, `func_080445DC`, `0x08044E44` (clans), `func_080CF690` (clan
ageing), `func_080CEC78` (mission fee), `0x080360F8` (calendar),
`func_080CBF34` (card stock).

Slots 9 and 28 are reserved for Ambervale and Bervenia Palace. A new game puts
Giza Plains in slot 20 and Cyril in slot 18, then hands over Sprohm. Every
other location is awarded by one mission, through a mission effect that sets
variable 0x80 (id 0x680 at record +0x12); 27 missions, 27 places, no overlap.
Flag 0x580+n marks area n as waiting to be freed.

Byte +0 of a 0x08563A70 record is a location id, and mission record +0x45
indexes that table.

Rules, **seen in the emulator**: walking one path advances the date one day and
standing still does not; day 20 is followed by day 1 of the next month; editing
`facilities` changes the town menu; with the clan story gate at 0 and spawn
chance 100% a wandering clan appears after one day's walk in a new game
(unedited: none), lasting `clan_lifetime_days` (6 as shipped).

Also **seen** (`research/worldmap_probe.py`): the party moves one path point a
frame; a wandering clan appears hidden, is shown a day later, stays on an odd
day and moves on an even one, and loses a day of life a day.

Rules **read from code only** (the instructions are asserted by
`tests/worldmap_data_check.py`): 5 months of 20 days; behaviour jump table takes
0..5; clans spawn only with at most 3 about;
shop rank steps at 10 and 20 (`0x02001F6C`), selecting item flags
0x10 / 0x20 / 0x40; the card stock
([above](#card-keeper-stock-and-reward-cards)). Town discounts, mission cost,
turf, treasure and paths are checked byte for byte on write, not booted.

The card keeper entry of a town menu is drawn only when story flag `0x5A8` is
set (0803CE5C), whatever the facility byte says. A new-game save loads at day 0
with no town placed; `world_save()` in `tests/worldmap_data_boot.py` places
Cyril, Sprohm and Giza for testing.

### The screen at run time

The world map is game mode 1 (`func_08030200`); its task is `func_0803197C`.
State is at 0x02002C10 (saved):

| off | contents |
|---|---|
| +0x06, +0x08, +0x0C | cursor x (14..224), y (22..330), map scroll (0..192) |
| +0x8C | location being put down (from variable 0x80) |
| +0xA4 | battle entry chosen on arrival |
| +0xB0 | 30 place records (0x02002CC0) |
| +0x224 | 5 marker records (0x02002E34) |
| +0x244 | the party's slot (5 bits) |
| +0x248 | bit 0, bit 1: slots 9 and 28 open |

A new game: cursor 120,216, scroll 156. A new place goes on any empty open slot
(state at 0x08032B48). The cursor on a slot covers x-4..x+20, y-8..y+16 of the
slot and is pulled to x+8, y+8 (`func_0803616C`). The map scrolls when the
cursor leaves screen lines 38..124 (`func_08038B58`).

The day step then lists missions (`080CFCD0`): a mission of rank not 0, not
listed, not done (flag `0x2FF` + id) unless flags bit 8, of this month or any,
whose encounter entry's location is on the map and whose three conditions hold
(a target under `0x600` is a flag, value 0 refuses it set and 1 refuses it
clear; else a variable at least the value); mission 0x17F waits for flags
`0x258..0x25C`.  Types 4 and 5 are running (status 0), the rest offered
(status 2); flags bit 1 puts one first.  Arriving, after a clan, the first
running type 4 or 5 mission of that location starts (`080D17C4`; id 0x1A
never).  `worldmission.py`: the list equals mGBA's in order in six saves after
a walk; the start is from the code, not watched.

Numbers of the map's code, in `world/rules.tsv` (written back):

| Rule | Where | Kind |
|---|---|---|
| frames of an icon dropping in, shaking, shaking when picked (less one) | `0x08032C5C`, `0x08032D2A`, `0x08034158` | `movs r1, #n` |
| story flag of the menu's Clan and Link rows | `0x08043E84`, `0x08043E88` | literal |
| story flag of the card keeper (a multiple of 8) | `0x0803CE5C` | `movs r0, #n; lsls #3` |
| x of the L and R buttons | `0x08031E56` `0x0804C294`; `0x08031E7C` `0x0804C24E` | `movs` |
| y of both buttons (even; the slide steps by 2) | `0x08031E3C`; `cmp #y-1` `0x08034E0E` `0x0804C268` | `movs`, `cmp` |
| x of the month name, of the day | `0x0804C2BA`, `0x0804C2DA` | `movs` |
| camera band of a walk, top and bottom | `0x08038B90`, `0x08038B92` | `movs` |
| the place's icon, x; y | `0x0803B258` `0x0803B9FA` `0x0803C1C2` `0x0803BF0E`; `0x0803B25A` (y-1) `0x0803B9FC` `0x0803C1C4` `0x0803BF10` | `movs` |
| blend of island and parchment (0..16) | `0x08030F5A`, `0x08030F62` | `movs` |
| tile x, y of the land save bit 0, bit 1 opens | `0x08038B08` `0x08038B0A`, `0x08038B34` `0x08038B36` | `movs` |
| slot closed until save bit 0, bit 1 | `0x0803636C` `0x080363D8` `0x0803650C`, `0x08036380` `0x080363EA` `0x08036508` | `cmp` |
| word of each line of a town's menu | `0x0803CDDC` `0x0803CE0C` `0x0803CE40` `0x0803CE7E` `0x0803CEB6` `0x0803CFF2` | `ldr [rX, #4*word]` |

Booted after an edit (mGBA against the drawer): buttons, month, day, blend,
both patches, the icon's place, the pub's word, the camera band (the walk's
scroll moves with it).  Read back only: closed slots, the other five words.

Windows and panels, also `world/rules.tsv`.  A value is in several
instructions (`worldmap.WINDOW_RULES` has the addresses), written together:

| Window | Routine | Written |
|---|---|---|
| foot menu | `08043468` | x, y, width 7..9, title, frame row |
| System menu | `0804393C` | y, width 7..8, title, frame row |
| Area List | `0803D3DC`, `0803D550` | x, y, title, rows 1..6 |
| Info | `0803BAE8`, `0803D290` | x, y, width 21..22, title, frame and inside rows |
| town menu | `0803AE80` | x, y, width 21..22, title, frame row |
| panels | `08038324`, slide `08034C94` | funds y; date x, y |
| held missions, both place windows | `08041BB0`; `0803AE80`, `0803BAE8` | picture per mission `icon` 0..3; DAYS title and column |
| picked line | loops under `08040388`, `08040F38`, `080421A4`, `080423D4` | BG row |

Widths only shrink: a wider list's text tiles run into the panels' tiles, and
an item strip is 20 cells.  Booted with every window and both panels moved
(mGBA against the drawer): Info, town and Law match every pixel; the others
differ only where the drawer leaves out what the game does: a long list's
text overwrites funds panel tiles, an opening window clears panel cells beside
it, and the scroll arrows.

`world/screen.tsv` holds the numbers only the drawer reads, and a build
ignores it: System x (its instruction is also its height), Area List width and
frame row (one instruction), Law x and y (one instruction, and the hand stays
at a fixed place) and width (its map pictures), funds x (a shared zero), the
text row (in the tile numbers of every string), the dot and chest rows and
facility icons (no instruction found), the hand's timing (mGBA).

A place's Info window and town menu also list the running missions held
there (`080D1218`): types 4/5, then 2/3, without flag `0x400` (all 4/5
retail missions have it), with days left (`-` for no limit).  Drawn from
`state['held']`; mGBA: every pixel but the scroll arrow past four rows.

A day walked also takes one off each entry's days (`080CF51C`): at 0 a
waiting one (status 3) is dropped, any other waits `wait_after_loss` days or
is dropped.  A dispatched unit's count (record bits 10..17) drops by
`done_mode` (`080D1C94`: 1 days, 2/3 battles), and with all five clan records
taken, the one with fewest days under `clan_leaving_days` leaves
(`080CF690`).  One day in mGBA: days, status and counts of 9 entries as
`worldmission.expire` and `dispatches` give them.

**Rumours** (`080D1B80`, `world/rumors.tsv`, written back): 128 records of 8
bytes at `0x085573F4`, 1..127: +0 title (0 unused; name `names/misc.tsv`
`0x08557E98`, 92 pointers; text message table 8, entry title - 1), +1 pub (0
any), +2 flag or variable (from `0x600`), +4 value, +5 and +7 the condition that
ends it.  At most 64 listed; NEW while flag `0x500` + title is clear.

Mission descriptions (`%(80)`, `08013C20`): text banks `0x084A002C` (ids
1..200) and `0x084AADFC` (201 on), `dialogue.txt` `fixed 4` and `fixed 5`.
Detail pages: message table 9, entries 1..3.

**The pub's list** (`080D0590`, `worldmission.pub_board`): from the held list
in order, entries with status 1 or 2, a `pub` of 0 or the location, and the
mission's place on the map.  Running ones take room of the 16; first types 3
and 5 without flag `0x400`; if nothing running has `icon` 2, one that has;
then icons 1 and 0 in turn.  A type 1 needs a free clan record.  Shown ones
get status 1; if the list is not full, other 1s go back to 2.  mGBA: order
and statuses of two lists equal.  The screen itself is not drawn.

**Taking and ending a mission** (`ffta/gamedata/missionflow.py`).  A on an
offered mission's page (`0805DF94`) refuses, in this order: a dispatch with
nobody to send (message 70 of table 4), the fee (71), the required items (87,
73 or 72), the skill (74), no member of `need_job` (75).  Else a dispatch
speaks message 76 (two pages) and shows the member list.  Accepting
(`080D0B48`) takes the fee (with the town's discount or surcharge), reserves
the two items of the EQUIP window (only the required ones also get byte +1 of
their record unlocked), sets status 0, `days_limit`, `done_amount`, moves the entry to the end and, for a
dispatch, rolls the grade.  The unit's score (`080CF310`): level, max HP, max
MP, attack, defence, power and resistance by `world/dispatch_weights.tsv`
(divide, then times), the job group's weight, x1.2 for `bonus_job`, x1.05 for
the clan skill, plus the best attack of four carried items; above
`dispatch_score` is grade 1, short by up to 9/29/49 is 2/3/4
(`rules.tsv`), else 5.  `dispatch_grades.tsv` has each grade's chance in 256
and gil and AP bonus; `job_keys.tsv` and `reward_pools.tsv` the rest.  Ending
(`080D1E70`): done flag on a win, the win or lose effects, items back, then
`wait_after_win`/`_loss` days.  mGBA: score exact for Caroline on 128, 270 and
216 (with the job and skill bonuses), fee, list, gil, clan experience and AP
equal after a dispatch won at grade 4 and one lost.  Quitting (`080D0ED4`, on
the mission's record) lets go what is held as a loss does (`080CF118`), then
waits `wait_after_loss` days (status 3, days at +3) or leaves the list: no
lose effects, no flags, the fee stays paid.  The list is 64 records of 16 bytes
(id in bits 0-9, status in bits 18-20 of the first word) linked by nodes
{record, previous, next} of 12 bytes at `0x020025C8`, head `0x020028C8`.

`worldwalk.py` also ports the daily step (turf, clan spawn) from the code, not
compared with mGBA: it rolls its own dice.

`ffta/gamedata/worldwalk.py` ports the walk (compared with mGBA frame by
frame: cursor, scroll, date, place and facing of every figure).

**Icon effects** (`0803701C`, one place at a time; the screen's work block,
`u32[0x03002810]`, holds the kind at +0x685, location-1 at +0x686, frames left
at +0x687, the effect's frame at +0x688; kinds 1, 2, 3, 5 compared with mGBA by
`worldmap_compare.py fx_*`):

| kind | does | set by |
|---|---|---|
| 1 | drops in: y from `0x08391878`, 48 frames, in front; sound 222 at frame 28; 70 frames | a place put down (`0x08032C46`) |
| 2 | shakes: x, y each + `rand() % 6 - 3`; sound 163 | places with flags 0x10 after a placement, 30 frames each (`080376AC`; `0803A958` sets 0x14 when a treasure hunt opens); the Area List's pick, 120 (`080340EC`) |
| 3 | cycles the animations +0, +8, +16, one every 8 frames | no writer found |
| 5 | shown 21 frames, hidden 8, until cleared | the Area List, on the pointed place (`0803D680`) |

The walking screen shows animation kind+1. `0803701C(1)` shows +8 more, or +16
when the place is freed (+0 if byte +2 of its record is 0): the map drawn by the
task `08035174`, started by the loader `0803172C` from `0804EAF4`, outside the
world map.

**Walking** (`func_080447B4`, `func_08045260`). Route = fewest paths, then
fewest points (`func_0804BB5C`). One path at a time, one point a frame,
position = lower slot + point; the figure faces the direction of the next five
points, set every fifth frame (`func_08044D90`). Each path walked is one day:
date (`func_080360F8`), area turf (`func_080CFAD4`), daily step
(`func_080D2E60`: mission list, clan ageing and spawning, expiry), then what
waits at the slot (`func_080D17C4`), first of: a wandering clan there; a queued
story mission; a mission whose battle entry names this location. Nothing else
starts a battle on a walk. Then dispatch count-downs (`func_080D1C94`).

**Marker records** (6 bytes; wandering clans and missions that stand on the map):

| bits | contents |
|---|---|
| 0..2 | figure 1..5, 0 = free |
| 4..5 | figure's looks: 0, 2 red, 1 blue |
| 6..9 | behaviour 0..5 |
| 10..14 | goal slot |
| 15 | hidden |
| 16..20 | slot |
| 21, 22 | to be announced, leaving |
| 23..30 | battle entry (wandering clan: 225 + location) |
| 32..40 | mission, 0 = wandering clan |
| 41..47 | days left (120 = stays) |

**Clan movement** (`func_08044E44`), while the party walks, on even days:
0 stay; 1 one step towards where the party is stepping; 2 towards the goal,
then stay; 3 a random neighbour; 4 towards the goal, then 3; 5 a random
neighbour that is home or beside home. Locked slots are never chosen.
`func_080447B4` then stops a clan that would walk the same path as the party,
take another clan's target or a standing clan's slot.

**Between two paths** the party stands 7 frames (6 counted, 1 to plan); the
day step itself takes the processor a few frames more. While it walks the
cursor is at the figure + (6, 4), a frame behind, and the map scrolls to keep
it on lines 62..100 (`func_08037428`, `func_08038B58`).

## Story flags and variables

Storage (the save is a copy of EWRAM from 0x02000000): flag n is bit n&7 of
byte `0x02001F70 + n//8` (n < 0x600); variable n is byte `0x02002030 + n`. In
mission records and other condition tables a u16 >= 0x600 means variable
(u16 - 0x600).

`python -m ffta.scene.flags <rom>` (about 45 s, default `build/D5/`) collects every
reference from code (all calls of the six accessors, with r0 propagated),
cutscene ops 0x1A / 0x1B / 0x65, the trigger VM at `0x08A1A908`, missions and
ROM tables; `--show flag 0x265` prints one. 716 flags and 53 variables are used;
of 589 accessor call sites none is unresolved without a hand rule
(`flags_rules.py`). `free.txt` lists numbers with no reference. It is **not**
proof they are free: a number can be built at run time.

**Seen in the emulator:** flag 0x5A8 (card keeper). Variable storage and the
story meaning of any flag have not been seen.
