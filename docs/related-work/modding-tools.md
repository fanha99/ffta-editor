# Editors and modding tools

[Back to index](../related-work.md).

## ffta-composer - `vendor/ffta-composer`

`github.com/ffta-decomp/ffta-composer`, last commit 2026-11-26. A browser scene
and dialogue editor. **GPL-3.0-only** with an attribution notice; no code of it
is in this repository.

Taken from `docs/scene-vm.md`, each re-checked against the ROM:

- a script is read by extent, trailing `0xFF` is padding, `0x17` ends a script
  ([scripts](../formats/scripts.md), "Where a script ends");
- the opcodes with relative targets (`0x19`, `0x64`..`0x71`).

Our opcode names come from our own disassembly, with its table as a second
opinion. It inserts dialogue by jumping to the tail and back
(`src/insertion.mjs`); we recompute jumps from labels.

Not yet used:

- **two-way choice** without new code: `0x0F` shows the menu, `0x71` branches
  when the result is zero; B cancel takes the other path
  (`docs/native-choice-regression.md`);
- spare scene ids 234..239 (not checked).

## FFTAUtils (spiiin) - not vendored

`github.com/spiiin/FFTAUtils`, 2014, abandoned, no licence. A WinForms map
editor. We cover everything in it. One idea: it exports into CadEditor, an
existing level editor, instead of having its own GUI (read 2026-12-13).

## FFTA web guide - `vendor/FFTA`

`github.com/ssaha2579/FFTA`. A C# web page about races and jobs for players. No
ROM data or formats.
