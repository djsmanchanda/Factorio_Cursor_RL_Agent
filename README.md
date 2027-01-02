<!-- Path: README.md | Purpose: Entry points for Forge and the archived Factorio agents. -->
# Forge

Forge builds a factory inside Factorio 2.1.28, from hand-mined ore to space travel and production on other planets. The [belt factory](forge/belt/README.md) is under development. Select it with `--mod belt`. The runner also supports the robot-fed factory in `forge/mod/`, its default.

## Tick-zero record

**20h 30m 15s of game time (4,428,900 ticks)** from a fresh start to the Solar System Edge on `rich-4` in Factorio 2.1.28. This is the fastest verified single-map finish as of 2 January 2027.

The belt factory visited Vulcanus, Fulgora, Gleba and Aquilo in that order with biolabs enabled. Run `spd28w167-zero-VFG-rich-4` recorded the Edge victory before the job was cancelled at tick 4,509,000.

## Getting started

- Start with the [runner guide](forge/README.md) and [shared baseline](forge/BASELINE.md).
- Run [offline checks](docs/testing.md) without a game or private lab.
- Use [Forge Operations](forge/OPERATIONS.md) for all games. Only use disposable worlds. Keep the [playground save](saves/README.md) unchanged.
- The independent [belt verification pilot](verification/belt/README.md) retains its geometry modules under `planners/`.

The previous deterministic, RL and Laya systems are [archived together](old-workflows/README.md). That guide explains how to recover their original file layout for existing forks.

## License and contributor credit

**All rights reserved.** [Request written permission](https://github.com/djsmanchanda/Factorio_Cursor_RL_Agent/issues/new) before copying, adapting, redistributing or recreating Forge using material covered by the [license](LICENSE).

For approved reuse, list **[Divjot Singh Manchanda (@djsmanchanda)](https://github.com/djsmanchanda)** as a Forge contributor and link back to this repository. Credit alone does not grant permission.
