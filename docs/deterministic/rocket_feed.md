<!-- Path: docs/deterministic/rocket_feed.md | Purpose: Describe selection, funding and native evidence for the disposable rocket-feed operation. -->

# Physical feed for the first rocket part

Use the [rocket-feed variant](../rl/laya_variants/ops-rocket-feed.json) with
the deterministic Laya action path on a prepared, disposable Space Age world.

```sh
python tools/run_laya_mixed.py run --root <prepared-disposable-world> \
  --actions deterministic --variant docs/rl/laya_variants/ops-rocket-feed.json
```

The variant adds an option to an existing decision window. Existing research
and phase termination rules still apply. For a compound variant, set
`ops_rocket_feed` to true in its settings. Measurement-only runs omit the
operation. The selected-operation API is also available on a disposable
`DeterministicSession` via `rocket_feed_observation()` and
`run("rocket_feed", silo_unit=..., selection=...)` with
`rocket_feed_enabled` set.

## Eligibility and execution

- Space Age is loaded on Nauvis/player. Rocket silo research is complete and
  the installed, active, powered silo exposes the enabled rocket-part recipe
  with zero parts and no craft already in flight.
- The silo input buffer and surveyed feeds are short of at least one ingredient
  for one live recipe craft. A legal direct link from an adjacent wooden, iron
  or steel chest covers each shortage. A new source has no installed competing
  inserter draw and contains only normal-quality rocket-part ingredients.
- Each selected tile is clear of ghosts, placeable, powered from the silo's
  grid, and inside a common construction network with robots and the full
  inserter bill. The shared material preflight checks the bill against other
  commitments. The selection binds the silo and source unit numbers, directions,
  exact tiles and recipe bill, and the operation takes a fresh survey before
  submitting an atomic inserter-ghost plan through the existing layout executor.
- The receipt `rocket_parts_advanced` requires the selected installed native
  pickup/drop links and a later sample with a positive rocket-part count on
  the same silo. Pending construction and crafting have separate receipt
  codes. Inherited parts, missing research or silo, power, coverage, occupied
  tiles and adjacent stock shortages remain explicit observation conditions.
  The operation supplies adjacent stock only. Preparing the silo, siting
  remote supply routes, making its inputs and launching are separate work.

## Shipped Space Age 2.1.25

`space-age/base-data-updates.lua` makes the native silo require 50 parts and
each part consume one processing unit, one low-density structure and one
rocket fuel. The research uses automation, logistic and chemical science and
unlocks the silo, rocket-part recipe and space platforms. The logistic
system requires space science, so requester chests cannot be assumed for the
first rocket. Farther progression runs through native platform travel,
including the Aquilo-to-solar-system-edge route unlocked by
`stellar-discovery-solar-system-edge` after fusion reactor and railgun research.

The standalone native benchmark installs fixture research, production
equipment and power, plus precursor stock and construction supplies. The
assemblers craft the three rocket ingredients and feed ordinary source chests.
The shared Factorio executor submits three inserter ghosts, bots build them,
and the native silo reaches one of 50 parts. This is isolated engine evidence
for the feed operation. Factory-earned silo research, sustained rocket
production, launch, platform travel and victory were outside the benchmark.

Enable the variant in a fresh or restarted disposable Python runner. The
survey is embedded Python-owned Lua, so the current layout executor works
without a mod deployment or Factorio reload.

## First paid platform launch

The [platform starter launch variant](../rl/laya_variants/ops-platform-starter-launch.json)
includes the feed option and the separate `platform_starter_launch` operation.
Use it with `--actions deterministic` on a prepared disposable Space Age
world. The launch option requires a native `rocket_ready` silo carrying exactly
one normal starter pack, with space platforms unlocked and no existing platform
request. The native part counter resets during assembly, so the gate uses the
engine's ready state. Missing research, incomplete assembly, missing or mixed
cargo, and an existing destination are typed conditions. The operation orders
launch to a native platform awaiting its starter pack and verifies the later
launch count, matching hub over Nauvis, and native `space-platform` research
trigger. A timeout preserves a pending delivery receipt.

The bounded Factorio 2.1.25 build 88022 benchmark began with researched
`rocket-silo`, `processing-unit`, `low-density-structure`, and `rocket-fuel`,
an installed silo, power, roboport, three construction robots, three stocked
inserters, source assemblers and chests, and a starter-pack assembler with its
physical cargo feed. Each rocket ingredient chest began with 49 items and its
assembler had precursors for one more. The starter-pack assembler received
60 platform foundations, 20 steel plates and 20 processing units. No platform
or ready rocket existed at setup.

At tick 2,400 the shared layout executor submitted three funded inserter ghosts
to connect the source chests. Construction robots installed them. Native
inserters and assemblers carried production forward without fixture changes
to cargo or recipe inventories after setup. The silo consumed 50 of each rocket
ingredient, and the paid starter pack occupied the rocket's cargo inventory.
The launch operation ordered at tick 12,720, `on_rocket_launched` fired at
13,882, and the hub and 100 foundation tiles were observed at 14,400, 200 game
seconds after the feed submission. The force recorded one launch and the
starter-pack cargo was spent. The native fixture exercised both shared actions
under its bounded tick driver. The Laya menu and dispatch are covered separately.

The platform now needs a delivered and installed asteroid collector to trigger
`space-science-pack`. Power, asteroid processing, orbital assembly and return
cargo to a landing pad are still needed for the first delivered space science.
Activation uses a fresh disposable Python runner with the launch variant.
