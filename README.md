# FFTA-MOD

Tooling to extract and (eventually) rebuild the data of **Final Fantasy Tactics
Advance** (GBA), aimed at authoring a new campaign on the game's own maps and
art.

Everything here is written from documented facts about the ROM's formats. It
reads a ROM you supply; no game data is included.

**[`docs/progress.md`](docs/progress.md) is the scoreboard** - the fifteen
things a new campaign needs, which are done, which are boot-tested, and what
is still in the way. Start there if you want the state of the project rather
than how to run it.

## Requirements

- Python 3.8+ - **standard library only** for extraction (the PNG writer is
  ours; Pillow is not needed)
- A Final Fantasy Tactics Advance (USA) ROM you dumped yourself, SHA-1
  `4ac05441f4de70a4ec3dd932116346c61b8783d9` (16 MiB, `AFXE`, version 0)

Every address in this repo was derived against that exact image. Against any
other revision the offsets point at the wrong bytes, so `extract_all.py` checks
the hash first and refuses to continue.

`capstone` is needed only for `tools/disasm.py`, which is for further
reverse-engineering, not for extraction.

## Run it

```sh
python tools/extract_all.py "path/to/Final Fantasy Tactics Advance (USA).gba"
```

Each stage prints what it produced and compares against the figures from our
known-good run, so you can tell immediately whether you got the same thing.

Tests live in `tests/`; the tools never import from them. One line per suite:

```sh
python tests/test.py all           # round trips and checks
python tests/test.py all --boot    # also boots images in gba-recomp
```

For the write side:

```sh
python tests/selftest.py "path/to/Final Fantasy Tactics Advance (USA).gba"
```

That makes real edits, emits both patch formats, and re-reads the modified ROM
with the same readers. It never writes to your ROM, and it does not run the
game.

To edit dialogue, dump it, change the text lines, and check it still encodes:

```sh
python tools/dialogue.py dump "path/to/rom.gba" assets/text/dialogue.txt
python tests/text_roundtrip.py "path/to/rom.gba"

Cutscene scripts, the same way:

```
python tools/scriptasm.py "path/to/rom.gba" dump
python tests/script_roundtrip.py "path/to/rom.gba"
python tools/scriptasm.py "path/to/rom.gba" apply --rom-out build/script.gba
```

Jobs, abilities, items and missions go through a spreadsheet, and saves can be
inspected or edited:

```
python tools/stats.py    "path/to/rom.gba" dump  assets/stats
python tools/stats.py    "path/to/rom.gba" apply assets/stats build/mod.gba
python tools/savefile.py info "path/to/rom.sav" --rom "path/to/rom.gba"
```

`docs/code-map.md` lists which game routine handles what.

`scriptasm.py` reads opcode lengths from the ROM's own dispatch table and
refuses to load if any operand layout it names disagrees with that table, so a
wrong field spec is a startup error rather than silent corruption. An extent is
sliced by pointer, not by its first `0x02` - 41% of the archive lies past
those. An unedited document rebuilds the source ROM byte for byte; a
one-instruction edit moves exactly the bytes it should. And the edit reaches
the screen: doubling the opening script's waits makes frame 3,600 draw
`He didn't wa` where the original draws `What's yo`.
```

`text_roundtrip.py` is the proof the codec is an inverse: every format-0
message in the ROM, decoded to text and encoded back, compared byte for byte,
plus twelve negative controls that must fail.

### Writing content that is longer than the original

Everything above edits in place. To write a line, or a scene, that does not
fit where the old one sat, the archive holding it has to be rebuilt somewhere
with room and hooked up again - which works because each of these archives is
reached through exactly one pointer literal, and every offset inside it is
relative to its own base.

```sh
python tools/dlgarc.py "path/to/rom.gba"          # structure + self-proof
python tools/make_mod.py "path/to/rom.gba" build dlgwreck dlgmoved dlggrow
python tests/boot_test.py "path/to/rom.gba" build --demo --sav build/blank.sav \
       --frames 3720 --frames 9000
```

**This is done and it is on screen.** The opening line grew from 63 bytes to
117 - a third line of text the original had no room for - and the game drew
it. The whole cutscene archive took 3,728 bytes of new script space across all
233 scripts and played byte-for-byte identically. In both cases the original
archive was **wiped to `0xFF` first**, so the relocated copy is the only one
that could have been read.

And you write it from the text dumps, not from Python:

```sh
python tools/dialogue.py  dump  "path/to/rom.gba" assets/text/dialogue.txt
#   edit any line to any length
python tools/dialogue.py  apply "path/to/rom.gba" assets/text/dialogue.txt \
       build/mod.gba

python tools/scriptasm.py "path/to/rom.gba" dump  -o assets/scripts/cutscenes.txt
#   add instructions anywhere; jumps are written as @labels
python tools/scriptasm.py "path/to/rom.gba" apply -i assets/scripts/cutscenes.txt \
       --rom-out build/mod.gba
```

Each decides for itself whether the edit fits where it sits or needs the
archive moved. Jumps in a script dump are labels, so they follow an inserted
instruction; a jump typed as a number makes `scriptasm` refuse an insertion in
the *middle* of that extent. `selftest.py` section [7] checks that this cycle produces bytes
**identical** to `dlggrow` and `scriptgrow0` - the two images that were run in
an emulator - so the authoring path inherits their boot test rather than
needing one of its own.

The control is the part that makes those claims mean anything. `dlgwreck`
wipes the dialogue archive without relocating it: the game freezes mid-scene
with the portrait up and no bubble, the same frame at 3,600 and at 9,000. The
archive is therefore live in exactly the frames the other images are judged
in, so `dlgmoved` matching the original cannot be explained by nothing having
read it.

To actually run one, you need [gba-recomp](https://github.com/)'s CLI - its
`recomp frames` boots an image headlessly and prints a frame hash plus boot
diagnostics:

```sh
python tools/make_mod.py  "path/to/rom.gba" OUTDIR
python tests/boot_test.py "path/to/rom.gba" OUTDIR --demo --sav "path/to/rom.sav"
```

`make_mod.py` writes one `.gba` per mechanism, **including two deliberately
broken controls**; `boot_test.py` runs them all and compares against the
unmodified ROM. Read the note in `boot_test.py` on what a matching hash does
and does not mean before trusting a green result - the first version of this
test passed everything and was measuring nothing.

## What you get

| Path | Contents |
|---|---|
| `assets/maps/` | 162 battle maps rendered to PNG, correct palettes |
| `assets/terrain/` | 162 gameplay grids as JSON - 16x16 cells of height + flags |
| `assets/tiles/` | 162 tilesets |
| `assets/palettes/` | 162 palette sets, BGR555 converted to RGB |
| `assets/blobs/` | 783 BIOS-LZ77 blobs, plus an index |
| `assets/text/` | 3,220 strings in 9 tables, plus the dialogue archives |
| `assets/encounters/` | 442 encounters, 2,850 placed units with job, level, position, equipment, and each encounter's map |
| `assets/scripts/` | 199 cutscene scripts disassembled, dialogue resolved to bank and index |
| `assets/portraits/` | 103 character portraits, 8bpp, 48x56 to 64x104, all in colour |
| `assets/sprites/` | 248 unit battle sprite sets, 34,714 frames, as contact sheets |
| `assets/audio/` | 285 MP2K samples as WAV, and an index of all 454 songs |
| `assets/manifest.json` | per-map tileset, palette, tile type and tile base |

`docs/related-work.md` covers the other projects in this space - the matching
decompilation we read for facts, the recompiler we test with, the PC port that
already exists, and the public wiki - with what each one does and does not
cover, and the licence position on each.

`docs/formats.md` documents every format, with the address and the function in
the ROM each fact came from.

## The individual tools

| Script | Purpose |
|---|---|
| `ffta_lzss.py` | FFTA's own LZSS codec (tile graphics, compressed messages) |
| `lz77.py` | BIOS LZ77 (palettes, map streams, 783 blobs) |
| `terrain.py` | the 16x16 gameplay grid |
| `bglayer.py` | rebuilds the 64x64 BG tilemap from its dictionary compositor |
| `render_maps.py` | tilemap + tileset + palette + animation tiles -> PNG |
| `text.py` | character encoding and the string-pointer tables |
| `messages.py` | the dialogue archives |
| `encounters.py` | encounter records and unit placement |
| `script_vm.py` | both script opcode tables and a script disassembler |
| `cutscenes.py` | the cutscene script archive, event directory and dialogue opcode |
| `find_callers.py` | every call site of a ROM function, and the index it passes |
| `find_text.py` | scans the whole ROM for string tables |
| `disasm.py` | Thumb disassembly, for the parts no decompilation covers |
| `build.py` | **write side** - edit the data, relocate, repoint, emit a patch |
| `patch.py` | **write side** - IPS and BPS writers, each with an applier |
| `tests/selftest.py` | **write side** - edits a ROM, patches it, reads the result back |
| `make_mod.py` | **write side** - emits `.gba` variants, one per mechanism, plus controls |
| `tests/boot_test.py` | **write side** - boots them all headlessly and diffs against the original |
| `ppm2png.py` | converts a `recomp frames` capture to PNG |
| `font.py` | renders the 3,175 glyph bitmaps, which is how the glyphs got names |
| `arcfmt.py` | the two archive containers, their self-checks, and the 'A7' codec |
| `portraits.py` | the 103 character portraits: tiles at `0x083E105C`, OAM frames at `0x08417F88` |
| `sprites.py` | the 248 unit battle sprite sets: tiles at `0x0869B89C`, OAM at `0x08852E7C` |
| `audio.py` | MP2K: the song table at `0x0814BB48`, its voice groups, and the PCM samples |
| `textcodec.py` | **write side** - text to bytes and back, the inverse of the reader |
| `dialogue.py` | **write side** - exports every message to one editable file |
| `tests/text_roundtrip.py` | **write side** - proves the codec over the whole corpus |
| `scriptasm.py` | **write side** - cutscene scripts to text and back; `dump`, `check`, `apply` |
| `tests/script_roundtrip.py` | **write side** - proves the assembler over every extent |
| `dlgarc.py` | **write side** - takes the dialogue archive apart so messages can change length |
| `literals.py` | finds every pointer into a region, by confirming a PC-relative load reads it |
| `laws.py` | laws, calendar, law cards, judges; `dump` / `apply` |
| `worldmap.py` | world map tables; `dump` / `apply` |
| `battles.py` | which battle happens: entries, offers, encounter records (`assets/battles/`) |
| `flags.py` | where every story flag and variable is used |
| `icons.py` | item and UI icons as PNG |
| `screens_export.py`, `screens_import.py` | world map, title, menu and ending pictures as PNG, and back |
| `probe_*.py`, `diag_bg.py` | the diagnostics that settled each question below |

## What we got wrong, and how we found out

Most of the time on this went into a handful of wrong turns. They are recorded here
because each one looked right for a while, and because the diagnostics that
caught them are in `tools/` and can be re-run.

**Drawing the two BG layers in the wrong order.** `render_maps.py` composited
layer 0 first and layer 1 over it. It is the other way round: **layer 1 is the
ground, layer 0 the props.** The opaque ground therefore covered the trees, the
snowman, the snow mounds, the fences and the scarecrow on every map - only
props that happened to sit where layer 1 was empty survived, which made the
output look almost right. **All 162 maps have content on both layers, so all
162 were wrong.** It was caught by comparing a rendered map against a
screenshot of the real thing, then rendering each layer on its own: layer 0
turned out to be exactly the missing objects. The same fix corrected a second
bug - colour index 0 was treated as opaque on the lower layer, which painted a
magenta fringe along each map's border, because palette 3's colour 0 really is
`(248, 0, 248)` in the ROM. Index 0 is transparent in every palette on both
layers, as on the hardware. Note the resolve-rate check in `extract_all.py`
stayed green throughout at 99.781%: it reads the tilemap buffer, not the
picture, so it could never have caught this.

**Publishing an obstacle that was our own misreading.** The dialogue archive's
documented blockers included "per-bank offsets are u16, so a bank cannot exceed
64 KB - one bank has **288 bytes of headroom**". That 288 came from bank 61,
which is reached as a message bank but is not one: read as a u16 slot table it
yields 240 decode errors in its first 400 slots, and its "offsets" are plainly
u32 values whose high half counts 3, 3, 3, 4, 4 as you walk it. The largest
offset in a bank that *does* decode is `0x4104`, so a real bank has about 48 KB
of headroom. A measured number is not a checked one, and this one had been
sitting in the docs as a reason not to attempt the work.

**Writing a reader stricter than the ROM.** `_implied_count()` required every
offset in a self-relative table to be a multiple of the table's entry width.
Nine of the story archive's 63 bank offsets are even but not 4-aligned, so the
walk aborted at bank 37 - and still returned 63, because by then it had already
recorded the minimum. The right answer by luck. Relocating the archive shifts
those banks by an odd multiple of 2, the luck runs out, and the walk reports
one bank instead of 63. What makes this one worth recording is the order it
happened in: the relocated images had **already booted and played correctly**
when our reader declared them broken. The emulator was right and the tool was
wrong.

**A dummy record that was live data.** The encounter table is indexed from 1,
so the 0x28 bytes at its base look like an unused slot 0 and the first
relocation copied them and wiped the original. Everything passed: the game's
own reader found all 442 records through the repointed literals, and the
unit-pointer invariant that pinned the table in the first place still held
exactly. Diffing the read-back against the original record by record is what
caught it - encounters 440, 441 and 442 had lost their coordinate lists,
because slot 0 is not a record at all but coordinate data that five absolute
pointers reach. The lesson is about which check found it: the invariant and
the structural reads both passed, and only comparing *every field of every
record* against the source disagreed.

**Eleven messages that were never in the game, and we were writing to two of
them.** A dialogue slot holding `0xFFFF` is unused. `dlgarc.py` had always
skipped those; `dialogue.py`, `text_roundtrip.py` and `messages.read_bank` had
not, and `bank + 0xFFFF` lands in whatever follows the bank - so each one
decoded as the *tail of a real message in the next bank*. `story 9:9` read as
`decision.@a@c@0`. They looked like messages because they were messages, just
not that slot's. 53 sentinel slots plus 13 pointing into their own slot table;
11 survived the codec and reached the editable dump. The dump is 2,881
messages, not 2,892 - and the count of format-0 entries that *fail* to decode
drops from 53 to 5, because most of our "unreadable messages" were phantoms.
Worse, `make_mod.py text` was writing to two of them, one of them landing in
the middle of a **format-1** entry, the one format the codec refuses to touch.
That image had been boot-tested and passed: the corruption is nowhere near the
opening scene. Found by relocating the archive a second time - moving it
changes the bytes after the last bank, so seven of the eleven changed with it
and the readers stopped agreeing with each other.

**A reader pinned to where the archive used to be.** `cutscenes.raw_scripts()`
and `dlgarc.banks()` both default their `end` to where the structure stops in
the shipped ROM. Follow the literal into a relocated archive and that default
is *below* the whole thing: one raised a `KeyError` three frames deep, the
other silently returned the last bank as zero bytes. The silent one is the
dangerous half. Nothing in this ROM stores where a structure ends - that is
the extent rule the whole project runs on - so a moved archive genuinely
cannot be walked without being told its size. Both now say that instead of
guessing. This is the fourth time the thing that was wrong turned out to be
our reader rather than the ROM.

**Assuming assets are BIOS LZ77.** The obvious first guess - scan for the `0x10`
header - found **0 of 174** candidate segments. Tile graphics use FFTA's own
LZSS codec instead (`func_0800543C`). Only palettes and some map streams are
BIOS LZ77. `probe_assets.py` is the probe that showed this.

**Trusting the `asset_gfx` labels** in a third-party ROM map. Several of those
segments disassemble as plain Thumb code (`cmp r0,#0x40` / `beq` / `strb`) -
they are false positives from an entropy heuristic. Look at the bytes.

**Taking `tiles_offset` for the tilemap.** It is the tile *graphics*. The
logical map is 16x16 cells reached through `unknown_10`; the 64x64 grid in the
loader is the VRAM BG surface, a third thing again. Decoded sizes that refuse to
match your model (here: 5,408-20,448 bytes against an expected 16,384) are the
signal to go back and read the loader.

**Assuming symmetry between sibling fields.** `unknown_04` and `unknown_08` look
like a matched pair of BG layers. They are not: `unknown_08` goes to a different
buffer entirely (`data_0200D1A0`, via `func_0801EFB0`), and compositing it into
the BG map produced a screen of noise. Only `unknown_04` feeds the BG map.

**The tile base.** After fixing the above, exactly half the maps still rendered
as noise. A type `0x22` tile resource is loaded at a non-zero VRAM offset, so
every BG tile index needs `dest/32` subtracted. Worth noting: applying this fix
made the out-of-range *statistic* slightly worse (3.075% -> 3.727%) while the
images went from noise to clean terrain. Trusting the number over the picture
would have reverted a correct fix - render and look.

**Reading a weak statistic as a result.** An encounter field spanning 1..162 -
exactly the battle-map count - put 89.5% of spawn coordinates on occupied
terrain. That looked like a finding until we computed the baseline: averaged
over *all* maps the figure is 85.9%, so the lift was 3.6 points. Maps fill ~60%
of the grid, so on-terrain is a near-useless test at that resolution. We
retracted the claim. Always compute what chance would give you before believing
a percentage.

**Framing a table 0x28 bytes at a time from the wrong byte.** The same table was
read from `0x0854CD8C` because a ROM pointer sat at +0x1C there. The real base
is `0x0854CD54` - fftadecomp's own symbol, which we had dismissed because it
"gave 0 records" under the wrong field layout. Being 0x38 off meant every record
straddled a boundary, and it still passed the checks we had, because the fields
we were comparing happened to shift together. What finally pinned the boundary
was a check with no slack in it: **the gap between consecutive unit pointers
must equal `count * 0x30`, and it does, for all 441 consecutive pairs.** Prefer
one exact invariant over several approximate ones.

**Guessing at a format instead of reading the code that consumes it.** Two
statistical attempts at the encounter-to-map link failed, and a third attempt
was going into brute-forcing an archive layout. The link came out in minutes
from a different angle: scan the ROM for Thumb `BL` pairs targeting the state
setter, and see which call sites pass index 7. Two do, both in a function
fftadecomp never decompiled, and reading it gave the answer outright - the map
is record field `+0x02`, and a cutscene opcode can override it. `find_callers.py`
is that scan. **fftadecomp being 94.79% matched means the function you want may
simply not be there; the ROM still has every call site.** The confirming
statistic came afterwards, and it is not close: 99.96% against an 89.67%
baseline.

**Expecting 32-bit pointers to the dialogue.** A full-ROM scan found only 35
pointing into the ~415 KB of dialogue. The archives index messages with **u16
offsets relative to the archive base**, and the story archive is two-level: u32
bank offsets, each bank a u16 message table.

**Believing a scan because it had a control.** Hunting the cutscene archive, a
whole-ROM scan for byte runs that parse under the 114-opcode table pointed at a
396 KB block, and a shuffle control seemed to back it: 70.6% of offsets started
a 40-instruction parse, against 22.5% for the same bytes shuffled. The block is
4bpp tile graphics - **17 distinct byte values, every nibble in 0..3**. With 114
of 256 byte values being valid opcodes, "it parses" is nearly vacuous, and the
shuffle lift came from runs of transparent zeros. A control rules out one null
hypothesis, not every one. The archive was then found in minutes by reading the
loader `func_0812237C`, which the decompilation had covered all along - the same
lesson as the map link, learned twice.

**Writing a gate whose own control beats it.** The write side refused to build
at all, reporting "326 literals point into the arena". The check scanned every
4-byte window of the code region for values in the arena range - but most of
those windows are instructions, not literals, and a Thumb instruction pair
reads as a plausible pointer often enough to swamp the signal. The same scan
over equally sized windows covering regions that are definitely in use returns
1,080 to 2,061. **326 was below the test's own control.** The gate is now the
exact, checkable property - every byte of the arena is `0xFF` in the source ROM
- and the reference count is reported with its baseline attached instead of
being asserted on. The habit that caught this is the same one from the
encounter-to-map link: compute what the test says about data you already know
the answer for.

**Breaking the invariant that proved the format.** Relocating one encounter's
unit list made `check_layout()` fail on the modified ROM, because packing the
lists back to back is what makes consecutive unit-pointer gaps equal
`count * 0x30` - the very property that pinned the table boundary. Whether the
game relies on it is still not established; every record carries an explicit
count. But the fix was cheap, so `commit_units()` rewrites all 442 lists
contiguously rather than bet on it. **If an invariant was good enough to
identify the format, treat it as load-bearing until you know otherwise.**

**Concluding "not reachable" from an incomplete call graph.** Searching for the
dialogue opcode, reverse reachability from the text subsystem returned **zero**
of the 114 handlers - twice, including once with 16,481 properly derived
function boundaries. The conclusion "the engine is decoupled from the text
system" was right; "so the call graph cannot find it" was wrong. The engine
dispatches through tasks, and a function pointer stored as a literal is not a
`BL`, so those edges simply were not in the graph. Adding 859 edges from
function-pointer literals in the code region made exactly two handlers light
up, one of which was the answer. **A reachability result is only as good as the
edge types you modelled - say which ones you left out.**

**Asserting a value that was already there.** The write-side selftest set
encounter 20's map to 7 and then checked that it read back as 7. Encounter 20
ships as map 7, so the edit changed nothing and the check could not fail. It
sat there green through every run. It surfaced only when `make_mod.py` printed
"0 bytes differ" for an image that was supposed to contain an edit. Both
scripts now refuse to run an edit whose new value equals the old one. **A test
that cannot fail is not a weak test, it is not a test.**

**A boot test with no power.** The first emulator run booted four modified
images and all four matched the original frame hash exactly. That reads like a
pass. Then the same run was done with `wreck.gba` - the **entire 112 KB
cutscene archive overwritten with `0xFF`** - and it matched too. Nothing reads
that archive during the attract loop, so the test could not have told a working
build from a destroyed one. Real power needed `--demo --sav` to reach content
that uses it; there `wreck` dies with CPU mode `Und` and a blank screen.
**Before believing a passing test, break the thing on purpose and check the
test notices.**

**A mapping that looked like ASCII and wasn't.** `text.char` put the digits
`0`-`9` at codes `0x30`-`0x39`, recovered by frequency analysis. It survived
every check for months because it is *almost* right - the letters around it
are correct, and nothing downstream could tell a digit from a kana. Rendering
the font settled it: those ten glyphs are hiragana, the real digits are at
`0xA6`-`0xAF` immediately before `A`, and the ROM's own number formatter
(`func_080142DC`) builds numbers from a third range again. 52 glyphs of
dialogue had been decoding as digits that are nothing of the kind.
**A result that matches a familiar pattern is the one to re-derive, not the
one to trust** - ASCII-looking offsets are exactly where a plausible wrong
answer hides.

**Three of four guesses survived.** Four glyphs had been named from their
context in otherwise readable sentences, and marked as inferred because that is
weaker than looking. When the font was rendered, `"` and `/` and `*` were
right and the ellipsis was a colon. That is roughly the hit rate context
deserves, and the reason to write down *how* a fact was established next to the
fact.

**Stray bytes that were the format.** The dialogue reader knew glyph banks
`0x80` and `0x81` and treated `0x82..0x8F` as stray bytes to step over. Stepping
over them desynchronises the walk, so letters get read as controls and controls
as letters - and because the damage looks like unknown control bytes, it reads
as "some of the format is still undecoded" rather than "the walk is wrong".
Reading all sixteen as `<bank><code>` took the corpus from 71.90% to 100% of
well-formed entries. **When a parser reports unknown values spread evenly over
the whole byte range at roughly letter frequencies, it is not finding unknowns,
it is lost.**

**A round trip that was 859 entries short.** With the codec written, decoding
and re-encoding every message disagreed on 859 of them - by exactly one
trailing zero byte. An entry decompressed from LZSS carries padding past its
terminator, so the message is what precedes the terminator and the rest belongs
to the compressor. The first instinct was to make the comparison looser.
Instead the padding got measured: 859 entries carry one byte, none carries
more, and every one of those bytes is zero. **A round trip that needs a
tolerance is telling you about a field you have not named yet.**

**A rebuild that was structurally perfect and 41% empty.** With the boot test
finally able to discriminate, a faithful relocation of the cutscene archive
froze the opening cutscene. The archive was rebuilt from disassembled
instructions, and the disassembler stops at the first `0x02` - but a script
does not end there. Across 229 of 232 consecutive pairs the first terminator
falls short of the next script's start, by 45,868 bytes in total. Everything
static still passed, because **the reader and the writer shared the
assumption**: the archive parsed, the event directory agreed pair for pair,
both patch formats round-tripped. Extents in this ROM come from pointers -
they did for the unit lists, the map archive and the message banks, and they do
here too. The old statistic "199 of 233 slots terminate on `0x02`" was measuring
where `0x02` bytes sit in the file, since a walk that overran its script just
continued into the next one. It is gone. **Self-consistency is not
correctness when one mind wrote both halves.**

**A near-miss invariant is a signpost, not a result.** The first dialogue test
asked whether each message id fits in its group's own bank: 24.6% violations
against a 36.1% permuted baseline. Better than chance, 0 of 200 permutations
matched it - and still wrong. The recurring value 248 in the operands was the
clue; `func_08009A90` routes ids at or above `0xF0` to a different, shared
bank. With that rule the violation rate was 1 in 1,201. The lesson is not to
stop at "significantly better than chance" when the hypothesis is an exact
invariant: **either it holds or you do not understand the format yet.**

**The exception we explained away.** That 1 in 1,201 was put down to our
message count, and 32 scripts that "did not walk" were written up as a
desynchronised 15%. Both were one mistake: `disassemble()` knew only `0x02` as
an end. `0x17` ends a script too, so those walks ran on into padding, and
everything after a first `0x02` was never read at all. Walking each script by
its extent gives 0 failures and 0 ids out of range. **When an invariant misses
by one, or a parser fails on a tidy minority, suspect the parser's assumption
before the data.** The pointer to this came from reading ffta-composer.

**Alignment that 16-byte tests could not see.** The script rebuild packed the
groups end to end, "because alignment buys nothing". The game reads each
group's table with a 32-bit load. Every boot-tested image had grown every
extent by 16 bytes, so the bases stayed aligned by luck; a 2-byte insertion
would have frozen the game, as the control in `tests/labels_test.py` does.
**A test that always grows by a round number does not test growth.**

Two smaller ones, for completeness: a module named `dis.py` shadows the standard
library's `dis` and breaks `capstone`'s import; and a probe script that runs at
import time will break any tool that imports it, so keep the
`if __name__ == '__main__':` guard.

## Provenance

Formats were established by reading [`shubshub/fftadecomp`](https://github.com/shubshub/fftadecomp)
and its toolkit for *facts* - addresses, struct layouts, stream grammars - and by
disassembling the ROM directly where that project has no coverage (notably
`func_0801F1A8`, `func_0801F2EC`, `func_0801F438`, which fall in an `.incbin`
gap). **That repository carries no licence**, so none of its code is copied
here; every codec and parser in `tools/` is our own implementation. If you plan
to redistribute work derived from it, ask its author for a licence first.
