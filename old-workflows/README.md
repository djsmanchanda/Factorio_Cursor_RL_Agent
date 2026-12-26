<!-- Path: old-workflows/README.md | Purpose: Locate retired systems and recover their original layout. -->
# Retired Factorio agents

[Deterministic, RL and Laya](deterministic-rl-laya/README.md) share planners, mods, build scripts, tests and data contracts. They are frozen together at `f6c6eaa2a1d53cee4a30cb50fd723e29a40ad783`. Treat paths and instructions inside that directory as historical, relative to the old repository root. Its workflows, service files and agent skills are inactive. Do not install, deploy or start them against an existing lab, game or save.

The archive keeps matching copies of four geometry modules used by the [belt verification pilot](../verification/belt/README.md), test package files, the case check, CI definition and save notes. Maintain active code at the repository root. Forge uses neither this directory nor its dependencies. The [playground save](../saves/README.md) remains at the root.

## For existing users and forks

From the repository root, export the full pre-move tree into a fresh directory when old imports, deployment paths, shared docs or the matching save are needed. Use a checkout with the commit in its history.

```sh
snapshot=$(mktemp -d)
git archive f6c6eaa2a1d53cee4a30cb50fd723e29a40ad783 | tar -x -C "$snapshot"
```

For offline historical tests alone, use an isolated environment with the archived requirements and run `python -m pytest -m fast` from `old-workflows/deterministic-rl-laya/`. Git-root checks may skip there. Keep these dependencies out of Forge.
