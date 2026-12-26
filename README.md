<!-- Path: README.md | Purpose: Entry points for Forge and the archived Factorio agents. -->
# Forge

Forge builds a factory inside Factorio 2.1.28, from hand-mined ore to space travel and production on other planets. The [belt factory](forge/belt/README.md) is under development. Select it with `--mod belt`. The runner also supports the robot-fed factory in `forge/mod/`, its default.

- Start with the [runner guide](forge/README.md) and [shared baseline](forge/BASELINE.md).
- Run [offline checks](docs/testing.md) without a game or private lab.
- Use [Forge Operations](forge/OPERATIONS.md) for all games. Only use disposable worlds. Keep the [playground save](saves/README.md) unchanged.
- The independent [belt verification pilot](verification/belt/README.md) retains its geometry modules under `planners/`.

The previous deterministic, RL and Laya systems are [archived together](old-workflows/README.md). That guide explains how to recover their original file layout for existing forks.
