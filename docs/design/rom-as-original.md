# The ROM as the original (done 2026-12-24)

A workspace holds only what was edited; the game's own files come from the ROM
when a page asks for them. How it behaves: [workspace](../workspace.md).

- `ffta/shipped.py` makes any file of an export from the ROM, one part at a time,
  by running the exporters into a temporary folder; `ffta/core/files.py` puts a
  workspace's own files over it.
- Scenes, spells and sound play an image built in memory (`Workspace.image`,
  `ffta/scene/built.py`). Maps, item icons and a unit standing are drawn from the
  ROM itself.
- `spells/data/` and `scene/data/` take 20 to 40 s to make, so they are kept in
  the temporary folder, by ROM and code.
- Formats did not change: 334 edits, one per kind of file, and a workspace with
  116 edited or added files build the same bytes as before. Not booted since.

| | time |
|---|---|
| create a workspace | 0.6 s, 4 files (was 90 s, 5,233 files twice); on a modded image 9 s |
| open a workspace | 2.2 s, again in the same window 0.6 s |
| Maps page the first time | 0.24 s |
| open a scene | 0.3 s unedited; 3.7 s the first time with nearly every kind of file edited |
| first read of a part | a map 0.07 s, a sprite set 0.3 s, all tables 0.2 s, dialogue 0.5 s, `icons/` 1.5 s, `audio/` 3.3 s |

On FFTA GG Beta 0.993 the editor's pages were compared, scenes and spells not.
