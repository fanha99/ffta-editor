---
name: ffta-coordinate
description: Coordinate several subagents on FFTA-MOD - pick work from the to-do list, split it into parts that do not share files, brief each agent in its own git worktree, review the diffs, merge into local master, test once and update status and the ROM map. Use when asked to divide work among subs, to coordinate or run agents in parallel (chia việc, gọi sub, điều phối), or to merge what agents finished.
---

# Coordinating subagents

The main session plans, reviews, merges, tests and updates the shared docs. The
agents write the code. Answer the user in Vietnamese.

## 1. Choose the work

- Read `docs/status.md` (To do), then the topic file of each candidate. Rate
  each: size, what it blocks, which files it touches, what is still unknown.
- Show the split as a short table (part, work, why) and wait for the user's
  go-ahead, unless they already told you to run it.
- Once a round is running, start the next to-do items on your own as soon as an
  agent is free and they share no files with what runs; do not wait for a merge.
  Tell the user what was started.
- Two parts that edit the same files do not run together: put one off, or name
  in both briefs who owns the file.
- Matching the game's own code comes first. Changes of ours to how the game
  works (patched routines, lifted limits) go into "Suggestions" of
  `docs/status.md` and are not built until the user picks one.
- Where the game's code must be read first, or new code may have to go into the
  game, the agent only investigates and reports. The user chooses the approach
  before anyone builds it.

## 2. How many agents

`~/.claude/usage.json`, `five_hour.used_percentage`, before starting or resuming
any: up to 80% 3-4 agents, over 80% at most 2, over 90% none.

## 3. A worktree each

```sh
git worktree add -b wt-NAME <scratchpad>/NAME master
```

To reuse one whose work is merged: check `git status --short` there is empty,
then `git merge --ff-only master` in it. `rom/`, `vendor/` and `thirdparty/` are
not in a worktree; the brief gives their paths.

## 4. The brief

General-purpose agent, all agents started in one message. Model by difficulty, to
save tokens: `sonnet` unless there is a reason; a stronger one only for a part
where Sonnet has already failed or got stuck, and say so to the user. Resume an
agent that knows the routine (SendMessage) instead of starting one that must read
it again, unless its context is nearly full. An agent starts knowing nothing, so
the brief holds:

- the worktree path and branch, and to never edit `E:/FFTA-MOD` itself;
- what to read first: `CLAUDE.md`, the topic docs, the skill that covers the
  work (`ffta-opcode`, `ffta-spell`, `ffta-worldmap`, `ffta-clan`);
- the goal, what must stay as it is, and which files other agents own;
- for the editor: strings in English and Vietnamese, inputs from
  `ffta/ui/inputs.py` (they ignore the mouse wheel), reuse of existing forms;
- files and pictures only through the project's libraries, no reader, parser,
  decoder or writer of its own: `ffta/core/files.py` (workspace and assets
  files), `ffta/playdata.py` and the `playfiles.py` of spells and sound,
  `ffta/scene/effectfiles.py` and `numbers.py` (scene effects), `ffta/pic/`
  (PNG, colours, tiles, pieces, drawing). What a library lacks is added there or
  reported. The report lists which calls read and write the new data;
- the environment:
  `FFTA_ROM="E:/FFTA-MOD/rom/Final Fantasy Tactics Advance (USA).gba"`,
  `FFTA_MGBA_CORE="E:/FFTA-MOD/thirdparty/mGBA/libretro/mgba_libretro.dll"`,
  `QT_QPA_PLATFORM=offscreen`, `PYTHONUTF8=1`;
- one quick check of its own part, not the suites; a new check must be able to
  fail (compare with a run without the change);
- keep CRLF; temporary files under the worktree's `build/`, its own removed at
  the end; the ROM is never written, nothing taken from it is committed;
- `E:/FFTA-MOD/vendor/fftadecomp` has no licence: facts only, no copied code;
- a denied command is reported, not worked around;
- it updates its topic docs, not `docs/status.md` or `docs/rom-map.md`;
- commit on its branch, no push, no merge; `Co-Authored-By` is the only trailer,
  never a `Claude-Session` line;
- the report: changes by file, the test command and its result, what is not
  verified, and every new fact about the ROM (address, extent, link, count).

## 5. While they run

Do not do their work or edit their files. Do not guess at results: until an
agent reports, it is still running. Correct one with SendMessage; it keeps its
context.

## 6. Review and merge, one branch at a time

1. `git diff master...wt-NAME`: read all of it. Look for files read or written
   outside those libraries (search the diff for `open(`, `csv`, `json`,
   `Image.open`, `struct.unpack`, `os.path.join`), a second copy of something
   that exists, checks that cannot fail, untranslated strings, plain Qt
   inputs, claims in the docs that the report does not support.
2. Look yourself at the frames behind a claim that something shows in the game.
3. Send faults back to the same agent; fix only trifles yourself.
4. `git merge --no-ff wt-NAME`. On a conflict keep the meaning of both sides.

After the last merge run the suites that cover the changes, once (`ffta-test`),
with `--boot` only where the write path or offsets changed.

## 7. Shared docs, in the same round

- `docs/status.md`: one line per item, "booted" only if it was.
- `docs/rom-map.md`: every new or corrected area, with every column filled, the
  gap column too (`python research/rom_map.py OUT.json` gives the gaps), the
  area in `research/rom_map.py`, and the percentage there and in
  `docs/formats.md`.
- Diagrams: boxes and arrows in `research/rom_map_svg.py`, then run it and look
  at the pictures.
- Routines the decomp has wrong or no C for: `docs/decomp-gaps.md`.

Commit to local `master`; push only when the user asks.

## 8. Finish

Report in Vietnamese: what each part now does for the user, where to try it,
what was tested and what was not, and what to do next. Remove only worktrees
made in this session whose branch is merged (`git worktree remove`, without
`--force`); other sessions have theirs.
