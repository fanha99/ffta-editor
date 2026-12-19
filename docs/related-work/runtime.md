# Emulator and ports

[Back to index](../related-work.md). Neither is vendored. Read 2026-12-13.

## mGBA - the emulator we test with

MPL-2.0. Two builds in `thirdparty/mGBA/`, both downloaded by hand
(`thirdparty/README.md`):

- the 0.10.5 window program, for playing (`workspace play`, the editor's button);
- the libretro core `libretro/mgba_libretro.dll` (buildbot nightly of
  2026-12-19), which `ffta/core/mgba.py` runs without a window for the boot
  tests. It takes the `frames` arguments of gba-recomp listed below, so
  `RECOMP=path/to/recomp.exe` puts the tests back on that. It reports
  `unhandled_swis: 0` always, and its frame hashes are not gba-recomp's.

The 0.10.5 window program loads Lua scripts only from its menu, so it is not
used for tests. A new-game save made on mGBA holds the same data as one made on
gba-recomp, in other flash sectors.

## gba-recomp - the earlier one, still usable

A Rust static recompiler with a prebuilt CLI. MIT + Apache-2.0, `gamedb.sqlite`
CC0. `tests/boot_test.py` finds it via `--recomp`, `$RECOMP`, then `PATH`.

```
recomp frames <rom> --frames N --demo --sav <save> --out f.ppm
```

prints a frame hash, DISPCNT, PC, CPU mode and the unhandled-SWI count.

A local build, `E:/BGA/out/windows/recomp.exe`, adds to
`frames`: `--dump-at F,F` (a hash and `x_F.ppm` per mark in one run),
`--save-state` / `--load-state` (frame numbers stay absolute) and `--any-rom`
(load a state into another ROM; not tried with a patched one, not used here).
The same state format serves F5/F8 in windowed `play`.

- FFTA is not in `gamedb.sqlite`, so only the interpreter path (`frames`) is used.
- `gba-pack` pins ROM and BIOS by SHA-256, so a packaged build refuses a modded
  ROM. We ship `.gba` + `.bps`.

## ffta-recomp (james2doyle) - a PC port

`github.com/james2doyle/ffta-recomp`, PolyForm Noncommercial 1.0.0. Static
recompilation for Linux, Windows, Steam Deck and Android, with widescreen,
shaders and save states. It needs the user's ROM and checks its hash; no asset
or format changes. Untested: whether it rejects a modded ROM (we expect so).
