# The player's clan in the preview

Facts: `docs/formats/save.md` "The clan", `docs/formats/scripts.md`
(`select_unit`, `bind_selected`).

## Done

- `ffta/scene/clan.py`: `new_game(data)` (encounter 28 from `units.tsv`, a
  workspace's edits included), `from_save(data, sav, slot)`, `from_ram`,
  `Clan.select` (`select_unit` 254/255), `Clan.flagged` (actor 255),
  `sprite(data, member)` (player palette).
- Write-back: `units/units.tsv` encounter 28 through the existing `units` build
  step; no new export, `EXPORT` unchanged. Booted: an edited job and an added
  member, with the encounter table moved.
- Tests: `python tests/test.py roster [--boot]`; `--boot` compares the save of
  a new game, the edited clan and eight `select_unit` cases with mGBA.

## stage.py hook (done on work/opcode, 2026-12-23)

In `ffta/scene/stage.py`:

1. `from ffta.scene import clan`; in `Stage.__init__`:
   `self.clan = clan.new_game(self.data)` (or a `clan=` argument, so that
   `clan.from_save` can be given), `self.picked, self.bound = {}, {}`.
2. `find(ident)`: first `if ident in self.bound: return self.bound[ident]`;
   then for `ident == 255` take `self.clan.flagged() or
   self.clan.by_special(2)` and look up its `.actor` (Marche is the default: a
   scene run alone has not run the `select_unit` of the one before it). A
   generic member has no `.actor`: it would need an actor of its own, with
   `member.job` and `clan.sprite`.
3. Replace `_op_select_unit = _op_restore`:

       def _op_select_unit(self, script, a):
           if a[0] >= 254:
               self.clan.select(a[0], [(u.id, u.side) for u in
                   [*self.actors.values(), *self.extras] if not u.ghost])
           else:
               self.picked[a[1]] = self.find(a[0])

       def _op_bind_selected(self, script, a):
           if self.picked.get(a[0]):
               self.bound[a[1]] = self.picked[a[0]]

   Without a `select_unit` run, 128.. already mean the encounter's units, so
   doing nothing is right. Clear `bound` and `picked` where `setmap` clears the
   actors only if the objects are replaced (the game keeps the selection).
4. `sprite_set`: for a generic clan member use `clan.sprite(self.data, m)`
   (`data.job` gives the enemy's colours).

In `ffta/scene/preview.py`: `CLAN = (2, 8, 9, 10)` (8, Montblanc, starts in the
clan).

Tried as a patch on `Stage` over all events: `bind_selected` 14 skipped -> 0,
`camera_on nobody` 13 -> 7; `actor_to_spot nobody` stays 1.

## Flags of unit +0x28 (done, 2026-12-23)

Facts: `save.md` "The clan". `Clan.unselect()` is `maptype 1` (booted).

## For stage.py (sent to the opcode worker)

- `place`'s last operand is the job (when over 1), not a height; an actor of
  128 and up that nothing bound is that temporary unit.
- Actor 128 + n of a loaded encounter is its n-th unit flagged `0x8000`
  (`stage.unit_job` takes the n-th of all units).
- `_op_maptype`: `if a[0] == 1: self.clan.unselect()`.
- `select_unit` walks the units in the order their map objects were made.

## Joining, dismissing, recruits (done, 2026-12-23)

- `Clan.join(special, job)` / `Clan.dismiss(member)`, `Clan.flag_of(unit)`.
- `stats.py`: `story_recruits.tsv` (job, booted), `named_recruits.tsv` (name,
  read back), in the `stats` folder (old workspaces lack them).
- Test: `python tests/test.py clan [--boot]`.
- For stage.py: on an accepted `recruit n`,
  `if self.clan.join(n, job): self.flags[self.clan.flag_of(n)] = 1`
  (job: `story_recruits.tsv`, unit n).
- Not ported: the recruit's abilities and equipment (immediates).

## Clan experience and level (done, 2026-12-23)

`clan.reward`, applied by `savefile.py set --done`, only with story flag 515.
Booted (`clan --boot`): five battles won, the clan's 18 bytes against the rule
(no level, level-up with its row, 99, clan at 99, flag clear), and a dispatch
(game-data.md, the result screen; only a wandering clan skips the clan part,
read). Mission gains (`missions.tsv` `exp_*`) and the level rows
(`clan_levels.tsv`) were already writable.

## The whole record (done, 2026-12-23)

`save.md` "The clan". `Member.record`, `clan.tables(data)` (jobs, items,
grants.tsv, learn.tsv), `mastered`, `usable`, `mastered_by_job`, `equip`;
`savefile.py set --unit/--ability --rom`. `jobs.tsv` gained `redirect` and
`innate_ability`.

- Not enforced by `savefile.py`: whether a job may wear an item (`080CB5A8`,
  `080CABA8`), which jobs a unit has unlocked.
- Changing `job` in a save does not redo the commands (+0x35) or the equipment's
  bits: the game's job-change routine is not ported.
- Ability mastering from a mission's AP is booted (dispatch).

## Party menu (data only, 2026-12-23)

`save.md`; `clan.panel(record, tables, job)`. Drawing the screen is not ported.
Not looked at: the clan grid's order, the Equip and abilities lists' routines.

## Numbers in files (done, 2026-12-23)

- `clan/rules.tsv` (`ffta/gamedata/clanrules.py`); `clan.numbers(data)` reads it,
  `Tables.numbers` and `Clan.numbers` carry it. Test: `roster --boot`.
- Left in code: encounter 28, level 50, stats 999, skill level 99, AP 100, the
  unit ids beside the in-clan flags. New Game's gil, items and clan levels are
  not exported (no Python uses them).
- `savefile.train_clan` reads its flag from the ROM it already reads; switch it
  to `clan.numbers` with the rest of that reader.

## Unknown

- Event 109's `actor_to_spot 2 1`: encounter 279's deploy pointer is 0, so the
  game reads the tile from address 0 (BIOS, no real tile; `08124560`). Skipping
  it is what a preview can do; not looked at in mGBA.
- Other `camera_on nobody` left (11, 12: actor 20; 58, 67, 94: actor 22) are
  not about the clan.
- (none about New Game: it seeds the generator with 1, so `new_game` gives the
  game's own names and numbers; booted.)

## No decomp C

| address | what it does | what was read instead | how verified |
|---|---|---|---|
| `0x0812260C` | `select_unit` handler | disassembly | mGBA, `roster --boot`, 254/255; other ids read only |
| `0x0800977C` | New Game: clan, money, items | disassembly | mGBA: the clan in memory and in the save |
| `081242A0` | `place` | disassembly | read |
| `08124560` (C exists, the null deploy list is not in it) | `actor_to_spot` | disassembly | read |
| `080D241C` | recruit builder | disassembly | mGBA, `clan --boot` (a story recruit) |
| `080D17C4` (C exists) and `0803B5C4`: result kinds | +0xA9 writers | disassembly | read; kind 0 booted |
| `08049500`, `08046200`, `08046A4C` | clan experience after a mission | disassembly (`08046854` has C and agrees) | mGBA, `clan --boot` (battles) |

Vendor C read and agreeing with use: `08002838`, `08075620`, `0800977C`,
`080C9F88`, `080CA268`, `080CCF44`,
`080CD1FC`, `080CAF78`, `080CAB24`, `080C92F0`, `080C9B8C`, `080C9644`, `08123234`, `081255C8`,
`08125578`, `080C83CC`, `08124CE8`, `080CB65C`.
