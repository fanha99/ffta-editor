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
- Icon effects (drop, shake, cycle, blink) drawn (`worldview.World.effect`),
  equal to mGBA in every pixel of 40..60 frames each (`fx_*` cases of
  `worldmap_compare.py`); the map another screen shows (`icons='view'`) picks
  other pictures, not compared.  No writer of effect 3 found.
- Foot menu, System menu and Area List (`worldmenu.py`): items and titles
  exported and written back (`menus.tsv`, `titles.tsv`, `titles/`); mGBA:
  every pixel of five states.  In the editor window Space opens the menu.
- A place's Info window (facilities, card keeper flag, Treasure Hunt), drawn
  and `words.tsv` written back; mGBA: every pixel of five states.  Key I in the
  editor window.
- Arrival: a town's menu (also A on it), every pixel in mGBA (two cases).
- The Law window (L): seven days, scrolling, the recommended law of the picked
  day; `lawmaps.tsv` written back; mGBA: every pixel of five states.  Set 0 in
  the editor window.
- No numbers of the game in the drawer's Python: `rules.tsv` (written back,
  table and booted checks in game-data.md) and `screen.tsv` (drawer only, why
  is in game-data.md).  Drawer gaps: panel tiles overwritten by a long list's
  text, panel cells cleared by an opening window, scroll arrows.
- Missions on offer (`worldmission.py`, from `stats/missions.tsv` and
  `battles/entries.tsv`): equal to mGBA's list, in order, in six saves; the
  story mission of a place is named on arrival (not watched).
- Missions held at a place, in its Info window and town menu
  (`worldmission.at_place`, `state['held']`, 080D1218): mGBA every pixel but
  the scroll arrow.  The turf battle of an attacked area is not listed; the
  editor window passes no held missions.
- The list's days, dispatch counts and the fifth clan leaving
  (`worldmission.expire`, `dispatches`; 080CF51C, 080D1C94, 080CF690): mGBA,
  one day, 9 entries equal.  `state['days']`, `['dispatch']`, `['returned']`;
  nothing sets `dispatch` but a caller (accepting is not ported).
- The pub's list (`worldmission.pub_board`, 080D0590): mGBA, two held lists,
  order and statuses equal.  The pub screen is not drawn.
- Taking a mission, a dispatch's score, report and reward, a mission's end
  (`missionflow.py`; 080D0B48, 080CF310, 080D1E70, 080CF118, 08047870): mGBA
  as in game-data.md.  Not ported: type 1's map marker, freeing an area,
  mission 0x17F, reward cards, the modifier at `0201F4F9`; reward pools are
  rolled at the report, the game rolls them when the mission is listed.
- Daily step: clan spawn (`080CF7F4`) and area turf (`080CFAD4`) in
  `worldwalk.py` from `clan_chance.tsv`, `clan_rules.tsv`, `clans.tsv`,
  `locations.tsv`; ported from the decompiled C, run in Python, not compared
  with mGBA.  The editor window's story step is 0, so no clan appears there.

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
| menus | `world/menus.tsv`, `titles.tsv`, `titles/`, `names/ui.tsv`, `units.tsv`, `font/`, sheet `obj_small` |
| drop of a new place | `world/motion.tsv` |
| HELP boxes (SELECT) | `world/place_help.tsv`, `message_banks.tsv`, `rules.tsv`, `dialogue.txt`, `laws/`, `engine/` |

## Unknown or not done

- Windows not drawn: the marks clan law cards give on the Law window,
  System's Save/Load/Options/Back, confirm boxes and messages.
- Which calendar set a game is on (save `0x1F6A`) is not set by the drawer's
  state (`menu['set']`).
- The Area List past 6 places (scroll arrows) is not drawn or compared.
- The hand's script (timing measured); the sounds of the menus.
- Missions: the 64-entry list's evictions (`080CEF78`) and the pub screen are not ported.  `080D17C4`'s first branch
  (when `0800A5D4` says so) is not read.  Clan behaviours 2..5 are ported from
  the code, not watched; nor is the fifth clan leaving.
- The frames between confirming a destination and the first step (the camera
  glides to the party) are not ported.
- Engage! and dust are not drawn.
- A name's piece layout changed in `pieces.tsv` moves where its picture is cut.
- Most of the 60 states of `func_0803197C`.

## Next steps

1. The pub screen; the clan law cards' marks on the Law window.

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
| `0803701C` | icon animation and effects | disassembly | effects frame by frame |
| `080376AC` | next place to announce | disassembly | not |
| `08037428` | cursor at the followed figure while walking | disassembly | every frame of a walk |
| `08044E44`, `080450DC`, `0804516C` | clan steps, neighbours | disassembly | behaviour 1 frame by frame |
| `0804BDB0`, `0804BDC4`, `08141860` | path direction, ArcTan2 | disassembly | facing frame by frame |
| `0801360C`, `08035CAC` | day digits drawn | disassembly, fftadecomp | pixels |
