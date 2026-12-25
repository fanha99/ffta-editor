# Routines with no C in the decomp

Game routines the tools port, take timing from or looked at, with no file in
`vendor/fftadecomp/src` (checked by file name, snapshot `8e836c8` of
2026-12-22; some have an unmatched draft in `Parked/`; the upstream project may have matched them since). Candidates for a
contribution there: write it from the ROM's assembly only. gba-recomp's emitted
C must not be copied anywhere.

| Address | What it does | State | What was read |
|---|---|---|---|
| `0x0801174C`, `0x08011CD0` | dialogue box text, two lines at a time | ported (`ffta/ui/stagebox.py`) | not recorded |
| `0x0801B630` | builds the two 32x32 maps of the `clip` 12, 13 window | ported | assembly; callee `0801AF08` has C |
| `0x0809B88C` | path movement | ported (path waits within 4 frames of mGBA) | assembly |
| `0x080D791C` | loader task: one 12-byte entry of tiles, palettes, map | played by our own loader; its frames are measured | assembly, its start |
| `0x080A23B8`, `0x080A39F8` | run a queued action (mode 11: a reaction's, no MP, always hits) | not ported | assembly, in part |
| `0x0812E6E0` | the condition of each reaction | not ported | assembly, in part |
| `0x08130454` | combo damage; an unmatched draft in `Parked/` | not ported | assembly |
| `0x080B3150` | gathers a combo's partners | not ported | assembly, in part |
| `0x080DB00C` | copies a unit's picture to a background | ported (`clip` 48, 49) | assembly, in part |
| `0x080E03F8` | starts the loader task (`0x080DFF04`, no C either) for n entries of a sequence; for Meteor and Giga Flare it also moves the camera | not ported | its callers' C |
| `0x080D4A28` | sets up the BG layer of a picture (`clip` 10, 11, 22) | not ported as code | its result, from the game's registers and maps in mGBA |
| `0x080D9528` | per-line scroll tables of `clip` 35..44 | taken as each layer's scroll | not read; its caller (which has C) |
| `0x0811E618` | `clip` 40 | ported | assembly |
| `0x080E2398` | the casting effect: loads, then the child of its kind | ported (`ffta/gfx/spells/casting.py`); `clip` 47's child `0x080E0E98` has C | assembly |
| `0x080E13A8` | casting child of effect kinds 7, 9, 11, 13, 17 | not ported | not read |
| `0x080FEBDC` | Steal 168, 263: throws an object between two units | not ported | assembly |
| `0x0812260C` | scene opcode `select_unit` | ported (draws nothing) | assembly |
| `0x081227F8` | scene opcode `camera_on` | ported | assembly, unused branches skimmed |
| `0x081242A0` | scene opcode `place`, the unit it makes | read | assembly |
| `0x080D241C` | recruit builder | the story recruits' immediates writable (`stats.py`) | assembly |
| `0x08046200`, `0x08049500`, `0x08046A4C` | clan experience after a mission | ported (`clan.reward`) | assembly |
| `0x0811CDCC` | `clip` 24..28 | ported (`ffta/scene/greyfx.py`) | assembly |
| `0x080F4DFC` | Saint Cross group | not ported | not read |
| `0x080F41C8` | Nurse (85) | ported (`ffta/gfx/spells/skills.py`); unmatched draft in `Parked/` | assembly |
| `0x080F6E74`, `0x080F6C48` | Earth Render, Firestream (100, 329) and their child | ported (`skills.py`); unmatched drafts in `Parked/` | assembly, in part |
| `0x080F9B14` | child of Jump and Life Render: moves the attacker's sprite | not ported | not read |
| `0x080DF31C` | a unit dissolving into sparks (`clip` 19..21) | ported | not recorded |
| `0x080F8E3C` | Fire, Bolt, Ice Sword (113..115) | ported (`ffta/gfx/spells/swords.py`) | assembly |
| `0x080EFAB0` | Death (61); an unmatched draft in `Parked/` | ported (`ffta/gfx/spells/death.py`) | assembly |
| `0x080F21E8` | summon Ifrit | not ported | not read |
| `0x081023E8` | task of abilities 210, 212, 214 | not ported | not read |
| `0x0803B5C4` | writes a mission's result kind (unit +0xA9) | read | assembly |
| `0x08141890` | unpacks a compressed loader entry | the format is read by our own code | not recorded |
| `0x0811F5E0` | window shapes of `clip` 51 | ported (`ffta/scene/grimoireshapes.py`) | assembly |
| `0x080DAAC4` | turned square of `clip` 51 | ported | assembly |

## World map

"Parked" = the decomp has unmatched C for it in `Parked`.

| Address | What it does | What was read |
|---|---|---|
| `0x0803197C` | world map state machine | assembly, parts |
| `0x08044E44` | clan steps and neighbours | assembly |
| `0x08045DF4` | mission report: builds the queue of rewards | assembly, parts |
| `0x0804B1AC` area (to `0x0804B7FF`) | discard screen of what found no room | assembly, parts |
| `0x0805EF44` area | accepting in the pub; mission 0x17F | assembly, parts |
| `0x080510B0` | card keeper: top menu, 256 states | assembly, parts |
| `0x080530A0` | card keeper: mark a card, price gate (Parked) | assembly |
| `0x080447B4` | walking task and day | Parked |
| `0x0804BB5C`, `0x0804BBC0` | route choice | Parked |
| `0x0804C044` | draws the sprite entries | Parked |
| `0x080CF9F0` | end of the clan spawn, days left | assembly |
| `0x08141860` | path direction, ArcTan2 | assembly |

Places where the decomp's C gives another result than the game: none found so
far.
