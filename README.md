# FFTA-MOD

Tooling to extract and (eventually) rebuild the data of **Final Fantasy Tactics
Advance** (GBA), aimed at authoring a new campaign on the game's own maps and
art.

Everything here is written from documented facts about the ROM's formats. It
reads a ROM you supply; no game data is included.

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

For the write side:

```sh
python tools/selftest.py "path/to/Final Fantasy Tactics Advance (USA).gba"
```

That makes real edits, emits both patch formats, and re-reads the modified ROM
with the same readers. It never writes to your ROM. **It does not run the game:
no edit here has been tested on hardware or in an emulator.**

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
| `assets/manifest.json` | per-map tileset, palette, tile type and tile base |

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
| `selftest.py` | **write side** - edits a ROM, patches it, reads the result back |
| `probe_*.py`, `diag_bg.py` | the diagnostics that settled each question below |

## What we got wrong, and how we found out

Most of the time on this went into four wrong turns. They are recorded here
because each one looked right for a while, and because the diagnostics that
caught them are in `tools/` and can be re-run.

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

**A near-miss invariant is a signpost, not a result.** The first dialogue test
asked whether each message id fits in its group's own bank: 24.6% violations
against a 36.1% permuted baseline. Better than chance, 0 of 200 permutations
matched it - and still wrong. The recurring value 248 in the operands was the
clue; `func_08009A90` routes ids at or above `0xF0` to a different, shared
bank. With that rule the violation rate is 1 in 1,201. The lesson is not to
stop at "significantly better than chance" when the hypothesis is an exact
invariant: **either it holds or you do not understand the format yet.**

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
