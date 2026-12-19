# Making a map and a mission

Recipes and traps. Formats are in [formats](formats.md), command options in the
[README](../README.md).

## The usual order

1. **Map.** Start from a shipped one (`mapdata.py export`) or from pictures
   (`picmap.py`). Either gives a directory, imported as map id 163 onwards.
2. **Mission.** A `newbattle.py` spec: `encounter.template` for everything not
   given, `map` for the new slot, `deploy` tiles, `units`.
3. **One build.** `campaign.py` with `maps` and `new_battles`; it refuses two
   steps changing the same byte.
4. **Boot it.** Reading the bytes back does not prove the game accepts them.

## Maps

| To get | Do |
|---|---|
| height a unit stands at, jumps | `terrain.tsv`, one `height/flags` per tile |
| a hole nobody enters | height 0 |
| water, no standing, out of play | set the flag bits ([terrain grid](formats/maps.md#terrain-grid)); `picmap.py` writes all flags 0 |
| a thing that hides units | `picmap.py --prop THING.png X Y H`: a picture alone hides nothing |
| a raised tile with sides | paint the sides into the ground picture; to hide the unit behind, make it a `--prop` too |
| draw on the grid | tile (x, y) at height h is a 32x16 diamond centred on pixel `(256 + 16*(x-y), 244 + 8*(x+y) - 8*(h-2))` |

Limits: tile base + tiles <= 1024; `picmap.py` 1023 different tiles and 8
palettes of 15 colours. Sky gradient comes from the template map.
Details: [new map slot](formats/writing.md#a-new-map-slot-with-its-own-data).

## Units and deployment

- `deploy_limit` cannot exceed the number of `deploy` tiles. A template may
  have few: give the tiles you need.
- Script actors still on the map at the deploy screen (`event 3`) count as
  units sent in.
- To force a story character into a battle, the intro script puts it on the map
  before `event 3`: `place 2 x/y 0 0/2 0`. It can still be taken off again
  (B on the deploy screen) unless `set_unit_bit 2 47 1` follows. Both seen with
  Marche only.

## Scripts and encounters

- A script names its actors by id. Give an entry an encounter without one of
  them and the game can hang; `actors.py` warns (`campaign.py` runs it).
- A unit's `id` makes it that special unit, look included. Some ids draw
  nothing, and 20 won the battle at its start; 13 and 40 work.
- A scene's special unit must be built before it is placed: use `place`;
  `place5` hung for one that `load_units` had not built.
- Ending conditions other than "defeat all": the mission's `survive`,
  `defeat` and `protect` ([other endings](formats/battles.md#other-endings)).
  Winning by reaching a tile would need new code. The encounter's
  objective byte only changes the text, banner and built-in win test.

## Boot testing a battle

- Start from a save written for the test (`savefile.py`); raise HP and defences
  so that waiting is safe.
- The deploy screen takes START only while the unit list is open, not while a
  unit is being positioned.
- Dump frames at several points and look at them; keep a control run on the
  original ROM (`tests/newbattle_test.py --boot` is the pattern).
