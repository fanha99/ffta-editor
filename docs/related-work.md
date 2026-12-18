# Related work - what else exists, and what we take from it

Everything here was checked against the repositories and pages themselves, not
recalled. Facts verified **2026-12-13** unless a date is given. Where a page
could move, the claim says how to re-check it.

Four projects touch this one, and they divide up cleanly: two decompile or
recompile the **code**, one documents some of the **data**, one is an abandoned
map editor. None of them does what this project does, and this project does not
do what any of them does.

---

## 1. gba-recomp - the emulator we test with

Upstream source, plus the prebuilt CLI toolkit (`recomp.exe`, `gba-pack.exe`,
`tcc/`, `docs/`). `tests/boot_test.py` finds it via `--recomp`, then `$RECOMP`,
then `PATH`; it hardcodes no location.

A Rust static-recompilation toolkit: it translates a cartridge ahead of time
into native code. **Licence: MIT + Apache-2.0, with `gamedb.sqlite` CC0** -
the only one of the four with a clean licence.

What it is actually worth to us is not the recompilation. It is
`recomp frames`, a headless emulator:

```
recomp frames <rom> --frames N --demo --sav <save> --out f.ppm
```

which prints a frame hash plus DISPCNT, PC, CPU mode and unhandled-SWI count.
That is the whole basis of `tests/boot_test.py`, and it is how we proved the
dialogue edit reaches the screen.

Verified facts, each one checked rather than assumed:

| Claim | Status |
|---|---|
| Every subcommand takes `<rom>`, so everything starts from a `.gba` | confirmed from `--help` on all of them |
| FFTA is **not** in `gamedb.sqlite` | confirmed - the db holds 1 image / 1,281 functions; FFTA's SHA-256 returns 0 rows |
| `recomp build` therefore has no function map for FFTA | follows from the above; the interpreter path (`frames`) works regardless and is what we use |
| `gba-pack` pins ROM **and** BIOS by SHA-256 and re-verifies every launch | confirmed from `docs/packaging.md` - so a packaged build cannot accept a modded ROM |
| A data-only mod does not invalidate the translation | confirmed from `docs/packaging.md`: *"The image is required at runtime regardless: translation covers code, but all data reads come from the user's image through the bus"* |

**Consequence for us:** `gba-pack` is for distribution, `recomp play/frames
<modded.gba>` is the development path. Our mod ships as a `.gba` plus a `.bps`,
not as a packaged binary.

---

## 2. fftadecomp - the matching decompilation

Cloned under `vendor/fftadecomp`, with its tooling in `vendor/fftadecomp-kit`
(both gitignored). Upstream: `github.com/shubshub/fftadecomp`.

A **matching** C decompilation: each recovered function is compiled and
byte-compared against the cartridge. 5,329 `.c` files, 18 MB of C, 23 `.s`.

### What 94.79% actually measures

Read from `fftadecomp-kit/tools/status.py` and `tools/match.py`:

- **Numerator / denominator: 5,308 of 5,600** entries in the **main function
  index** - only functions starting **below `0x08150000`**. The index is built
  by `analyze.py` scanning for prologues, then corrected by `refine.py`.
- **"Matched"** means `src/<addr>.c` exists **and** compiling it with agbcc,
  assembling and `objcopy`ing produces bytes **identical** to that function's
  span in the cartridge. `match.py`: *"The verdict is byte-exact or it is
  not"*.
- **81.06% of bytes** = 1,087,786 / 1,341,981, the union of the indexed bytes
  of matched functions, overlaps counted once.

Two things that are easy to misread, and both matter:

1. **The denominator is the code region, about 1.34 MB - not the 16 MB ROM.**
   The asset region `0x08150000`-`0x08A39820`, roughly 9 MB, is not in it at
   all. So 81.06% is not "81% of the game".
2. **The denominator is itself derived and moves.** Their README says so:
   *"Its totals can change as function boundaries are recovered."*

### Can it build a ROM?

Yes, by two different routes, and the distinction took a correction to get
right:

- `make rom` runs `armips asm/ffta.s`. This path does **not** involve the C:
  `asm/ffta.s` has no reference to `src/` and links no objects. Their
  `linker.ld` says as much - *"the 'link' is really just the ordered section
  list in asm/ffta.s"*.
- `tools/rebuild.py --compiled` **does** use the C. It compiles every
  `src/*.c`, splices each function's compiled bytes into the base image at its
  own address, fills the gaps with original bytes, and writes
  `build/mixed.gba`. So 5,308 functions in that image genuinely come from
  compiled C.

**But it is a proof harness, not a modding pipeline.** It raises
`compiled byte mismatch at 0x...` when a compiled function differs from the
original - change a function and it refuses to build. All data, and the
unmatched ~5% of functions, still come from the user's ROM.

That is the exact opposite of our write side, which exists to produce a
*different* ROM and verifies that the patch reproduces that new image. Same
technique, opposite purpose.

Their stated goal is matching. Nothing in the README or `AGENTS.md` states a
goal of a build you can modify.

### Toolchain, and why the C looks the way it does

`docs/toolchain.md`: the ROM was built with **agbcc**, GCC 2.9 with an
ARM/Thumb patch set, banner dated 12 May 2005. Modern compilers do not
reproduce two systematic behaviours - at least **434 functions** read stack
arguments straight off `sp`, and at least **2,408** return through the Thumb
interworking epilogue `pop {r0}; bx r0`. So the C is shaped by the matching
constraint; it is readable, but it is written to make a 2005 compiler emit
specific bytes.

### Licence - unresolved

**The repository has no LICENSE file**, so by default all rights are reserved.
GitHub detects no licence.

Issue **#350** (`shubshub/fftadecomp/issues/350`), opened by
`tatelee1990-ffta`, asked for one. shubshub replied on **26 Nov 2026**:

> "Happy to grant you a single licence to use it in your work while we figure
> out a longer term licence solution"

That is an **interim, personal grant to use**. It is not a licence file, it
names no licence, and it is **not permission to publish or redistribute**. Two
follow-up comments - one asking to confirm that reading, one offering material
back - have no reply as of 2026-12-13. The issue appears open; no close event
is recorded.

**Practical effect:** private use is covered. A public fork, or a derived port,
is not. The "fork it and port it" route is blocked at publication, not at
development.

### How we use it, and the rule we follow

Facts about the ROM are not copyrightable; their expression of those facts is
theirs. So: **read for facts, never copy the C.** Every fact taken from it is
re-verified against the ROM before it goes in our tools.

What it has given us, all re-checked independently:

- `func_0801407C` confirmed our control widths (2 bytes for
  `@a @b @c @k @n @p @s @u @w @x @y`, 3 for `@! @% @< @> @g @l @r @t`, 4 for
  `@f`) - which we had already derived from `expand_format1`, so two
  independent routes agreed.
- The same function revealed `@S`, a control we had never seen. We then
  verified against the ROM that it occurs in **0** archive entries.
- It showed the renderer does **not** validate the glyph lead byte, so
  `0x80..0x8F` is a property of the data and not a rule the code enforces.
- `func_0801344C` gave the font: bitmaps at `data_08433330[][128]`, widths at
  `data_084966B0[]`. Both addresses then checked against each other and the ROM.
- `func_080142DC` showed numbers are built from glyphs `0x118`-`0x121`, which
  is part of what exposed our wrong digit mapping.

**This is the single most valuable thing about the repo for us: it decompiles
the consumers of the data we are decoding.** Reading the loader beats scanning
bytes, every time it has come up.

---

## 3. ffta-recomp (james2doyle) - the PC port already exists

`github.com/james2doyle/ffta-recomp`. 67 stars, 457 commits, 13 open issues.
A **static recompilation** - not a decompilation - built on `gbarecompx`, a
fork of gba-recomp. Described by its author as an experimental preview.

- Builds for Linux x64, Windows 10+ x64, Steam Deck / SteamOS AppImage, and
  Android 9+ arm64 APK.
- **Requires your own ROM at runtime**, hash-verified at launch, path cached in
  `rom.cfg`. BIOS is a clean-room `emibios`, not a Nintendo dump.
- Claims validated widescreen up to 448 px, a shader stack (MMPX, sharp
  scaling, pixel grid, LCD grille, LCD boost, dither, deband), frame
  interpolation, save states, 2-10x fast-forward, a "No Laws" cheat, and GBA
  screen simulation modes.
- **Licence: PolyForm Noncommercial 1.0.0.**

**Why this matters to us.** When we discussed a downstream port in the Ship of
Harkinian mould, this is the thing that already exists - and it took the
*recomp* road, which confirms exactly what that road's ceiling is. The ROM is
still required and hash-verified, so the enhancements are all presentation:
widescreen, shaders, scaling. **No asset replacement, no new renderer, no
format changes.** A modded ROM will almost certainly fail its hash check.

The decomp road is the only one that reaches a true port, and it is the one
that is blocked on licence and on the C not yet being the program.

---

## 4. FFTAUtils (spiiin) - abandoned, and we have passed it

`github.com/spiiin/FFTAUtils`. 4 stars, 1 fork, **14 commits**.

**Dates settle this one.** First commit 24 Feb 2014, last commit **2 Apr
2014** - dormant for about 12.5 years. **No LICENSE file and no licence in the
sidebar.** Unlicensed and abandoned, by an author who has not touched it since
2014, so asking for a licence is not a realistic route either.

Contents, from the listings and commit messages (file contents not read):

| Folder / commit | What it is |
|---|---|
| `FFTA_MapEditor` | WinForms (inferred from `Form1.Designer.cs`, `Form1.resx`), with `LZ77.cs`, `LZSS.cs`, `LZWEncoder.cs` |
| `Compressors` | a single binary, `GBAmdc.exe`. No source |
| commit messages | "map 0 renderer (some params hardcoded for now)", "height map test renderer", "decoder for arrange data array", "maps params printer", "gbamdc compressor" |
| Mar-Apr 2014 commits | convert exported map data to **CadEditor** format (spiiin's generic level-editor framework) |

**Does it cover anything we want?** Only things we have already done, and done
further:

| | FFTAUtils | here |
|---|---|---|
| map rendering | "map 0 renderer, some params hardcoded" | all **162** maps, BG entries resolved **99.781%** |
| height map | test renderer | full terrain grid, 16x16 cells, cross-checked against spawns (2,849/2,850 on real terrain vs an 89.67% chance baseline) |
| compression | `GBAmdc.exe`, binary only | both codecs in Python with a **compressor** landing within +0.1% of the game's own on all 162 tile resources |
| text / dialogue | none | full codec, exact inverse over 2,892 entries |
| script engine | none | 114-opcode table, archive, dialogue opcode |
| encounters / units | none | 442 records, 2,850 placements |
| font | none | 3,175 glyphs rendered, 257 named |

**Answer to "can we go faster by referencing it": no.** There is no code worth
taking (unlicensed, 2014 WinForms, one undocumented binary), and nothing in it
addresses what is actually left here - relocating the dialogue archive, and
audio.

The one idea worth keeping is architectural, not code: it exported its data
into **CadEditor**, an existing generic level-editor framework, instead of
writing a GUI from scratch. If a map editor is ever wanted here, targeting an
existing editor's format is worth weighing against building one. That is a
design observation, not reuse.

---

## 5. Data Crystal wiki - the only public data documentation

`datacrystal.tcrf.net/wiki/Final_Fantasy_Tactics_Advance`. Pages last edited
**24 Jan 2024**.

What it has:

- **ROM map**: a handful of offsets - days per month at `0x036102`, Square Enix
  logo tileset pointers, title-screen background pointer, and the map 0 pointer
  block at `0x08569104`. Sections read "More to be added...". It is scattered
  offsets, not a spec.
- **Maps**: the most useful page. `struct FFTA_map`, 0x58 bytes, offsets
  relative to `0x08569104`; field list (graphics `0x00`, arrangement `0x04`,
  palette `0x0C`, height map `0x10`, animation `0x14`...); the tile format as
  `{Height, Permissions}`; RAM locations.
- **Compression formats**: the generic decompressor around `0x0801F100`, the
  type byte (`0x10`, `0x01`, `0x11`), and a full C# LZSS decompressor.
- A **TBL** (text table) page exists and has **not been read yet** - it is the
  one page that might overlap our character encoding. Worth checking.

**That claim was wrong, and the correction matters.** The three pages above are
in the `/` namespace; there is a second set in the `:` namespace, reached from
the game's index page, and I had not looked at it. `:Strings`, `:Scripting` and
`:String_Tables` (all last edited 24 Jan 2024) are substantial. So Data Crystal
**does** document the message encoding and the script engine, and the survey
below is the corrected version.

- **`/TBL`**, the page the index calls "Text table", is a **stub** - one line of
  template text pointing at `:Strings`. No table, no byte values.
- **`:Strings`** documents the character encoding: `0x8X 0xXX` printed
  characters in rows `800x`-`812x`, the `0x40` control prefix, a control-code
  list, the `0x32` LZSS string header, the `0x01` single-byte mode, CRN data at
  `0x0855128C` with pointers at `0x085516D0`, and character names at
  `0x08566A00`.
- **`:Scripting`** documents **75 opcode rows** with descriptions and operand
  meanings - set map, place character, move character, camera, fade, BGM,
  weather, show clip, show message box.
- **`:String_Tables`** gives four table addresses with pointer counts.

What it still does not have: nothing on the **encounter/unit tables**, nothing
on the **font or glyph bitmaps**, no **ROM address or pointer table for the
script archive** (only operand values), and no **terminator** for a script.

### What came out of reading it

Everything below was checked against the ROM before being believed. The wiki
won some and lost some, and so did we.

**Confirmed, independently, in both directions:**

| | wiki | ours | verdict |
|---|---|---|---|
| digits | `0x80 0xA6`-`0x80 0xAF` | `0xA6`-`0xAF` | agree - and this independently confirms the digit fix that replaced our wrong `0x30`-`0x39` |
| `0x01` single-byte mode, byte-1 | yes | `text.py` already had it | agree; `text.decode(0x08566A00)` returns `Arthur` |
| control prefix `0x40` | yes | yes | agree |
| 11 control codes | gives **meanings** | we had only **widths** | their meanings fit our widths exactly: `0x6E` newline, `0x73` space, `0x74 0xXX` delay, `0x72 0xXX` CRN, `0x25 0xXX` party name, `0x3E 0xXX` custom space, `0x61` wait, `0x63` clear, `0x70` next-page icon, `0x53` choice |
| universal strings | 767 pointers | 767 | agree |
| item/location names | 753 | 753 | agree |
| mission names | 512 | 512 | agree |
| random names | 725 | 725 | agree |
| dialogue opcode | `0x0F`, length 4 | `0x0F` found independently | agree |
| 72 opcode lengths | documented | read from the ROM table | **67 agree, 5 differ** |

**Where we are right and the wiki is wrong.** The five disputed lengths are
`0x16` (ours 3, theirs 1), `0x2B` (5 / 9), `0x2E` (8 / 7), `0x3C` (6 / 2) and
`0x65` (5 / 2). `func_08122ABC`, the script dispatcher, settles it:

```c
const CommandEntry *entry = &table[*command];
result = entry->handler(state, command);
state->position += entry->length;
```

with `typedef struct { u16 length; CommandHandler handler; } __attribute__((packed)) CommandEntry;`

That is a packed 6-byte entry with the length at offset 0 - exactly how
`opcode_lengths()` reads it, and exactly how the engine advances. Our five are
read correctly from the structure the game itself uses, so the wiki's five are
transcription errors. Their other 67 are a free cross-check on ours.

**Where the wiki's silence is informative.** The same dispatcher has **no
bounds check** - it indexes `table[*command]` for any byte, and loops only
while a handler returns `0x110`. So there is no terminator opcode: a script
stops when a handler returns something else. Our `END = 0x02` is an
approximation of that, not the mechanism.

**A wrong turn, recorded.** Our disassembler walks 181 of 213 distinct scripts
to `0x02` (85.0%); of the 32 failures, 31 stop on `0xFF`. I tried to call
`0xFF` a second terminator, and the first test seemed to agree - adding it took
"clean walks" from 62.2% to 99.1%, and real lengths reached `0xFF` 84 times
where 300 random length tables averaged 8.6 and never passed 27. Both figures
were artifacts. The 99.1% came from excluding `0x02` as a stop, so walks ran
past their real end; and `0x00` is 18.5% of bytes in that region, so with
`0x00` alone **random lengths beat the real table, 72.4% to 60.1%** - the test
had negative discriminating power. The extent check then failed for every
candidate: even the known `0x02` is followed immediately by another script
start only 8 times in 154, because slots are shared and not laid out in
address order. And the dispatcher shows `0xFF` would index 255 entries into a
114-entry table and jump through garbage. **So `0xFF` is not a terminator; the
31 scripts that reach it are being mis-walked.** Our real figure is 85.0%, not
99.1%, and the remaining 15% is an open problem rather than a solved one.

### Two things it gave back to us

- **The terrain permission byte.** Data Crystal documents `0x00` walkable,
  `0x01` impassable, `0x02` water, other values non-selectable. We had the
  cell flags listed as undecoded with 7 observed values (0, 1, 2, 3, 4, 8, 9),
  so this names **3 of our 7**. Worth folding into `docs/formats.md`.
- **163 vs 162 maps.** Data Crystal says 163 maps indexed `0x00`-`0xA2`; we
  have 162. Checked: record 162 (`0xA2`) reads `arr=+0x20380000`, which is
  garbage, and records 0-161 are all plausible. The table holds **162
  records**. The two agree once you notice map ids are **1-based** with
  `0` meaning "no map" - 163 id values, 162 maps. Our count stands.

---

## Where each project sits

| | code | data formats | writes a modded ROM | runs the game | licence |
|---|---|---|---|---|---|
| gba-recomp | translates it | - | - | **yes, headless** | MIT / Apache / CC0 |
| fftadecomp | **recovers it as C** | - | no, refuses a changed function | rebuilds the original | **none** |
| ffta-recomp | translates it | - | - | yes, as a PC/Android port | PolyForm NC |
| FFTAUtils | - | maps only, 2014 | unknown, abandoned | - | **none** |
| Data Crystal | - | maps, compression | - | - | wiki |
| **this project** | - | **the data side** | **yes, verified** | via gba-recomp | ours |

The gap this project sits in is real: **fftadecomp has the code and almost
nothing on data formats** - its `files/` directory is 25 MB of
`code_XXXXXX_YYYYYY.bin` blobs, bytes that have not become code, linked back in
verbatim. Its byte coverage is stuck at 81.06% while its function coverage is
94.79%, and much of that gap is data. We have the data.

---

## Provenance rules this project follows

1. **fftadecomp: read for facts, never copy the C.** Every fact is re-verified
   against the ROM before it enters our tools. The interim grant in issue #350
   covers private use only.
2. **FFTAUtils: do not copy.** Unlicensed and abandoned.
3. **Data Crystal: facts, with attribution.** A wiki of ROM offsets is
   reference material; cite the page when a fact comes from it rather than from
   our own measurement, so the two never get confused.
4. **gba-recomp: licensed, usable.** MIT/Apache. We only invoke its CLI and
   read its docs; no code is vendored.
5. When an external fact and our own measurement disagree, **measure again and
   write down which won** - that is how both the map count and the terrain
   flags got resolved above.

---

## Open items to re-check

- Data Crystal's **TBL page** - the only public thing that might overlap our
  character encoding, and the place to see whether anyone else has the digits
  wrong at `0x30`-`0x39` the way we did.
- **fftadecomp issue #350** - whether a real licence ever lands. Until then the
  decomp road stays closed at publication.
- Whether **ffta-recomp** will load a modded image, or whether its launch hash
  check rejects one outright. Untested; we have no reason to need it, since
  `recomp frames` takes any image.

## ffta-composer (hitsmaxft) - a browser scene and dialogue editor

`github.com/ffta-decomp/ffta-composer`, vendored at `vendor/ffta-composer`,
read 2026-12-18. **GPL-3.0-only** with an attribution notice. No code of it is
in this repository; copying any would bring its licence and notice with it.

Its `docs/scene-vm.md` describes all 114 scene opcodes. What we took, each
re-checked against the ROM:

- a script is read by extent, trailing `0xFF` is padding, and `0x17` ends a
  script (`formats/scripts.md`, "Where a script ends"; our figures match its 207
  programs and 34,395 instructions);
- the list of opcodes with relative targets (`0x19`, `0x64`..`0x71`).

Our opcode names (`formats/scripts.md`, "The 114 opcodes") were written from our own
disassembly of the handlers, after reading their table, which served as a
second opinion on what the handlers do. Their names and wording are not copied.

It inserts dialogue by jumping to the tail and back (`src/insertion.mjs`); we
recompute jumps from labels instead. Not yet checked, worth reading next:
native two-way choices (`0x71`), and spare
scene ids 234..239.

## ffta2-editor (FFTA2, Nintendo DS)

Vendored at `vendor/ffta2-editor`; MIT, (c) 2025 Rurusachi. It uses devkitPro's
`ndstool` to unpack and repack the ROM and parses every game format in Java.
Jobs, abilities, items and missions are read from data tables; what an effect
id *does* is game code it never reads, and effect, element and flag names are
typed in by its author.

Carries over to GBA: the element order (Fire, Wind, Earth, Water, Ice,
Lightning, Holy, Dark). Does not: charset, string tables, effect numbers, the
four-field effect slots.
