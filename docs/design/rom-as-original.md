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
| 1 | `ffta/shipped.py`: any file of an export from the ROM, one part at a time; `core/files.py` takes it (`Workspace.files`) | **done**: every file equal to the export's (`tests/test.py shipped`); no page uses it yet |
| 2 | scene player, spells, sound, world map read through it, `RomData` and the ROM itself where they can | |
| 3 | editor pages: maps and sprites, then tables, dialogue | |
| 4 | `create` writes `mod.json` only; what is edited is told from the ROM; export to edit; old workspaces converted | |
| 5 | `.ffta/original`, the pictures of whole maps and other unused exports dropped | |

## Known

- `Shipped` runs the exporters into a temporary folder. First read of a part: a
  map 0.09 s, a sprite set 0.2 to 0.4 s, all tables 0.2 s, dialogue 0.5 s,
  portraits 1.1 s, screens 1.4 s, icons 1.5 s, `engine/` 3 s, `audio/` 3.3 s,
  piece banks 3.8 s, `spells/` 4.6 s. So pages that show pictures, `engine/`,
  sound and spells should read the ROM, not these files (steps 2 and 3).
- Not checked on a modded image.
