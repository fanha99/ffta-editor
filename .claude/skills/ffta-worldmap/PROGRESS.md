# World map: progress

## Done

- Tables read and written: places, paths, facilities, towns, clans, treasure,
  cards (`worldmap.py`); now also sprite animations, panel tiles, the drop of a
  new place (`anims.tsv`, `hud.tsv`, `motion.tsv`).
- Place and month names exported as pictures and written back (`worldpics.py`).
- Engage! and dust tiles added to the screen sheets; bank `place_burst` (was
  `engage_break`) now draws from the tiles the game loads.
- Placement, walking, day step, clan behaviour, arrival: documented.
- Seen in mGBA: one path point a frame, one day a path, banners equal the
  block, a clan hidden then shown, still on an odd day, moved on an even one.

## What a drawer would read (all from a workspace)

| what | file |
|---|---|
| background, island, slot patches | `screens/worldmap/` |
| sprite pieces and tiles | `screens/banks/worldmap/` (read only), tiles edited through the screen sheets |
| animation steps | `world/anims.tsv` |
| slots, links, path points | `world/slots.tsv`, `paths.tsv` |
| location kind (icon picture) | `world/locations.tsv` |
| names, month names | `world/banners/`, `world/months/` |
| funds and date panels | `world/hud.tsv` |
| new-place drop | `world/motion.tsv` |

Layout and speed constants are code, not data: see `game-data.md`; icons at
(slot x*8, slot y*8 - scroll + 17), figures at (x + 8, y - scroll + 11), banner
at (slot x*8 - (w*4 + 12), clamped, slot y*8 + 10 - scroll), w in tiles.

## Unknown or not done

- Not booted: an edited name, month, animation or panel.
- `banks/` is read only: piece lists (where the parts of a sprite go) cannot be
  edited; animation steps can.
- The day digits are font glyphs; the menu at the foot and its windows are not
  traced; the screen's palettes are not written back.
- Most of the 60 states of `func_0803197C` (menus, dispatch, cards screen).
- Appear and leave animations of a marker (`func_08044158`); the collision
  rules and behaviours 2..5 were not watched.
- Whether a mission's marker (`func_080D0B48`) behaves as a clan's in every way.

## Next steps

1. Boot an edited name and month (screenshot on mGBA).
2. A world map view in the editor drawn from the files above.
3. Port walking and the day step from the routines in `code-map.md`.

## No decomp C

| address | what it does | what was read instead | how verified |
|---|---|---|---|
| `0803197C` | world map state machine | disassembly (parts) | walks in mGBA |
| `08044E44` | a clan's next step | disassembly | behaviour 1 and the odd day in mGBA |
| `080CF9F0` (tail of `080CF7F4`) | end of the clan spawn, days left | disassembly | spawned record in mGBA |
| `08035D00` | month picture and day | disassembly | export pictures read as the month block |
| `080447B4` | walking task and day | fftadecomp Parked | walks in mGBA; collisions not |
| `0804BB5C`, `0804BBC0` | route choice | fftadecomp Parked | not on its own |
| `0804C044` | draws the sprite entries | fftadecomp Parked | banners and figures in mGBA |
