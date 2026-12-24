# The player's clan: what is left

What is done and how it works: `docs/formats/save.md` ("The clan"),
`docs/formats/scripts.md` (`select_unit`, `bind_selected`),
`docs/formats/game-data.md` (recruitment, clan levels). Routines without decomp
C: `docs/decomp-gaps.md`.

## Not ported

- A recruit's abilities and equipment (immediates in the recruit builder).
- The job-change routine: changing `job` in a save does not redo the commands
  (+0x35) or the equipment's bits.
- The Party menu's screen; `clan.panel` gives only its numbers.
- `savefile.py` does not check whether a job may wear an item (`080CB5A8`,
  `080CABA8`) or which jobs a unit has unlocked.
- In code, not in `clan/rules.tsv`: encounter 28, level 50, stats 999, skill
  level 99, AP 100, New Game's gil, items and clan levels.
- `savefile.train_clan` reads its flag from the ROM, not from `clan.numbers`.

## Unknown

- The order of the clan grid; the routines of the Equip and abilities lists.
- Event 109's `actor_to_spot 2 1`: encounter 279's deploy pointer is 0, so the
  game reads the tile from address 0 (`08124560`). A preview skips it; not
  looked at in mGBA.
- `camera_on nobody` left in events 11, 12 (actor 20) and 58, 67, 94 (actor 22)
  is not about the clan.
- Read, not booted: `select_unit` with other ids than 254, 255; a wandering
  clan's battle (no clan experience).
