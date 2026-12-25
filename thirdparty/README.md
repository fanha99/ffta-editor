# Third-party programs

Nothing here is part of this repository or shipped with it: download it
yourself.

| Folder | Program | Used by |
|---|---|---|
| `thirdparty/mGBA/` | [mGBA](https://mgba.io/downloads.html) 0.10.5 (MPL-2.0), the Windows portable build | `python -m ffta.workspace play DIR` |
| `thirdparty/mGBA/libretro/` | [mGBA libretro core](https://buildbot.libretro.com/nightly/windows/x86_64/latest/mgba_libretro.dll.zip) (MPL-2.0): `mgba_libretro.dll` | the boot tests (`ffta/core/mgba.py`), the editor's scene preview |
| `thirdparty/gba-recomp/` | [gba-recomp](https://github.com/JRickey/gba-recomp/releases) (MIT or Apache-2.0): put `recomp.exe` and `gamedb.sqlite` here | `python -m ffta.workspace play DIR`, the boot tests without mGBA |

`play` uses `$RECOMP` if set, else mGBA, else gba-recomp, each from
`thirdparty/` or `PATH`. On Linux an installed mGBA also counts (`mgba-qt` or
`mgba`), and the libretro core is `mgba_libretro.so`.

[FFTARecomp](https://github.com/Jorge262007/FFTARecomp) is not used by these
tools. It and gba-recomp both run the USA ROM (tested by hand, 2026-12-23),
whatever its version 3.1 README says.
