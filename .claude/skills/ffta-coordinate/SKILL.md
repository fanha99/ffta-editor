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

## 2. How many agents, and their cost

`~/.claude/usage.json`, before starting or resuming any. `five_hour`: up to 80% 2
agents, over 80% 1, over 90% none.

Most of the cost is an agent reading its own context again at every call
(measured 2026-12-25: 65%, at 175-240k tokens a call). So:

- One small part a subagent: one screen, one clip, one spell routine. The next
  part goes to a new agent, not to the same one.
- A session of the user's own (`spells`, `world`, in a worktree beside this
  folder) gets a package: several small items in order, a commit each, one report
  at the end, then it stops. The user clears it before the next package.
- Resume an agent only within 5 minutes of its last call or for a small fix: later
  its whole context is written to the cache again. Do not stop one halfway; let
  it finish the item, commit and report.
- Agents compact by `autoCompactWindow` in `~/.claude/settings.json`, which is set
  per model id: when Sonnet's id changes, add the new one.

## 3. A worktree each

```sh
git worktree add -b wt-NAME <scratchpad>/NAME master
```

To reuse one whose work is merged: check `git status --short` there is empty,
then `git merge --ff-only master` in it. `rom/`, `vendor/` and `thirdparty/` are
not in a worktree; the brief gives their paths.

## 4. The brief

The user may ask for more agents than section 2 gives: their word wins that time.

Agent type `ffta-coder` (`.claude/agents/ffta-coder.md`): Sonnet, few tools, and
the standing rules, environment, libraries and report format already in it. Do not
repeat those. A stronger model only for a part where Sonnet has already failed,
and say so to the user. The brief is short and holds:

- the worktree path and branch;
- the goal, what must stay as it is, and where to stop;
- the files it owns, and which files other agents own;
- what to read, found by you with grep: file and line range or section, the ROM
  addresses already known, one finished part to copy the pattern from. Not "read
  the docs"; name the sections of the skill that apply (`ffta-opcode`,
  `ffta-spell`, `ffta-worldmap`, `ffta-clan`), as a file path.

## 5. While they run

Do not do their work or edit their files. Do not guess at results: until an
agent reports, it is still running. Correct one with SendMessage; it keeps its
context.

## 6. Review and merge, one branch at a time

1. `git diff master...wt-NAME`: read all of it. Look for files read or written
   outside those libraries (search the diff for `open(`, `csv`, `json`,
   `Image.open`, `struct.unpack`, `os.path.join`), a second copy of something
   that exists, `#` comments, checks that cannot fail, untranslated strings, plain Qt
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
- Routines read: `docs/code-map.md`; those the decomp has wrong or no C for:
  `docs/decomp-gaps.md`.

Commit to local `master`; push only when the user asks.

## 8. Finish

Report in Vietnamese: what each part now does for the user, where to try it,
what was tested and what was not, and what to do next. Remove only worktrees
made in this session whose branch is merged (`git worktree remove`, without
`--force`); other sessions have theirs.
