# Spell animations, branch work/spell

Skill: `.claude/skills/ffta-spell/SKILL.md`.

## To do at merge

- Raise `EXPORT` in `ffta/workspace.py` once, so older workspaces record the new
  animations' data (not done on this branch).
- `ffta.exe` not rebuilt.

## Done

| Animations | File | Verified |
|---|---|---|
| 160..167 Steal (8 abilities) | `spells/steal.py` | capture + compare of 160, 165, 166, 167: tiles and every frame same; `compare.png` looked at |
| 186..198 Beastmaster skills (13 abilities) | `spells/beastmaster.py`, `Sparks` in `spell.py` | `fire_capture.py 186` + `fire_compare.py 186`: tiles and all 34 frames same; `compare.png` looked at; `tests/test.py spells` |

Only 186 was captured: the routine does not read the id. Not drawn: the
target's pose, the hit effect and (for some units) a palette script at
`0x0894BDF8`; the song is not compared.

## In progress / next
