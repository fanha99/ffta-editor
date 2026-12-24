# Text and font

[All formats](../formats.md)

Code: `ffta/strings/textcodec.py`, `ffta/strings/dialogue.py`, `ffta/strings/messages.py`,
`ffta/strings/textbanks.py`, `ffta/strings/text.py`, `ffta/strings/dlgarc.py`, `ffta/strings/font.py`.

## Text

```
0x8N <code>      one glyph, index (N << 8) | code, N = 0..F (0x80 0x08 bank 0, 0x81 bank 1)
0x40 ...         control ('@'): 0x40 0x73 space, 0x40 0x3C <n> kerning, 0x40 0x3E <n> wide space
0x01             switch to single-byte mode (each later byte is <code>+1)
0x00             end of string
```

Controls in dumps: `@s` space, `@n` newline, `@p` page break, `@a@c` end of
message, `@<` `@>` kerning, `@r` substitute a name, `@%` counted insert. Widths:
2 bytes for `@a @b @c @k @n @p @s @u @w @x @y`, 3 for
`@! @% @< @> @g @l @r @S @t`, 4 for `@f`.

`@S(n)` is a choice box (`func_0801407C`, `0x0801427C`): two NUL-terminated
answers follow. Dumps end each with `@|`: `@S(10)OK!@|No@|`. 38 messages use
it, all in the banks outside the archives.

String-pointer tables (3,220 strings, dumped to `assets/text/`):

| Table | Count | Contents |
|---|---|---|
| `0x085567F0` | 767 | UI strings |
| `0x08526680` | 753 | unit / monster names |
| `0x085680DC` | 725 | random names of units who join: 0..309 race below 4 or 5, 310..499 Viera, 500..724 race above 5 (`080C9E00`, read in the code); a save keeps the index |
| `0x0855A64C` | 512 | mission names |
| `0x08565F14` | 128 | clan names |
| `0x085516D0` | 107 | internal ids (`CRN_NONE`, `CRN_DEF`) |
| `0x08557E98` | 92 | misc |
| `0x085668B0` | 84 | status / symbol text |
| `0x08569034` | 52 | misc |

### Dialogue

| Archive | Shape |
|---|---|
| `0x084E8FD4` | single bank, 11 config messages |
| `0x089C1484` | u32 bank offsets, then 63 banks of u16 message tables |

Offsets are relative to the archive base. An offset table's length is implied by
its smallest offset.

Per message (`func_08013E9C`):

```
u16 flags    bit0 = format, bit1 = compressed, bits 4-7 = mode
payload      FFTA LZSS when bit1 is set
```

Format 0 (`func_0801407C`) is the encoding above. Format 1 (`func_08013F20`) is
compact: bytes under 0x80 are characters, the rest expand through
`func_0801439C`'s map (in `ffta/strings/messages.py`).

Rules every reader must follow (`messages.entry_slots()`):

- Slot `0xFFFF` is unused, not a message.
- Bank 61 is a directory, not a bank: see below. `dlgarc.rebuild()` copies
  unchanged banks verbatim.
- Bank offsets are not monotonic, and nine are only 2-byte aligned. Bank 61
  must stay 4-byte aligned: it opens with u32 offsets.
- The bank count comes from the smallest top-level offset, not slot 0.
- Every `0x0F` operand names a slot, so slot count, order and sharing must survive
  a rebuild.
- A relocated archive needs its size passed in (`cutscenes.raw_scripts()`,
  `dlgarc.banks()`).

The story archive at `0x089C1484` in numbers: 63 bank slots over 54 distinct
banks; 4,894 entry slots over 2,258 distinct offsets (1,469 repeat one); 56
`0xFFFF` slots. The top table ends at `0xFC`, banks tile with no gaps up to the
event directory `0x08A19970`, and offsets are 2-aligned (one entry offset is
odd). The largest offset in a bank that decodes cleanly is `0x4104`.

The dump holds the story and config messages, the generic-battle lines and
the banks below.

### Banks outside the archives

Each is one bank by itself (u16 offsets, `0xFFFF` unused, count = first / 2),
read by `func_08013E9C`. Shop, pub, law, item and ability text, farewells and
others; 29 banks, `0x08497418`..`0x084EF394`.

| Dump name | Found through |
|---|---|
| `[table N:M]` | u32 table at `0x0836D678` (27 slots, 0 = none; slots 23 and 24 share a bank), message M of slot N. Slots 1 and 9 are also named by literals. |
| `[fixed N:M]` | literals in code: N = 0 `0x08497418`, 1 `0x084B64A4`, 2 `0x084B83A0`, 3 `0x084C3D50`, 4 `0x084A002C` (descriptions of missions 1..200), 5 `0x084AADFC` (201 on) |

3,399 entries: 3,010 of format 0 (dumped), 389 of format 1 (385 an empty
`@c`). `textbanks.py` lists every literal per bank; a scan of the aligned ROM
pointers found no other bank.

A line that no longer fits moves its whole bank to free space and repoints
every literal and table slot (booted: a longer shop greeting; a bank moved with
its old bytes wiped shows as shipped). Open: which screen uses each bank; the
choice box has not been edited and then seen on screen.

### Sixteen glyph banks, not two

All of `0x80..0x8F` lead a glyph; 378 distinct glyphs are in use, banks 0..12.
The renderer does not validate the lead byte, but our tokeniser is strict on
purpose, to reject slots that point into the middle of a message.

### Writing text back

```
[story 1:10 flags=32 comp=1]
You should speak@nup. Tell them your@nname, at least.@p@cYou can't be the@n"new kid" forever!@a@c@0
```

Spaces are literal; unnamed glyphs appear as `{bank:code}`. Round trip
`loads(dumps(x))` is exact for all format-0 entries. Bytes after a message's
terminator are compressor padding.

A same-length edit can be made in place. A longer one needs the archive rebuilt
and relocated (`ffta/strings/dlgarc.py`, see [writing](writing.md)). Both have been
seen on screen. A real bank has about 48 KB of room before its u16 offsets
overflow.

A story bank also takes new messages: an index from the bank's count up, without
gaps, below `0xF0`, in `dialogue.txt` as any other block (booted: two added to
the opening's bank). Bank 61 takes none.

### Format 1 is refused, not guessed

`compact()` does not write format 1 (226 entries): our reader of
`func_08013F20` cannot express letters, so either it is wrong or format 1
carries no prose. Unsettled. Write new dialogue as format 0; untouched format-1
entries keep their bytes.

### The font

At `0x08433330`, 3,175 uncompressed glyphs of 128 bytes; widths (3..12) at
`0x084966B0`; drawn by `func_0801344C`. Each glyph is two 8x16 halves (bytes
0..63 left, 64..127 right), 4bpp, four levels used.

### What the font says

| Bank 0 range | Contents |
|---|---|
| `0x00`-`0x50` | hiragana |
| `0x51`-`0xA1` | katakana |
| `0xA2`-`0xA5` | vu, comma, stop, long-vowel mark |
| `0xA6`-`0xAF` | digits 0-9 |
| `0xB0`-`0xE3` | `A`-`Z`, `a`-`z` |
| `0xE4`-`0xFE` | punctuation |
| `0x123`+ | kanji |

A second digit set is at `0x118`-`0x121`.

### Naming the glyphs

All bank-0 glyphs are named. 155 indices (kanji) are still unnamed; they occur
only in leftover Japanese. `{0:F6}` `"`, `{0:F1}` `/`, `{1:09}` `*` and `{0:EE}`
(colon) are identified from context and the font.

### The box of a scene

Window tiles: archive `0x083A94CC`, BG palette `0x0841A0C0`; arrow and choice
cursor: archive `0x083A93AC`. Font levels 1..3 are palette colours 4..6; lines
are 15 px apart in a box, 16 in notices and centred text (white, black edge). A
box is as wide as the message's widest line in tiles, + 2 on the right side,
text + 8 with a portrait, 27 at most; its height is max(6, 2 x lines) + 2 rows.
A notice is at (2, 2); bit 7 of its id picks text table slot 1, else 2
(`0x0836D678`). The arrow shows on pages ending `@p`. A portrait on the left is
mirrored. `ffta/ui/stagebox.py` draws it.

### Bank 61: lines of the generic battles

26 u32 offsets from the archive base, each to a u16 message bank; 6,120 messages.
An event whose bank is 61 (events 115..118, 121, 122, 173..177: script groups 40,
41, 43, 61) reads lines that depend on the battle. With `e` = the battle entry
index (save `0x3C2A`, written by `set_battle`), for message ids below 240
(`0x08009A24`, `0x08009A90`):

```c
sub  = (e - 1) / 10;
text = bank61[sub] message (id + 24 * ((e - 1) % 10));
```

So each entry owns 24 lines. 92 of the 94 entries that use such an event have
text. The 6,120 lines are 1,182 of format 0 and 4,938 empty format-1 ones
(`@a@c`).

The 26 offsets count from the story archive's base (`0x08009A24` indexes them
from the literal that finds the archive), so `dlgarc.rebuild()` rewrites them
when the block moves. `dialogue.py` dumps the lines with words as
`[battle E:L]` (entry, line 0..23); a header added for an empty line gives it
words, written as format 0 with flags 0x30.

For a speaker on the map the game also adds `func_08125994` to the id
([dialogue](scripts.md#dialogue)), so `message 1` reads one of lines 1..6: in
the shipped text six wordings of one remark (moogle "kupo", bangaa "ss"). A new
battle should give all six words.
