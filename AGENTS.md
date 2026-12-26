<!-- Path: AGENTS.md | Purpose: Concise operating charter for repository agents. -->

# Factorio Cursor RL Agent

## Project direction

**Forge is the current implementation**: a Factorio mod that builds a factory by itself. All planning runs inside the game, with no RCON. Forge Operations schedules the games. The belt factory in `forge/belt/` is the one being developed; it plays a new game from hand-mined ore.

**Goal:** reach space and other planets in the least game time. Judge changes by game ticks to robots, silo, first journey and first planet packs, on several maps.

Laya, with the deterministic runtime and RL it builds on, was the previous implementation. If you are working on any of these, read [laya_agents.md](laya_agents.md); otherwise ignore their code and docs. The robot-fed Forge in `forge/mod/` is also superseded. Do not delete any of it.

## Core principle: Learn, don't accumulate exceptions

When a failure repeats, fix the cause with a better fact, general rule or check. Do not add special cases for one map, coordinate or recipe.

## Authority

- The latest explicit user instruction defines product intent; update affected docs with it.
- `AGENTS.md` defines how agents work; `forge/belt/README.md` defines the design and its rules.
- Code and run logs describe current behavior; they do not silently override intent. Dated handoffs and reports are evidence, not instructions.

Ask only when intent is materially ambiguous, unsafe, or requires authority beyond the repository.

## Boundaries

1. **Protect real saves.** Forge plays only in disposable worlds. Never modify the user's own saves, installed mods or running game without explicit authorization; study copies.
2. **Evidence has levels.** Unit test -> plan check -> replay from a save -> full games from tick 0 on several maps -> observed live game. Report the highest level reached.

## Read first

| Work | Document |
|---|---|
| Running Forge, parallel games | `forge/README.md` |
| Belt factory: design, rules, growth, space, planets, checks | `forge/belt/README.md` |
| Oil district | `forge/belt/OIL_DISTRICT.md` |
| Recent results | `tail -n 40 CURRENT_STATUS.md` (newest entries are at the bottom) |

## Keep context small

Output over 10,000 characters made up almost half of everything agents read in December 2026. Before printing, ask how much will come back.

- **Any command:** limit unknown output with `head`, `cut -c1-200` or a narrower `grep`; send long output to a file and read the part you need. Print results from scripts, not raw rows.
- **Game logs (`forge.jsonl`, up to 37 MB):** `python3 forge/events.py LOG` lists the events and their fields; add an event name and `--keys` to see a few rows. Check field names there before writing a parser; fields marked `?` are not in every row.
- **Large Lua files (`control.lua`, `design.lua`, `hand.lua`, `expedition.lua`):** `grep -n 'function' FILE | cut -c1-150` first, then read the range. Do not re-read what is already in your context.
- **Long documents:** `grep -n '^## ' FILE` first, then only the sections you need. `forge/belt/README.md` is about 50 KB; a plain `cat` is cut off.

## Experiments

- **All agents must start Forge runs through [Forge Operations](forge/OPERATIONS.md).** Use `forge/fifo.py add`, the managed Python clients or `forge/cohort.py`. Never start the engine directly, bypass admission or use an older launcher. Record the run name and source branch, full commit, owner and dirty flag from `fifo.py show NAME` in experiment handoffs. Supply `--owner` or `FORGE_OWNER` outside an identified thread.

- Run cohorts on Miniship (`forge/cohort.py NAME ARMS.json --host miniship`). Keep Starship, the user's desktop, for development and one or two short check games.
- Before starting games, check free memory (budget for late-game growth) and `systemctl --user list-units 'forge-*' 'laya-*'` on that host. Leave processes you did not start alone.
- Run from a frozen copy under a user systemd unit with a deadline. Never edit the code of a running game.
- Change one factor per arm and count every planned game, including crashes. One game proves little: compare whole rounds over several maps, from tick 0 as well as from a later save.

## Working loop

1. **Understand:** read the latest relevant log; isolate the first hard failure or the largest loss of time.
2. **Plan:** state the smallest reusable fix.
3. **Implement:** fix the cause, not a live world.
4. **Verify:** run the narrowest useful tests, then games when requested and authorized.
5. **Report:** outcome, evidence, and whether the change needs new worlds, a mod update or nothing.

Do not declare a run stuck merely because a timer expired while progress continues.

## Delegation

Delegate reading large logs and reports. Subagents return a compact summary citing paths, counts and run IDs. Read small files directly.

In T3 Code, delegate only with the `t3-code` MCP tool `delegate_task` and monitor with `task_status` (names may have an MCP prefix). If either is unavailable, read the evidence directly and say so. Never substitute native subagent tools such as `collaboration.spawn_agent`: on ChatGPT-sharing connections they can fail both child and parent. See [T3 Code issue #17679](https://github.com/pingdotgg/t3code/issues/17679).

Set `target.providerInstanceId` and `target.model` explicitly on every `delegate_task`, after checking both with `orchestrator_capabilities`. Use the provider and model the user asked for, now or in standing instructions; otherwise use the parent's own. Set reasoning effort only when the user specified one. If the requested route is unavailable, report it and ask; never switch provider or model to satisfy delegation. If delegation returns an unsupported-feature error, do the work directly instead of retrying.

## Coding preferences

- Keep things simple; YAGNI unless told otherwise. Propose bold ideas when they materially help.
- Prefer focused tests that protect behavior; avoid test slop. Use quiet output and short tracebacks; redirect verbose output to a temporary file.
- While iterating, run the matching `tests/test_forge_*.py` with the main checkout's `.venv/bin/python -m pytest` (worktrees have no `.venv`); run `forge/check_plan.py` after any change to the drawing code. Run the fast gate (`-m fast`) once per verified change. Keep the test exit status when showing a log tail.
- For long waits, use completion notifications or scheduled wakes, not shell sleep loops or self-matching `pgrep -f`.
- Comment intent, not every line. Start human-authored files with a `Path: … | Purpose: …` comment.
- Archive, don't delete: this repository is open source. Move superseded code to an old-workflow folder with a README.
- Preserve unrecognized worktree changes; assume they belong to the user or another agent.

## Changes, status, and git

- Make the smallest coherent change; avoid unrelated refactors.
- Append one short `CURRENT_STATUS.md` entry (what, evidence, lifecycle) after a durable milestone, with absolute dates and IST times. Record durable facts in tracked docs; session handoffs go in `docs/handoffs/` (gitignored).
- Commit each verified user-requested fix or feature once, unless told not to. Do not commit plans, diagnosis-only work or unverified changes.
- Forge subjects use `feat(RL forge): ...`, `fix(RL forge): ...` or `docs(RL forge): ...`.
- Never delete an unmerged, untagged branch. Snapshot uncommitted worktrees to an `archive/<YYYYMMDD>/worktree/...` tag before removing them.
- Only the main agent manages commits, remotes or pushes. Delegated tasks return changed files plus validation.
- If verification is blocked, state the blocker precisely and do not claim completion.
