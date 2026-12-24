# The ROM as the original (agreed 2026-12-24)

A workspace holds only what was edited. The game's own files come from the ROM
when a page asks for them, in place of `.ffta/original` and of the 5,233 files
an export writes.

## Why

Creating a workspace took 89 s: 64 s making the files (the same with every write
kept in memory, so it is computing, not disk), 22 s copying them, 3 s the play
image. From the ROM a map is read in 4 ms, a portrait, icon or sprite set in 1 to
4 ms, a spell in about 10 ms.

## Rules

- Formats do not change: an edited file is the one an export writes, edited.
  Build and `.fftamod` stay as they are.
- A file for another program is exported when asked for ("export to edit"); the
  export of everything stays as a command.
- Opening a workspace needs the ROM.
- After each step an edited workspace builds the same bytes as before it.

## Steps

| # | task | state |
|---|---|---|
| 1 | `ffta/shipped.py`: any file of an export from the ROM, one part at a time; `core/files.py` takes it (`Workspace.files`) | **done**: every file equal to the export's (`tests/test.py shipped`) |
| 2 | scene player, spells, sound, world map | **done**: scenes, spells and sound play an image built in memory (`Workspace.image`, `scene/built.py`; `wsdata.py` is gone), the world map reads `Workspace.files` |
| 3 | editor pages: maps and sprites, then tables, dialogue | **done**: nothing under `ffta/ui/` reads `.ffta/original`; what the pages show of two workspaces (unedited, nearly every kind of file edited) compared with the code before |
| 4 | `create` writes `mod.json` only; what is edited is told from the ROM; export to edit; old workspaces converted | **done**: 334 edits, one per kind of file, and a workspace with 116 edited or added files build the same bytes as before; the pages show the same (2,667 items) |
| 5 | reading an `.ffta/original` in `core/files.py`, the pictures of whole maps and other unused exports dropped | **done**: nothing but the conversion of an older workspace knows `.ffta/original`; an export has 488 pictures fewer (`python -m ffta.field.render_maps` still draws the maps) |

## Known

- Opening a scene: 0.3 s unedited, 0.1 s again; 3.7 s the first time and 2.3 s
  after a change with nearly every kind of file edited. A spell image 0.2 s, the
  world map 1.8 s the first time.
- Creating a workspace 0.6 s and 4 files, was 90 s and 5,233 (twice); on a modded
  image 9 s, to refuse one that cannot be read. The first look at the edits of a
  converted workspace took 8.6 s, later ones read nothing again.
- `spells/data/` and `scene/data/` take 20 to 40 s to make, so they are kept in the
  temporary folder, by ROM and code.
- Not booted; the `.exe` not rebuilt.
- Opening the Maps page for the first time: 0.24 s, 28 files opened, was 3,960
  (1.1 s with the files in the disk cache, 9 to 12 s without). Opening a workspace
  2.2 s, 0.6 s again in the same window, was 1.4 s; the Screens and World map pictures
  pages 1.5 s the first time, songs 0.9 s.
- `Shipped` runs the exporters into a temporary folder. First read of a part: a
  map 0.07 s, a sprite set 0.3 s, all tables 0.2 s, dialogue 0.5 s, `icons/`
  1.5 s, `audio/` 3.3 s. Each portrait, spell tile block, screen picture and
  piece bank is a part of its own. Maps, item icons and a unit standing are drawn
  from the ROM itself.
- On FFTA GG Beta 0.993 the pages show the same as before step 3; step 2 not checked there.
