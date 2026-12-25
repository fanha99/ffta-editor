# Graphics

[All formats](../formats.md)

## Character portraits

`ffta/gfx/portraits.py` writes `assets/portraits/`. 103 portraits, 8bpp.

### Layout

| What | Where |
|---|---|
| portrait archive | `0x083E105C`, offset archive, 103 entries |
| entry | bare `func_0800543C` stream, 8bpp tiles |
| frame archive | `0x08417F88`, offset archive, 103 entries (`func_080CB968`) |
| frame | `u16 count`, then `count` x 6 bytes of OAM attributes |
| palette archives | `0x083D5A1C`, `0x083D965C`, `0x083DD360`, 165 'A7' entries each |

### A portrait is a group of sprites

It is not one rectangle: the frame places each sprite (48x56 to 64x104 overall).

| field | bits | meaning |
|---|---|---|
| attr0 | 0-7 | Y, wrapping |
| attr0 | 13 | 1 = 8bpp (always set here) |
| attr0 | 14-15 | shape: 0 square, 1 wide, 2 tall |
| attr1 | 0-8 | X, wrapping |
| attr1 | 14-15 | size |
| attr2 | 0-9 | first tile, in 32-byte units |

Tiles are in 1D order, so an 8bpp tile advances attr2 by two. Portraits use
palette indices `0x61`..`0x8F`; index 0 is transparent. Portrait 91 also has 13
pixels of `0x90`, past its palette.

### Colour

A palette is an 'A7' entry and must be decoded with its codebook
(["Two archive containers"](compression.md#two-archive-containers)); 96 bytes
out, 48 entries loaded at palette index `0x60` (`movs r2, #0x60` at
`0x0812B324`), so pixel `v` is entry `v - 0x60` and entry 0 is never drawn.
The COLOR MODE option picks the archive (`func_080CB8D4`): 0, the default,
`0x083D5A1C`; 1 `0x083D965C`; 2 `0x083DD360`. Which portrait and palettes: special units `+0x0B..+0x0D`
([game data](game-data.md)), jobs `+0x0D..+0x0F`.

### Writing portraits

`RomBuilder.rebuild_portraits()` moves the pixel archive to free space and
repoints `0x080CB828`, `0x080CB864`, `0x080CB88C` and `0x080CB8D0`, so a portrait
may compress larger than the original. Tile length and frame list stay. Booted
with the original wiped: dialogue box and battle status box
(`tests/portraits_test.py --boot`).

`ffta/gfx/portraits.py export ROM DIR` writes indexed PNGs and `import ROM DIR OUT`
puts edited ones back. With the exported palette the pixel value is the colour
number (0 transparent, 1..47; 48 is the `0x90` pixel) and nothing may be drawn outside the sprites of
the frame. Any other PNG of the same size gets [a palette of its own](#own-palettes).

## Unit battle sprites

248 sprite sets, 5,917 animated actions, 34,714 frames. The layout follows the
C# loader in `other/FFTA_AIO_2020`, checked against the ROM by `extract_all`.
Unit tiles are not compressed.

### The chain

| literal | points to | holds |
|---|---|---|
| `0x0802102C` | `0x08390E44` | 248 pointers, one per sprite set |
| `0x08021048` | `0x0869B89C` | 4bpp tile data |
| `0x08021050` | `0x08852E7C` | OAM frame lists |
| `0x080CBA80` | `0x08419D60` | unit palettes, 16 colours each |

For set `s`, action `a`, frame `f`:

    actions = u32[0x08390E44 + 4*s]      a table of 12-byte records
    anim    = u32[actions + 12*a]        0 where the action is unused
    count   = u16[anim]
    rec     = anim + 4 + 0x14*f          20 bytes a frame
    tiles   = 0x0869B89C + u32[rec + 0]
    oam     = 0x08852E7C + u32[rec + 4]

A set's action table runs to where the next set's begins. `oam` is the portrait
frame format, but 4bpp.

### Frame record

| Off | Field |
|---|---|
| +0x00, +0x04 | tile offset, OAM list offset |
| +0x08 u8 | duration |
| +0x09 u8 | command: 1 show, 2 offsets only, 3 / 4 toggle flip x / y, 6 blank, 8 event |
| +0x0A, +0x0B u8 | event value, setting |
| +0x0C, +0x0E u16 | two offsets copied to the animation (nudge) |
| +0x11, +0x12 u8 | flip x, flip y |

Read in `func_080210E4`. +0x10 and +0x13 are not. Blank and event frames (401
of them) have no tiles or OAM list.

### Standing poses

The body is layer 0 of an action. In the game's scenes a unit facing 0..3 is
drawn with action 0, 1, 1, 0, mirrored for 2 and 3 (read from OAM and VRAM on
mGBA), and goes through that action's frames. Script ops set the facing: `place`, `place5` (its
third operand), `walk_to`, `walk_by`, `facing`, `set_facing`.

### Who uses which set

| source | sprite | palette |
|---|---|---|
| jobs `0x08521A14`, 116 x `0x34` | u16 at +0x07; in water +0x09 | +0x0B, low nibble player, high enemy |
| special units `0x085273D8`, 2..0x5E x `0x0E` | u16 at +0x04; in water +0x06 | +0x08 |
| items `0x0851D180` (weapons) | u16 at +0x0E, sets 124..184 | +0x0D, not traced |
| frog status (`func_0809801C`) | 42; in water 230 | |

An action record is three frame lists: the picture and two layers over it,
looked up by the same animation (`0x08097704`; weapon sets through
`0x0809836C`). 60 sets use one: the weapons, and the card of set 103's
animation 5. A layer frame with both picture words `0xFFFFFFFF` shows nothing.
Exports and sheets list layer k of action a as action `a + 1000 k`.
A frame's own flips (record +0x11, +0x12) turn each object about the unit's
place, and `dx`, `dy` are added after (weapon sets use this; checked on the
sword of `clip` 29).

Sets 112, 117 and 186 are empty; 185 and 187 are weapon-like and nothing read
names them. A palette nibble of 0..2 indexes the palette table; higher means
the unit's own palette from `0x0841A560` (`0x080CBBC0`).

### Own palettes

`ffta/gfx/ownpal.py`. A sprite sheet, sprite picture or portrait PNG that does
not use the exported palette is reduced to 15 (a whole sheet, or all pictures of
a set together) or 47 colours (median cut; transparency from alpha or index 0,
else the top-left colour), and a new
palette is written to all three COLOR MODE tables, so every mode shows the same
colours. Outside a portrait's sprites, pixels are dropped with a warning.

| | where | limit |
|---|---|---|
| unit | 16-colour entry in `0x0841A560`, `0x0841BB40`, `0x0841B060`; special unit `+0x08` (number, OBJ bank), `+0x0A` | special units only: a set a job draws is refused, so is a set no special unit draws; entries 9..86; sets sharing tiles (122/123, 45/84, 86/106, 126/187) refused |
| portrait | the three 'A7' archives, rebuilt with entries past 165 (booted); special units `+0x0C/+0x0D`, jobs `+0x0E/+0x0F` | |

Own unit palettes load into OBJ bank 3 or 4, as shipped, so at most two
different new ones show correctly on one screen (the build warns past two).
Booted in a scene: two sprites, two portraits (`tests/ownpal_test.py --boot`).

### Writing unit sprites

`ffta/gfx/spritewrite.py <rom> export|import SET DIR`: one indexed PNG per picture,
pixels only; a tile shared with other frames changes for them too.

`clone SET DONOR DIR` fills an empty set with a copy of the donor's tiles, drawn
from the edited `export DONOR DIR`: every pose (30 pictures for the Goblin, 42
for the Archer), sizes and OAM lists as the donor's. Booted in a battle: an
unedited clone looks as its donor, a repainted one shows, attacked and fallen.

`build SET DONOR DIR` fills an empty set from `DIR/frames.tsv` (which `export`
writes): one row a frame with its command, duration, event value and setting,
nudge, flips, picture and the picture's top left from the unit's position. Frame
counts and picture sizes are free; the actions are the donor's. Each picture is
cut into OAM objects of 8x8 to 16x16, at most 24 tiles and 9 objects, and the
set's VRAM size becomes 16 or 24. Booted in a battle: a rebuilt Goblin looks as
the original, and one 8 pixels taller shows the added pixels. Longer actions are
not booted.

The engine's limits: a unit has `u16[0x08391224 + 2*set]` tiles of VRAM, and
`func_080210E4` does not load a frame of more than 24.

`new_set()` fills an empty set from four 16x32 pictures (front, back, and the
two bobbing), a donor's action table and frame records, one 16x32 OAM object.
The new action table ends in 12 bytes of `0xFF`, which is how `sprites.py` finds
its length. Booted: standing and walking in a scene, palette 0, and in a battle,
where a fallen unit still stands (attack, damage and fallen poses use the same
four pictures).

Empty sets: 112, 117, 186, and new ones 248..255, taken in order. 256 is the
limit because `0x08029904` keeps a set number in a byte. Three tables are per
set; writing a set moves them all to free space with 256 entries:

| Table | Literals | Entry |
|---|---|---|
| `0x08390E44` | `0x0802102C` | action table pointer |
| `0x08391224` | `0x08021060` | u16 VRAM tiles of the unit, 16 or 24 (`0x08021054`); without an entry the unit is not drawn |
| `0x08393F0C` | `0x08087BD4`, `0x08087C54`, `0x08087D8C` | u16, low byte = small picture in `0x083B5A5C` (`func_08087B30`) |

A new set takes its donor's two u16 values. Booted: set 248 in a battle looks as
its donor. The small picture has not been seen on screen.

Small pictures 0..51 are people; 52 and 53 are the "MISSION" and "In Jail"
signs. The monster sets (88..101) name a sign or a person, not themselves.

## Item icons

`ffta/gfx/icons.py <rom>` writes `assets/icons/`. 'A7' archive at `0x083C83FC`,
entry = item id, 16x16 4bpp as four 8x8 tiles (`func_080CB980`). Palette: high
nibble of `0x083C7FE8 + 2*id` picks one of three banks at `0x0841A100` (BG
palettes 13..15). 38 UI icons are at `0x083D3D64`, palette numbers at
`0x083D3D18`. Export only. **Boot-tested** (icons 288, 303, 304, 323). Ids past
501 have no name.

## World map, title, opening, menu and ending graphics

| Screen | Loading code |
|---|---|
| world map | `func_08038324`; palettes `func_080314C8`, table `0x08391960`, one set per COLOR MODE (we use mode 0) |
| menus | the `func_08137EC4` region, `func_08087xxx` (load and party screens) |
| title | `func_08135D6C`; palettes from table `0x083A8C54` (mode 0) |
| boot logo | `func_0813BEEC`; the map is written one entry to the right |
| opening | `0x0813F604`..`0x0813FCF0` |
| book | `func_08140310` |
| ending | `func_0812BD4C`: table `0x083A832C` of {offset, size, tilemap}, graphics archive `0x08A1BEDC` at tile 0x52, BG palette bank 8 = palette 25 of `func_080CBABC` |

Addresses in `ffta/gfx/screens_assets.py`, codecs in `ffta/gfx/screens_codec.py`.
`screens_export.py <rom>` writes `assets/screens/`;
`screens_import.py <rom> DIR OUT.gba` writes tile pixels back (not palettes);
with `--remap` also the tilemaps, so a picture can be drawn anew within its
block's tile count (title 512 8bpp, world map 640, shared by its four
pictures). Sheets have no tilemap. `research/screens_probe/` (Rust, needs gba-recomp) traces loaders.

The menu sheets are laid out as the game places their tiles: pieces in tile
order, each with its own palette bank (banks 7 and 9..15 of `0x0894EBDC`; objects
0 and 12 of `0x0894EDDC`), read from tilemaps and OAM of the load and party menus.
Judged by eye, as those screens do not show them: all of `menu/obj_a`, the
words after "Speed" in `menu/panel_b`, `menu/panel_c` from tile 10 and a few
single pieces. A menu PNG exported before this layout does not import.
`menu/obj_b` redrawn from captured OAM matches the screen; its oval is half of
the shadow under a unit (the game mirrors it and draws it translucent).

No table describes a sheet as a whole. Objects have piece lists in the ROM: u16
count, then count × OAM attributes 0, 1, 2 (size, offset, flip, tile, palette);
those at `0x08393E9E`..`0x08393EFE` cover `menu/obj_b` from tile `0x1C4` and
match its layout. Their palette field is 0. Backgrounds have palette and place
in each tilemap entry (e.g. `0x083C4510`); rectangle sizes are constants in code.

Piece lists are drawn by `080014C8` (size table `0x08149510`), which callers give
a position, flips and a palette offset. A compressed block carries its unpacked
size, but the loaders copy a constant number of halfwords (e.g. `08087300`).

Animated interface objects (read, not tested by an edit):

| what | layout |
|---|---|
| cell bank | u32 offsets (count = first / 4), each to a piece list |
| animation bank | u32 offsets, each to u16 count, then count × {u16 cell, u16 frames} |
| definitions `0x083A9058`, 0x1C bytes (`0813D518`) | +0 cell bank, +4 animation bank, +8 s16 x, y, +0x10 u16 lifetime (-1: until the animation ends), +0x12 u8 palette, draw mode, priority, flags, mode, s8 scroll layer, +0x18 u16 x, y |

Banks sit around `0x089A0000`. Where their tiles are loaded from is not traced.

**Boot-tested:** boot logo, title, world map, party screen; recolouring
`worldmap/island` and `title/picture`, both also redrawn with `--remap`. Not seen: ending, menu sheets one by one,
opening pictures, book pages. Whether any picture is missing is unknown.

Limits: `title/obj_logo_letters` is 0x2C00 bytes and cannot grow into the next
block. Raw blocks overlap at `0x089569F8`, `0x08960EC0`, `0x08964838`; import
refuses to edit a shared byte.

### World map words

Place names and month names are pictures, in `A7` blocks of 64-byte entries
(two tiles). `world/banners/NN.png` and `world/months/N.png`
(`ffta/gamedata/worldpics.py`), written back by `worldmap.py apply`; a changed
block is moved to free space. Booted after an edit (a name, a month:
every pixel as drawn from the edited files).

| what | where |
|---|---|
| place names | `0x083AB42C`, 225 entries; location n has `u8[0x08391DE4+n-1]+5` of them from `u16[0x08391E02+2(n-1)]/2` |
| their layout | piece list `u32[0x08391A48+4(w-5)]`, w = 5..9 tiles (40..72 x 16); OBJ palette row 0; OBJ tile 0x4C |
| month names | `0x083ACD68`, 6 entries a month from `u8[0x0839195A+m-1]/2`; piece list `0x083919B0` (48 x 16, palette row 4) |
| day number | two font glyphs (`func_08035CAC`), piece list `0x083919BE` |
| funds digits | tiles 0xA9..0xB2 of the panel tiles, blank 0xB3 (`func_08035BD4`) |

The sprites' animation scripts (u32 offsets, each u16 count and
(u16 picture, u16 frames)) are `world/anims.tsv`: location icons `0x08950F4C`,
feathers `0x089511A4`, buttons `0x089511F8`, figures `0x08951220` (party),
`0x089512E0` (red), `0x089513A0` (blue), Engage! `0x08951460`, dust
`0x08951550`.

### World map screen

At rest (walking screen), back to front; `ffta/gamedata/worldview.py` draws it
from a workspace's files, else the ROM's.

| what | where |
|---|---|
| parchment, island | BG0, BG1 (`screens/worldmap/`), both scrolled by the map scroll; island over parchment 13/8 |
| funds and date panels | BG3, windows of 10x3 at tile (0,17) and 11x2 at (19,18); `world/hud.tsv` + 132 / 149; char block 2 holds `frame_tiles` at tile 0, `banner_tiles` at 82 |
| funds | tiles 0xA9+digit (blank 0xB3), palette 13, 8 cells ending at tile (8,18) |
| month, day | OBJ at (156,145), (224,145); month tiles 94, day tiles 110 |
| day digits | font glyphs 0x118+d (`world/digits.png`); one digit: the leading "0" is cleared and the block moved up a line |
| cursor | `feathers` at (cursor x, cursor y - scroll) |
| places | `location_icons` animation kind+1 (+8 greyed, +16 red) at (slot x, slot y - scroll + 17) |
| figures | `walker_*` animation = facing (0 at rest) at (x + 8, y - scroll + 11), priority 2 at rest |
| name banner | tiles 76; x = slot x - (4w + 12), w = width - 5, kept on screen; y = slot y + 10 - scroll, at most 144 |
| L Law, R Info | `buttons` picture 0 at (4,24), (212,24), OBJ tiles +64, +70 |
| OAM order | cursor, month, day, banner, buttons, figures, places |
| colours | BG palettes as in ROM; OBJ one fade step short (value x 31 / 32): the fade copies only BG's last step (`func_08035174`) |

The piece lists of all sprites are `world/pieces.tsv`
(`x,y,WxH,tile[,pN][,h][,v][,priN]`; a longer list moves to free space), the
palettes of the three COLOR MODEs (table `0x08391960`) `world/palettes.tsv`,
the digit widths `world/digits.tsv`.  Booted with a name, month, digits, a
palette row and a longer piece list edited: every pixel as drawn from the
edited files.

### World map menus

The list windows: START opens the foot menu; its rows open the System menu and
the Area List.  `ffta/gamedata/worldmenu.py` draws the three from the same
files (mGBA: every pixel).

| what | where |
|---|---|
| foot menu items | u16[5] UI string ids at `0x081499AC`: Party, Clan (flag 0x303), Link (flag 0x559), Area List, System (`08043DF4`) |
| System items | u16[4] at `0x081499B6` (`08043ECC`) |
| Area List items | the placed locations in order, units strings 717+n (`0803D320`) |
| titles | table `0x0836D6E4` {u8 tiles, first, picture, 0} a number: 3 MENU, 10 LIST; picture = entry of the `A7` block `0x083D5070`, 6 tiles (`08018524`) |
| window | foot (11,3) 9 wide, System (11,3) 8, both 3+2n high; list (8,2) 14 wide, 3+2n up to 5 places, else 15 with 6 rows shown (tiles) |
| frame | frame-sheet tiles 5..10 (`08016344`), BG3, palette 12; the inside is tile 1 on BG2 blended 13/8 over what lies below (`08016560`) |
| a row | two tiles high: dot (tiles 11, 12, palette 13) and the text in the font's own levels, palette 11 picked, 12 not |
| hand | obj_small tiles 5, 6, 7 (20, 9, 6, 5 frames) at (window x - 1, row y + 5); measured, its script not found |

The Area List puts the cursor on the picked row's place (+6, +4), scrolls it
into lines 38..124 and blinks its icon.

A place's Info window (R, `0803BAE8`), at (4,2), 22 x 14 tiles, the inside in
palette 10: title 18; the name at x 24 of row 2 with the small icon (animation
25 + kind) at (38,48); a bar of tiles 0x51, 0x50 on row 4; the town's
facilities from row 5 (`0803CDAC`: strings `0x085668B0`
2..6, icons of set 2: pub 1, shop 0, prison 2, card keeper 4 (flag 0x5A8),
monster bank 3); "Treasure Hunt" (string 7, icon 5 in palette 14) when the
place's flags have 1 and 4.  The hand is obj_small tiles 0, 1 at (16 + 0..8,
row y + 4).  The missions held there are listed above
([game data](game-data.md#the-screen-at-run-time)).

Arriving at a town, or A on the party's town, opens the same window with
title 3 (MENU) and the inside in palette 12, both buttons gone (mGBA: every
pixel); a place without facilities opens nothing.

The Law window (L, `08039424`, `08038ECC`), at (2,2), 27 x 17 tiles: the head
(`0x08955EB8` two lines, `0x08955F24` at line 16), then seven days from today,
two lines each from line 2.  Map entries count from BG tile 0x56 (tiles:
`screens/worldmap/banner_tiles`, which starts at 0x52); lines of a map follow
one another.  A day's row kind is 2 when marked (today), +4 on the last row or
before an unmarked one, +8 before a marked one; the maps by kind are pointer
tables `0x08391D44` (the law, columns 0..14), `0x08391D6C` (the recommended
one, columns 12..26, on the picked row only), `0x08391DBC` (the edge above it).
The law's name is at x 8, the other at x 104, both +16 on a marked row, in
palettes 5 and 9.  The days are `laws/law_sets.tsv`, the names and the
recommended law `law_table.tsv`.  L stays, the panels of BG3 are gone.
mGBA: every pixel of five states.  Left and right move the hand to the
recommended column.  Clan law cards (which mark more days) are not drawn.

SELECT opens a HELP box (`0801174C`; `help_box` of `screen.tsv`): the notice
window of a scene with title 1 on its top edge, two lines a page, an arrow
while a page follows; A or B turn and close it.  By the Law window it shows
message `law_help` + law, or `law_recommend_help` + law in the right column,
below the hand (rows 0..3) or above; on the map, over the place under the
cursor, message `place_help.tsv`.  `message_banks.tsv` (`0x0836DA1C`) says
which text bank holds a message number.  mGBA: every pixel of six states.

`world/menus.tsv`, `words.tsv`, `lawmaps.tsv`, `titles.tsv` and `titles/NN.png` are written
back by `worldmap.py apply`.

### The pub

The room is event 162 (`screen.tsv` `pub_event`: map 63 and its units), drawn
by the scene player; the windows are ours (`ffta/gamedata/worldpub.py`), the
keeper's box `ffta/ui/worldpub.py`.  The town menu's Pub row opens it.

| What | Where |
|---|---|
| list windows by kind 1..7 (menu, rumours, missions, members, -, -, quit) | `0x08393890`, 16 bytes: x, y, width, rows (`world/pub_windows.tsv`) |
| top row of a list by its length (rumours to 8: length - 1; missions, quit to 6: length) | `0x08393910`, 8 bytes (`pub_heights.tsv`) |
| L and R arrows of a mission's pages | `0x083BE6B4`, 4 tiles (`screens/worldmap/menu_arrows`); `0802B8E8` copies `0x420` bytes from there |
| RANK, PAGE | BG tiles of `screens/worldmap/banner_tiles_alt` |
| icon of an item in a text | `08015DAC`: item to 375 its own; a mission item 394 + `item_icons` kind; gil 392 |

A window is its width + 2 columns; the menu's starts a column off the screen.
Picked line: BG palette 11; the others 12.  Numbers in texts are the glyphs
`0x118` on.

mGBA (`research/worldmap_pub_compare.py`): the confirm box, both answers, every
pixel.  Other states differ only in what moves (hand, orb, arrows, a torch of
the map, letters still appearing), and: the picked rumour title, whose
`@>(03)` `names/misc.tsv` reads as a space.

Quit Mission (`0805EFEC`, state from 0): the running missions in window 4 at a
time (`0805DA10(3, 4, 1)`); A or B as above, L/R turn the three pages.  A on a
page (`0805DAA8` option 1) asks message 3 of table 1 when `080D2E78`, flags
byte +0x41 bit 4, else sound `0x64` back to the list.  Those missions show
"Paid" (ui text 68) and the prompt "A CANCEL": `0805D91C` draws it at (40, 7),
two 32x8 OBJ tiles 303 and 307, palette 0, from the `ffta-codec` block
`0x083AF504` (512 bytes to tile 296, `screens/worldmap/pub_prompt`).  Yes: the
mission is quit (`game-data.md`), message 81.  A then rebuilds the list:
message 68 and the list, or message 69 and the menu; the cursor is back on the
Quit row.  No funds box is up after quitting.

Member list (`080611F0`, window 4, title MEMBERS, no funds box): the clan's
records last to first, without specials 2 and 8, flags `u16` +0x28 bits
`0x1C`, those away, and for a mission with `need_job` other jobs.  Beside it,
for the member the hand is on: a 6x7 window at cell (20, 8) (frame tiles
13..20, fill 3, palette 11), "Lv:" (`banner_tiles_alt` 33, 34) and the level
(frame tiles 30..39) on row 13; "R Info" (`banner_tiles_alt` 17..22) at cell
(24, 2), palette 13; the unit's sprite anchored at (184, 100) (`0802995C`,
`08029D48`).  It plays animation 0 for 32 frames, then by the grade
`080CF310` would give the member: 1, 2 animation 6; 3, 4 stays 0; 0, 5
animation 3 (`080614C4`, `08021004`, `08060E30`).  Another member starts over.
R opens the unit's whole status screen (`g_state_0200F390` mode `0x1B`), not
ported: R does nothing here.  Compared with mGBA (`members`, `m_*` steps): the
differences are the keeper, a torch, the hand and the page arrows.

EQUIP (`0805EAA8` states 9..11, `0805E354`, `0805E5C0`), after the member is
chosen: window 5 (CHOSE, two item slots and OK) and, A on a slot, window 6 (the
held items, a scrolling list).  The window is hidden while the keeper speaks
(messages 77, 80, 84, 86, 88, 89) and those speeches advance with A only; with
no item held it still opens, after OK.  "L Remove" (`080613D0`, 5x2 at tilemap
`0x153`) is up while the cursor's slot holds an item that is not required,
except while window 6 is open; the hand of window 5 stays then.  In window 6 an
item already in a slot is greyed: A on the other slot's item does nothing, A on
the cursor slot's own item empties it.  A short list wraps (`0805F824`), a
scrolling one stops at its ends (`0805FA4C`; its L+direction page jump is not
ported).  Compared with mGBA (`equip`, `equip_few` steps): the differences are
animation phase (hands, arrows, torch).  Not compared: a mission with required
items (`0805DE30` also swaps when the chosen item's flags bit 0 is set, not
ported).  Members are a new game's clan.

### The card keeper

The room is event 166 (`screen.tsv` `cards_event`), the keeper's portrait 10
(measured by pixels); leaving is event 167.  Drawing and keys:
`ffta/gamedata/worldcards.py`; the box is the pub's.  The town menu's card
keeper row (flag `card_keeper_flag`) opens it.

| What | Where |
|---|---|
| mode, top menu, stock list | `08050F1C`, `080510B0` (jump table `0x080510D0`, 256 states), `08051DB4` |
| A: menu, list | `08051D50` (Trade to 254, Gossip to state 180, Leave), `080524C0` (card to the trade `08052870`) |
| messages of table 4 | 108 greeting, 109 again, 110 list, 111 no stock, 115 bye, 141 first visit (flag `0x5AD`; then straight to the list) |
| menu words | ui 30..32 |
| windows (x y w h) | menu 0 9 9, list 2 2 15 7 rows, info box 19 4 9 4 (`080537A8`) |
| info labels | 4 pointers at `0x083937F8` (`world/cardlabels.tsv`): Rate = price `080CC218`, Rank `080CCA20`, then Cards and Rank of the trade's totals; a box's numbers end 8 x (width - 1) pixels in |
| row icons | 393 law, 394 antilaw (card above 85) |

The top menu wraps round; the list stops at its ends.

mGBA (`research/worldmap_cards_compare.py`): differing pixels are what moves in
the room (the keeper and the cards, the hand, the orb).

The trade (`08052870`):

| What | Where |
|---|---|
| hand list (x y w h) | 2 6 15 14, 4 cards of 3 rows (icon and name, RANK below); title word 10 at column 11 in the frame row above (row 6); stops at its ends |
| boxes | wanted card 2 1 15 5, price 18 3 11 2, totals 18 6 11 4 |
| marked card | font colour numbers + 3 in the same palette |
| RANK | tiles 47..50 of `banner_tiles_alt`, digit tiles 30..39 of the frame |
| TRADE sign | tiles LZSS `0x083AF710` (768 bytes, loader `08053648`, OBJ `0x06015800`, palette 0); OAM frames `0x08422764` (11 offsets, 4 pieces each, the last two empty) from (70, 48); script `0x0841CE18`: 9 steps of 4 frames |
| messages of table 4 | 112 no cards, 113 offer (2 pages), 114 done, 116 no |
| offer | left and right change Yes/No; B goes back to the trade without a message |

After B on the list or the yes, the stock list; after a no, the trade with its
marks cleared.  `research/worldmap_cards_compare.py`: what differs is what
moves (keeper, cards, hand, orb, list arrows, choice cursor; the sign at its
best frame).  The next-page arrow of a two-page message, the intro's too, is
drawn a few pixels from the game's place (open).

Not done: the discard; Gossip's
market news (states 180..183); SELECT help; L with up/down (a page of 7);
a message closing by its `@t(60)` (a key is waited for); letters appearing one
by one.

## Screen piece lists

Which tiles make a screen's picture is data in the ROM. A **bank** is u32
offsets from its start (the first is also the table's size), one a picture; a
picture is a u16 count and that many (attr0, attr1, attr2) as OAM takes them,
tile numbers counting from where the screen loads its tiles (some screens add a
base). A **script** beside it is u32 offsets, one an animation or layer, each a
u16 count and (u16 picture, u16 duration) pairs.

`func_080014C8` turns a picture into OAM entries. Its wrappers are
`func_08001CF0`, `func_08001E18`, `func_08001F34` and `func_08002050` (own
entry buffer and capacity each: 48, 32, 128, 16).

- arguments: list, x, y, flags, tile base, priority add, palette add, entry
  buffer, capacity, entries already used; it returns the new number used.
- tile = (attr2 tile + base) mod 1024; priority and palette row are added too.
- flags are ORed into attr0 | attr1 << 16, except `0x10000000` (mirror the
  whole picture left to right) and `0x20000000` (top to bottom): these toggle
  each piece's own flip and place it at x - px - width (y - py - height).
  On an affine piece those two bits are part of the matrix number instead.
- the wrappers take: list, x, y, OBJ mode (attr0 bits 10..11), mosaic, 256
  colours, mirror left-right, flip top-bottom, tile base, priority add,
  palette add. The decompilation's `flip_x`, `flip_y` are mosaic (`0x1000`) and
  256 colours (`0x2000`); the flips are the pair after them (forced one at a
  time in `func_08001CF0` and `func_08001F34`, seen in mGBA; mosaic only as the
  OAM bit).
- `func_080016D4` and its wrappers (`func_08001DAC`, `func_08001ED0`,
  `func_08001FEC`, `0x08002108`) take no flags.
- a piece wholly outside 240x160 is left out; the list stops at the capacity.
- piece sizes come from the table at `0x08149510`, {u16 w, u16 h} by
  shape x 4 + size. The other attribute bits (affine, mosaic, mode) pass
  through from the list.

`ffta/gfx/banks_title.json`, `banks_low.json` (menu, world map) and
`banks_high.json` (title glows, opening) give each bank's tiles, colours and
readers; `python -m ffta.gfx.banks` draws them.

- No bank records a picture's size: it is what its pieces cover, round an
  anchor the code (or the opening's table at `0x083A9058`) places.
- Banks use relative offsets, so one can live anywhere once every literal that
  names it is changed. Scripts name pictures by number: keep the numbers.
- "ADVANCE" at `0x089A0390` was replaced by another picture of other pieces and
  another size (literal `0x081365E0`; seen in mGBA). On the final title screen
  the word is part of the background instead.
- Tile loads mostly have a fixed size in the code, so a larger picture needs
  free VRAM and that number changed; the opening's come from the decompressor.
- Unknown: tiles of banks `0x0894EB4C` and `0x0894EB58` (no pointer to them).

### Sheets and writing them back

`ffta/gfx/banks_*.json` names three kinds of picture data, each drawn as
`screens/banks/<name>/sheet.png` + `bank.json`: an offset-table bank, bare
piece lists the code names one by one (`banks_screens.json`: title words,
logo letters, opening captions, menu buttons and marks), and background
tilemaps of a fixed size:

| tilemap | size | added | copied by |
|---|---|---|---|
| `0x0894F7DC` | 16x12 | 254 | `func_08075620` |
| `0x0894F95C` | 28x8 | 254 | `func_0808BA08` |
| `0x0894FB1C`, `0x0894FC18` | 18x7 | 0 | `func_080735E0` |
| `0x0894FD14` | 32x9 | 0 | `func_080753C8` |
| `0x0894FF54` | 13x2 | 50 | `func_080870A8` |
| `0x0894FF88`, `0x0894FFC4` | 30x1 | 347 | `func_0807411C` |

Their tiles are in BG charblock 2 as `08087300` loads it: window pieces at
tile 0, `panel_a` 82, `panel_b` 148, `panel_c_party` 347. Widths are judged by
what reads right; the counts and added numbers are the code's.

Parts of `menu/panel_b` (`0x083B4214`) that code lays out itself, without a
piece list or tilemap (`w x h` tiles, row by row). They are the `"rects"` of
`banks_screens.json`: `menu/ability_labels`, `equip_tabs`, `ability_icons`,
`unit_marks`.

| tiles of the block | picture | palette row | drawn by |
|---|---|---|---|
| 10..13 | 2x2 card | 14 | `080753C8` |
| 55..70 | A, R, S, C: 2x2 icons beside the ability slots | 13, 14, 13, 14 | `08074A54` |
| 82..105 | six 2x2 tabs, `u8[0x08393B46 + kind]` is the picture | 15 selected, else 9 | `0806EE98`, `0807974C`, `0808BE0C` |
| 184, 185 | 2x1 AP | 15 | `080670B4` |
| 186..189 | 2x2 | 15 | `080753C8` |
| 190, 191 | 2x1 | 12 | `08075620` |
| 192 | 1x1 | 13 | `08075620`, `08080D38` |
| 196..203, 204..210, 211..218, 219..226 | Action, Reaction, Support, Combo (ability kinds 1, 2, 3, 5): 3, 2, 3, 3 tiles, then 5 on the next line, same column | 13 | `080670B4` |

`08066C98` loads 196..226 as tiles 0x230.. and 184, 185 as 0x24F; `0806E960`
82..105 as 0x10E. No reader found for 1..3, 6..8, 23..26, 31, 32, 71..75,
77..81, 193..195 (25 tiles).

The build writes an edited sheet back (`bankimport.py`): changed pixels only,
into the tile each comes from. Refused: two changes of one tile pixel (also
from a tile sheet in `screens/`), a pixel no piece covers, another size or
palette. A tile block that no longer fits is moved and its literals repointed.

The ROM's unaccounted stretches: [rom-map](../rom-map.md).
