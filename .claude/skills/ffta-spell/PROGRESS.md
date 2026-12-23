# Spell animations, branch work/spell

Skill: `.claude/skills/ffta-spell/SKILL.md`.

## To do at merge

- Raise `EXPORT` in `ffta/workspace.py` once, so older workspaces record the new
  animations' data (not done on this branch).
- `ffta.exe` not rebuilt.

## Done

| Animations | File | Verified |
|---|---|---|
| 75..78, 120, 138, 142, 289 breaks (8 abilities) | `spells/breaks.py` | capture + compare of 75, 76, 120, 138, 289: tiles and every frame same; `compare.png` looked at |
| 160..167 Steal (8 abilities) | `spells/steal.py` | capture + compare of 160, 165, 166, 167: tiles and every frame same; `compare.png` looked at |
| 186..198 Beastmaster skills (13 abilities) | `spells/beastmaster.py`, `Sparks` in `spell.py` | `fire_capture.py 186` + `fire_compare.py 186`: tiles and all 34 frames same; `compare.png` looked at; `tests/test.py spells` |
| 247..249 potions (3 abilities) | `spells/potion.py` | capture + compare of 247, 248, 249: tiles and every frame same; `compare.png` of 247 looked at; `tests/test.py spells` |
| 146..150 Veils (5 abilities) | `spells/veils.py` | capture + compare of all five: tiles and every frame same; `compare.png` of 146 looked at; `tests/test.py spells` |
| 239..246 Gadgeteer (8 abilities) | `spells/gadgeteer.py` | capture + compare of all eight: tiles and every frame same (437); line wave checked by pixels on 239 (439 of 38400 differ with it, the units; 3500..5000 without); `compare.png` of 239 looked at; `tests/test.py spells`. One target, coin sequence 4 |
| 87, 92, 181 Subdue, Drop Weapon, Hunting (3 abilities) | `spells/subdue.py` | capture + compare of all three: tiles and every frame same (181 with its unit test patched out, `PATCHES` of `fire_capture.py`); `compare.png` of 181 looked at |
| 234..238 status shots, Confushot to Stopshot (5 abilities) | `spells/confushot.py` | capture + compare of all five with the "status takes" test patched: tiles and every frame same; BG rows 6..8 checked on 234 and 237; `compare.png` of 234 looked at; `tests/test.py spells` |
| 199..207 Morpher morphs (9 abilities) | `spells/morph.py` | capture + compare of all nine: tiles and every frame same; `compare.png` of 199 looked at; `tests/test.py spells`. Facing 1 only (the battle's unit); the other picture set and mirroring not played |
| 130, 133 Mog Guard, Mog Shield (2 abilities) | `spells/mogguard.py` | capture + compare of both: tiles and all 138 frames same; `compare.png` of 130 looked at |
| 11, 104 Dispel, Holy Sign (2 abilities) | `spells/dispel.py` | capture + compare of both: tiles, BG2, BG3 window, objects, palettes same on all 86 frames; `compare.png` of 104 looked at |
| 81, 134 Sensor, Blitz (2 abilities) | `spells/sensor.py` | capture + compare of both: tiles and all 114 frames same; `compare.png` of 81 looked at. `load_sequence` now adds a block's value to 1-bit blocks only (2-bit ones are copied: `0x080D6F64`) |
| 112, 174 Mog Peek, Take Aim (2 abilities) | `spells/sensor.py`, `Spell.pose` | capture + compare of both: tiles and all 176 frames same; 81 compared again; `compare.png` of 112 looked at; `tests/test.py spells` |
| 83, 175 Greased Bolt, Faster (2 abilities) | `spells/greased.py` | capture + compare of both: tiles and all 115 frames same |
| casting effect, kinds 0, 1, 2, 3, 8 (no animation id; `clip 47`) | `spells/casting.py` | `research/casting_compare.py` with 0x503, 0x000, 0x101, 0x202, 0x308 on event 227: objects, tiles, map, scroll, blend, colours same on all 90 frames; `tests/test.py spells` |

| 151, 180, 225, 226, 230, 253, 257 (7 abilities) | `spells/plain.py` | capture + compare of all seven: tiles and every frame same; `tests/test.py spells` |
| 79, 82, 109, 172, 176, 261, 280, 285 (8 abilities) | `spells/plain.py` | capture + compare of all eight: tiles and every frame same (280 with its pose patched to 0x34, `PATCHES`: the captured caster has no 0x5C and the cast stops). Poses of 261, 280, 285 are sprite sets 88, 93, 95 (not compared). `Spell.scripts` now takes colours from 256 on from the object palette (176) |
| casting effect before a spell | `spells.before`, `ui/spellview.py` | plays from the exported files the same as from the ROM (`tests/test.py spells`); condition read from `0x080A6A30`, `0x080E2398`; the order was not compared in mGBA |
| 23, 116, 136, 159, 183, 315 Ultima, Omega (6 abilities) | `spells/ultima.py`; `Frame.windows` scroll, `Frame.bright` | captures of 23, 183, 315: tiles same; objects, palettes, layers, blend same on all 272 frames; window pixels differ by the target unit, not drawn |
| 15, 37, 97 Break, Expert Guard | `spells/shatter.py`, `spells/guard.py` | 15 and 37: tiles and every frame same; 97 not captured (same code) |
| `clip` 29, 33, 34 of scenes (no animation id) | `spells/scene.py` | the exported files play them as the ROM; compared in events 65, 93 (particles; map of 33, 34); opcode wired them (`work/opcode` b55769b) and found no difference |
| 152, 182 Oblivion, Addle | `spells/oblivion.py` | tiles and every frame same (77) |
| 124..126 breaths (3 abilities) | `spells/breath.py` | tiles and all 56 frames same, the caster's pose patched (`PATCHES`); facing 1 only |
| 74, 90, 111, 132, 135, 216, 224, 250, 254..256, 258, 259, 270, 286, 293, 298, 302, 304, 336 (20 animations) | `spells/timed.py` | capture + compare of all 20: tiles and every frame same (132: the game shows one frame twice) |
| 231..233 Fireshot, Boltshot, Iceshot | `spells/shot.py` | capture + compare of all three: tiles and every frame same from the spell's first; the frames before it (the pose, its song) are from the code, not compared |
| 297 Devil Gaze | `spells/devilgaze.py` | capture + compare: tiles and every frame same |
| 251 Elixir | `spells/elixir.py` | capture + compare: tiles and every frame same |
| 260 Cureall | `spells/cureall.py` | capture + compare: tiles and every frame same |
| 65 Toad | `spells/toad.py` | capture + compare: tiles and every frame same; the sprite change not drawn |

| 35, 42 Slow, Haste | `spells/speed.py`; `Frame.affine`, `spell.bg_affine`, `affine_screen` | capture + compare of both: tiles and all 82 frames same, BG2 matrix, byte map and tiles included; `compare.png` of 42 looked at |
| 283 Matra Magic | `spells/matra.py` | capture + compare: tiles and all 83 frames same (objects, BG3 window, scroll, blend, palettes); `compare.png` looked at |
| 273, 278 Twister, Sandstorm | `spells/twister.py` | capture + compare of both: tiles and every frame same; the sway compared as the first line's hofs, the other lines by eye in `compare.png` of 273. One target |
| 14, 334, 338 Judge, Judge Sword | `spells/judge.py` | capture + compare of all three: tiles and all 159 frames same |

Judge's offsets between its parts (BG2 to BG3, flash, bursts) are task steps
read off the captures, not numbers of the ROM.

Only 186 was captured: the routine does not read the id. Not drawn: the
target's pose, the hit effect and (for some units) a palette script at
`0x0894BDF8`; the song is not compared.

## No decomp C

Routines these animations rest on that have no file in `vendor/fftadecomp/src`
(checked by file name).

| Address | What it does | Read instead | Verified |
|---|---|---|---|
| `0x080D791C` | loads one 12-byte loader entry (tiles, palettes, map) | ROM data and assembly (earlier rounds) | every capture's tiles |
| `0x080E03F8` | starts the loader task for n entries of a sequence | its callers' C; not read itself | captures' tiles |
| `0x080E2398` | casting effect: loads, then the child of its kind (`clip 47`, effect id `0x159`) | assembly | `casting_compare.py` |
| `0x080E13A8` | casting child of kinds 7, 9, 11, 13, 17 (not ported; `clip 47` does not use it) | not read | - |
| `0x080F4DFC` | Saint Cross group (not ported) | not read | - |
| `0x080F8E3C` | sword skills (not ported) | not read | - |
| `0x080F21E8` | summon Ifrit (not ported) | not read | - |
| `0x080D4A28` | helper of `0x080D49FC` (BG2 at a place) | assembly; its effect from the captures | windows/map compares |
| `0x081023E8` | task of 210, 212, 214 (not ported) | not read | - |
| `0x080FEBDC` | task of Steal 168, 263: throws an object between the two units (not ported) | assembly | read only |

Every routine ported this round (`0x08105930`, `0x08105684`, `0x0810578C`,
`0x080D8E00`, `0x080D4224` and `0x08147830` for palette operation 7; Subdue: `0x080F4614`, `0x080A8858`;
status shots: `0x0810533C`; Mog shields: `0x080FB35C`; Dispel: `0x080E4CF4`, `0x080E4B40`; Sensor: `0x080F38C4`, `0x080F378C`) has C.
Read as assembly for the tile loader: `0x080D758C`, `0x080D7674`, `0x080D7080`,
`0x080D6F64` (no C read; checked by the captures' tiles).
The pose (`0x080DDF68`, `0x080DDA94`, `0x0809836C`, `0x080F378C`) has C.

Wrong C (differs from the game): none found.

79, 82, 109, 172, 176, 261, 280, 285 (`0x080F33A4`, `0x080F3B00`,
`0x080F8C38`, `0x080FF76C`, `0x080FFCC0`, `0x08107130`, `0x0810A55C`,
`0x0810B0DC`) and the missing-animation path (`0x080975DC`, `0x08021618`) have
C. Their `0x080DCFE4` (target's reaction) and 109's `0x080DF9E4` are not
drawn.

The seven `plain.py` routines and the pose (`0x080DDC18`, `0x080DDA94`), the
particle table (`0x080D6098`, `0x080D4DEC`) have C. Object flag `0x20` is
applied in `0x0801093C` (C not read; the captures of 180 and 230 give the
mirroring).

## Not drawn, or left out

- Routines that wait on the attacker's pose use `Spell.pose` (the captured
  battle's caster, sprite set 31, no weapon); another unit's or a weapon's pose
  has other timing.
- Steal ids 168 and 263: six particle objects and a child task `0x080FEBDC`
  (no C in vendor; disassemble) with both units' positions.
- Unit movement, poses, flashes, hit effects; sound is not compared.

## To wire at merge: `clip 47` (opcode's files)

`clip 47` = `Casting(rom)` (effect 0x503) on the actor, then `Stop` (animation
38), `ffta/gfx/spells/casting.py`:

    cast = Casting(rom, x=unit_x, y=unit_y, palette=map_palette,
                   caster=(sprite_set, facing))     # or ready=<frame of the
    cast.frames()                                   # pose's first event>

- (x, y) is the unit's place on the screen (event 227: 137, 120).
- Frame 0 is the first of the caster's casting pose: the caller starts
  animation 0x3C + facing on the actor, and holds it `Casting.HOLD` (60) frames
  at frame `cast.ready`. In the game some frames of loading go before (nothing
  shown; not counted).
- `Stop` follows when the frames end. The time between the two in the game is
  its loader's (about 20 frames); not ported.
- Another caster than the captured one is not in the exported data: give
  `ready` from the scene's own pictures there.

## In progress / next

Nothing half done. 187 animations are playable; about 150 with a named ability are
not (`PLAYABLE` against `assets.abilities_by_animation`). What stops them:

- Summons 66..73 (`0x080F082C`): engine sprite objects, a card panel, affine
  zoom, per-line windows, one task per creature.
- Steal 168, 263: both units' places; task `0x080FEBDC` (no C).
- Jump, Life Render (121, 317): child `0x080F9B14` moves the attacker's sprite.
- Aim legs/arm/armor and others on `0x0800B2A4` engine sprite objects; Saint
  Cross group and sword skills have no C. Meteor (62) and Giga Flare, Explode
  (21, 312; `0x080E76A4`) rotate a background: `Frame.affine` draws it now.
- 154..158, 208..214 throw things between two units (`0x080FDB98`,
  `0x081023E8`); 88, 123 are mostly the target's sprite.
- 290 (`0x0810B978`): particles and songs are clear from its C (as
  `timed.py`'s 286, two bursts at pose events), but the capture hangs after the
  casting effect with the pose patched to 0x34 or 0x54, so nothing to compare.
- Next candidates: 21/312 (above); 105/131 Air Render, Mog Lance
  (`0x080F7720`, attacker's pose); 106/327 (`0x080F7B18`); 300/306
  (`0x0810E8FC`).
- Single routines not yet read: 84, 118, 140, 155, 169, 170/171, 177, 215,
  228, 229, 251, 252, 262, 264, 267, 279, 324, 335 and groups with their own
  child tasks.

Where the C of vendor differs from the game, read the recompiled C
(`E:\BGA\target\emit\*.c`, `L_080Exxxx_t:`; read only) or the assembly, do not
copy a number from mGBA.

`spells/breaks.py`: the arcs' 8 pixels are explained (world height -16). Their
swap of OAM order on the last frame is still copied from mGBA: objects are sorted
on insert by x + z, then priority (`0x080105C4`, `0x08011058`), nothing found
that reorders them.

Numbers: `numbers.Num` for what the ROM holds, `numbers.Own` for the player's
only (`player.tsv`); no new bare constant.  Palette operation 12: the next
command of another kind starts from the added colours (`0x080D4224`,
`0x081475A4`; compared on a patched animation 90).
