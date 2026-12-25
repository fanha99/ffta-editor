# Spell animations: what is left

What plays (228 animations), with routines and facts:
`docs/formats/battle-engine.md` ("Playing spells"). Routines without decomp C:
`docs/decomp-gaps.md`.

## Not drawn

- A flash of a unit also colours the shadow piece in its frame record; the game
  draws that piece with OBJ palette 0 (45 pixels at the feet in 337).
- `Spell.scripts` stops at palette script operation 8 (every channel n
  sixteenths towards white); `ffta/scene/effectparts.py` (`_whitened`) has it.

- The units (`units.py`; `battle-engine.md`, "The units"): reaction only for
  24..32, `skills.py`, Subdue's and 231..233; no damage number; palette scripts
  do not colour them; Toad's sprite change; unit movement; 109's `0x080DF9E4`;
  for some units a palette script at `0x0894BDF8`.
- Unexplained: 117 stands early after its shake; sprite set 36's bow pose shows a frame
  sooner than ours; 95's second pose is a frame early.
- 113..115: the pose starts a frame after the sprite (`late.swords`),
  unexplained. Pose 0x54 itself not compared.
- Stands of a unit that is not the target's own (attacker apart from the
  target) are not compared with mGBA.
- 220..222: sounds were not compared.
- The swing song at the pose's event 0 (`battle-engine.md`, `0x080DDC18`): in
  `skills.py` only 105, 127, 131, 143 and 184 play it; the others were not checked.
- One target, first cast. Morphs, breaths and poses are for facing 1.
- `skills.py` draws 106, 117, 128 and 329 with sprite set 11 (31 has no events
  for their poses).
- A routine that waits for the attacker's pose uses `Spell.pose`, the captured
  battle's caster (sprite set 31); another unit or weapon has other timing.

- 266 and 284 ask poses sprite set 31 lacks: the player poses 266 with
  `caster.skills` (11) and 284 with `caster.munch` (12); only the capture's
  patched pose was compared.

## How sure

- Not captured: 97 (same code as 37). Compared with a patched test or pose
  (`PATCHES` in `research/fire_capture.py`): 181, 234..238, 280, 124..126.
  231..233 are compared from the spell's first frame, not during the pose.
  Ultima's window pixels differ by the target unit. The order casting effect,
  then spell, was not compared.
- 220, 221 captured with the item fixed (`PATCHES`): the game pictures the one
  the target wears.
- Copied from mGBA, not explained: the breaks' arcs swap OAM order on their last
  frame (objects are sorted on insert by x + z, then priority: `0x080105C4`,
  `0x08011058`). Judge's offsets between its parts are read off captures.
- 61, 279 captured with the kill patched in (`PATCHES`); the miss path
  captured unpatched. Units differ on the 12 frames of the KO fall. The path
  of a soul returning (no bit 7) was not ported or captured.

## Next

About 126 animations with a named ability do not play. By what they need:

- Summons 66..73 (`0x080F082C`): engine sprite objects, a card panel, affine
  zoom, per-line windows, a task a creature.
  `summon.py` has the shared part and Shiva; a creature is a `Summon` subclass
  with `ANIMATION`, `appear()` and `attack()`. Left: Kirin, Madeen, Ifrit (its
  attack `0x080F21E8` has no C), Phoenix, Ramuh (windows), Carbuncle (affine
  BG), Unicorn (affine, window). Open: sounds against mGBA, the camera move
  (`0x080E03F8`), the target's reaction `0x080F0EF4`; 229 starts the routine.
- Both units' places: Steal 168, 263 (task `0x080FEBDC`), 154..158, 208..214
  (`0x080FDB98`, `0x081023E8`), Drain. 88 and 123 are mostly the target's sprite.
- Jump, Life Render (121, 317): child `0x080F9B14` moves the attacker's sprite.
- Aim armor and others: engine sprite objects (`0x0800B2A4`).
- Skipped, a large unported child: 229 (`0x081051A0`) only starts the summons
  `0x080F082C`.
- 290 (`0x0810B978`): clear from its C, but the capture hangs after the casting
  effect with the pose patched to 0x34 or 0x54.
- No C: the Saint Cross group, sword skills.
- 324 (`0x0811896C`) only starts the routines of 307..311, none ported.
- Not read: 84, 155, 262, 264, 267, and groups with
  their own child tasks.

Numbers are `numbers.Num` (in the ROM) or `numbers.Own` (the player's only), no
bare constants.
