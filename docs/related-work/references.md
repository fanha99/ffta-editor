# Wikis and unread leads

[Back to index](../related-work.md).

## Data Crystal

`datacrystal.tcrf.net/wiki/Final_Fantasy_Tactics_Advance`, pages of 2024-01-24,
read 2026-12-13. Cite the page when a fact comes from it.

| Page | Content |
|---|---|
| ROM map | a few offsets |
| Maps | `struct FFTA_map`, tile and height format, compression |
| `:Strings` | character encoding, control codes, string header |
| `:Scripting` | 75 opcodes with operands |
| `:String_Tables` | four pointer tables and their counts |
| `/TBL` | stub |

Nothing on encounters, the font, or where scripts are stored.

Against our measurements:

- agrees on digits (`0xA6`..`0xAF`), control codes, the four table counts, the
  dialogue opcode `0x0F` and 67 of 72 opcode lengths;
- wrong on the lengths of `0x16`, `0x2B`, `0x2E`, `0x3C`, `0x65` (ours, 3, 5, 8,
  6, 5, come from the dispatcher's table at `0x08122ABC`);
- names terrain flags 0 walkable, 1 impassable, 2 water;
- says 163 maps: that is 163 ids including "no map" (0); the table holds 162.

## FFTA notes v12.2 (BCROBERT)

Text files of 2013 to 2015, no licence: facts only, each checked in the ROM. Kept
in `other/` (not committed). Read 2026-12-25. New to us: the combo table, what
Throw and Hurl throw, accuracy numbers in code, names of the monster races and
of the effect records, and the sites of the "numbers in code" in
[status](../status.md#suggestions). Wrong: its "double EXP" writes `lsrs #3`
(`e5 08`); twice the EXP is `lsrs #15` (`e5 0b`).

## Not yet read

`github.com/kwsch/FF_TA`, a damage calculator.
