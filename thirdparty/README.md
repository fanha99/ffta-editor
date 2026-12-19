# Third-party programs

Nothing here is part of this repository or shipped with it: download it
yourself.

| Folder | Program | Used by |
|---|---|---|
| `thirdparty/gba-recomp/` | [gba-recomp](https://github.com/JRickey/gba-recomp/releases) (MIT or Apache-2.0): put `recomp.exe` and `gamedb.sqlite` here | `python -m ffta.workspace play DIR` |

`play` looks at `$RECOMP`, then anywhere under `thirdparty/`, then `PATH`.

[FFTARecomp](https://github.com/Jorge262007/FFTARecomp) is not used: its
version 3.1 README says the USA ROM, the only one these tools read, is not
supported for now (read 2026-12-19).
