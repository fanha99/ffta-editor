# Emulator and ports

[Back to index](../related-work.md). Neither is vendored. Read 2026-12-13.

## gba-recomp - the emulator we test with

A Rust static recompiler with a prebuilt CLI. MIT + Apache-2.0, `gamedb.sqlite`
CC0. `tests/boot_test.py` finds it via `--recomp`, `$RECOMP`, then `PATH`.

```
recomp frames <rom> --frames N --demo --sav <save> --out f.ppm
```

prints a frame hash, DISPCNT, PC, CPU mode and the unhandled-SWI count.

The tests use a local build, `E:/BGA/out/windows/recomp.exe`, which adds to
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
