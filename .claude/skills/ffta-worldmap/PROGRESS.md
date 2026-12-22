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
- The screen's piece lists, COLOR MODE palettes, day digits and their widths
  exported and written back (`pieces.tsv`, `palettes.tsv`, `digits.png`,
  `digits.tsv`); booted with each edited (every pixel as drawn).
- The walking screen drawn from the files (`worldview.py`): 8 mGBA frames and
  2 with edited files match in every pixel.
- The walk (`worldwalk.py`): a three-path walk (159 frames) and a clan chasing
  (51) equal in cursor, scroll, date and figures at every frame; pictures
  equal but 6 of 158, each a frame or two where a path ends.
- The editor: a button on the World map page opens `ui/worldmapview.py`
  (click walks, right click puts a clan, wheel scrolls, a new game's three
  places or every place on made-up spots; right click can also drop a new
  place, read from `world/motion.tsv`: effect 1 of `0803701C`, not compared
  with mGBA, its sound 222 at frame 28 not played); test `world_map` in `ui-records`,
  off screen only, `.exe` not rebuilt. A frame takes about 60 ms to draw, so
  a walk skips frames; standing figures do not animate.

**The merge must raise `EXPORT` in `ffta/workspace.py`**: `world/` has new
files.

## What the drawer reads (all from a workspace)

| what | file |
|---|---|
| background, island, slot patches, tile sheets | `screens/worldmap/`, `screens/index.json` |
| which tiles a sprite set loads, and its tile base | `screens/banks/worldmap/*/bank.json` (read only) |
| where pieces sit | `world/pieces.tsv` |
| animation steps | `world/anims.tsv` |
| slots, links, path points | `world/slots.tsv`, `paths.tsv` |
| location kind (icon picture) | `world/locations.tsv` |
| colours | `world/palettes.tsv` |
| names, month names, day digits | `world/banners/`, `months/`, `digits.png`, `digits.tsv` |
| funds and date panels | `world/hud.tsv` |
| drop of a new place | `world/motion.tsv` |

## Unknown or not done

- The menus (town menu, Party / Area List / System) and their windows: not
  traced, not exported.
- Walk: clans spawning (`080CF7F4`), area turf, missions, dispatches and what
  happens on arrival are not ported; a journey ends at its goal or at a clan.
  Clan behaviours 2..5 are ported from the code, not watched (random ones use
  the drawer's own numbers).
- The frames between confirming a destination and the first step (the camera
  glides to the party) are not ported.
- Marker icons: `0803701C(1)` (called from `08035174`) picks by map entry:
  bit 1 of its flags set, the picture +16 over the walking one (+0 if its
  count is 0), else +8; effects 2 (shake), 3 (cycles the three every 8 frames)
  and 5 (blink) are not ported, nor who sets them.  `08044158` only chooses
  the mission marker that appears or leaves (needs the mission list).  Engage!
  and dust are not drawn.
- A name's piece layout changed in `pieces.tsv` moves where its picture is cut.
- Most of the 60 states of `func_0803197C`.

## Next steps

1. Who sets the icon effects and the other icon pictures.
2. The foot menu, then the other menus' windows.
3. The rest of the day step (`080D2E60`: spawn, mission list) and arrival.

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
| `0803701C` | which icon animation: walking passes 0 | disassembly | icons in mGBA |
| `08037428` | cursor at the followed figure while walking | disassembly | every frame of a walk |
| `08044E44`, `080450DC`, `0804516C` | clan steps, neighbours | disassembly | behaviour 1 frame by frame |
| `0804BDB0`, `0804BDC4`, `08141860` | path direction, ArcTan2 | disassembly | facing frame by frame |
| `0801360C`, `08035CAC` | day digits drawn | disassembly, fftadecomp | pixels |
