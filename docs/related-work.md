# Related work

What else exists and what we take from it. Read this page, then only the topic
you need. `vendor/` is gitignored. Checked **2026-12-18** unless a date is given.

| Topic | Read it when | File |
|---|---|---|
| Decompilations (FFTA GBA) | you need what a routine does, or a table's fields | [decompilations](related-work/decompilations.md) |
| Editors and modding tools | scripts, scene authoring, data editing | [modding-tools](related-work/modding-tools.md) |
| FFTA2 (Nintendo DS) | rarely | [ffta2](related-work/ffta2.md) |
| Emulator and ports | boot tests, distribution | [runtime](related-work/runtime.md) |
| Wikis and unread leads | cross-checking a fact | [references](related-work/references.md) |

## `vendor/` at a glance

| Folder | Game | Licence | Value to us |
|---|---|---|---|
| `ffta-decomp-fftadecomp` | GBA | docs CC BY 4.0, `tools/` MIT, C: none | **high**: first place to look for code |
| `charlie-troy-ffta-decomp` | GBA | none | **high**: field meanings (missions, AI, jobs, items) |
| `FFTA_Engine_Hacks` (LeonarthCG) | GBA | none | **high**: new jobs, items, formats of mods built on it |
| `ffta-composer` | GBA | GPL-3.0-only | **medium**: script VM, native choices |
| `fftadecomp` (shubshub) | GBA | none | **low**: superseded, still cited by our docs |
| `jcollingj-ffta-decomp` | GBA | none | **none** |
| `fftadecomp-kit` | GBA | none | **none**: matching tooling only |
| `FFTA` (ssaha2579) | GBA | none for its own code | **none**: web player guide |
| `ffta2-editor` | DS | MIT | **none** left: one fact taken |
| `ffta2-decomp-public` | DS | CC0 | **none** now |
| `FFTA2-One-Screen` | DS | MIT | **none** |

The "none" folders can be deleted without losing anything this project uses.
`ffta2-decomp-public` also holds untracked files that are not part of the
repository (`*.nds`, `mwccarm.zip`): keep those if they are wanted.

## Rules

1. Unlicensed code (and the recovered C in `ffta-decomp-fftadecomp`): read for
   facts, never copy. Re-check every fact against the ROM before a tool uses it.
2. MIT code may be copied only with its notice. GPL code would bring its licence
   with it, so none is copied.
3. Cite the source of any fact we have not measured ourselves.
4. When an external claim and our measurement disagree, measure again and record
   which one holds.
