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
when the target is the actor (`cmp sl, r8`) and 49 otherwise. What follows the
roll, typically "target does not have the status yet", is in theirs.

`tools/ai.py` writes both: a routine's table word (judged like another routine)
and each roll's `n`. Checked by reading the edited image back; **not seen in a
battle**.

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
| 3 | tiles: ptr {ptr {u8 format, u8 flags, u16, data}, ...}; flags 2 = compressed |
| 4, 5 | fill from a tile pattern |

A palette block is {u8 rows, u8 columns, u16 BGR555...}, uncompressed, copied to
colours 1.. of a row. `tools/spells.py` finds 294 kind-2 entries with 205 blocks
and writes their colours (booted: Fire's colours turned, seen in a battle). Which
animations use a block comes from the pointers each routine names: per routine,
not per variant. 46 of 224 routines name none.

Open: tile pixels, motion (code), new animations.
