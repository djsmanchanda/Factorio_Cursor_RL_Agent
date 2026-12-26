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

## Paid asteroid collector and V4

The portless Factorio 2.1.25 `platform-collector` benchmark continues from the
paid hub. The original fixture has 50 sets of rocket ingredients and spends
them on its first flight. The continuation starts with 50 additional processing
units, 50 low-density structures and 50 rocket fuel in its three source chests.
Its separate collector assembler and two inserters are scaffolded. Its input
chest begins with 20 low-density structures, eight electric engine units and
five processing units. These are the only added inputs.

The existing bot-built feeds continue delivering rocket ingredients. After
native platform research unlocks the collector recipe, the fixture's tick
driver configures the collector assembler and its inserter loads the finished
item into the next rocket. The same driver projects three foundation ghosts.
Native platform construction consumes three of the ten foundation items that
arrived with the paid starter pack.

The second rocket carried exactly one normal collector when ordered to the
existing hub at tick 21,720 and launched at tick 22,882. The silo had consumed
100 sets of rocket ingredients across both flights. At tick 23,880 the hub held
the collector, the platform had 103 foundation tiles, and space-science research
was still locked. The shared layout executor accepted one collector ghost.
At tick 23,944, native platform construction installed collector unit 64 on
platform 1 and `on_research_finished` reported `by_script=false` for
`space-science-pack`. The next sample confirmed the collector item had been
consumed and the recipe was enabled. The unlock took 359.1 game seconds from
the first feed submission at tick 2,400.

Run `python -m pytest tests/test_rocket_feed.py -k collector` with the private
2.1.25 engine and matching data. This is fixture evidence for the delivery,
construction and V4 trigger. The benchmark stops its actions at that gate.

### Opt-in Laya operation

Use [the collector variant](../rl/laya_variants/ops-platform-collector.json)
in a fresh disposable Python runner with `--actions deterministic`. It also
enables the existing rocket feed and starter launch. During the normal Laya
decision window, `platform_collector` offers the next available step for the
surveyed platform and hub over Nauvis. It spends native hub stock on up to three
foundation ghosts at the starter hub's north edge, orders a ready rocket with
exactly one normal collector as cargo, and sends the paid collector ghost to
the shared layout executor once the hub has received the item. It can also
install a normal collector already present in the selected hub.

The native save retains the platform, hub, surface and shipment identity.
Retries observe a pending shipment or ghost before offering another mutation.
A shipment with missing readback remains fenced, and a mismatched destination,
mixed cargo, missing stock or obstructed site produces a typed blocker. V4
verification requires the exact installed collector, the hub-stock debit, and
the native force unlock. The prepared fixture still supplies the infrastructure,
the second rocket's ingredients and the collector assembler's input bill.
The benchmark drives the shared native steps and exercises the session dispatch
with their captured replies. The normal Laya menu path is tested separately.
