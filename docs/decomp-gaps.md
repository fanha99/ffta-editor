# Routines with no C in the decomp

Game routines the tools port, take timing from or looked at, with no file in
`vendor/fftadecomp/src` (checked by file name, snapshot `fba878c` of
2026-12-03; the upstream project may have matched them since). Candidates for a
contribution there: write it from the ROM's assembly only. gba-recomp's emitted
C must not be copied anywhere.

| Address | What it does | State | What was read |
|---|---|---|---|
| `0x0801174C`, `0x08011CD0` | dialogue box text, two lines at a time | ported (`ffta/ui/stagebox.py`) | not recorded |
| `0x0801B630` | builds the two 32x32 maps of the `clip` 12, 13 window | ported | assembly; callee `0801AF08` has C |
| `0x0809B88C` | path movement | not ported (path waits are 16 frames longer in the game) | not read |
| `0x080D791C` | loader task: one 12-byte entry of tiles, palettes, map | played by our own loader; its frames are measured | assembly, its start |
| `0x080DB00C` | copies a unit's picture to a background | ported (`clip` 48, 49) | assembly, in part |
| `0x080E03F8` | starts the loader task for n entries of a sequence | not ported | its callers' C |
| `0x080E2398`, `0x080E13A8` | the caster's casting effect (`clip` 47) | not ported | not recorded |
| `0x080FEBDC` | Steal 168, 263: throws an object between two units | not ported | assembly |
| `0x0812260C` | scene opcode `select_unit` | ported (draws nothing) | assembly |
| `0x081227F8` | scene opcode `camera_on` | ported | assembly, unused branches skimmed |
| `0x08141890` | unpacks a compressed loader entry | the format is read by our own code | not recorded |

Places where the decomp's C gives another result than the game: none found so
far.
