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
| `0x080D4A28` | sets up the BG layer of `clip` 22's picture | not ported as code | its result, from the game's registers and maps in mGBA |
| `0x080D9528` | per-line scroll tables of `clip` 35..44 | taken as each layer's scroll | not read; its caller (which has C) |
| `0x0811E618` | `clip` 40 | ported | assembly |
| `0x080E2398` | the casting effect: loads, then the child of its kind | ported (`ffta/gfx/spells/casting.py`); `clip` 47's child `0x080E0E98` has C | assembly |
| `0x080E13A8` | casting child of effect kinds 7, 9, 11, 13, 17 | not ported | not read |
| `0x080FEBDC` | Steal 168, 263: throws an object between two units | not ported | assembly |
| `0x0812260C` | scene opcode `select_unit` | ported (draws nothing) | assembly |
| `0x081227F8` | scene opcode `camera_on` | ported | assembly, unused branches skimmed |
| `0x0800977C` | New Game: clan, money, items | ported (`ffta/scene/clan.py`) | assembly |
| `0x081242A0` | scene opcode `place`, the unit it makes | read | assembly |
| `0x080D241C` | recruit builder | the story recruits' immediates writable (`stats.py`) | assembly |
| `0x08046200`, `0x08049500`, `0x08046A4C` | clan experience after a mission | ported (`clan.reward`) | assembly |
| `0x0811CDCC` | `clip` 24..28 | ported (`ffta/scene/greyfx.py`) | assembly |
| `0x080F4DFC` | Saint Cross group | not ported | not read |
| `0x080F8E3C` | sword skills | not ported | not read |
| `0x080F21E8` | summon Ifrit | not ported | not read |
| `0x081023E8` | task of abilities 210, 212, 214 | not ported | not read |
| `0x0803B5C4` | writes a mission's result kind (unit +0xA9) | read | assembly |
| `0x08141890` | unpacks a compressed loader entry | the format is read by our own code | not recorded |

## World map

"Parked" = the decomp has unmatched C for it in `Parked`.

| Address | What it does | What was read |
|---|---|---|
| `0x0803197C` | world map state machine | assembly, parts |
| `0x08044E44`, `0x080450DC`, `0x0804516C` | clan steps and neighbours | assembly |
| `0x080447B4` | walking task and day | Parked |
| `0x0804BB5C`, `0x0804BBC0` | route choice | Parked |
| `0x0804C044` | draws the sprite entries | Parked |
| `0x080CF9F0` | end of the clan spawn, days left | assembly |
| `0x080376AC` | next place to announce | assembly |
| `0x08035D00`, `0x08035CAC`, `0x0801360C` | month picture and day digits | assembly |
| `0x0803701C`, `0x08037428` | icon animation; cursor while walking | assembly |
| `0x0804BDB0`, `0x0804BDC4`, `0x08141860` | path direction, ArcTan2 | assembly |

Places where the decomp's C gives another result than the game: none found so
far.
