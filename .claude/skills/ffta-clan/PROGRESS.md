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

## stage.py hook (not done: the scene files belong to the opcode work)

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

## Unknown

- The list order `select_unit` walks is the order units were put on the map
  (seen with script `place`; the order of deployed units in a battle is not
  looked at). The patch above takes `actors` then `extras`, not that order.
- Where the flag `0x400` is cleared.
- What `0x2000` is (guest is a guess), and bit `0x0001`, set on a unit a script
  placed.
- Game binds 128.. to the battle units flagged `0x8000` in slot order
  (`08124CE8`); `stage.unit_job` takes the k-th unit of the whole encounter.
  Not checked whether a loaded scene differs.
- Events 109 and 110: encounter 279 has no deploy tiles, so `actor_to_spot 2 1`
  (109) places nobody; where the game takes the tile is not read.
- Other `camera_on nobody` left (11, 12: actor 20; 58, 67, 94: actor 22) are
  not about the clan.
- A new game's generic names are random (`080C9E00`): `new_game` leaves them
  empty.

## No decomp C

| address | what it does | what was read instead | how verified |
|---|---|---|---|
| `0x0812260C` | `select_unit` handler | disassembly | mGBA, `roster --boot`, 254/255; other ids read only |
| `0x0800977C` | New Game: clan, money, items | disassembly | mGBA: the clan in memory and in the save |

Vendor C read and agreeing with use: `080C9644`, `08123234`, `081255C8`,
`08125578`, `080C83CC`, `08124CE8`, `080CB65C`.
