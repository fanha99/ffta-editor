# FFTA-MOD

Goal: ship a new campaign for Final Fantasy Tactics Advance (GBA), using the
game's own maps, sprites, text and music, by building tools rather than
hand-patching bytes.

State of the project and the to-do list: `docs/status.md` (read it when choosing
or closing work; an agent with a brief does not need it).

## Read only what the task needs

| Topic | File |
|---|---|
| ROM formats, by topic | `docs/formats.md` (index), then `docs/formats/<topic>.md` |
| How to make a map and a mission; traps | `docs/guide.md` |
| Which game routine does what | `docs/code-map.md` |
| Boot-tested images and controls | `docs/boot-tests.md` |
| Other projects, licences | `docs/related-work.md` |
| How to use the tools, layout, building the `.exe` | `docs/tools.md` |

## Rules

- ROM: USA only, SHA-1 `4ac05441f4de70a4ec3dd932116346c61b8783d9`, copied to
  `rom/Final Fantasy Tactics Advance (USA).gba` (never committed). Build tools
  and tests read it there unless `FFTA_ROM` or `--rom` says otherwise
  (`ffta/core/rompath.py`). Tools never write to it.
- A workspace holds only what differs from the ROM. Code reads the ROM or a
  workspace, never `assets/`: that is a dump to look at.
- Pictures (workspace and dump): one sheet per set plus a JSON/TSV
  saying which piece goes where. No per-frame or per-tile small files, no
  separate assembled copies. Every picture is edited in that form and cut back
  into ROM data by the build.
- No `#` comments in code (only `#!` lines and `# noqa`). ROM facts and reasons go
  in the topic docs.
- `vendor/fftadecomp` has no licence: read it for facts, never copy its code.
- After changing `ffta/`, `research/` or `tests/`, run only the suites that cover
  the change, once (`ffta-test` skill). An agent given part of a task runs one
  quick check of its own part; the coordinator runs the suites after the merge.
- Keep docs short: reference facts and open unknowns. No account of failed
  attempts for things that are solved.
- When a task is finished or a new gap is found, update `docs/status.md`: one
  line per item, details go in the topic file. An agent with a brief reports it
  instead.
