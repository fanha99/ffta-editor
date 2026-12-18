# Writing back and testing

[All formats](../formats.md)

## Writing it back

`tools/build.py` edits a copy of the ROM in memory and returns a patch; it never
writes to your ROM file.

### Three structures, three strategies

| Structure | Pointers to it | Strategy |
|---|---|---|
| encounter table `0x0854CD54` | **31**: 27 to the base, 2 to record 1, 2 to record 29 | edit in place, or move all 31 to add records |
| map archive `0x08569104` | 29, all to the base | fixed stride; to move it, rewrite the offset fields ([maps](maps.md)) |
| cutscene archive `0x089A5D54` | 1 (`0x081223C0`) | rebuild, relocate, repoint |
| story dialogue `0x089C1484` | 1 (`0x08009A88`) | rebuild, relocate, repoint |
| story config `0x084E8FD4` | 1 (`0x080094B8`) | relocatable in principle, never run, so it may only shrink or keep its size |
| event directory `0x08A19970` | 1 (`0x08009A20`) | rebuild, relocate, repoint |

`tools/literals.py` counts the pointers. All relocations above except story
config have been boot-tested.

### Making a fixed-stride table longer

- Nothing bounds-checks an encounter or map index.
- Encounter record pointers (+0x04, +0x10, +0x1C) are absolute, so records need
  no rewriting when the table moves.
- **Encounter slot 0 is not a dummy:** it is coordinate data that encounters
  440..442 point into. Copy it to the new base and leave the original in place.
- The map table has 162 records (0..161); tile data follows immediately.

### Where it is safe to make a script longer

Anywhere, when jumps are labels (["Jumps and labels"](scripts.md#jumps-and-labels)).
With numeric jumps (old dumps), appending and prepending are safe but inserting
in the middle breaks jumps that span it; `scriptasm.growth_risk()` refuses that
unless `force`.

### Authoring: the dump-and-apply cycle

`dialogue.py apply` and `scriptasm.py apply` choose by themselves:

| | in place | relocated |
|---|---|---|
| dialogue | every edit keeps its length and is uncompressed | otherwise; then all story edits go through the rebuild |
| scripts | no extent changed size | any extent did |

`--no-relocate` forces in place. Format 1 text is refused.

9 of the 63 dialogue bank slots share one block, and slots 0 and 60 another.
`dlgarc.rebuild()` raises on edits that name two slots of one group.

### Free space

5,924,516 bytes of `0xFF` at `0x08A3991C`, ending before code at `0x08FE068C`.
`arena_clear()` refuses to build if the arena is not all `0xFF` in the source.

### Unit lists and an invariant worth preserving

Encounter record +0x04 points at the unit list, count at +0x00. In the original
ROM the lists are packed in record order (gap = `count * 0x30`). Whether the game
depends on this is unknown, so `set_units()` + `commit_units()` rewrite all 442
lists contiguously.

### The compressor

`ffta_lzss.compress()` round-trips all 162 tile resources, within 0.1% of the
original size. `set_tiles()` refuses a stream that grew.

### Patches

`tools/patch.py` writes and verifies IPS and BPS. Prefer BPS: it has checksums;
IPS also cannot address past 16 MiB or truncate.

## Running it

```sh
python tools/make_mod.py  "rom.gba" OUTDIR            # emit the variants
python tests/boot_test.py "rom.gba" OUTDIR --demo --sav "rom.sav"
python tests/selftest.py                              # edit, patch, re-read
```

Boot tests use gba-recomp's `recomp frames` (frame hash, CPU mode);
`tools/ppm2png.py` converts the frame. A crash shows CPU mode `Und` and a
one-colour frame.

- `--demo --sav` is needed: the attract loop never reads the cutscene archive.
- Every boot test needs a control that wipes the original data and must fail.
- Passing our own readers does not prove the game accepts an image: reader and
  writer can share a mistake.

Not yet shown: the edited script in the `make_mod.py` ladder is not reached by
the demo input. (Script edits were seen on screen separately, with a `wait`
change.)
