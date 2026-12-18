# FFTA (GBA) decompilations

[Back to index](../related-work.md). "Matched" means compiled C reproduces the
cartridge bytes. None of these builds a modified game from source alone.

## ffta-decomp/fftadecomp - `vendor/ffta-decomp-fftadecomp`

`github.com/ffta-decomp/fftadecomp`, last commit 2026-12-07.

- `reconstruction/` holds 5,475 matched modules (5,284 C files), with
  `address-index.csv` (5,618 named entries), `symbols.json` (9,269 addresses) and
  `source-index.json`. `undone/` holds unmatched candidates.
- Covers 5,306 of the 5,329 addresses in shubshub's `src/`, and 312 more.
  Part of it is imported from there, attributed per file.
- `tools/` has data codecs (MIT): missions, unit records, scene scripts, MP2K
  track events, `A7` graphics archives, map layouts.
- **Licence:** docs and metadata CC BY 4.0; `tools/` and `tests/` MIT. No grant
  for the recovered C, and the imports from shubshub have none upstream.

Checked: all 5,475 range hashes in `source-index.json` match our ROM, and each
source file matches its recorded hash. Not checked: that the C compiles to those
bytes (needs agbcc), and the codecs were not run as round trips.

Use it for:

- looking up a routine by address (start here);
- **new music**: `tools/mp2k_track_assets.py` defines the track event widths from
  the retail dispatcher. Its event parser ran over the 1,610 distinct track
  pointers in the song table without error (a weak check: it rejects little);
- **write sprites and tiles**: `tools/indexed_graphics_codec.py`, not yet
  compared with our formats.

## charlie-troy/ffta-decomp - `vendor/charlie-troy-ffta-decomp`

`github.com/charlie-troy/ffta-decomp`, last commit 2026-10-15. Aimed at modding
the battle AI. Only 173 functions matched, so its value is the documents.
**No licence.**

| Document | What it gives |
|---|---|
| `docs/mission-data.md` | mission fields, mission index `0x08563A70` |
| `docs/ai-findings.md`, `ai-case-rules.md`, `ability-table.md`, `turn-order.md` | enemy AI, a gap in our [status](../status.md) |
| `docs/unit-struct.md`, `unit-flags.md` | unit struct stats, status effect bits |
| `docs/job-table.md`, `item-table.md` | second opinion on [game data](../formats/game-data.md) |
| `docs/map-data.md`, `tools/map_data.py` | packed-block redirects and re-compression (for **new map slot data**) |

Facts that add to ours:

| Claim | Against the ROM |
|---|---|
| mission +0x0E days to finish once accepted; they give 6 bits (11..16) | holds, but the getter reads 8 bits (11..18); merged into [game data](../formats/game-data.md) |
| mission +0x34 = AP reward / 10 (our "unit unknown") | `0x080478F8` scales it like gil; the unit is not confirmed |
| `0x08563A70` byte +0 = world-map symbol, +1 = script trigger id | not checked; we read +0 as a location id |

Wrong: "formations do not exist as a table". Our encounter records hold the
units ([battles](../formats/battles.md)).

## shubshub/fftadecomp - `vendor/fftadecomp`, `vendor/fftadecomp-kit`

`github.com/shubshub/fftadecomp`, local copy of 2026-12-03, 5,329 `.c` files.
The base of our early work; `docs/formats.md` and `docs/code-map.md` cite it.
Its `asm/` lists the whole code region, including unmatched functions. The kit
is matching tooling we do not use.

- Its percentages cover the code region below `0x08150000`, not the 16 MB ROM.
- `tools/rebuild.py --compiled` refuses any function that differs from retail:
  a proof harness, not a mod pipeline.
- Compiler: agbcc.
- **No licence.** Issue #350: on 2026-11-26 shubshub offered one user an interim
  grant to use it; no permission to publish. Last checked 2026-12-13.

## jcollingj/ffta-decomp - `vendor/jcollingj-ffta-decomp`

`github.com/jcollingj/ffta-decomp`, last commit 2026-10-18. 346 matched
functions, mostly list, tree and allocator helpers; its `docs/MAP_RESEARCH.md`
says no map format is recovered. **No licence.** Nothing here we lack; its
SkyEmu control scripts are macOS-only and we boot-test with gba-recomp.
