# World map: what is left

What is done, and what was compared with mGBA: `docs/formats/game-data.md`
("World map", "The screen at run time") and `docs/formats/graphics.md` ("World
map screen", "World map menus"). Routines without decomp C:
`docs/decomp-gaps.md`.

## What the drawer reads

| what | file |
|---|---|
| background, island, slot patches, tile sheets | `screens/worldmap/`, `screens/index.json` |
| which tiles a sprite set loads, and its tile base | `screens/banks/worldmap/*/bank.json` (read only) |
| where pieces sit; animation steps | `world/pieces.tsv`, `anims.tsv` |
| slots, links, path points; location kind | `world/slots.tsv`, `paths.tsv`, `locations.tsv` |
| colours | `world/palettes.tsv` |
| names, month names, day digits | `world/banners/`, `months/`, `digits.png`, `digits.tsv` |
| funds and date panels | `world/hud.tsv` |
| menus | `world/menus.tsv`, `titles.tsv`, `titles/`, `names/ui.tsv`, `units.tsv`, `font/`, sheet `obj_small` |
| drop of a new place | `world/motion.tsv` |
| HELP boxes (SELECT) | `world/place_help.tsv`, `message_banks.tsv`, `rules.tsv`, `dialogue.txt`, `laws/`, `engine/` |
| numbers | `world/rules.tsv` (written back), `screen.tsv` (drawer only) |
| law card stock, reward cards (`cards.py`) | `laws/law_stock.tsv`, `law_table.tsv`, `law_sets.tsv`; `world/reward_pools.tsv` |

## Not ported or not drawn

- The pub (`worldpub.py`) is drawn; not: member preview, EQUIP window and
  mission items brought, cancelling a mission.
- The card keeper's screen. Stock, market, prices and exchange are computed
  (`cards.py`), nothing is drawn. Read so far: room = event 165 (map 64,
  units 2 and 55, camera 120 208), leaving = event 167; mode `08050F1C`, top
  menu `080510B0`, stock list `08051DB4` (msg 0x6E/0x6F, window 15 x 17 at 2,2;
  A `080524C0`; 254 `08052870`, 255 back), trade `08052870` (states 0 msg 0x70,
  20..22, 101 msg 0x71, 0x72 done, 0x74 no; mark `080530A0`, price `080CC218`),
  helpers `080531F0`..`08053C74`; the decomp has C for all but `080530A0`.
  The other towns' interiors: events 163 shop, 164 prison, 166 monster bank.
- The marks clan law cards give on the Law window; System's Save, Load, Options
  and Back; confirm boxes and messages.
- The Area List past 6 places (scroll arrows); Engage! and dust.
- The camera's glide to the party between confirming a destination and the first
  step.
- Missions: turf battles (`080D1218`'s insert, `080D2FD8`), a marker's end
  after its battle (`080D0F74`), the modifier at `0201F4F9`, the report's
  random item (`080D2114`). The walk rolls rewards at the listing with its own
  dice (`state['rolled']`), not the game's seed, and does not keep the marker
  and mission item records of `state['save']` in step.
- The editor window: which calendar set a game is on (save `0x1F6A`) is not set
  (set 0), no held missions are passed, the story step is 0 so no clan spawns.
  A frame takes about 60 ms, so a walk skips frames.

## Unknown

- From the code only, not watched: clan behaviours 2..5, spawning, turf, the
  fifth clan leaving, a story mission starting on arrival.
- What leads to the random item and card at `08047B4C`; the use of the
  `rand % 310` a listed mission keeps.
- `080D17C4`'s first branch (when `0800A5D4` says so).
- The hand's script (timing measured); the sounds of the menus; what sets icon
  effect 3.
- Most of the 60 states of `func_0803197C`.
- A name's piece layout changed in `pieces.tsv` moves where its picture is cut.
