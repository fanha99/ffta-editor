# Battle engine: status, turns, AI

[All formats](../formats.md)

Behaviour of code, not data; tools write only the AI's effect rules and the
spell colours. "ours" = derived from the ROM here; "theirs" = from `charlie-troy-ffta-decomp`, not re-checked
([related work](../related-work/decompilations.md)).

## Status bits, unit +0xE8..+0xED

Setters are `0x080CDD1C..0x080CE380`. Each name comes from the abilities whose
effect routine sets the bit (ours); the same names as theirs.

| Byte | 0x01 | 0x02 | 0x04 | 0x08 | 0x10 | 0x20 | 0x40 | 0x80 |
|---|---|---|---|---|---|---|---|---|
| +0xE8 | | Quicken | Auto-Life | Regen | Astra | Reflect | Petrify | Berserk |
| +0xE9 | Frog | Poison | Blind | Zombie | Conceal | Defending | Boost | Hibernate |
| +0xEA | Advice | Mow Down speed penalty | Morphed | Cover | Doom | Haste | Slow | Stop |
| +0xEB | Shell | Protect | Sleep | Silence | Confuse | Charm | Immobilize | Disable |
| +0xEC | Addle | Expert Guard | Speed down | Attack up | Attack down | Magic up | Magic down | Defense up |
| +0xED | Defense down | Resistance up | Resistance down | Controlled | HP class when petrified (theirs) | unnamed | unnamed | unnamed |

Persistent bits in u16 +0x28 (theirs): 0x40 yellow card, 0x800 zombie, 0x1000
outside both AI sides, 0x8000 side (enemy).

### Durations

One byte each. `0x08131C58` clears a counter whose status bit is off (ours, from
its call order; setters `0x080CE418 + 8n`). Which status owns which byte follows
that order; the meaning of +0xE6 is theirs.

| +0xD8 | +0xD9 | +0xDA | +0xDB | +0xDC | +0xDD | +0xDE | +0xDF |
|---|---|---|---|---|---|---|---|
| zombie revival | doom | haste | slow | stop | shell | protect | sleep |

| +0xE0 | +0xE1 | +0xE2 | +0xE3 | +0xE4 | +0xE5 | +0xE6 |
|---|---|---|---|---|---|---|
| silence | confuse | charm | immobilize | disable | addle | id of the unit covered, or linked |

## Numbers held in instructions

Sheet `stats/battle_numbers.tsv` (`ffta/gamedata/battlenumbers.py`).

| Address | Value | Meaning | Reader |
|---|---|---|---|
| 0812C61E, 0812C62C | 50, 15 | accuracy added by Concentrate, Turbo MP | func_0812C610 |
| 0812C648, C656, C664 | 20, 10, 50 | target blind, target confused, attacker blind | func_0812C634 |
| 0812D1C6, 0812D1D4 | 20, 10 | status chance: Concentrate, Turbo MP | func_0812D1B8 |
| 083A8444 (4 x s8) | 1 2 2 4 | evasion divisor: front, side, side, back | func_0812C7F4 (literal 0812C8D8) |
| 083A8448 (4 x s8) | 0 -10 -10 -20 | added to status resistance, same order | func_0812D1DC (literal 0812D2EC) |
| 080C9BAA, BAE; 0812E672, 08133120 | 50, 50; 49, 49 | level cap | func_080C9B8C, func_0812E5B4, result apply |
| 0812E652 + E654 | 10 << 16 | EXP at equal level | func_0812E5B4 |
| 0812E65E; 0812E664 + E668 | 1; 100 | least and most EXP | func_0812E5B4 |
| 080CE80C | 200 | gil per step of mission byte +0x3E (fee) | fee getter |
| 08093096 + 3098 | 5 << 16 | MP back each turn | routine at 0809308E |
| 08131A6A | lsrs #1 | power function 41 = max HP >> 1 (effect 15) | 08131A60 |

- The facing index is func_0812C700's; the offsets at 083A843C (0, -1, 1, 2)
  are added to the target's direction.
- Open: play above level 50 (no level-indexed table found); the combo damage
  shape at 08130454 (fields unnamed); the reward's 200 is (100 + bonus) * 2.

## Turn order

`0x0809DF7C` (ours). Per unit: CT u16 +0xD0, speed s16 +0xD2, carry u16 +0xD4.

1. Petrified, speed 0, or +0xED bit 6: CT and carry become 0.
2. Else `CT += speed + carry`, `carry = 0`.
3. If the highest CT exceeds 1000: `delta = min(highest - 1000, 500)`; each unit
   loses `delta` (or all it has) and keeps the amount lost as carry.

Speed (`0x0812E368`): item-adjusted speed; halved by Speed down or the Mow Down
penalty, doubled by Haste, halved by Slow.

## Enemy AI

The levers that are data:

| Where | Meaning |
|---|---|
| ability +0x1A | chance in percent that the AI keeps the ability; 0 never, 100 always |
| job +0x32 | the same for the plain attack |
| ability +0x19 | when it is considered: 2 = status; theirs: 1 low HP, 3 last resort, and 2 is rejected when the target is below half HP |
| ability +0x18 | special cases (theirs: "AI condition") |

The keep test (`0x0812F1DC`, ours): `p*100 + rand()%100 < rand()%10000 + 1`
rejects. The real rate is slightly above `p` percent.

The evaluator is `0x080C32C0`. After eligibility checks (theirs: MP, statuses,
reflect) it goes through the ability's effects and jumps on each one's **routine
index** (byte +1 of the effect record). The turn driver is `0x0809E1E0`.

### Effect rules (ours)

Jump table `0x080C3624`: 92 words, routine r at r-1, 66 distinct bodies. A body
either accepts the ability (`0x080C37B4`) or goes on to the next effect
(`0x080C477A`); no effect left rejects it. Routine 5's entry is the accept
address itself, routine 14's the next-effect address.

Most bodies first roll `rand() % 101 <= n` (`cmp r0, #n`): 85 rolls, n = 10
when the target is the actor (`cmp sl, r8`) and 49 otherwise.

A status test is one `bl` to a reader of a status bit (`0x080CD8B4..0x080CDCA4`,
one function per bit), so a test can be pointed at another status.

`ffta/battle/ai.py` writes all three: a routine's table word (judged like another
routine), each roll's `n`, and the status each of the 67 tests reads. Checked by
reading the edited image back. Seen in a battle: rule 21 (Goblin Punch and most
attacks) judged like 14 makes a Goblin walk off instead of attacking.

### What each rule wants (ours, from the code; not checked in play)

"Target" is the unit the move is aimed at. A rule that rolls must also pass.

| Rules | Accepts when the target |
|---|---|
| 1 / 2 | passes `0x0812E368` and has CT >= 500 / <= 699 |
| 3 | lacks any of Attack up, Magic up, Defense up, Resistance up |
| 4, 6, 21 | forecast s16 +0xC > 0 (damage, inferred) |
| 5, 18, 26, 39, 40, 44, 68, 81 | always |
| 7 | u16 +0xD6 > 1 (judge points, inferred) |
| 8 | has an ability with flag 2 and MP > 0 |
| 9 | MP <= max MP / 3 |
| 10, 12, 17, 19, 20, 27 | lacks Astra, Frog, Advice, Stop, Speed down, Berserk |
| 11, 53, 54, 58, 79 | would end with other status words: the effects are tried on a copy |
| 13, 23, 25, 36, 47, 57, 62 | **has** Frog, Disable, Immobilize, Blind, Petrify, Silence, Poison |
| 15, 50, 59 | roll only |
| 16 | is the actor and `0x080013C8` is non-zero; no roll |
| 22, 24, 31, 32, 33, 35 | lacks Disable, Immobilize, Regen, Reflect, Auto-Life, Blind |
| 28 | has Haste and no Stop, or no Haste and no Slow |
| 29 | unless it has Disable, Immobilize, Blind, Berserk and 1 HP |
| 30 | lacks any of Disable, Immobilize, Slow, Stop |
| 37, 42, 45, 46, 51, 52 | lacks Mow Down penalty, Doom, Sleep, Petrify, Slow, Haste |
| 38 | forecast s16 +0xC < 0 (healing, inferred) and HP <= max HP / 3; otherwise the whole ability is refused |
| 41, 80 | lacks Charm or Confuse |
| 43 | lacks any of Slow, Blind, Confuse, Silence, Frog, Poison, Sleep |
| 48 | lacks Defense down or Resistance down |
| 49 | wears an item of type 24..26 (equipment u16 +0x2A..) |
| 55 | lacks Expert Guard and HP <= max HP / 3 |
| 56, 60, 61, 69, 70, 71 | lacks Silence, Conceal, Poison, Attack down, Boost, Addle |
| 63 | is not a zombie (+0x28 & 0x800) and `0x08131030` is 0 |
| 64 | `0x08131030` is 1 |
| 65, 66, 67 | `0x0812F0D8` > 0 |
| 72, 73, 76, 77, 78, 82, 83 | lacks Defense down, Defense up, Magic down, Resistance down, Resistance up, Protect, Shell |
| 75 | HP > 1 |
| 92 | byte `0x02003C33` is set and `0x080C832C` is 0 |
| 14 and the rest | never |

## Spell animations (ours)

Ability +0x14 is the animation id, started by `0x080D3508`.

| Ids | Table | Entry |
|---|---|---|
| 1..341 | `0x083947D8` | 8 bytes at id-1: u32 routine, u16 work size, u16 ? |
| 342.. | `0x08395280` | same, at id-342 (internal) |

Related spells share a routine, which picks a variant from the id (Fire
`0x080E7F4C`: id - 24). Graphics are loaded by 12-byte entries
{u8 kind, u8 flags, u16 size, ptr source, u32 destination} (`0x080D791C`):

| Kind | Source |
|---|---|
| 0, 1 | raw; compressed (`0x08141890`) |
| 2 | palettes: {u8 n, -, -, -, ptr n x {ptr block, u8 bank row, u8 BG/OBJ, u8 first row, u8 rows}} |
| 3 | tiles: ptr {ptr block, u8, u8, u8 VRAM base}; see below |
| 4 | a 32x32 map filled from a tile pattern |
| 5 | the same for a rotated background: a byte an entry, {ptr pattern, u16 base} |

A palette block is {u8 rows, u8 columns, u16 BGR555...}, uncompressed, copied to
colours 1.. of a row. `ffta/gfx/spells/assets.py` finds 294 kind-2 entries with 205 blocks
and writes their colours (booted: Fire's colours turned, seen in a battle). Which
animations use a block comes from the pointers each routine names: per routine,
not per variant. 46 of 224 routines name none.

A tile block is {u8 bits, u8 flags, u16, data}. Flags: 1 = the tiles are 8bpp
in VRAM (else 4bpp), 2 = data is BIOS LZ77. `bits` (1, 2, 3, 4 or 8) is the
stored depth; a shallower block is widened while copying, adding a palette
offset to the non-zero pixels. Pixels are packed low bits first. The entry's
size is the VRAM bytes, so the pixel count is size x 2 (4bpp) or size (8bpp).

`ffta/gfx/spells/assets.py` writes the 373 blocks as PNG strips of 8x8 tiles. A picture
keeps its size and depth; a block that compresses longer moves to free space
(booted: Fire with other tiles). The tile dump is greys: which palette row a
block is drawn with is decided by code.

`numbers.tsv` holds numbers of the routines (particle and song counts, waits,
lifts, poses, positions, palette script delays): the address of a `movs` or
`subs` immediate, or of data of the routine (Confushot's rows at `0x08149E38`,
the Gadgeteer's tick at `0x08149E56`, Stop's casting word at `0x0811E9A4`), its
value, the animations that run it. `ffta.gfx.spells apply` writes an edited one back,
and the players read it from the image, so a build and the player agree (booted:
a count, a script delay, a lift and a countdown of animations 90 and 252; the
pose, position, script delay and data ones are read back only). A larger count
than the shipped one is refused (the tables follow each other). A player
declares a number as `Num(address, ...)`.

`player.tsv` holds the numbers with no known place in the ROM (the captured
caster, frames a task takes to start, waits only measured): `Own(name, value,
what)`, read by the players, ignored by a build.

### Playing spells (ours)

| File in `ffta/gfx/spells/` | Animations | Routine, per-target child |
|---|---|---|
| `cure.py` | 2..4 Cure, Cura, Curaga | `0x080E3C0C`, `0x080E3AC8` |
| `barrier.py` | 13 Barrier | `0x080E56B0` |
| `esuna.py` | 5 Esuna | `0x080E4054`, `0x080E3E84` |
| `raising.py` | 20 Raise | `0x080E72B4`, `0x080E7130` |
| `bio.py` | 22 Bio | `0x080E7C04`, `0x080E7B04` |
| `protect.py` | 9, 10 Shell, Protect | `0x080E4A14`, `0x080E4844` |
| `reflect.py` | 36 Reflect | `0x080E93B4` |
| `autolife.py` | 8 Auto-Life, 96 Aura | `0x080E4628` |
| `shot.py` | 231..233 Fireshot, Boltshot, Iceshot: the attacker's pose, then variant 0 of the spell | `0x080E7F4C`, `0x080E8384`, `0x080E87C0` |
| `devilgaze.py` | 297 Devil Gaze | `0x0810D470`, `0x0810D34C` |
| `elixir.py` | 251 Elixir | `0x081060FC` |
| `cureall.py` | 260 Cureall | `0x08106F38` |
| `toad.py` | 65 Toad | `0x080F06A4` |
| `skills.py` | 85 Nurse | `0x080F41C8`, `0x080F3F7C`, `0x080F40DC` |
| `skills.py` | 95 Mow Down | `0x080F6060`, `0x080F5F7C` |
| `skills.py` | 99 Whirlwind | `0x080F6A40`, `0x080F695C` |
| `skills.py` | 100 Earth Render, 329 Firestream | `0x080F6E74`, `0x080F6C48` |
| `skills.py` | 105 Air Render, 131 Mog Lance | `0x080F7720` |
| `skills.py` | 106 Far Fist, 327 Breath of God | `0x080F7B18`, `0x080F7A34` |
| `skills.py` | 107 Air Blast | `0x080F7F70`, `0x080F7EC0` |
| `skills.py` | 110 Wild Swing | `0x080F86EC`, `0x080F8608` |
| `skills.py` | 117 Warcry | `0x080F9168`, `0x080F9094` |
| `skills.py` | 127 Wyrmkiller, 184 Sidewinder | `0x080FA76C` |
| `skills.py` | 128 Bangaa Cry | `0x080FADA8`, `0x080FACF8` |
| `skills.py` | 141 Swallowtail | `0x080FC13C`, `0x080FC058` |
| `skills.py` | 143 Piercethrough | `0x080FC504`, `0x080FC444` |
| `stop.py` | 38 Stop, 313 Stillness | `0x080E9920`, `0x080E97F4` |
| `silence.py` | 41 Silence | `0x080EA2D8`, `0x080EA1F8` |
| `gigaflare.py` | 21 Giga Flare, 312 Explode | `0x080E76A4`, `0x080E75B8` |
| `meteor.py` | 62 Meteor | `0x080EFD50`, `0x080EFCC0` |
| `flare.py` | 63 Flare | `0x080F01E0` |
| `holy.py` | 12 Holy | `0x080E54C8` |
| `water.py` | 16 Water | `0x080E6590`, `0x080E61E4` |
| `life.py` | 6, 7, 102 Life, Full-Life, Revive | `0x080E41E4` |
| `aero.py` | 17 Aero, 303 White Wind | `0x080E691C`, `0x080E6714` |
| `blind.py` | 19 Blind | `0x080E6FA0` |
| `astra.py` | 59 Astra | `0x080EF120`, `0x080EEF98` |
| `poison.py` | 64 Poison | `0x080F0594`, `0x080F03D0` |
| `sleep.py` | 33 Sleep | `0x080E8B24`, `0x080E8A30` |
| `beastmaster.py` | 186..198 the Beastmaster's 13 skills | `0x08100D00` |
| `lvspells.py` | 300 LV? S-Flare, 306 LV?D Holy | `0x0810E8FC`, `0x0810E738` |
| `steal.py` | 160..167 the Thief's Steal skills | `0x080FEE60` |
| `aim.py` | 220..222 Aim: Armor, Weapon, Wallet | `0x08103E14` |
| `aimlimb.py` | 170, 171 Aim: Legs, Arm | `0x080FF5C8`, `0x080FF2C4` |
| `breaks.py` | 75..78, 120, 138, 142, 289 Powerbreak and the other breaks | `0x080F2FFC` |
| `potion.py` | 247..249 Potion, Hi-Potion, X-Potion | `0x08105D40` |
| `veils.py` | 146..150 the Veils (Wood, Fire, Earth, Metal, Water) | `0x080FE594` |
| `morph.py` | 199..207 the Morpher's morphs | `0x08100E58`, `0x080E3788` |
| `gadgeteer.py` | 239..246 the Gadgeteer's skills | `0x08105930`, `0x08105684`, `0x0810578C` |
| `subdue.py` | 87 Subdue, 92 Drop Weapon, 181 Hunting | `0x080F4614` |
| `confushot.py` | 234..238 Confushot, Charmshot, Blindshot, Silenshot, Stopshot | `0x0810533C` |
| `mogguard.py` | 130 Mog Guard, 133 Mog Shield | `0x080FB35C` |
| `dispel.py` | 11 Dispel, 104 Holy Sign | `0x080E4CF4`, `0x080E4B40` |
| `greased.py` | 83 Greased Bolt, 175 Faster | `0x080F3CCC` |
| `plain.py` | 151, 180, 225, 226, 230, 253, 257: Unspell, Aim: Vitals, Cuisine, Tail Wag, Catnip, Echo Screen, Antidote; 79, 82, 109, 172, 176, 261, 280, 285: Mug, Body Slam, Rush, Cupid, Blackout, Goblin Punch, Suffocate, Knife | `0x080FE7BC`, `0x081007F0`, `0x0810471C`, `0x0810482C`, `0x0810522C`, `0x081064A4`, `0x08106AF4`, `0x080F33A4`, `0x080F3B00`, `0x080F8C38`, `0x080FF76C`, `0x080FFCC0`, `0x08107130`, `0x0810A55C`, `0x0810B0DC` |
| `sensor.py` | 81 Sensor, 134 Blitz, 112 Mog Peek, 174 Take Aim | `0x080F38C4` |
| `ultima.py` | 23, 116, 136, 159, 183 the Ultima attacks, 315 Omega | `0x08115D74`, `0x08115B6C`, `0x08115CE4`, `0x081160E4` |
| `shatter.py` | 15 Break | `0x080E5F50` |
| `guard.py` | 37, 97 Expert Guard | `0x080E9554` |
| `oblivion.py` | 152 Oblivion, 182 Addle | `0x080FE920` |
| `breath.py` | 124..126 Fire, Bolt, Ice Breath | `0x081086D0` |
| `death.py` | 61 Death, 279 LV5 Death | `0x080EFAB0`, `0x080EF484`, `0x080EF638`, `0x080EF970`, `0x0810A4B0` |
| `timed.py` | 90, 135, 216, 224, 250, 258, 259, 270, 286, 293, 298, 302, 336, 74, 111, 132, 254, 255, 256, 304, 86, 118, 140, 169, 177, 215, 217, 228, 252, 271, 274, 288, 108, 178, 282 Holy Blade, Mog Aid, Death Sickle, 100{81:07} Wool, Ether, Eye Drops, Bandage, Guard-Off, Karma, Goo, Circle, Zombify, JP Gift, First Aid, Beatdown, Mog Rush, Maiden Kiss, Soft, Holy Water, Angel Whisper, Cover, Cheer, Featherblow, Boost, Sonic Boom, Beso Toxico, Conceal, Frogsong, Phoenix Down, Dragon Force, Hand Slap, Poison Claw, Backdraft, Oust, Limit Glove | `0x080F5208`, `0x080FB75C`, `0x08102DC0`, `0x0810457C`, `0x08105F64`, `0x08106C04`, `0x08106DA0`, `0x08108D9C`, `0x0810B25C`, `0x0810C4D4`, `0x0810D590`, `0x0810E09C`, `0x0811A66C`, `0x080F2E78`, `0x080F897C`, `0x080FB4B8`, `0x081065B4`, `0x08106778`, `0x0810693C`, `0x0810E264`, `0x080F4450`, `0x080F93E0`, `0x080FBEA0`, `0x080FF180`, `0x080FFEC0`, `0x08102BD4`, `0x08102FEC`, `0x08105044`, `0x081062C4`, `0x08108F84`, `0x08109990`, `0x0810B754`, `0x080F830C`, `0x081001F0`, `0x080F830C` |
| `fire.py` | 24..26 Fire, Fira, Firaga | `0x080E7F4C`, `0x080E7D20` |
| `thunder.py` | 27..29 Thunder family | `0x080E8384`, `0x080E8158` |
| `blizzard.py` | 30..32 Blizzard family | `0x080E87C0`, `0x080E8590` |
| `speed.py` | 35 Slow, 42 Haste | `0x080E921C`, `0x080E8F3C` |
| `judge.py` | 14 Judge, 334, 338 Judge Sword | `0x080E5978` |
| `twister.py` | 273 Twister, 278 Sandstorm | `0x0810973C`, `0x08109664` |
| `matra.py` | 283 Matra Magic | `0x0810AC28` |
| `swords.py` | 113..115 Fire, Bolt, Ice Sword | `0x080F8E3C` |
| `blowup.py` | 98 Meltdown, 266 Blowup | `0x080F6520`, child `0x080F6490` |
| `bind.py` | 335 Bind | `0x0811A488` |
| `cards.py` | 339 Yellow Card, 337 Yellow Clip | `0x0811A97C`, `0x0811A7C0` |
| `heartrender.py` | 318 Heart Render | `0x08116CB0` |
| `checkmate.py` | 139 Checkmate | `0x080FBC1C` |
| `munch.py` | 284 Munch | `0x0810ADF4` |
| `summon.py` | 69 Shiva (the part 66..73 share) | `0x080F082C`, `0x080F173C`, `0x080F2574` |

What routines share is `ffta/gfx/spell.py`; a new routine is a new file, listed
in `spells/__init__.py`. Run one with `python -m ffta.gfx.spells play <rom>
<outdir> [--animation N] [--background shot.png] [--at x,y] [--play]` (on Linux
the sound needs `pw-play`, `paplay` or `aplay`), or from
the editor's ability page, which shows the workspace's colour and tile edits and
each cell at its real size. The page draws each frame as it shows it
(`ffta/gfx/spellfast.py`, numpy: the pixels of `compose`, a few ms a frame) and
mixes the sound with it (`sound/mixer.py`); nothing is stored.

All but Water match mGBA on every frame in tiles, BG2 map and scroll, blend,
particle objects and palettes (`research/fire_capture.py <id>`, then
`research/fire_compare.py <id>`). Thundaga's game frames fall 3 behind from
loading; ours do not. The frost of Blizzard is BG3, on only inside window
objects (attr0 mode 2; flag `0x8000` at +18 of an object entry); its registers
are compared, its look only by eye. One target, first cast; other variants of a
routine are not played.

- Death (`0x080EFAB0`): loader `0x08399A98` (palette; 2976 B of BG tiles at
  `0x0600F440`; 1248 B of OBJ tiles at `0x06017B00`), particles `0x08399ABC`
  (3 x 24 B), reaction records `0x08399B04` (2 x 20 B), sounds `0x08399B2C`
  (song 260) and `0x08399B34` (276, the miss), 8 B each, reaction delays
  `0x08149D0C` (236, 180). `0x080DD670` says whether the target dies. The soul
  is the target's sprite redrawn as a BG2 map (`0x080DC1E8`, task `0x080DB00C`,
  palette row 7). Not drawn: the fall `0x080DF8E8` (song 121), the camera
  (`0x080E03F8`), a surviving target without bit 7 of unit +0xC, whose soul
  returns. LV5 Death (`0x0810A4B0`) starts it on each target in turn.
- Shell, Protect, Reflect and Esuna have no burst model. The loader (kind 4)
  writes a map from {u32 data, u16 tile, u8 row}; data is {u8 wide, high,
  anchor x, anchor y, mode, flags, runs as a model cell's}. Modes: 1 once, 2
  across, 3 down, 4 both, 5..7 mirrored right, below, both. Flags without 2
  are not read. A blank keeps the flip bits.
- Raise's light falls from screen y 62 to 86 over 119 frames; its glow is a
  10x10 box on BG3 in palette row 7, which the compare does not check (seen by
  eye). Its circling objects start 49 frames after the glow.
- Particle object entry: u16 +18 bit `0x20` mirrors the object left to right
  (180, 230), bit `0x8000` makes it a window mask.
- Sword skills (`0x080F8E3C`, 113..115, index = id - 113): loader sequences
  `0x0839C354` (2 entries: palette, object tiles), sprite `0x0839C388`, its
  tile `0x0839C394`, sequence and flip by facing `0x08149D64`, `0x08149D68`,
  palette script `0x0839C360`, song `0x0839C3A0` (to `0x0839C3B8`), pose 0x54
  with holds `0x0839C39C`, reaction script `0x0839C36C` copied with its effect
  from `0x0839C380` (1, 4, 3). The pose starts a frame after the sprite
  (measured, not explained). Matched with pose 0x34 on the captured set 31,
  units included on all 71 frames.
- Summons (`0x080F082C`, 66..73, kind = id - 0x42): loader sequences
  `0x0839A358` (8), entry counts `0x0839A378`, card sprites `0x0839A3C0` (8);
  appearance tasks `0x0839A59C` (sizes `0x0839A5BC`), attack tasks
  `0x0839A8E8` (sizes `0x0839A910`), one of each a creature. The card task is
  `0x080F0BFC`, its orbit `0x080F0AC0`, the closing cards `0x080F0D58` (starts
  `0x0839A4E4`, ends `0x0839A4E8`, heights `0x0839A4EC`); sounds `0x0839A4D4`,
  `0x0839A4DC`, and Shiva's `0x0839A574`, `0x0839A8B8`. Seen in captures and not
  explained: the card's priority turns once more when it changes sequence and
  once after the attack ends, and the closing cards are not mirrored. Shiva
  matches on all 298 frames (maps, blend, palettes, objects, units). The
  camera has moved so that the target stands at screen (120, 120), and the
  summoner holds animation `0x98` + facing from before the first frame to the
  end: both measured (player numbers `summon.target_y`, `summon.pose`), the
  setter in the loader `0x080E03F8` not read. The target's reaction
  (`0x080F0EF4`) is not played.
- The casting effect goes before an animation unless its word is `0x7FFF`, has
  any of bits 12..15, or names colour row 0xB or 0xD (`0x080A6A30`,
  `0x080E2398`). The ability page plays it first, at the target's place, for
  the kinds `casting.py` has (`spells.before`); the loading pause between the
  two is not shown.
- The potions' tables are by animation - 247: sequence `0x0839FEBC`, first
  particle object `0x0839FF14`, three more `0x0839FFF8` after the u8 frames of
  `0x083A0004`, two sound events at `0x083A0064`.
- The veils' tables are by animation - 146: sequence `0x0839DA88` (4, 3, 3,
  3, 4 entries), particle objects `0x0839DB7C` (u8 count `0x0839DB90`), BG2
  model `0x0839DC18`, its tile base `0x0839D8C8`, blend `0x0839DC2C`, song
  `0x0839DC40`.
- The morphs' tables are by animation - 199, two of each: facing 0 or 3 /
  1 or 2 - sequence `0x0839639C` / `0x083963C0`, BG2 model `0x083963F8` /
  `0x0839641C`, tile base `0x08396440` / `0x08396452`; facings 2 and 3 are
  mirrored. Blend `0x0894DE6C`, palette script `0x0894CF34`, song event
  `0x0839646C`. The player draws facing 1.
- Steal's routine also has ids 168 and 263: six particle objects and a task
  (`0x080FEBDC`) given the positions of both units; not played.
- The breaks' objects are started one by one (`0x080D5E80`), in the particle
  resource format, not from a 24-byte table. Their x, y, z are the map's (y is
  height; screen y = (x + z) / 4 - y / 2, `0x0801C984`), so the arcs' y - 16 is
  8 pixels down. On their last frame the arcs swap places in OAM: seen in mGBA,
  cause in the sprite list (`0x080105C4`) not found.
- Drain (`0x080E6E10`) is not played: it needs both units, and the screen
  scrolls from the target to the caster while its objects fly.
- Esuna's box is on the screen before it is placed, in colours all black; its
  colours come from a script alone.
- Sleep's one particle object starts 40 frames after the burst (`LATE`), and
  the burst's last cell stays until its child ends, frame 101 (`HOLD_TO`).
- Astra's burst keeps its last cell until the palette script ends; Poison's and
  Blind's scripts stop a frame after the burst; Aero's burst and palette
  rotation run as long as its blend.
- Palette operations played: 0 (to listed colours; untimed: set after the
  wait), 1 (to each colour's grey, (30r+59g+11b)/100), 4, 7 timed ({u16
  colour, u8 much, u8 own}: each channel colour*own/16 + other*much/16),
  10 (rotate {u8 turns, u8 up}), 11 (rotate, listed colours coming in), 12, 13.
- Hunting's third object and second song show for a target with a flag
  (`0x080A8858`, selector 3); the player draws them, and
  `research/fire_capture.py` patches that test to capture them.
- The status shots' tables are by animation - 234: BG2 rows 6..8 `0x0839FA64`,
  three palette scripts `0x0839FA78`, one particle object `0x0839FA50`. The
  object and its song start only when the status takes (`0x080DD670`); the
  player draws them, `research/fire_capture.py` patches the test.
- Mog Guard and Shield tables by variant (ability 0x85 takes the second):
  loader `0x0839CC74` (count `0x0839CC7C`), picture place `0x0839CC80`, two
  sound events at `0x0839CC88`; script `0x0894A6E8`, blend `0x0894D9F4`.
- Dispel and Holy Sign: the ring is BG3 (screen `0x06005000`) inside one window
  object (`0x08396D70`); variant 1 (Holy Sign) takes script `0x0894A410` in
  place of `0x089494E0` and object colours `0x088EA2D4`. A rotation script
  (`0x08949528`) turns the colours another script is fading.
- Sensor's routine also has 112 Mog Peek and 174 Take Aim: script
  `0x08949FC0`, object row 6 from `0x088EA990`, and a child `0x080F378C` that
  waits 71 frames, starts the attacker's pose and at its second event adds one
  object (`0x0839ACB8`) with sound `0x0839AD08` ten frames later.
- Aim: Armor, Weapon, Wallet (`0x08103E14`, sequence `0x0839F31C` of 7):
  cast particles `0x0839F370`; a bubble `0x08502630` blinking around the item
  taken (220, 221: icon bank 2 `0x0841A100`, its colours the unit palette of
  the item's nibble, `0x08419D60`, in object row 8) or a coin `0x085028E0`
  (222); pose holds `0x0839F424` (event 3, 68 frames); the picture again 10
  frames after that event, script `0x0894A76C`, particles `0x0839F3A0` and for
  222 the coins `0x0839F3D0`; target's reaction `0x0839F3E8` + 20 per kind.
  `0x080DC12C` is a position query, not a pose reset.
- Attacker's pose (`0x080DDF68`, command `0x8007`): action 7, animation by the
  weapon's category + facing (`0x0809836C`; 0x34 none, 0x6C bow). A routine
  gives two {u8 type, event, repeat, delay}; an event is a frame record with
  command 8, and a type other than 0 holds the pose `delay` frames there
  (`0x080DDA94`). Animation n is record (n >> 2) * 2 + (n & 3 in 1, 2) of the
  set's action table (`0x08021004`). The player takes the captured battle's
  attacker (sprite set 31, bow, facing 1); another weapon or unit times it
  otherwise.
- A pose the set lacks hangs the battle: `0x080DDA94` has no timeout and does
  not leave when the sprite's frames run out. Type 0 (or event -1) reads the
  event of the first existing of the handles +0x4C, +0x50, else the body +0x44
  (`0x08099C34`); another type asks every existing one to be at the event or
  already held (flag `0x100`, `0x08097478`). A record without command 8 never
  gets there. A null record leaves the body handle at -1 (`0x080975DC` stores
  the result of `0x08021618`): the unit is not drawn, and -1 counts as an
  existing handle whose event never matched on mGBA (it reads outside memory;
  hardware not checked). Measured with sprite set 31: animations 106 (pose
  `0x90`, no events) and 329 (`0x54`, null) still wait at frame 21600; 106 with
  its pose changed to `0x34` ends by 20300.
- `research/pose_check.py` follows each animation routine to its `0x080DDF68`
  calls: of 341, 148 ask a pose, 172 none, 21 are not determined (a bare wait
  or a call it cannot read). Branches by ability and by effect descriptor flags
  bit 2 (+0x0C; meaning not read) give several poses; some monster branches
  skip the pose (Fire, `0x080E805C`). Over jobs' own and learnable abilities, 11
  pairs fault on every pose it finds: Dragoon set 12 Jump (`0xA4`, facings 1, 2
  null), set 89 Fire/Blizzard/Thunder (that skip) and a dummy job.
  `research/pose_check.py table` writes these calls to
  `ffta/gfx/spells/poses.json`; `ffta/battle/poses.py` warns at a check or build
  of pairs the shipped ROM does not have. Not covered: the 21 undetermined
  animations, ids above 341, poses asked outside `0x080DDF68`.
- Casting effect (`casting.py`, `0x080E2398`; not an animation): before a spell
  as effect id `0x159` (`0x080D3508`) and in `clip 47`. Its word is the u16 at
  +6 of the spell's record in `0x083947D8`: low byte the effect, bits 8..11 the
  BG colour row of `0x088EA66C`. Effects 0, 1, 2, 3, 8 share child `0x080E0E98`:
  casting pose (animation 0x3C + facing), at its first event a 60 frame stop,
  and two frames later the glow (`0x088F5568`, blend `0x0894D8C8`), particles
  (table `0x08395A4C`, count `0x08395AA8`) and songs `0x08395ADC`,
  `0x08395AD4`. `research/casting_compare.py [WORD]` checks it on event 227.
- A particle piece's tile number is added to the object's tile and palette row
  (a cell may carry the next row in it).
- Gadgeteer tables by animation - 239: the picture's tiles and map two loader
  entries each at `0x0839FC08`, its colours `0x0839FD64` (BG row 6), script
  `0x0839FD8C`, map `0x0839FDAC`; the sparkles' colour row `0x0839FD84` of
  `0x088E9C70` (skill 6: `0x088EA81C`). Three particle objects at the caster
  (`0x0839FCC8`), two on each target (`0x0839FD10`), 40 frames apart. The coin
  is sprite `0x084FE428`, sequence 3..6 by the gadget and the unit; 3 more for
  values ending 3, 5, 7 (routine phase `0x103`); the player shows 4. The
  picture scrolls (-1, -1/2) a frame and BG2HOFS of line y gets sine(8y)>>7.
- A turn during a fade moves each colour with its share of the fade (Stop).
  Ops 0 and 1 work their steps out from the buffer as they start.
- A loader tile block (kind 3) whose header lacks flag 1 is copied as it is,
  except a 1-bit one, whose value names the colour (`0x080D6F64`,
  `0x080D6FBC` take no value). Value 0 leaves it blank (Meteor: its particle
  object draws nothing).
- Giga Flare: BG2 rotated (mode 1, map `0x088F4F98`, centre (120, 80)) turns
  half round in 150 frames (line walk `0x080076A0`), scale s16 a frame at
  `0x083978E0`; blend `0x0894D8DC` ends it (141 frames). Every 27 frames a
  one-colour script starts on colour 0x70 + step (`0x080D47C8`; `0x0894941C`,
  from step 6 `0x08949830`). Then BG3 (map `0x088F53DC`, Flare's script and
  blend, first targets 0x0C) with three objects `0x08397880`, and a child a
  target 40 frames apart (object `0x083978C8`, reaction `0x08397A0C`). Explode
  takes the other script of each pair and object rows from the second row of
  `0x088EA1F8`, `0x088EA6F8`.
- Meteor (nothing rotates): the camera moves to the target (`0x080E03F8`,
  which also runs the 8 loader entries at `0x08399BA4`; no decomp C), then the
  rock (sprite object `0x084FA398`, tile `0x3BF`, row 6) and the trail on BG3
  (map `0x088F5404`) fly from (232, -12) to the target in 90 frames; the rock
  starts at y -16. WIN0 keeps BG3 off lines 144..159 while they fly. Then BG2
  (one tile, map `0x088F5480`) shows inside a circle growing to radius 154 in 60
  frames, BG3 outside it; BG3 goes off. The rock ends (156 frames, one step) and
  the map sprite `0x088ED5D0` (BG3, tile `0x288`, row 8) breaks it under BG2.
  Scripts `0x0894B128` (map colours), `0x08949464` (rock), `0x08949438` (BG2,
  whose end turns BG2 off); blend `0x0894D784`; two songs `0x08399C30`; one
  particle object `0x08399C04`; reaction `0x08399C1C`, no wait.
- Ultima's dome: WIN0 is an ellipse of radius r by r/2 (BG3, one tile, the
  ground), WIN1 a circle's upper half over that ellipse's lower (BG2: a 6x6
  tile block over the screen, scrolled 1/2 line a frame, its colours turning);
  both 4 lines above the target (`0x080D9F60`, `0x080DA074`). r runs 0..32
  over 80 frames (s16 by kind at `0x08149F60`, `0x08149F66`). The colour fade
  starts from the turned colours and what it writes keeps turning. Then BLDY
  whitens the screen (`0x0894D94C`). Omega takes row 1 of `0x088EABB8`.
- Scenes (`scene.py`): `clip 29`, `33` and `34` are effects 391, 395 and 396,
  the last variants of `0x08115D74` (only the gathering particles),
  `0x080E5F50` (other colours and blend) and `0x080E9554` (no song).
- A map sprite (`0x080D4B64`, resource flags `0x000C`) has the burst model's
  format; flags without bit 0 draw it on a background. Its tiles for Expert
  Guard are the effect system's own (`0x083947B4`, loaded by `0x080D3208`).
- A map picture placed by `0x080D7220` takes {u8, u8, anchor x, y}. Which wait
  ends it differs: in `timed.py` it goes after blend and scripts, a map sprite
  after its own frames.
- Barrier's first burst rises 24 pixels over 120 frames on BG2; the second is
  on BG3, in the same screen block.
- Life's glow is BG3 at screen `0x06005000`, a 3x3 quarter mirrored (loader
  kind 4); its two circling objects have the particle resource format.
- Particle objects take OAM in the order they start.
- A burst map value can carry rows of its own; they add to the routine's row.

- Holy is two tasks in turn: twelve affine orbs on a fixed path for 120
  frames (`0x080E4EB0`, matrix values at `0x08396E78`, sines at `0x08149568`),
  then a 30x5 map on BG2 with its vertical offset rewritten on each line
  (`0x080D9350`, run lengths at `0x08396F68`) so that each line shows four
  times.  The game drops one frame between them.

- Water has no picture: BG3 (body) and BG2 (surface) are each one tile all
  over, cut out by window lines.  WIN1 is full and each line of the ball is
  written with its edges swapped, which the hardware wraps, so BG3 shows
  inside them; WIN0 is the surface ellipse (`0x080DA074`), where BG2 replaces
  BG3.  The ball's lines are at `0x0894DF50`.  On the ramp's last step the
  surface is not redrawn.
- Water's window lines are not in a capture, so the compare checks the pixels
  inside them: all match up to frame 51; frames 52..61 differ where the target
  is in its hit pose.

Skills of one pose and a child a target (`skills.py`; read in code unless said,
all 17 equal to mGBA in every frame):

- The routine takes a pose (`0x080DDF68`, table of {u8 type, event, repeat,
  delay}), acts on its event, then starts a task on each target every 30 or 40
  frames (particle objects, reaction `0x080DCFE4`, a song). Nurse's three
  flowers start 16, 28 and 40 frames in (u8 at `0x08149D10`).
- 170, 171 on oneself: the target stands from the child's start and the pose's
  release from event 0 lets it walk (equal on all 287 frames).
- `0x080DE1F0` (the pose is over) also answers yes for an animation held at an
  event. Inferred from mGBA (95 and 110): an animation that runs out is over as
  its last step begins.
- `0x080DDF68` entry types: 1 stays `delay` frames at the event, 3 (and 2)
  stays until `0x080DE3BC` resumes it (Far Fist).
- Air Render, Mog Lance: no child, the routine does the first target's part
  itself. The pose (`0x34`; 131 `0x8007`, the weapon's) stops at event 2, the
  map `0x088F58E0` shows at the attacker plus {s16 x, y} by facing
  (`0x08149D4C`); after its scripts and blend the pose goes on, and its event 3
  starts the target's part a frame later.
- The pose task (`0x080DDC18`), with flag 1, plays the swing song at the pose's
  event 0 (`0x080DE02E`), also after a stop; a pose not asked by weapon
  (`0x8000`) counts as unarmed, song 126. Songs and frames equal mGBA for 105,
  127, 131 and 184; the player has it for these and 143, not checked for the other
  routines of `skills.py`.
- Loader `0x080E03F8`, fourth argument: 0..6 are its cases, 7 is none of them:
  105 and 131 leave the camera where it is (the captured unit at (121, 87),
  not (120, 96); `fire_compare.PLACES`).
- Wyrmkiller, Sidewinder: no child. A map sprite on BG2 as a rotated
  background of 128x128 (map of 16x16 bytes, 255 blank): its cells hold runs of
  bytes (`0x080D66F0`'s form), not of u16. It turns about the point (u8
  `0x0839CA48`, `0x0839CA4A` by variant) 64 pixels over the target by its y
  scale alone: 15 s16 at `0x0839C9EC`, then the same backwards, negated. It is
  8 higher when the attacker has bit 15 of +0x30 (`0x080DD73C`): what that
  marks is not read, not drawn.
- Particle objects flagged by `0x080D6180` stay on their last cell until their
  task is freed, a frame after they are over.
- A map sprite that is over is cleared from the map only while its background
  stays on (inferred from mGBA, 95 and 106).
- Far Fist's and Breath of God's child ends with the reaction, not with its
  objects: its last subtask is the damage number (30 frames). Read in code;
  in the compared cast the pose outlasts it.
- Poses 0x90 (106, 327), 0x98 (117, 128) and 0x54 (329) have no events in the
  captured caster's sprite set 31: the game's cast hangs there. They were
  compared with 0x34 patched in (`fire_capture.PATCHES`); the player poses
  sprite set 11 by default (`caster.skills`, its choice, not verified).
- 100 and 329 are cast on a unit elsewhere in the captured battle
  (`fire_compare.PLACES`).

### Black magic tables

Fire's addresses; Thunder and Blizzard have the same kinds (their files).
Each table has one entry per variant (id - 24):

| Table | Entry |
|---|---|
| `0x08397BF4` | loader sequence: palettes, tiles |
| `0x08397CC0` | burst model: u16 ?, u16 offset of its [(cell, frames)] |
| `0x08397CCC` | u16 added to the model's map values |
| `0x08397C94` | two particle objects, 24 bytes each: resource, sequence, position, tile, palette, priority, start frame |
| `0x08397CD4` | blend: {u16 BLDCNT, u8 EVA, u8 EVB, u16 steps, steps x {u16 frames, u8 EVA, u8 EVB}} |
| `0x08397CA4`, `0x08397CB0` | palette scripts; the second starts after the u8 at `0x08397CBC` |
| `0x08397D1C` | sound events: {u16 frame, u8 channel x 2, u16 command x 2}; command = song |

- Model cell: {u8 wide, high, anchor x, anchor y}, then runs: u16 with the length
  in the low 14 bits; `0x8000` counts up from the next u16, `0x4000` repeats it,
  neither is that many u16 literals. `0x3FF` is blank. BG2 scroll is anchor -
  target position.
- A cell number's `0x40` mirrors it left to right, `0x80` top to bottom. A
  blend step of `0xFFFF` frames sets the weights at once.
- Object cell: u16 n, n x {u16 attr0, u16 attr1, u16 tile}, positions relative.
- A palette script with flag 2 starts at colour 256 + first: the objects'
  palette (176's `0x0894A5F0`).
- 261, 280, 285 pose with animations `0x54`, `0x5C`, `0x54` that sprite set 31
  lacks; the player takes sets 88, 93, 95 (Goblin, Antlion, Tonberry). A cast
  of 280 by a unit without the animation stops there in mGBA.
- Palette script: {u8 first colour, u8 flags, u8 count, u8 n, u16 delay},
  n x {u8 op, u8 timed, u16 frames, u16 data}. Op 13 waits, 12 adds an RGB
  offset to the saved colours, 4 fades to a colour over the frames (untimed:
  sets it at once); a following fade starts from that colour as this one ends.

Cure (`cure.py`) has no burst model: a 6x6 block of tiles on BG2, object lists
around screen point (120, 96) and then at the target, on the same entry format.

- Rotated or scaled BG2 (`0x080D73AC`, `0x080D6E30`): BG mode 1, 256-colour
  tiles at VRAM `0x0600C000`, a 256x256 map of bytes at `0x06005800`, blank
  255. Pattern bytes (`0x080D66F0`) are runs as in a text map, each value a
  byte and runs padded to an even address. The matrix is BgAffineSet's; ours
  is mGBA's float version (`spell.bg_affine`); the GBA BIOS takes a table and
  may differ by one in the last place.
- Matra Magic: BG3 is on inside the object window only. Its two window objects
  start their steps again until removed (task flag 8, `0x080D61E4`).
- Twister: BG2's hofs has a sine added per line (`0x080D8E00`: {u8 phase a
  frame, a line, amplitude, phase}), from the frame after the picture shows.
- Judge: the picture's script fades from BG palette row 6, which the routine
  fills white as it starts (`0x080E5A70`).

Open: motion (code), new animations, more tiles per block, the other routines.

#### The units (`units.py`)

`units.add(spell, frames)` puts the attacker and the target into the frames;
without it they are the effect alone. It adds frames where a reaction lasts
past the effect.

The editor's preview gives it the set and a weapon of the first job that can use
the ability, the attacker one tile (16, 8) down-right of the target unless the
ability's range (+0x06) is 0. Facing 0..3 looks down-left, up-left, up-right,
down-right; only 0 and 1 are drawn (no mirroring). The effect's timing follows
the attacker shown: its events for the pose of its weapon type, or of the
routine's fixed pose, and its swing song (`numbers.instead`). Where its set
lacks the pose or an event, the captured attacker's timing is kept and the unit
stands. All of the effect is drawn at the target, also what a routine draws
round the caster (not checked against mGBA).

The swing song is `0x080DDE1C`(group, weapon item, flags), called only from the
pose routine at `0x080DE03A`: item types (+8) 13, 14 give 127, type 19 128;
otherwise, with flags 5 as almost every pose entry has, no weapon gives 126 and
a weapon 347. Flags `0x15` (greased bolt, `0x0839AED4`) let a hit pick a song
by weapon category (123..132), not modelled; 109 (`0x0839C2A4`) computes its
flags.

`fire_capture.py ID --attacker SET ITEM` captures with sprite set `SET` holding
`ITEM`. Effect 231 as sets 31 (bow), 2 (sword) and 36 (bow) matched on every
effect frame (89, 79, 88 frames). For set 36 the units differ on 7
frames before 44 (table below).

Read in code:

- Reaction `0x080DCFE4(unit, script, kind, delay, flags, parent, amount)`: a
  unit flagged as answering (+0x0C bit 7) gets task `0x080DC55C`, another only
  the number. It waits `delay` frames, then runs the 20-byte script: {s16
  frame, u8 effect id, u8 -, s16 frame, s16 action, s8 count, u8 sel[3], s16
  frames[3], u8 -[2]}, a frame of -1 for none. It ends when all it started has.
- Flash (`0x080DBB74`, `0x080DBB14`; task `0x080DAE7C`): the unit's palette to
  its end colours over 6 frames, 4 held, 6 back. Effect id -> u8 {mode, colour}
  at `0x08395574` + 4 x id (mode 1: grey); colour -> {u16 to, u8 of it, u8 of
  its own} at `0x0839554C`, in sixteenths (`0x08147830`).
- Actions: -2 the hit animation (animation 8 + facing), if the value hurts
  (`0x080DC4E0`); -3, -4 a shake (`0x080DF7F8`, `0x080DEC84`: 2 or 1 pixels, 3
  frames a side, 20 or 8 frames); -5 and effect ids: not drawn. Selectors:
  damage number (30 frames), MP, status.
- Script of a routine: `REACTION` of its class. A weapon record's +0x0B is -1
  behind the unit, else in front. Routines flash their attacker too (100 effect
  2, 329 effect 1, 117 effect 8).

Measured in mGBA (`numbers.Own` or in the code's comment):

- The reaction shows 2 frames after `delay`; a stand shows 2 frames after the
  child that makes it starts, and a pose sees it 1 frame before it shows.
- Standing a unit (`0x080DE278`, own facing `0x080DE268`, `0x080DE328`): action
  1 (walk, records of 16, 8, 16, 8 frames) paused (`0x0809A570`) and stepped one
  record (`0x0809A530`), so the second record is held. Who does it: every child
  at its start, on its target (`0x080DD748` = `0x080DD760` with action -2, 178
  callers); the reaction task `0x080DC55C` when its action is over
  (`0x080DC6AE`).
- The pose entry task `0x080DDA94` waits with `0x08097478(obj, event)`, true at
  the event or when every sprite is already paused, counts the entry's delay and
  releases the pause whatever the unit shows. A unit stood before its pose
  reached the event is held for the delay from the stand, then walks on.
- 107 and 128 start the reaction in the routine itself (phases 0x103, 0x104),
  the frame after its objects, scripts and children are over and without waiting
  for the attacker's pose; the child does not (`0x080F7EC0`, `0x080FACF8`).
- The shadow is its own object, tile `0x0869AAB4` mirrored, at (-8, -4), and
  shakes with the unit. Half of the shake's offset shows, +1 nothing down.

`fire_compare.py` compares the captured unit's pixels (`units.png`). Equal on
every frame: 24, 85, 99, 100, 105, 106, 107, 110, 113..115, 127, 128, 131, 139, 141, 143, 170,
171, 184, 220, 222, 231, 284, 300, 306, 318, 327, 329, 335, 339 (300 with `0x080DD5EC` patched to 0 and
`0x080DC4E0` to 1 in the capture: as captured it takes the other reaction, below).
Differ:

| Animation | Frames | Cause |
|---|---|---|
| 35 | 57..71 (of 82) | probably the target's reaction, not drawn |
| 95 | 38, 40 | the second pose one frame early |
| 117 | 138 | the stand after the shake comes a few frames early; the script task's end is not read |
| 98 | 2, 148..177 | the fall `0x080DF8E8` is not drawn; frame 2 not explained |
| 181 | 0, 1 | the pose before the effect is not the player's |
| 266 | 173..202 (of 203) | the fall, as 98 |
| 337 | 4..18 | 45 pixels: the shadow in the frame record takes the flash, the game's does not; to frame 15 also the idle animation's phase |
| 231, set 36 | 7 before 44 (of 103) | the bow pose shows 1 frame sooner than ours; not explained |

Not drawn: the caster's sparkle and sounds, the darkening, the damage number.
The reaction is wired for 24..32, 85..181 of `skills.py` and `subdue.py`, and
231..233; other routines show the attacker only, or nothing. Palette scripts do
not colour the units. The idle animation starts at its first frame (the game's
phase is its own). The sound is our own PCM mixer, not compared with the game.

Meltdown and Blowup (`0x080F6520`; loader `0x0839B800`, 6 entries):

- Pose `0x24` (98) or `0x54` with a wait on event 2 (266), then map
  `0x088F58EC` on BG2 at the caster, scripts `0x0894A07C`, `0x0894A0B0`, blend
  `0x0894D69C`; when the scripts are over, map sprite `0x088EF6CC` (tile
  `0x2AC`, row 7), scripts `0x0894A0E8` and `0x0894AAB0` (26 frames later),
  particles `0x0839B848`; 266 lets the pose go on after 16 frames. Then, sprite,
  blend and scripts over, 3 particles `0x0839B860` and the fall
  `0x080DF8E8(caster, 1, 30)`, which is not drawn. Sounds `0x0839B8BC` (266),
  `0x0839B8C4`, `0x0839B8CC`, `0x0839B8D4`.
- Command options bit 2 gives 266 another form: pose `0x24` and a count of 60
  frames for the event. Not played. The captured cast takes it; the capture
  clears it (`PATCHES`).
- Command +0x16 set: camera argument 0 and no effect (phase `0x106`); not
  played. Other targets get a child `0x080F6490` each, 30 frames apart; not
  played.
- Matched with pose `0x34` for `0x54` on set 31. Units differ from the fall on
  (from frame 148 of 178, 173 of 203).

Bind (`0x0811A488`; loader `0x083A6650`, 3 entries):

- Two engine sprites of `0x084F6130` on the target; after a wait a third of
  `0x084FE8B0`, in front of them in OAM. The reaction (`0x083A6674`) starts with
  it, no delay.

Yellow Card and Yellow Clip (`0x0811A97C`, `0x0811A7C0`; loaders
`0x083A67B4`, `0x083A6774`, 2 entries each):

- One map sprite (`0x088F3604`, `0x088F3334`) on the target, moved by linear
  interpolation over a blend sequence (`0x0894DEA8`, `0x0894DE94`). The card
  comes from 8 pixels over the target to 24 under; the clip rises from under
  it to it, with flash effect 4 on the target (`0x080DBB14`).
- The card ends with the reaction (`0x083A67CC`) and a second sound.

Heart Render (`0x08116CB0`; loader `0x083A4D1C`, 6 entries):

- The attacker is hidden (`0x080DBEB4`) from 30 frames in until the last
  particles are over. Particles by facing where it stood (`0x083A4FD4`, and
  `0x083A4FE4` for the return; `0x080D6194` takes a flag by facing from
  `0x083A4FF4`, not drawn), two sets on the target (`0x083A4D64`,
  `0x083A4EB4`), reaction `0x083A4FF8` when the second is over.

Checkmate (`0x080FBC1C`; loader `0x0839CF58`, 3 entries):

- Attacker pose (entry `0x0839CF90`), then a picture (`0x088F5AFC`) on affine
  BG2 at the target, blend sequence `0x0894DA80`, palette script `0x0894848C`
  (delay 120), reaction `0x0839CF7C`, sound table `0x0839CF94`.
- 60 frames on, the picture's scales follow two s16 tables of 60 entries,
  across `0x0839CF9C` and down `0x0839D014`.

Munch (`0x0810ADF4`; loader `0x083A1D64`, 4 entries):

- Attacker pose `0x5C` (entry `0x083A1E1C`), particles from the table at
  `0x08149F04` by facing, sound `0x083A1E20`.
- The item is the s16 at target `+0x28` (`0x080DD56C`). With no item, or with
  bit 7 of target `+0x0C` clear (`0x080DD580`), it goes straight to the
  reaction (the second entry of `0x083A1DF4` when there is no item).
- Else the item's icon (cell `0x083954B8`, tiles at object `0x3D3`, palette
  row 8) sits 32 pixels above the target, blinks for 6 frames, then palette
  script `0x0894A76C` (delay 20), sound `0x083A1E28`, particles `0x083A1DC4`
  (2 entries) and the reaction.
- The captured unit's set has no `0x5C`, so the player poses Munch with set
  12 (`caster.munch`; 188 frames, 182 with the capture's pose).
- The capture patches `0x0810AEEE` (pose `0x34`), `0x0810AF90` (the flag
  branch) and `0x0810AED4` (item 1). `fire_compare.py` reports the icon's
  frames as a particles difference: it leaves objects outside `loaded` out of
  the game's side. Object for object with them in, all 182 frames are equal.

LV? S-Flare and LV?D Holy (`0x0810E8FC`, camera argument 7, 5 loader entries):

- A child (`0x0810E738`) a target, one every 76 frames, four at a time; no pose
  of the attacker.
- The child stands its target, clears palette row 6 and, a frame later, starts
  together: map `0x088F46F0` 4 pixels up, BG2 (BG3 for odd targets); palette
  script `0x08949F68` (306) or `0x0894CE14` (300) moved to row 6; blend
  `0x0894D69C` with first targets 12 (BG2, BG3); 2 particles at `0x083A2C90`;
  sound `0x083A2CFC`; the reaction, delay 60. The background goes off when the
  blend and the script are over.
- Reaction scripts `0x083A2CC0` + 20 x kind (kind 1: 300). For 300 a target
  with `0x080DD5EC` true (+0x0C bit 7 and the value of bit 0 or 1, +0x1E or
  +0x20, negative) takes the third: flash effect 6, action -5.
- Captured, 300's target is that case: action -5 and a negative -2
  (`0x080DC4E0`) run task `0x080DE918` (sound 0x113, two pose records at
  `0x083955F8`), which is not drawn. Which condition of the ability gives the
  negative value is not read.
- 300's palette row 6 differs from the game on frames 24 and 44 in bit 15
  only, which is not displayed.

## Editable spell data

`ffta/gfx/spells/playfiles.py`. A byte has one source; the players' image and a
build are made from these.

| Bytes | File |
|---|---|
| tile block data | `spells/tiles/<block>.png`; packed as the game does: nearest longest match at least 2 back, no padding (all 359 packed blocks) |
| palettes | `spells/palettes.tsv` |
| numbers in instructions | `spells/numbers.tsv`, `scene/numbers.tsv` |
| loader records | `spells/data/loader`, `palette_lists`, `palette_loads`, `tile_refs`, `tile_pointers` |
| particle objects, cells, steps | `objects`, `resources`, `cell_words`, `pieces`, `step_words`, `steps` |
| BG maps | `map_cells`, `screen_maps`, `screens`, `runs`, `tiles_of_runs` |
| palette scripts, blends, sounds | `scripts`, `commands`, `blends`, `blend_steps`, `sounds` |
| animation table, other colours | `animations`, `colour_heads`, `colours` |
| everything else | `tables.tsv`: address, struct letters, values, reading function |

A row is a record at its address; `scene/data/` has what only the scene effects
read. `layout.tsv` holds each row's length: a build refuses a row of another
length or address, a changed fixed column (named in the file's first line) and a
pointer to something no pointer points at. A tile block that packs longer is
moved. `blocks.tsv`, `code.tsv`, `from_effects.tsv` and `layout.tsv` are read
only.

A row of `tables.tsv` names its table and fields in `columns`
(`spells/tablenames.py`). Offsets of a structure in it are fixed, and a count
may go down to 1 but not above the shipped (`layout.tsv`).

Booted in mGBA: the hole colours of `clip 12` (`scene/data/colours.tsv`, event
25: 3308 pixels change, the player agrees at 100%), the x of the particles of
`clip` 29, 33, 34 (`spells/data/objects.tsv`, event 93: 68 pixels in two sampled
frames) and song 637 silenced (`audio/`, the captured output drops from RMS 3634
to 423; compared as numbers, not listened to).

Open: about 20 rows of `tables.tsv` are "unknown".
