# Picture viewer

A window of its own that shows any picture of the game put together as on
screen, and says where each dot comes from. Read only. Written; tested off screen
only (`tests/test.py view`).

    python -m ffta.view [ROM | WORKSPACE]      its own window

## What it does

- Left: a tree by kind (portraits, unit sprites, screen banks, tile sheets,
  icons), with search by number, name or ROM address.
- Middle: the picture, zoom 1..16, pieces outlined on demand; frames of an
  animation as a strip, played at their own durations.
- Right: the palettes the game uses it with, one click to change.
- Under the pointer: colour number, piece, tile, ROM address, codec, and **every
  other picture that shows this tile**; a click opens one.
- Tile view: the raw block of the picture, tiles no picture shows greyed.
- A workspace: its edits are built onto a copy of its ROM, never onto the ROM
  itself, and that image is read like any ROM. So a tile shared by two pictures
  changes both, as in the game. Pictures that differ from the base ROM are
  marked, with before and after; Reload builds again. An edit that does not
  build is named with its reason, and the last good pictures stay.

## Parts

| part | does | imports |
|---|---|---|
| `ffta/view/kinds/<kind>.py` | `listed(rom)`: [(key, name)]; `load(rom, key)`: a `Set` and its blocks | the kind's module in `ffta/gfx/`, `ffta/pic/`; no Qt |
| `ffta/view/index.py` | {(block, tile): [(kind, key, frame)]}, built once in the background | kinds; no Qt |
| `ffta/view/source.py` | a ROM, or a workspace built to an image: (base, image, refusals); which pictures differ | `ffta/workspace.py`; no Qt |
| `ffta/view/window.py` | the window | `ffta/pic/`, `ui/qpic.py`; nothing of the editor |

- A block is (ROM address, codec, bpp, first tile). A raw block gives a dot's
  exact ROM address; a packed one gives the block's address and the offset after
  unpacking, and says so.
- `load` is the ROM layer of step 4 of the [library](picture-library.md): when a
  kind moves, its module takes the function over and the viewer calls it there.
- Build and index run off the window's thread. Index 3..6 s; a workspace 12 s to
  open, 5..6 s to reload, 30..42 s on a freshly written folder: nearly all of it
  compares files, so no build step is left out.
- A workspace of an older export is brought up to date in a temporary copy
  (150 s the first time, then as above).
- The editor can hold the same window later.

## Order

| # | task | proof |
|---|---|---|
| 1 | kinds: screen banks, tile sheets, portraits, unit sprites, icons | every picture equals the present export, by colour number |
| 2 | index | tiles of `menu/panel_b` in no picture: those `banks/coverage.json` counts |
| 3 | workspace source | unedited: no picture marked; one edited shared tile marks every picture the index gives for it; a refused edit is reported and the old pictures stay; the workspace and its ROM are unchanged |
| 4 | window | opened off screen on each kind; time to show a picture under 0.2 s |

Maps, world map screens, spells and fonts are left out of the first version:
the first two have their own drawers, the others are laid out by code.

Limits:

- Tilemapped screens (title, opening, ending, world map) are in no kind: an edit
  of one is not marked.
- Bank pictures are shown without their timed animations.
- A modded ROM opened directly needs the shipped one in `rom/` to follow moved
  blocks. Not tried on a GG workspace.
- Marks are tested with edited screens, not with edited portraits or units.
