# Battle engine: status, turns, AI

[All formats](../formats.md)

Behaviour of code, not data. No tool writes any of this. "ours" = derived from
the ROM here; "theirs" = from `charlie-troy-ffta-decomp`, not re-checked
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

The evaluator is `0x080C32C0` (theirs): after eligibility checks (MP, statuses,
reflect) it switches on the **effect routine index** (byte +1 of the effect
record), 92 cases. Changing how a routine is judged is a code change. The turn
driver is `0x0809E1E0`.

Spell animations are not covered.
