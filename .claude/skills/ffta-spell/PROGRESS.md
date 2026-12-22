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

Only 186 was captured: the routine does not read the id. Not drawn: the
target's pose, the hit effect and (for some units) a palette script at
`0x0894BDF8`; the song is not compared.

## Not drawn, or left out

- Steal ids 168 and 263: six particle objects and a child task `0x080FEBDC`
  (no C in vendor; disassemble) with both units' positions.
- Unit movement, poses, flashes, hit effects; sound is not compared.

## In progress / next

Nothing half done. New rule: where the C of vendor differs from the game, read
the recompiled C (`E:\BGA\target\emit\*.c`, `L_080Exxxx_t:`; read only) or the
assembly, do not copy a number from mGBA.

Next by number of abilities: Morpher morphs 199..207 (9, `0x08100E58` to
`0x080E3788`: tables indexed animation + 57 & 0xFF; loader `0x080D7A70`, a BG2
model through `0x080D4B64` sliding 32 px in 120 frames, blend `0x0894DE6C`,
script `0x0894CF34`; unit facing 0 and 3 one set of tables, others a second);
summons 66..73 (8, `0x080F082C`, large); Gadgeteer 239..246 (8, `0x08105930`,
child tasks `0x08105684`, `0x0810578C`); Ultima (6, `0x08115D74`).

`spells/breaks.py`: the arcs' 8 pixels are explained (world height -16). Their
swap of OAM order on the last frame is still copied from mGBA: objects are sorted
on insert by x + z, then priority (`0x080105C4`, `0x08011058`), nothing found
that reorders them.
